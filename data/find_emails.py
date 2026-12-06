"""Founder email finder + verifier. Standard library only. NEVER sends an email.

For each founder in data/startups.db:
  1. Domain: from the startup website.
  2. MX lookup (DNS over HTTPS, port 443, so it works anywhere).
  3. Public addresses: look for addresses the company itself publishes on its
     homepage / contact / about page (respects robots.txt, max 3 pages).
  4. Candidates: first, first.last, firstlast, flast, ... (most common first).
  5. SMTP RCPT TO probe (no message is ever sent) plus a catch-all test with a
     random address. If outbound port 25 is blocked, we say so: no fake "verified".

Statuses:
  published              company publishes this address itself (strongest signal)
  verified               server accepted this address, rejects random ones
  risky_catch_all        server accepts everything; the address is only a guess
  rejected_all           server rejected every candidate; try another source
  unverified_smtp_blocked  MX ok, but port 25 blocked here; pattern guess only
  mx_ok_unverified       MX ok, SMTP skipped (--no-smtp)
  no_mx                  domain cannot receive mail

PRIVACY: results go to data/private/ (gitignored), NOT into the committed
database. Emails of real people must not be published in a public repo.

Usage (from repo root):
  python data/find_emails.py --limit 5
  python data/find_emails.py --no-smtp
"""
import argparse
import csv
import json
import os
import random
import re
import smtplib
import sqlite3
import string
import time
import unicodedata
import urllib.parse
import urllib.request
import urllib.robotparser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "startups.db"
OUT_DIR = ROOT / "data" / "private"
UA = "ColdMailAssignmentBot/0.1 (student assignment; no mail is sent)"
HELO = os.getenv("PROBE_HELO", "localhost")
MAIL_FROM = os.getenv("PROBE_FROM", "probe@example.com")
DELAY = 1.5  # seconds between domains: be polite

TITLES = {"dr", "mr", "mrs", "ms", "prof", "shri", "smt"}


# ---------- name and domain helpers ----------
def domain_of(website):
    if not website:
        return None
    if "//" not in website:
        website = "https://" + website
    host = urllib.parse.urlparse(website).netloc.lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host or None


def _ascii(s):
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


def name_parts(full):
    toks = [re.sub(r"[^a-z]", "", _ascii(t).lower()) for t in (full or "").split()]
    toks = [t for t in toks if t and t not in TITLES]
    if not toks:
        return "", ""
    return toks[0], (toks[-1] if len(toks) > 1 else "")


def candidates(first, last):
    """Local parts, most common for Indian startups first."""
    if not first:
        return []
    out = [first]
    if last:
        out += [f"{first}.{last}", f"{first}{last}", f"{first[0]}{last}",
                f"{first}_{last}", f"{first[0]}.{last}", last, f"{first}{last[0]}"]
    seen, uniq = set(), []
    for c in out:
        if c not in seen:
            seen.add(c)
            uniq.append(c)
    return uniq


# ---------- network steps ----------
def mx_lookup(domain):
    """MX hosts, best first, via DNS-over-HTTPS (no extra dependency)."""
    url = "https://dns.google/resolve?name=" + urllib.parse.quote(domain) + "&type=MX"
    req = urllib.request.Request(url, headers={"Accept": "application/dns-json", "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read())
    except (OSError, ValueError):
        return None
    answers = [a for a in data.get("Answer", []) if a.get("type") == 15]
    hosts = []
    for a in answers:
        parts = a["data"].split()
        if len(parts) == 2 and parts[1] != ".":
            hosts.append((int(parts[0]), parts[1].rstrip(".")))
    return [h for _, h in sorted(hosts)]


def provider(mx_hosts):
    joined = " ".join(mx_hosts).lower()
    if "google" in joined:
        return "google_workspace"
    if "outlook.com" in joined or "protection.outlook" in joined:
        return "microsoft_365"
    if "zoho" in joined:
        return "zoho"
    return "other"


def published_emails(domain):
    """Addresses the company itself publishes. Respects robots.txt, max 3 pages."""
    found = set()
    base = "https://" + domain
    rp = urllib.robotparser.RobotFileParser()
    try:
        rp.set_url(base + "/robots.txt")
        rp.read()
    except OSError:
        pass
    for path in ("/", "/contact", "/about"):
        url = base + path
        try:
            if not rp.can_fetch(UA, url):
                continue
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=10) as r:
                html = r.read(300_000).decode("utf-8", "ignore")
        except OSError:
            continue
        for m in re.findall(r"[A-Za-z0-9._%+\-]+@" + re.escape(domain), html):
            found.add(m.lower())
        time.sleep(1)
    return sorted(found)


def smtp_probe(mx_host, local_parts, domain, timeout=8):
    """RCPT TO probe. No DATA command, so no message is ever sent.
    Returns ({address: smtp_code}, None) or (None, error)."""
    results = {}
    try:
        s = smtplib.SMTP(timeout=timeout)
        s.connect(mx_host, 25)
        s.helo(HELO)
        s.mail(MAIL_FROM)
        for lp in local_parts:
            code, _ = s.rcpt(f"{lp}@{domain}")
            results[f"{lp}@{domain}"] = code
        s.quit()
    except (OSError, smtplib.SMTPException) as e:
        return None, str(e)
    return results, None


# ---------- decision logic ----------
def check_founder(name, website, use_smtp=True):
    first, last = name_parts(name)
    domain = domain_of(website)
    base = {"founder": name, "domain": domain, "provider": "", "status": "", "email": "",
            "method": "", "published": [], "note": ""}
    if not domain or not first:
        base.update(status="no_domain", note="missing domain or name")
        return base

    mx = mx_lookup(domain)
    if not mx:
        base.update(status="no_mx", note="domain has no mail servers")
        return base
    base["provider"] = provider(mx)

    cands = candidates(first, last)
    pub = published_emails(domain)
    base["published"] = pub
    for lp in cands:
        if f"{lp}@{domain}" in pub:
            base.update(status="published", email=f"{lp}@{domain}", method="company_website")
            return base

    if not use_smtp:
        base.update(status="mx_ok_unverified", email=f"{cands[0]}@{domain}", method="pattern_guess")
        return base

    junk = "zz" + "".join(random.choices(string.ascii_lowercase, k=10))
    res, err = smtp_probe(mx[0], cands + [junk], domain)
    if res is None:
        base.update(status="unverified_smtp_blocked", email=f"{cands[0]}@{domain}",
                    method="pattern_guess", note=f"SMTP probe failed: {err[:80]}")
        return base
    if res.get(f"{junk}@{domain}") in (250, 251):
        base.update(status="risky_catch_all", email=f"{cands[0]}@{domain}",
                    method="pattern_guess", note="server accepts any address")
        return base
    for lp in cands:
        if res.get(f"{lp}@{domain}") in (250, 251):
            base.update(status="verified", email=f"{lp}@{domain}", method="smtp_rcpt")
            return base
    codes = set(res.values())
    base.update(status="rejected_all" if codes <= {550, 551, 552, 553, 554} else "unknown",
                note=f"codes seen: {sorted(codes)}")
    return base


def mask(email):
    if not email or "@" not in email:
        return ""
    local, dom = email.split("@", 1)
    return local[0] + "***@" + dom


# ---------- run ----------
def run(limit=None, use_smtp=True):
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    rows = c.execute(
        "SELECT f.id, f.name, f.role, s.name AS startup, s.website "
        "FROM founders f JOIN startups s ON s.id = f.startup_id ORDER BY f.id"
    ).fetchall()
    c.close()
    if limit:
        rows = rows[:limit]
    out = []
    for r in rows:
        res = check_founder(r["name"], r["website"], use_smtp)
        res.update(founder_id=r["id"], startup=r["startup"])
        out.append(res)
        time.sleep(DELAY)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    ap.add_argument("--no-smtp", action="store_true")
    a = ap.parse_args()
    results = run(a.limit, use_smtp=not a.no_smtp)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / "email_report.csv"
    cols = ["founder_id", "founder", "startup", "domain", "provider", "status",
            "email", "method", "published", "note"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in results:
            row = {k: r.get(k, "") for k in cols}
            row["published"] = ";".join(r["published"])
            w.writerow(row)

    print(f"{'founder':<20} {'startup':<14} {'provider':<17} {'status':<24} email (masked)")
    print("-" * 100)
    for r in results:
        print(f"{r['founder']:<20} {r['startup']:<14} {r['provider']:<17} "
              f"{r['status']:<24} {mask(r['email'])}")
    print(f"\nFull report (private, gitignored): {path}")


if __name__ == "__main__":
    main()