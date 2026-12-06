"""Download YC companies JSON and filter for companies located in India."""

import json
import re
from pathlib import Path

import requests

YC_COMPANIES_URL = "https://yc-oss.github.io/api/companies/all.json"
OUTPUT_PATH = Path(__file__).resolve().parent / "raw" / "yc_india.json"

# Match "India" as a whole word so US places like "Indiana" are excluded.
INDIA_WORD_RE = re.compile(r"\bindia\b", re.IGNORECASE)


def is_india_company(company: dict) -> bool:
    """Return True if the company's location fields or regions indicate India."""
    for field in ("all_locations", "location"):
        loc = company.get(field) or ""
        if isinstance(loc, str) and INDIA_WORD_RE.search(loc):
            return True

    regions = company.get("regions") or []
    if isinstance(regions, list):
        for region in regions:
            if isinstance(region, str) and region.strip().lower() == "india":
                return True

    return False


def main() -> None:
    response = requests.get(YC_COMPANIES_URL, timeout=60)
    response.raise_for_status()
    companies = response.json()

    if not companies:
        raise RuntimeError("Downloaded YC companies list is empty.")

    print("Sample record fields:", list(companies[0].keys()))

    india_companies = [c for c in companies if is_india_company(c)]

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_PATH.open("w", encoding="utf-8") as f:
        json.dump(india_companies, f, indent=2, ensure_ascii=False)

    print(f"Total companies: {len(companies)}")
    print(f"India companies saved to {OUTPUT_PATH}: {len(india_companies)}")


if __name__ == "__main__":
    main()
