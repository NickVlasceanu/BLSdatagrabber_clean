"""
BLS Data Downloader — auto-updating
=====================================
Checks both BLS pages for the most recent data, compares
against what was last downloaded, and only pulls new files
when an update is detected. Safe to run on a monthly cron.

Sources:
  1. Employment Projections (Table 1.2) — updated every 2 years
     https://www.bls.gov/emp/tables/occupational-projections-and-characteristics.htm

  2. OES National — updated annually each May
     https://www.bls.gov/oes/tables.htm

Setup:
  pip install curl_cffi beautifulsoup4

Run manually:
  python main.py

Run monthly via cron (example):
  0 9 1 * * cd /your/project && python main.py >> bls_data/run.log 2>&1

State is stored in bls_data/state.json.
Delete that file to force a full re-download.
"""

import os
import re
from datetime import datetime
from urllib.parse import urljoin

from utils import (
    download_file,
    extract_zip,
    fetch_page,
    get_session,
    load_state,
    save_state,
)

OUTPUT_DIR = "bls_data"
STATE_FILE = os.path.join(OUTPUT_DIR, "state.json")

SOURCES = {
    "emp_projections": {
        "page": "https://www.bls.gov/emp/tables/occupational-projections-and-characteristics.htm",
    },
    "oes_national": {
        "page": "https://www.bls.gov/oes/tables.htm",
    },
}

# ── Source-specific detection ─────────────────────────────────────────────────

def find_emp_link(session, soup, page_url: str) -> dict | None:
    """
    Locate the XLSX download link on the Employment Projections page.
    Uses the file's Last-Modified header as the version key — the page
    has no reliable meta-date, and the filename never changes between releases.
    """
    for a in soup.find_all("a", href=re.compile(r"\.xlsx$", re.I)):
        href = a["href"]
        if "/emp/" in href:
            url = urljoin(page_url, href)
            head = session.head(url, timeout=15)
            last_modified = head.headers.get("Last-Modified")
            return {
                "url": url,
                "last_modified": last_modified,
                "dest_filename": f"emp_projections_{(last_modified or 'unknown').replace(' ', '_').replace(',', '').replace(':', '')}.xlsx",
            }
    return None


def find_oes_link(soup, page_url: str) -> dict | None:
    """
    Find the most recent OES national zip link.
    The page lists years in descending order, so the first match is newest.
    Pattern: oesm{YY}nat.zip
    """
    pattern = re.compile(r"oesm(\d{2})nat\.zip", re.I)
    for a in soup.find_all("a", href=pattern):
        href = a["href"]
        match = pattern.search(href)
        if match:
            year = f"20{match.group(1)}"
            zip_name = href.split("/")[-1]
            return {
                "url": urljoin(page_url, href),
                "zip_filename": zip_name,
                "year": year,
                "extract_dir": os.path.join(OUTPUT_DIR, f"oes_national_may{year}"),
            }
    return None


# ── Per-source handlers ───────────────────────────────────────────────────────

def handle_emp_projections(session, state: dict) -> bool:
    key = "emp_projections"
    page_url = SOURCES[key]["page"]
    print(f"\n[Employment Projections]")
    print(f"  Page: {page_url}")

    soup = fetch_page(session, page_url)
    info = find_emp_link(session, soup, page_url)

    if not info:
        print("  WARNING: Could not find XLSX link. Page structure may have changed.")
        return False

    print(f"  Last modified: {info['last_modified']}")
    last_modified = state.get(key, {}).get("last_modified")

    if last_modified == info["last_modified"]:
        print(f"  Up to date (last modified {last_modified}). Skipping.")
        return False

    print(f"  Update detected (was: {last_modified or 'never downloaded'})")
    dest = os.path.join(OUTPUT_DIR, info["dest_filename"])
    download_file(session, info["url"], dest, page_url)

    state[key] = {**info, "downloaded_at": datetime.now().isoformat()}
    return True


def handle_oes_national(session, state: dict) -> bool:
    key = "oes_national"
    page_url = SOURCES[key]["page"]
    print(f"\n[OES National]")
    print(f"  Page: {page_url}")

    soup = fetch_page(session, page_url)
    info = find_oes_link(soup, page_url)

    if not info:
        print("  WARNING: Could not find OES national zip link. Page structure may have changed.")
        return False

    print(f"  Most recent: May {info['year']} ({info['zip_filename']})")
    last_zip = state.get(key, {}).get("zip_filename")

    if last_zip == info["zip_filename"]:
        print(f"  Up to date ({last_zip}). Skipping.")
        return False

    print(f"  Update detected (was: {last_zip or 'never downloaded'})")
    zip_dest = os.path.join(OUTPUT_DIR, info["zip_filename"])
    download_file(session, info["url"], zip_dest, page_url)
    extract_zip(zip_dest, info["extract_dir"])

    state[key] = {**info, "downloaded_at": datetime.now().isoformat()}
    return True


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    state = load_state(STATE_FILE)
    session = get_session()

    print(f"BLS Data Check — {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print("=" * 50)

    downloaded = []
    if handle_emp_projections(session, state):
        downloaded.append("emp_projections")
    if handle_oes_national(session, state):
        downloaded.append("oes_national")

    save_state(state, STATE_FILE)

    print("\n" + "=" * 50)
    if downloaded:
        print(f"Downloaded: {', '.join(downloaded)}")
    else:
        print("Nothing new. Both sources are current.")

    print("\nTracked state:")
    for k, v in state.items():
        print(f"  {k}:")
        for field, val in v.items():
            print(f"    {field}: {val}")


if __name__ == "__main__":
    main()
