"""Build SQLite database data/startups.db and data/review.csv from tagged + manual startups."""

import csv
import json
import re
import sqlite3
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent
TAGGED_JSON_PATH = DATA_DIR / "startups_tagged.json"
MANUAL_CSV_PATH = DATA_DIR / "manual_startups.csv"
BLOCKLIST_PATH = DATA_DIR / "blocklist.txt"
DB_PATH = DATA_DIR / "startups.db"
REVIEW_CSV_PATH = DATA_DIR / "review.csv"

MANUAL_CSV_HEADER = ["name", "website", "one_liner", "category", "city"]

VALID_CATEGORIES = {
    "AI/ML",
    "GenAI/LLM",
    "SaaS",
    "DevTools/Infra",
    "AI Automation",
}

SCHEMA_SQL = """
DROP TABLE IF EXISTS founders;
DROP TABLE IF EXISTS startups;

CREATE TABLE startups (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    slug TEXT,
    website TEXT,
    one_liner TEXT,
    description TEXT,
    category TEXT,
    city TEXT,
    hq_in_india INTEGER,
    is_hiring INTEGER,
    team_size INTEGER,
    stage TEXT,
    batch TEXT,
    source TEXT NOT NULL
);

CREATE TABLE founders (
    id INTEGER PRIMARY KEY,
    startup_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    role TEXT,
    college TEXT,
    past_companies TEXT,
    skills TEXT,
    interests TEXT,
    bio_text TEXT,
    bio_source_url TEXT,
    email TEXT,
    email_status TEXT,
    email_method TEXT,
    FOREIGN KEY (startup_id) REFERENCES startups(id)
);
"""


def slugify(name: str) -> str:
    """Generate a URL-safe slug for manual startups that lack one."""
    return re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")


def load_blocklist() -> set[str]:
    """Ensure data/blocklist.txt exists and return lowercased startup names to skip."""
    if not BLOCKLIST_PATH.exists():
        BLOCKLIST_PATH.write_text("", encoding="utf-8")
        return set()
    lines = BLOCKLIST_PATH.read_text(encoding="utf-8").splitlines()
    return {line.strip().lower() for line in lines if line.strip()}


def ensure_manual_csv() -> None:
    """Create data/manual_startups.csv with header row if missing."""
    if MANUAL_CSV_PATH.exists():
        return
    with MANUAL_CSV_PATH.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(MANUAL_CSV_HEADER)


def load_yc_rows(blocklist: set[str]) -> list[tuple]:
    """Load startups from data/startups_tagged.json, skipping blocklisted names."""
    if not TAGGED_JSON_PATH.exists():
        return []
    with TAGGED_JSON_PATH.open("r", encoding="utf-8") as f:
        companies = json.load(f)

    rows: list[tuple] = []
    for c in companies:
        name = (c.get("name") or "").strip()
        if not name or name.lower() in blocklist:
            continue
        rows.append(
            (
                name,
                c.get("slug") or slugify(name),
                c.get("website"),
                c.get("one_liner"),
                c.get("long_description"),
                c.get("primary_category"),
                c.get("hq_city"),
                1 if c.get("hq_in_india") else 0,
                1 if c.get("isHiring") else 0,
                c.get("team_size"),
                c.get("stage"),
                c.get("batch"),
                "yc-oss",
            )
        )
    return rows


def load_manual_rows(blocklist: set[str]) -> list[tuple]:
    """Load startups from data/manual_startups.csv, skipping blocklisted names."""
    ensure_manual_csv()
    rows: list[tuple] = []
    with MANUAL_CSV_PATH.open("r", encoding="utf-8-sig", newline="") as f:
        header_line = f.readline()
        delimiter = "\t" if "\t" in header_line else ","
        f.seek(0)
        reader = csv.DictReader(f, delimiter=delimiter)
        for raw_row in reader:
            row = {
                (k.strip() if k else k): (v.strip() if isinstance(v, str) else v)
                for k, v in raw_row.items()
            }
            name = row.get("name") or ""
            if not name or name.lower() == "name" or name.lower() in blocklist:
                continue
            category = row.get("category") or ""
            if category not in VALID_CATEGORIES:
                print(
                    f"Warning: skipping manual row {name!r} with invalid category {category!r}"
                )
                continue
            rows.append(
                (
                    name,
                    slugify(name),
                    (row.get("website") or None),
                    (row.get("one_liner") or None),
                    None,
                    category,
                    (row.get("city") or None),
                    1,
                    0,
                    None,
                    None,
                    None,
                    "manual",
                )
            )
    return rows


def write_review_csv(conn: sqlite3.Connection) -> None:
    """Export startups summary to data/review.csv for spreadsheet review."""
    cursor = conn.execute(
        "SELECT id, name, category, city, is_hiring, one_liner FROM startups ORDER BY id"
    )
    with REVIEW_CSV_PATH.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "name", "category", "city", "is_hiring", "one_liner"])
        writer.writerows(cursor.fetchall())


def main() -> None:
    blocklist = load_blocklist()
    all_rows = load_yc_rows(blocklist) + load_manual_rows(blocklist)

    with sqlite3.connect(DB_PATH) as conn:
        conn.executescript(SCHEMA_SQL)
        conn.executemany(
            """
            INSERT INTO startups (
                name, slug, website, one_liner, description, category,
                city, hq_in_india, is_hiring, team_size, stage, batch, source
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            all_rows,
        )
        conn.commit()

        write_review_csv(conn)

        source_counts = conn.execute(
            "SELECT source, COUNT(*) FROM startups GROUP BY source ORDER BY source"
        ).fetchall()
        category_counts = conn.execute(
            "SELECT COALESCE(category, 'Uncategorized'), COUNT(*) "
            "FROM startups GROUP BY category ORDER BY COUNT(*) DESC"
        ).fetchall()
        total = conn.execute("SELECT COUNT(*) FROM startups").fetchone()[0]

    print(f"Built {DB_PATH} with {total} startups (skipped blocklist entries: {len(blocklist)})")
    print("Counts per source:")
    for source, count in source_counts:
        print(f"  {source}: {count}")
    print("Counts per category:")
    for category, count in category_counts:
        print(f"  {category}: {count}")
    print(f"Wrote review spreadsheet: {REVIEW_CSV_PATH}")


if __name__ == "__main__":
    main()
