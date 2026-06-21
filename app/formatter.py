import yaml
import logging

logger = logging.getLogger(__name__)

DISCLAIMER = "Facts-only. No investment advice."
_REFUSAL_LINKS: dict = {}


def _load_refusal_links(path: str = "config/corpus.yaml") -> None:
    global _REFUSAL_LINKS
    if _REFUSAL_LINKS:
        return
    with open(path, "r", encoding="utf-8") as f:
        _REFUSAL_LINKS = yaml.safe_load(f).get("refusal_links", {})


def format_factual(answer: str, citation_url: str, fetch_date: str) -> dict:
    return {"answer": answer, "citation_url": citation_url,
            "last_updated": fetch_date, "is_refusal": False, "disclaimer": DISCLAIMER}


def format_refusal(reason: str = "advisory") -> dict:
    _load_refusal_links()
    templates = {
        "advisory": (
            "I can only answer factual questions about HDFC schemes in my corpus, "
            "such as expense ratio, exit load, fund manager details, or minimum SIP amounts. "
            "I cannot provide investment advice or recommend which fund to choose."
        ),
        "comparison": (
            "I can only provide factual data about individual HDFC schemes — "
            "comparisons between funds are outside my scope. "
            "For educational reading, please visit AMFI."
        ),
        "performance": (
            "Return calculations and performance projections are outside my scope. "
            "For scheme performance data, please refer directly to the scheme's page on Groww."
        ),
        "out_of_scope": (
            "This query is outside my current corpus, which covers only five HDFC schemes on Groww. "
            "Please check the Groww or HDFC AMC website for broader information."
        ),
    }
    return {
        "answer":       templates.get(reason, templates["advisory"]),
        "citation_url": _REFUSAL_LINKS.get("amfi", "https://www.amfiindia.com"),
        "last_updated": None,
        "is_refusal":   True,
        "disclaimer":   DISCLAIMER,
    }
