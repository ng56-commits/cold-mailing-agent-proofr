"""Extract structured founder profiles from bios using Ollama and store in startups.db."""

import csv
import json
import os
import sqlite3
import urllib.error
import urllib.request
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent
INPUT_CSV_PATH = DATA_DIR / "founders_input.csv"
CACHE_PATH = DATA_DIR / "raw" / "founder_cache.json"
DB_PATH = DATA_DIR / "startups.db"

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:3b")

EMPTY_EXTRACTION = {
    "college": None,
    "past_companies": [],
    "skills": [],
    "interests": [],
}


def load_founders_csv() -> list[dict[str, str]]:
    """Read data/founders_input.csv (utf-8-sig, tab/comma auto-detected), skipping empty bio_text."""
    if not INPUT_CSV_PATH.exists():
        raise FileNotFoundError(f"Missing input CSV: {INPUT_CSV_PATH}")

    rows: list[dict[str, str]] = []
    with INPUT_CSV_PATH.open("r", encoding="utf-8-sig", newline="") as f:
        header_line = f.readline()
        delimiter = "\t" if "\t" in header_line else ","
        f.seek(0)
        reader = csv.DictReader(f, delimiter=delimiter)
        for raw_row in reader:
            cleaned = {
                (k.strip() if k else k): (v.strip() if isinstance(v, str) else "")
                for k, v in raw_row.items()
            }
            if not cleaned.get("bio_text"):
                continue
            if not cleaned.get("startup_name") or not cleaned.get("founder_name"):
                continue
            rows.append(cleaned)
    return rows


def build_prompt(founder_name: str, startup_name: str, bio_text: str) -> str:
    """Build strict extraction prompt requiring only explicitly stated facts."""
    return (
        "Extract structured background facts for this startup founder from the bio text.\n"
        "Return ONLY valid JSON with this exact schema:\n"
        '{"college": string or null, "past_companies": [strings], '
        '"skills": [strings], "interests": [strings]}\n\n'
        "Rules:\n"
        "- Extract ONLY what is explicitly stated in the bio text. Never guess or infer.\n"
        "- Use null for college or [] for lists when not explicitly stated.\n"
        "- past_companies means previous employers only, NOT startups founded or co-founded "
        f"by the founder (do not include {startup_name} or their other own startups).\n"
        '- Normalise college names cleanly (e.g. "IIT Bombay", "IIT Kanpur", "IIT Kharagpur").\n'
        "- If several colleges/degrees are stated, put the undergraduate college in \"college\".\n\n"
        f"Founder: {founder_name}\n"
        f"Current startup: {startup_name}\n"
        f"Bio: {bio_text}\n"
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


def validate_extraction(data: object, startup_name: str = "") -> dict | None:
    """Validate and normalize the extracted JSON structure."""
    if not isinstance(data, dict):
        return None

    college = data.get("college")
    if college is not None:
        if not isinstance(college, str):
            return None
        college = college.strip() or None

    normalized: dict[str, object] = {"college": college}
    for key in ("past_companies", "skills", "interests"):
        val = data.get(key)
        if val is None:
            normalized[key] = []
            continue
        if not isinstance(val, list) or not all(isinstance(x, str) for x in val):
            return None
        items = [x.strip() for x in val if x.strip()]
        if key == "past_companies" and startup_name:
            startup_lower = startup_name.strip().lower()
            items = [x for x in items if x.lower() != startup_lower]
        normalized[key] = items

    return normalized


def extract_with_ollama(founder_name: str, startup_name: str, bio_text: str) -> tuple[dict, bool]:
    """Call Ollama with 1 retry; return (extraction_dict, reached_ollama)."""
    prompt = build_prompt(founder_name, startup_name, bio_text)
    reached_ollama = False

    for _ in range(2):
        try:
            raw = call_ollama(prompt)
            reached_ollama = True
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError, OSError):
            continue

        validated = validate_extraction(raw, startup_name=startup_name)
        if validated is not None:
            return validated, True

    return dict(EMPTY_EXTRACTION), reached_ollama


def load_cache() -> dict[str, dict]:
    """Load cached founder extractions keyed by (founder_name, startup_name)."""
    if not CACHE_PATH.exists():
        return {}
    try:
        data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_cache(cache: dict[str, dict]) -> None:
    """Persist founder extraction cache to disk."""
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(
        json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def cache_key(founder_name: str, startup_name: str) -> str:
    """Create a stable string key for (founder_name, startup_name)."""
    return f"{founder_name}||{startup_name}"


def main() -> None:
    rows = load_founders_csv()
    cache = load_cache()

    unmatched_startups: list[str] = []
    spot_check_rows: list[tuple[str, str, list[str]]] = []

    with sqlite3.connect(DB_PATH) as conn:
        startup_map = {
            name.strip().lower(): sid
            for sid, name in conn.execute("SELECT id, name FROM startups").fetchall()
        }

        for row in rows:
            startup_name = row["startup_name"]
            founder_name = row["founder_name"]
            startup_id = startup_map.get(startup_name.lower())
            if startup_id is None:
                unmatched_startups.append(startup_name)
                continue

            key = cache_key(founder_name, startup_name)
            cached = validate_extraction(cache.get(key), startup_name=startup_name)
            if cached is not None:
                extracted = cached
            else:
                extracted, should_cache = extract_with_ollama(
                    founder_name, startup_name, row["bio_text"]
                )
                if should_cache:
                    cache[key] = extracted
                    save_cache(cache)

            conn.execute(
                "DELETE FROM founders WHERE startup_id = ? AND LOWER(name) = LOWER(?)",
                (startup_id, founder_name),
            )
            conn.execute(
                """
                INSERT INTO founders (
                    startup_id, name, role, college, past_companies,
                    skills, interests, bio_text, bio_source_url
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    startup_id,
                    founder_name,
                    row.get("role") or None,
                    extracted["college"],
                    json.dumps(extracted["past_companies"], ensure_ascii=False),
                    json.dumps(extracted["skills"], ensure_ascii=False),
                    json.dumps(extracted["interests"], ensure_ascii=False),
                    row["bio_text"],
                    row.get("bio_source_url") or None,
                ),
            )
            spot_check_rows.append(
                (founder_name, extracted["college"] or "-", extracted["past_companies"])
            )

        conn.commit()

    if unmatched_startups:
        print("Unmatched startup_name(s):", ", ".join(unmatched_startups))
    else:
        print("Unmatched startup_name(s): none")

    print("\nfounder | college | past_companies")
    print("-" * 60)
    for founder_name, college, past_companies in spot_check_rows:
        print(f"{founder_name} | {college} | {', '.join(past_companies) or '-'}")


if __name__ == "__main__":
    main()
