import json
import os
import re
import zipfile

from curl_cffi import requests
from bs4 import BeautifulSoup


def load_state(state_file: str) -> dict:
    if os.path.exists(state_file):
        with open(state_file) as f:
            return json.load(f)
    return {}


def save_state(state: dict, state_file: str) -> None:
    os.makedirs(os.path.dirname(state_file), exist_ok=True)
    with open(state_file, "w") as f:
        json.dump(state, f, indent=2)


def get_session() -> requests.Session:
    return requests.Session(impersonate="chrome124")


def fetch_page(session: requests.Session, url: str) -> BeautifulSoup:
    r = session.get(url, timeout=30)
    r.raise_for_status()
    return BeautifulSoup(r.text, "html.parser")


def get_page_date(soup: BeautifulSoup) -> str | None:
    """Read the BLS meta-date tag, which reflects the last content update."""
    tag = soup.find("meta", attrs={"name": "meta-date"})
    if tag:
        return tag.get("content")
    for tag in soup.find_all(string=re.compile(r"Last Modified Date", re.I)):
        parent = tag.parent
        if parent:
            text = parent.get_text(" ", strip=True)
            m = re.search(r"\d{4}-\d{2}-\d{2}|\w+ \d+, \d{4}", text)
            if m:
                return m.group()
    return None


def download_file(session: requests.Session, url: str, dest: str, referer: str) -> None:
    print(f"    GET {url}")
    r = session.get(url, headers={"Referer": referer}, stream=True, timeout=120)
    try:
        r.raise_for_status()
        total = int(r.headers.get("Content-Length", 0))
        downloaded = 0
        with open(dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=65536):
                f.write(chunk)
                downloaded += len(chunk)
                if total:
                    print(f"    {downloaded / total * 100:.1f}%", end="\r")
    finally:
        r.close()
    size_kb = os.path.getsize(dest) / 1024
    print(f"\n    Saved {dest} ({size_kb:,.0f} KB)")


def extract_zip(zip_path: str, extract_dir: str) -> None:
    os.makedirs(extract_dir, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as z:
        z.extractall(extract_dir)
        names = z.namelist()
    print(f"    Extracted {len(names)} file(s) to {extract_dir}/")
