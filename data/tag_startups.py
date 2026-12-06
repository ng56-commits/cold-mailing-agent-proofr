"""Two-stage classifier for active Indian YC startups (keyword pre-filter + Ollama LLM)."""

import json
import os
import re
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

INPUT_PATH = Path(__file__).resolve().parent / "raw" / "yc_india.json"
CACHE_PATH = Path(__file__).resolve().parent / "raw" / "llm_tags_cache.json"
OUTPUT_PATH = Path(__file__).resolve().parent / "startups_tagged.json"

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:3b")

# Deterministic keyword rules per category (matched as whole words, case-insensitive).
CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "AI/ML": [
        "ai",
        "artificial intelligence",
        "machine learning",
        "ml",
        "deep learning",
        "neural network",
        "neural networks",
        "computer vision",
        "nlp",
        "natural language processing",
        "predictive",
    ],
    "GenAI/LLM": [
        "llm",
        "llms",
        "gpt",
        "chatgpt",
        "genai",
        "generative ai",
        "foundation model",
        "foundation models",
        "rag",
        "copilot",
        "conversational ai",
        "chatbot",
        "chatbots",
        "agent",
        "agents",
        "agentic",
    ],
    "SaaS": [
        "b2b",
        "saas",
        "platform",
        "crm",
        "erp",
        "enterprise software",
    ],
    "DevTools/Infra": [
        "api",
        "apis",
        "sdk",
        "sdks",
        "infrastructure",
        "infra",
        "developer",
        "developers",
        "devtools",
        "dev tools",
        "open source",
        "open-source",
        "cli",
        "ci/cd",
        "observability",
        "deployment",
        "database",
        "databases",
        "kubernetes",
    ],
    "AI Automation": [
        "workflow",
        "workflows",
        "automate",
        "automates",
        "automated",
        "automating",
        "automation",
        "agents",
        "agentic",
        "autonomous",
        "rpa",
        "orchestration",
    ],
}

VALID_PRIMARY_CATEGORIES = {
    "AI/ML",
    "GenAI/LLM",
    "SaaS",
    "DevTools/Infra",
    "AI Automation",
    "Other",
}

KEEP_FIELDS = [
    "name",
    "slug",
    "website",
    "one_liner",
    "long_description",
    "team_size",
    "industry",
    "tags",
    "batch",
    "stage",
    "isHiring",
    "launched_at",
    "hq_in_india",
    "hq_city",
    "primary_category",
    "reason",
    "url",
]

# Precompile whole-word patterns so short terms like "AI" or "ML" do not match substrings (e.g. "retail").
CATEGORY_PATTERNS: dict[str, re.Pattern[str]] = {
    category: re.compile(
        r"\b(?:" + "|".join(re.escape(kw) for kw in keywords) + r")\b",
        re.IGNORECASE,
    )
    for category, keywords in CATEGORY_KEYWORDS.items()
}

INDIA_WORD_RE = re.compile(r"\bindia\b", re.IGNORECASE)


def extract_hq(all_locations: str | None) -> tuple[str, bool]:
    """Return (hq_city, hq_in_india) from the first semicolon-separated location."""
    if not all_locations:
        return "", False
    hq_city = all_locations.split(";")[0].strip()
    return hq_city, bool(INDIA_WORD_RE.search(hq_city))


def passes_stage1(company: dict) -> bool:
    """Stage 1 pre-filter: match keywords ONLY against one_liner and tags."""
    tags = company.get("tags") or []
    tags_text = " ".join(str(t) for t in tags) if isinstance(tags, list) else str(tags)
    searchable = f"{company.get('one_liner') or ''} {tags_text}".strip()
    if not searchable:
        return False
    return any(pattern.search(searchable) for pattern in CATEGORY_PATTERNS.values())


def build_prompt(company: dict) -> str:
    """Build the classification prompt for a single startup."""
    name = company.get("name") or ""
    one_liner = company.get("one_liner") or ""
    long_desc = (company.get("long_description") or "")[:400]
    tags = company.get("tags") or []
    tags_str = ", ".join(str(t) for t in tags) if isinstance(tags, list) else str(tags)

    return (
        "Classify this startup into exactly ONE primary_category from: "
        '["AI/ML", "GenAI/LLM", "SaaS", "DevTools/Infra", "AI Automation", "Other"].\n'
        "Rules:\n"
        '- Choose "Other" for fintech lending, marketplaces, logistics, hardware, '
        "edtech, healthcare services, or anything where software/AI is not the core product.\n"
        "- Give exactly ONE primary_category.\n"
        "- Return ONLY valid JSON matching:\n"
        '{"primary_category": "<one of the 6 options>", '
        '"is_software_product": true or false, '
        '"reason": "<under 10 words>"}\n\n'
        f"Name: {name}\n"
        f"One-liner: {one_liner}\n"
        f"Description: {long_desc}\n"
        f"Tags: {tags_str}\n"
    )


def call_ollama(prompt: str) -> dict:
    """Call Ollama /api/generate with temperature 0 and JSON output format."""
    payload = json.dumps(
        {
            "model": OLLAMA_MODEL,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0},
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        f"{OLLAMA_URL}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    return json.loads(body["response"])


def validate_classification(data: object) -> dict | None:
    """Validate LLM JSON schema and return normalized dict or None."""
    if not isinstance(data, dict):
        return None
    category = data.get("primary_category")
    is_sw = data.get("is_software_product")
    reason = data.get("reason")
    if category not in VALID_PRIMARY_CATEGORIES:
        return None
    if not isinstance(is_sw, bool):
        return None
    if not isinstance(reason, str) or not reason.strip():
        return None
    return {
        "primary_category": category,
        "is_software_product": is_sw,
        "reason": reason.strip(),
    }


def classify_with_ollama(company: dict) -> tuple[dict, bool]:
    """Classify a company via Ollama with 1 retry. Returns (result, should_cache)."""
    prompt = build_prompt(company)
    reached_ollama = False

    for _ in range(2):
        try:
            raw = call_ollama(prompt)
            reached_ollama = True
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError, OSError):
            continue

        validated = validate_classification(raw)
        if validated is not None:
            return validated, True

    fallback = {
        "primary_category": "Other",
        "is_software_product": False,
        "reason": "Classification failed",
    }
    return fallback, reached_ollama


def load_cache() -> dict[str, dict]:
    """Load cached LLM classifications keyed by slug."""
    if not CACHE_PATH.exists():
        return {}
    try:
        with CACHE_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_cache(cache: dict[str, dict]) -> None:
    """Persist LLM classification cache to disk."""
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with CACHE_PATH.open("w", encoding="utf-8") as f:
        json.dump(cache, f, indent=2, ensure_ascii=False)


def main() -> None:
    with INPUT_PATH.open("r", encoding="utf-8") as f:
        companies = json.load(f)

    active = [c for c in companies if c.get("status") == "Active"]
    stage1 = [c for c in active if passes_stage1(c)]
    print(f"Active: {len(active)} | Stage 1 pre-filter kept: {len(stage1)}")

    cache = load_cache()
    tagged: list[dict] = []

    for company in stage1:
        slug = company.get("slug") or company.get("name") or ""
        cached = validate_classification(cache.get(slug))
        if cached is not None:
            result = cached
        else:
            result, should_cache = classify_with_ollama(company)
            if should_cache and slug:
                cache[slug] = result
                save_cache(cache)

        if not result["is_software_product"] or result["primary_category"] == "Other":
            continue

        hq_city, hq_in_india = extract_hq(company.get("all_locations"))
        enriched = {
            **company,
            "hq_in_india": hq_in_india,
            "hq_city": hq_city,
            "primary_category": result["primary_category"],
            "reason": result["reason"],
        }
        tagged.append({field: enriched.get(field) for field in KEEP_FIELDS})

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_PATH.open("w", encoding="utf-8") as f:
        json.dump(tagged, f, indent=2, ensure_ascii=False)

    cat_counts = Counter(row["primary_category"] for row in tagged)
    hq_india_count = sum(1 for row in tagged if row["hq_in_india"])
    hiring_count = sum(1 for row in tagged if row["isHiring"])

    print(f"Total kept: {len(tagged)}")
    print("Count per primary_category:")
    for category in ("AI/ML", "GenAI/LLM", "SaaS", "DevTools/Infra", "AI Automation"):
        print(f"  {category}: {cat_counts[category]}")
    print(f"Count hq_in_india: {hq_india_count}")
    print(f"Count isHiring: {hiring_count}")
    print("\n15 sample rows:")
    for row in tagged[:15]:
        print(f"  - {row['name']} | {row['primary_category']} | {row['reason']}")


if __name__ == "__main__":
    main()
