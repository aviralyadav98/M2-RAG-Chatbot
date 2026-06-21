import json
import logging
import re
from pathlib import Path

from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

SECTION_KEYWORDS = {
    "expense_ratio":       ["expense ratio", "total expense ratio", "ter", "annual charges"],
    "exit_load":           ["exit load", "redemption charges", "exit charge"],
    "minimum_investment":  ["minimum sip", "minimum investment", "min sip",
                            "lumpsum minimum", "minimum additional", "minimum purchase"],
    # investment_objective checked before benchmark: Groww page text often reads
    # "Investment Objective: ... tracking NIFTY benchmark" — objective is the primary
    # label for such chunks, not the incidentally-mentioned index name.
    "investment_objective": ["investment objective", "scheme objective", "fund objective"],
    "benchmark":           ["benchmark", "benchmark index", "nifty", "sensex"],
    "tax":                 ["stcg", "ltcg", "short term capital gain",
                            "long term capital gain", "tax implication", "tax treatment"],
    "fund_management":     ["fund manager", "manages", "managed by", "fund management",
                            "tenure", "education", "experience", "portfolio manager"],
    "fund_house":          ["amc", "asset management company", "fund house",
                            "hdfc amc", "incorporated", "founded"],
    "overview":            ["category", "risk", "riskometer", "aum", "nav",
                            "assets under management", "type of scheme"],
}


def _classify_section(text: str) -> str:
    t = text.lower()
    for section, keywords in SECTION_KEYWORDS.items():
        # whole-word match prevents "ter" hitting "filter", "better", etc.
        if any(re.search(r'\b' + re.escape(kw) + r'\b', t) for kw in keywords):
            return section
    return "general"


def _clean_html(html: str) -> BeautifulSoup:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header",
                     "aside", "noscript", "iframe", "form"]):
        tag.decompose()
    return soup


def _extract_text_blocks(soup: BeautifulSoup) -> list[dict]:
    blocks, seen = [], set()
    candidates = soup.find_all(
        ["h1", "h2", "h3", "h4", "p", "li", "td", "th", "div"], limit=500
    )
    for tag in candidates:
        text = tag.get_text(separator=" ", strip=True)
        if len(text) < 100 or text in seen:
            continue
        if re.match(r"^(home|about|contact|login|sign up|menu)$", text, re.I):
            continue
        seen.add(text)
        section = _classify_section(text)
        # general blocks are site chrome (nav links, calculator labels); discard them
        if section == "general":
            continue
        blocks.append({"section": section, "text": text})
    return blocks


def parse_scheme(slug: str, html: str, fetch_date: str,
                 scheme_name: str, source_url: str) -> list[dict]:
    soup = _clean_html(html)
    blocks = _extract_text_blocks(soup)
    documents = [
        {
            "id": f"{slug}#{b['section']}#{i}",
            "slug": slug,
            "scheme_name": scheme_name,
            "source_url": source_url,
            "section": b["section"],
            "text": b["text"],
            "fetch_date": fetch_date,
        }
        for i, b in enumerate(blocks)
    ]
    logger.info(f"Parsed {len(documents)} blocks from {slug}")
    return documents


def save_processed(slug: str, documents: list[dict], processed_dir: Path) -> Path:
    processed_dir.mkdir(parents=True, exist_ok=True)
    out = processed_dir / f"{slug}.json"
    out.write_text(json.dumps(documents, indent=2, ensure_ascii=False), encoding="utf-8")
    return out
