import re
import logging
import yaml

logger = logging.getLogger(__name__)

ADVISORY_PHRASES = [
    "you should invest", "i recommend", "you should buy", "i suggest",
    "best fund", "would be a good", "you should consider investing",
]
PERFORMANCE_PHRASES = [
    "will give you", "expected return", "you can expect",
    "projected", "will earn", "will grow to",
]

_CORPUS_URLS:  set[str] = set()
_REFUSAL_URLS: set[str] = set()


def _load_allowlist(path: str = "config/corpus.yaml") -> None:
    global _CORPUS_URLS, _REFUSAL_URLS
    if _CORPUS_URLS:
        return
    with open(path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    _CORPUS_URLS  = {s["source_url"] for s in cfg["schemes"]}
    _REFUSAL_URLS = set(cfg.get("refusal_links", {}).values())


def _count_sentences(text: str) -> int:
    return len([s for s in re.split(r"[.!?]+", text) if s.strip()])


def _has_advisory_language(text: str) -> bool:
    t = text.lower()
    return any(p in t for p in ADVISORY_PHRASES + PERFORMANCE_PHRASES)


def _safe_citation(url: str, chunks: list[dict]) -> str:
    _load_allowlist()
    if url in _CORPUS_URLS or url in _REFUSAL_URLS:
        return url
    fallback = chunks[0]["source_url"] if chunks else next(iter(_CORPUS_URLS))
    logger.warning(f"Citation not in allowlist; replaced with {fallback}")
    return fallback


def validate(answer: str, citation_url: str, chunks: list[dict]) -> dict:
    issues = []

    # 1. Sentence cap
    if _count_sentences(answer) > 3:
        parts  = re.split(r"(?<=[.!?])\s+", answer.strip())
        answer = " ".join(parts[:3])
        issues.append("Truncated to 3 sentences")

    # 2. Advisory language
    if _has_advisory_language(answer):
        answer = ("I can only provide factual information about the requested scheme. "
                  "For investment decisions, please consult a SEBI-registered financial advisor.")
        issues.append("Advisory language detected")

    # 3. Citation allowlist
    safe = _safe_citation(citation_url, chunks)
    if safe != citation_url:
        issues.append(f"Citation replaced: {citation_url} -> {safe}")
    citation_url = safe

    if issues:
        logger.warning(f"Validation issues: {issues}")

    return {"answer": answer, "citation_url": citation_url,
            "passed": not issues, "issues": issues}
