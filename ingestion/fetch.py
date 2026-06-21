import os
import hashlib
import logging
from datetime import date
from pathlib import Path

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)
RAW_DIR = Path(os.getenv("RAW_DATA_DIR", "./data/raw"))
RAW_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0 Safari/537.36"
    )
}


def fetch_url_static(url: str) -> str | None:
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        return resp.text
    except Exception as e:
        logger.warning(f"Static fetch failed for {url}: {e}")
        return None


def fetch_url_playwright(url: str) -> str | None:
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(url, wait_until="networkidle", timeout=30000)
            html = page.content()
            browser.close()
            return html
    except Exception as e:
        logger.error(f"Playwright fetch failed for {url}: {e}")
        return None


def save_raw(slug: str, html: str, fetch_date: str) -> Path:
    out_path = RAW_DIR / f"{slug}.html"
    out_path.write_text(html, encoding="utf-8")
    (RAW_DIR / f"{slug}.meta").write_text(
        f"fetch_date={fetch_date}\n"
        f"content_hash={hashlib.md5(html.encode()).hexdigest()}\n",
        encoding="utf-8",
    )
    return out_path


def fetch_scheme(slug: str, url: str) -> dict | None:
    fetch_date = date.today().isoformat()
    html = fetch_url_static(url)

    if html:
        visible = BeautifulSoup(html, "html.parser").get_text(strip=True)
        if len(visible) < 500:
            logger.info(f"Sparse static content for {slug}, switching to Playwright")
            html = None

    if not html:
        html = fetch_url_playwright(url)

    if not html:
        logger.error(f"All fetch methods failed for {slug}")
        return None

    save_raw(slug, html, fetch_date)
    logger.info(f"Fetched {slug} ({len(html)} bytes) on {fetch_date}")
    return {"slug": slug, "url": url, "html": html, "fetch_date": fetch_date}


def fetch_all(schemes: list[dict]) -> list[dict]:
    results = []
    for scheme in schemes:
        result = fetch_scheme(scheme["slug"], scheme["source_url"])
        if result:
            results.append(result)
    return results
