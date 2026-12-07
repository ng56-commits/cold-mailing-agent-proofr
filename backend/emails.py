"""Email drafting with a no-made-up-facts guard, test send, and outreach tracker.

Flow for one draft:
  1. Build a list of VERIFIED facts (user profile, startup record, founder record,
     and real overlaps between them).
  2. Ask the local LLM to write a short email using only those facts.
  3. Validate: every capitalised name and every number in the email must appear in
     the facts. If not, retry once with the violations listed.
  4. If it still fails, fall back to a plain template built only from the facts.

Safety: the tool NEVER sends to a founder. "Test send" goes only to TEST_SEND_TO
(the user's own address). Real outreach is marked manually via the tracker.
"""
import json
import os
import re
import smtplib
import urllib.request
from datetime import datetime, timezone
from email.message import EmailMessage

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.matching import (
    _conn,
    _load_json,
    load_profile,
    profile_terms,
    same_college,
    shared_company,
)

router = APIRouter()

from dotenv import load_dotenv
load_dotenv()
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
STATUSES = ["draft", "contacted", "replied", "meeting_set", "completed"]


# ---------- storage ----------
def _ensure(c):
    c.execute(
        "CREATE TABLE IF NOT EXISTS outreach ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, startup_id INTEGER, founder_id INTEGER,"
        "startup_name TEXT, founder_name TEXT, subject TEXT, body TEXT, facts TEXT,"
        "source TEXT, status TEXT DEFAULT 'draft', created_at TEXT, updated_at TEXT)"
    )
    c.commit()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _row(r):
    d = dict(r)
    d["facts"] = _load_json(d.get("facts"), [])
    return d


# ---------- facts ----------
def _first_sentence(text, limit=160):
    text = (text or "").strip().replace("\n", " ")
    m = re.split(r"(?<=[.!?])\s", text, maxsplit=1)
    return (m[0] if m else text)[:limit].rstrip()


def build_facts(profile, startup, founder):
    """Return (facts, shared). `shared` is the subset that is real common ground."""
    facts, shared = [], []
    name = profile.get("name")
    if name:
        facts.append(f"My name is {name}")

    bits = []
    if profile.get("degree"):
        bits.append(f"I am studying {profile['degree']}")
    if profile.get("college"):
        bits.append(f"at {profile['college']}")
    if bits:
        facts.append(" ".join(bits))

    for pr in (profile.get("projects") or [])[:2]:
        t = (pr.get("title") or "").strip()
        if t:
            facts.append(f"I built {t}: {_first_sentence(pr.get('summary'))}")
    for co in (profile.get("past_companies") or [])[:1]:
        facts.append(f"I have worked at {co}")

    sname = startup["name"]
    if startup.get("one_liner"):
        facts.append(f"{sname}: {startup['one_liner']}")
    if startup.get("is_hiring"):
        facts.append(f"{sname} is listed as hiring")

    if founder:
        fname = founder["name"]
        if founder.get("role"):
            facts.append(f"{fname} is {founder['role']} at {sname}")
        if founder.get("college"):
            facts.append(f"{fname} studied at {founder['college']}")
        pcs = founder.get("past_companies") or []
        if pcs:
            facts.append(f"{fname} previously worked at {', '.join(pcs[:3])}")

        if same_college(profile.get("college"), founder.get("college")):
            s = f"We both studied at {founder['college']}"
            facts.append(s)
            shared.append(s)
        co = shared_company(profile.get("past_companies") or [], pcs)
        if co:
            s = f"We have both worked at {co}"
            facts.append(s)
            shared.append(s)

    # Skills and interests are different claims: "I work with X" vs "I am interested
    # in X". Never state an interest as a skill.
    text = " ".join([startup.get("one_liner") or "", startup.get("description") or ""]).lower()

    def _in_text(t):
        return re.search(r"\b" + re.escape(t.lower()) + r"\b", text) is not None

    skills = [t.strip() for t in (profile.get("skills") or []) if len(t.strip()) >= 3]
    interests = [t.strip() for t in (profile.get("interests") or []) if len(t.strip()) >= 3]
    skill_hits = [t for t in skills if _in_text(t)][:3]
    interest_hits = [t for t in interests if _in_text(t)][:2]
    if skill_hits:
        s = f"I work with {', '.join(skill_hits)}, which {sname} also mentions"
        facts.append(s)
        shared.append(s)
    if interest_hits:
        s = f"I am interested in {', '.join(interest_hits)}, which {sname} also mentions"
        facts.append(s)
        shared.append(s)
    return facts, shared


def clean_body(body, user_name):
    """Small models often glue the sign-off onto the last line. Normalise it."""
    body = body.strip()
    m = list(re.finditer(r"thanks,?", body, flags=re.IGNORECASE))
    if m and m[-1].start() > len(body) * 0.5:
        body = body[: m[-1].start()].rstrip()
    return f"{body}\n\nThanks,\n{user_name}"


# ---------- LLM ----------
def _llm_json(prompt):
    body = json.dumps(
        {"model": MODEL, "prompt": prompt, "stream": False, "format": "json",
         "options": {"temperature": 0.3}}
    ).encode()
    req = urllib.request.Request(
        OLLAMA_URL + "/api/generate", data=body, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=180) as r:
        raw = json.loads(r.read())["response"]
    try:
        d = json.loads(raw)
        if isinstance(d, dict) and d.get("subject") and d.get("body"):
            return {"subject": str(d["subject"]).strip(), "body": str(d["body"]).strip()}
    except (ValueError, TypeError):
        pass
    return None


def _prompt(facts, first, user_name, extra=""):
    listed = "\n".join(f"- {f}" for f in facts)
    return (
        "Write a short, warm, honest cold email from a student to a startup founder "
        "asking about internship opportunities.\n\n"
        f"VERIFIED FACTS (the only things you may state):\n{listed}\n\n"
        "RULES:\n"
        "- Maximum 110 words in the body.\n"
        "- Use at most 3 of the facts. Prefer shared overlaps if present.\n"
        "- Do NOT mention any company, school, person, product, number or achievement "
        "that is not in the facts. Do NOT say you used their product or read their content.\n"
        "- No filler like 'I hope this email finds you well'. Start straight with who you are.\n"
        "- Be specific: mention one concrete thing the student built or worked on, using the "
        "facts' own wording. If a fact says the student worked at a company, include what they did there.\n"
        "- Do not say 'aligns with my projects' or any vague phrase; say what the overlap is.\n"
        "- No flattery or superlatives.\n"
        "- One clear ask: a short chat, or a pointer to the right person.\n"
        f"- Start with 'Hi {first},' and end with 'Thanks,' then a new line and '{user_name}'.\n"
        '- Reply as JSON: {"subject": "...", "body": "..."}\n'
        + extra
    )


# ---------- validation ----------
_COMMON = {
    "hi", "hello", "thanks", "thank", "best", "regards", "i", "i'm", "i've", "i'd",
    "would", "if", "and", "the", "a", "my", "we", "your", "it", "this", "that", "please",
    "also", "currently", "after", "before", "interested", "happy", "open", "could",
    "can", "do", "dear", "sincerely", "internship", "intern", "ai",
}


def _words(text):
    return {w.lower() for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9\.\-']*", text)}


def violations(body, facts, extra_allowed=()):
    allowed = _words(" ".join(facts)) | {w.lower() for w in extra_allowed} | _COMMON
    bad = []
    for m in re.finditer(r"\b[A-Z][A-Za-z0-9\.\-']+", body):
        word = m.group(0).rstrip(".")
        before = body[: m.start()].rstrip()
        if not before or before[-1] in ".!?:\n,":  # sentence start or after greeting comma
            if word.lower() in allowed or word.lower() in _COMMON:
                continue
            if not before or before[-1] in ".!?:\n":
                continue
        if word.lower() not in allowed:
            bad.append(word)
    for num in re.findall(r"\b\d[\d,\.]*\b", body):
        if num.rstrip(".,") not in " ".join(facts):
            bad.append(num)
    return sorted(set(bad))


_INST = re.compile(r"\b(?:IIITDM|IIIT|IIT|IIM|NIT|BITS)\b")


def institute_violations(body, profile, shared):
    """An institute name may only appear if it is the user's own college or real shared ground.
    Stops 'IIT Kurnool' when the founder's IIT was in the facts."""
    ok = set(_INST.findall((profile.get("college") or "") + " " + " ".join(shared)))
    return sorted({t for t in _INST.findall(body) if t not in ok})


# ---------- template fallback (cannot invent anything) ----------
def template_email(profile, startup, founder, shared, facts):
    first = founder["name"].split()[0] if founder else None
    greet = f"Hi {first}," if first else f"Hi {startup['name']} team,"
    name = profile.get("name") or "a student"
    intro = f"I'm {name}"
    if profile.get("degree") and profile.get("college"):
        intro += f", studying {profile['degree']} at {profile['college']}"
    intro += "."
    lines = [greet, "", intro]
    projects = [f[len("I built "):].split(":")[0].strip()
                for f in facts if f.startswith("I built ")]
    para = []
    if projects:
        para.append(f"Recently I built {projects[0]}.")
    if shared:
        para.append(shared[0] + ".")
    if startup.get("one_liner"):
        para.append(f"I came across {startup['name']} ({startup['one_liner'].rstrip('.')}).")
    if para:
        lines += ["", " ".join(para)]
    lines += [
        "",
        "Would you be open to a short chat, or could you point me to the right person "
        "about internship opportunities?",
        "",
        "Thanks,",
        name,
    ]
    return {"subject": f"Student interested in {startup['name']}", "body": "\n".join(lines)}


def generate(profile, startup, founder):
    facts, shared = build_facts(profile, startup, founder)
    first = founder["name"].split()[0] if founder else f"{startup['name']} team"
    user_name = profile.get("name") or "a student"
    extra_allowed = [startup["name"], user_name, first]

    extra = ""
    for _ in range(2):
        try:
            out = _llm_json(_prompt(facts, first, user_name, extra))
        except OSError:
            out = None
        if out:
            bad = violations(out["body"], facts, extra_allowed)
            bad = bad + institute_violations(out["body"], profile, shared)
            if not bad:
                out["body"] = clean_body(out["body"], user_name)
                return out, facts, "llm"
            extra = ("\nYour previous draft mentioned things not in the facts: "
                     + ", ".join(bad) + ". Remove them.")
    return template_email(profile, startup, founder, shared, facts), facts, "template"


# ---------- API ----------
class DraftReq(BaseModel):
    startup_id: int
    founder_id: int | None = None


class DraftEdit(BaseModel):
    subject: str
    body: str


class StatusReq(BaseModel):
    status: str


@router.post("/api/drafts")
def create_draft(req: DraftReq):
    c = _conn()
    try:
        _ensure(c)
        profile = load_profile(c)
        if not profile:
            raise HTTPException(404, "No profile found. Upload a CV first.")
        s = c.execute("SELECT * FROM startups WHERE id=?", (req.startup_id,)).fetchone()
        if not s:
            raise HTTPException(404, "Startup not found.")
        existing = c.execute(
            "SELECT * FROM outreach WHERE startup_id=? AND status='draft' ORDER BY id DESC LIMIT 1",
            (req.startup_id,)).fetchone()
        if existing:  # one draft per startup; delete it to redraft
            return _row(existing)
        f = None
        if req.founder_id:
            f = c.execute("SELECT * FROM founders WHERE id=? AND startup_id=?",
                          (req.founder_id, req.startup_id)).fetchone()
        if not f:  # no founder given, or the id is stale after a database rebuild
            f = c.execute("SELECT * FROM founders WHERE startup_id=? ORDER BY id LIMIT 1",
                          (req.startup_id,)).fetchone()
        startup = dict(s)
        founder = dict(f) if f else None
        if founder:
            founder["past_companies"] = _load_json(founder.get("past_companies"), [])

        email, facts, source = generate(profile, startup, founder)
        now = _now()
        cur = c.execute(
            "INSERT INTO outreach (startup_id, founder_id, startup_name, founder_name,"
            " subject, body, facts, source, status, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (startup["id"], founder["id"] if founder else None, startup["name"],
             founder["name"] if founder else None, email["subject"], email["body"],
             json.dumps(facts), source, "draft", now, now),
        )
        c.commit()
        return _row(c.execute("SELECT * FROM outreach WHERE id=?", (cur.lastrowid,)).fetchone())
    finally:
        c.close()


@router.get("/api/drafts")
def list_drafts():
    c = _conn()
    try:
        _ensure(c)
        return [_row(r) for r in c.execute(
            "SELECT * FROM outreach WHERE status='draft' ORDER BY id DESC")]
    finally:
        c.close()


@router.put("/api/drafts/{draft_id}")
def edit_draft(draft_id: int, edit: DraftEdit):
    c = _conn()
    try:
        _ensure(c)
        c.execute("UPDATE outreach SET subject=?, body=?, updated_at=? WHERE id=?",
                  (edit.subject, edit.body, _now(), draft_id))
        c.commit()
        r = c.execute("SELECT * FROM outreach WHERE id=?", (draft_id,)).fetchone()
        if not r:
            raise HTTPException(404, "Draft not found.")
        return _row(r)
    finally:
        c.close()


@router.delete("/api/drafts/{draft_id}")
def delete_draft(draft_id: int):
    c = _conn()
    try:
        _ensure(c)
        c.execute("DELETE FROM outreach WHERE id=? AND status='draft'", (draft_id,))
        c.commit()
        return {"ok": True}
    finally:
        c.close()


@router.post("/api/drafts/{draft_id}/test-send")
def test_send(draft_id: int):
    """Sends ONLY to TEST_SEND_TO (your own inbox). Never to a founder."""
    host, to = os.getenv("SMTP_HOST"), os.getenv("TEST_SEND_TO")
    user, pw = os.getenv("SMTP_USER"), os.getenv("SMTP_PASS")
    if not (host and to and user and pw):
        raise HTTPException(400, "Set SMTP_HOST, SMTP_USER, SMTP_PASS and TEST_SEND_TO in .env.")
    c = _conn()
    try:
        _ensure(c)
        r = c.execute("SELECT * FROM outreach WHERE id=?", (draft_id,)).fetchone()
    finally:
        c.close()
    if not r:
        raise HTTPException(404, "Draft not found.")
    msg = EmailMessage()
    msg["Subject"] = "[TEST] " + r["subject"]
    msg["From"] = user
    msg["To"] = to
    msg.set_content(r["body"])
    try:
        with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=30) as s:
            s.starttls()
            s.login(user, pw)
            s.send_message(msg)
    except (OSError, smtplib.SMTPException) as e:
        raise HTTPException(502, f"Could not send test email: {e}")
    return {"ok": True, "sent_to": to}


@router.put("/api/outreach/{item_id}/status")
def set_status(item_id: int, req: StatusReq):
    """Tracker move. 'contacted' means YOU sent it yourself outside this tool."""
    if req.status not in STATUSES:
        raise HTTPException(400, f"status must be one of {STATUSES}")
    c = _conn()
    try:
        _ensure(c)
        c.execute("UPDATE outreach SET status=?, updated_at=? WHERE id=?",
                  (req.status, _now(), item_id))
        c.commit()
        r = c.execute("SELECT * FROM outreach WHERE id=?", (item_id,)).fetchone()
        if not r:
            raise HTTPException(404, "Item not found.")
        return _row(r)
    finally:
        c.close()


@router.get("/api/tracker")
def tracker():
    c = _conn()
    try:
        _ensure(c)
        out = {s: [] for s in STATUSES}
        for r in c.execute("SELECT * FROM outreach ORDER BY updated_at DESC"):
            out[r["status"]].append(_row(r))
        return out
    finally:
        c.close()
