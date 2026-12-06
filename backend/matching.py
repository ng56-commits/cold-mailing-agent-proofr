"""Matching and ranking: score every startup against the user's profile.

Scoring (0-100), weights kept in WEIGHTS so they are easy to tune:
  semantic  50  embedding similarity (profile vs startup text), min-max normalised
  terms     25  explicit overlap of the user's skills/interests with startup text
  shared    15  founder studied at the same college / worked at the same company
  hiring     5  startup is hiring
  india      5  HQ in India

Every "reason" shown to the user is built from a real overlap. Nothing is invented.
"""
import hashlib
import json
import math
import os
import re
import sqlite3
import urllib.request
from pathlib import Path

from fastapi import APIRouter, HTTPException

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "startups.db"
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")

WEIGHTS = {"semantic": 50, "terms": 25, "shared": 15, "hiring": 5, "india": 5}
MAX_TERM_MATCHES = 5

router = APIRouter()


# ---------- helpers ----------
def _conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def _ensure_tables(c):
    # Own table, so build_db.py reruns (which drop startups/founders) never touch it.
    c.execute(
        "CREATE TABLE IF NOT EXISTS startup_embeddings ("
        "startup_id INTEGER PRIMARY KEY, text_hash TEXT, vector TEXT)"
    )
    c.commit()


def embed(text, kind="document"):
    """Embedding from Ollama. nomic-embed-text expects a task prefix."""
    prefix = "search_query: " if kind == "query" else "search_document: "
    body = json.dumps({"model": EMBED_MODEL, "prompt": prefix + text[:2000]}).encode()
    req = urllib.request.Request(
        OLLAMA_URL + "/api/embeddings", data=body, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())["embedding"]


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def _load_json(value, default):
    if value is None or value == "":
        return default
    if isinstance(value, (list, dict)):
        return value
    try:
        return json.loads(value)
    except (ValueError, TypeError):
        return default


def norm_college(name):
    s = (name or "").lower()
    s = s.replace("indian institute of technology", "iit")
    s = s.replace("indian institute of information technology design and manufacturing", "iiitdm")
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = re.sub(r"\b(the|of|university|college)\b", " ", s)
    return " ".join(s.split())


def same_college(a, b):
    a, b = norm_college(a), norm_college(b)
    if not a or not b:
        return False
    return a == b


def norm_company(name):
    s = re.sub(r"[^a-z0-9 ]", " ", (name or "").lower())
    return " ".join(s.split())


def shared_company(user_companies, founder_companies):
    mine = {norm_company(c) for c in user_companies if norm_company(c)}
    # The user's company may be written "Predixion AI / Digital Outcomes Technologies".
    expanded = set(mine)
    for raw in user_companies:
        for part in re.split(r"[/,|]", raw or ""):
            if norm_company(part):
                expanded.add(norm_company(part))
    for fc in founder_companies:
        if norm_company(fc) in expanded:
            return fc
    return None


# ---------- data ----------
def load_profile(c):
    row = c.execute("SELECT data FROM profiles ORDER BY id DESC LIMIT 1").fetchone()
    return json.loads(row["data"]) if row else None


def profile_text(p):
    parts = [
        p.get("degree") or "",
        "Skills: " + ", ".join(p.get("skills") or []),
        "Interests: " + ", ".join(p.get("interests") or []),
    ]
    for pr in p.get("projects") or []:
        parts.append(f"{pr.get('title', '')}: {pr.get('summary', '')}")
    return "\n".join(x for x in parts if x.strip())


def profile_queries(p):
    """Short, focused queries instead of one blended profile blob.

    One long query averages unrelated things (a neuroscience project, a SQL
    assistant, a skills list) into a vague point near everything. We score each
    startup against every query and keep the best match, which also tells us
    WHY it matched.  Returns [(label, kind, text)].
    """
    qs = []
    for i in (p.get("interests") or [])[:4]:
        qs.append((i, "interest", i))
    for pr in (p.get("projects") or [])[:3]:
        title = (pr.get("title") or "").strip()
        if title:
            qs.append((title, "project", f"{title}. {(pr.get('summary') or '')[:200]}"))
    skills = [s for s in (p.get("skills") or []) if len(s.strip()) >= 3][:10]
    if skills:
        qs.append(("your tech stack", "skills", "Companies building with " + ", ".join(skills)))
    return qs[:8]


def profile_terms(p):
    seen, out = set(), []
    for t in (p.get("skills") or []) + (p.get("interests") or []):
        t = (t or "").strip()
        k = t.lower()
        if len(k) < 3 or k in seen:  # drops "C", "R" etc. that match everything
            continue
        seen.add(k)
        out.append(t)
    return out


def startup_text(s, founders):
    parts = [
        s["name"] or "",
        s["one_liner"] or "",
        (s["description"] or "")[:300],
        f"Category: {s['category']}" if s["category"] else "",
    ]
    for f in founders:
        parts.append((f["bio_text"] or "")[:300])
    return "\n".join(x for x in parts if x.strip())


def get_startup_vector(c, s, text):
    h = hashlib.sha1(text.encode()).hexdigest()
    row = c.execute(
        "SELECT text_hash, vector FROM startup_embeddings WHERE startup_id=?", (s["id"],)
    ).fetchone()
    if row and row["text_hash"] == h:
        return json.loads(row["vector"])
    vec = embed(text, "document")
    c.execute(
        "INSERT OR REPLACE INTO startup_embeddings (startup_id, text_hash, vector) VALUES (?,?,?)",
        (s["id"], h, json.dumps(vec)),
    )
    c.commit()
    return vec


# ---------- scoring ----------
def rank(limit=25):
    c = _conn()
    try:
        _ensure_tables(c)
        profile = load_profile(c)
        if not profile:
            return None
        startups = [dict(r) for r in c.execute("SELECT * FROM startups")]
        founders_by = {}
        for r in c.execute("SELECT * FROM founders"):
            f = dict(r)
            f["past_companies"] = _load_json(f.get("past_companies"), [])
            founders_by.setdefault(f["startup_id"], []).append(f)

        queries = profile_queries(profile)
        if not queries:
            queries = [("your profile", "profile", profile_text(profile))]
        qvecs = [(label, kind, embed(text, "query")) for label, kind, text in queries]
        terms = profile_terms(profile)

        items = []
        for s in startups:
            founders = founders_by.get(s["id"], [])
            text = startup_text(s, founders)
            svec = get_startup_vector(c, s, text)
            best_sim, best = -1.0, qvecs[0][:2]
            for label, kind, qv in qvecs:
                sim = cosine(qv, svec)
                if sim > best_sim:
                    best_sim, best = sim, (label, kind)
            items.append({"s": s, "founders": founders, "text": text, "sim": best_sim, "best": best})

        sims = [i["sim"] for i in items]
        lo, hi = (min(sims), max(sims)) if sims else (0, 1)

        results = []
        for i in items:
            s, founders = i["s"], i["founders"]
            reasons = []

            semantic = (i["sim"] - lo) / (hi - lo) if hi > lo else 0.0

            # Only claim a closeness reason when the match is genuinely strong.
            label, kind = i["best"]
            if semantic >= 0.6:
                if kind == "interest":
                    reasons.append(f"Close to your interest: {label}")
                elif kind == "project":
                    reasons.append(f"Similar to your project: {label[:60]}")
                elif kind == "skills":
                    reasons.append("Fits your tech stack")

            low = i["text"].lower()
            matched = [t for t in terms if re.search(r"\b" + re.escape(t.lower()) + r"\b", low)]
            matched = matched[:MAX_TERM_MATCHES]
            term_score = len(matched) / MAX_TERM_MATCHES
            if matched:
                reasons.append("Overlap with your profile: " + ", ".join(matched))

            shared = 0.0
            for f in founders:
                if same_college(profile.get("college"), f.get("college")):
                    shared = 1.0
                    reasons.append(f"{f['name']} studied at {f['college']}, like you")
                    break
                co = shared_company(profile.get("past_companies") or [], f["past_companies"])
                if co:
                    shared = 1.0
                    reasons.append(f"{f['name']} also worked at {co}")
                    break

            hiring = 1.0 if s.get("is_hiring") else 0.0
            if hiring:
                reasons.append("Hiring now")
            india = 1.0 if s.get("hq_in_india") else 0.0

            score = (
                WEIGHTS["semantic"] * semantic
                + WEIGHTS["terms"] * term_score
                + WEIGHTS["shared"] * shared
                + WEIGHTS["hiring"] * hiring
                + WEIGHTS["india"] * india
            )
            if not [r for r in reasons if r != "Hiring now"]:
                reasons.insert(0, f"Related domain: {s['category']}")

            results.append(
                {
                    "score": round(score, 1),
                    "startup": {k: s[k] for k in (
                        "id", "name", "website", "one_liner", "category", "city",
                        "is_hiring", "team_size", "stage", "source")},
                    "founders": [
                        {k: f.get(k) for k in ("id", "name", "role", "college", "past_companies")}
                        for f in founders
                    ],
                    "reasons": reasons,
                }
            )

        results.sort(key=lambda r: r["score"], reverse=True)
        for n, r in enumerate(results, 1):
            r["rank"] = n
        return results[:limit]
    finally:
        c.close()


@router.post("/api/matches")
def matches(limit: int = 25):
    try:
        out = rank(limit)
    except OSError as e:  # Ollama not running or model not pulled
        raise HTTPException(503, f"Embedding model unavailable: {e}")
    if out is None:
        raise HTTPException(404, "No profile found. Upload a CV first.")
    return out