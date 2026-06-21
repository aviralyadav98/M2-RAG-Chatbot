import logging
import os

import chromadb
import yaml
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)

EMBED_MODEL_NAME = "BAAI/bge-small-en-v1.5"
COLLECTION_NAME  = "mf_faq"
_model      = None
_collection = None

# Ordered longest-first so "total expense ratio" matches before "expense ratio"
SECTION_HINT_MAP: list[tuple[str, str]] = [
    ("total expense ratio",      "expense_ratio"),
    ("expense ratio",            "expense_ratio"),
    ("annual charges",           "expense_ratio"),
    ("exit load",                "exit_load"),
    ("redemption charges",       "exit_load"),
    ("exit charge",              "exit_load"),
    ("minimum sip",              "minimum_investment"),
    ("minimum investment",       "minimum_investment"),
    ("min sip",                  "minimum_investment"),
    ("lumpsum minimum",          "minimum_investment"),
    ("minimum additional",       "minimum_investment"),
    ("benchmark index",          "benchmark"),
    ("benchmark",                "benchmark"),
    ("short term capital",       "tax"),
    ("long term capital",        "tax"),
    ("tax implication",          "tax"),
    ("tax treatment",            "tax"),
    ("stcg",                     "tax"),
    ("ltcg",                     "tax"),
    ("fund manager",             "fund_management"),
    ("who manages",              "fund_management"),
    ("managed by",               "fund_management"),
    ("portfolio manager",        "fund_management"),
    ("investment objective",     "investment_objective"),
    ("scheme objective",         "investment_objective"),
    ("fund objective",           "investment_objective"),
    ("asset management company", "fund_house"),
    ("fund house",               "fund_house"),
    ("assets under management",  "overview"),
    ("riskometer",               "overview"),
    ("type of scheme",           "overview"),
]


def _get_model() -> SentenceTransformer:
    global _model
    if _model is None:
        _model = SentenceTransformer(EMBED_MODEL_NAME)
    return _model


def _get_collection():
    global _collection
    if _collection is None:
        client = chromadb.PersistentClient(
            path=os.getenv("CHROMA_PERSIST_DIR", "./data/index"),
            settings=Settings(anonymized_telemetry=False),
        )
        _collection = client.get_collection(COLLECTION_NAME)
    return _collection


def _load_schemes(path: str = "config/corpus.yaml") -> list[dict]:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)["schemes"]


def resolve_scheme(query: str) -> str | None:
    q = query.lower()
    for scheme in _load_schemes():
        checks = [scheme["slug"], scheme["scheme_name"].lower()] + \
                 [a.lower() for a in scheme.get("aliases", [])]
        if any(c in q for c in checks):
            return scheme["slug"]
    return None


def _extract_section_hint(query: str) -> str | None:
    q = query.lower()
    for phrase, section in SECTION_HINT_MAP:
        if phrase in q:
            return section
    return None


def _run_query(embedding: list, n: int, where: dict | None) -> list[dict]:
    """Single ChromaDB query; returns list of {text, meta, score}. Never raises."""
    try:
        res = _get_collection().query(
            query_embeddings=[embedding],
            n_results=n,
            where=where,
            include=["documents", "metadatas", "distances"],
        )
    except Exception as e:
        logger.warning(f"ChromaDB query failed (where={where}): {e}")
        return []
    return [
        {"text": doc, "meta": meta, "score": round(1 - dist, 4)}
        for doc, meta, dist in zip(
            res["documents"][0], res["metadatas"][0], res["distances"][0]
        )
    ]


def retrieve(query: str, top_k: int = 5, min_similarity: float = 0.35) -> list[dict]:
    """
    Cascaded section-aware retrieval with deduplication.

    Stage 1: slug + section filter (most precise)
    Stage 2: slug-only filter (if stage 1 yields < 2 results above threshold)
    Stage 3: unfiltered (if slug is unknown)

    Deduplicates near-identical sibling chunks (same first-100-char fingerprint)
    before returning top_k results to the generator.
    """
    embedding = _get_model().encode(query, normalize_embeddings=True).tolist()
    slug    = resolve_scheme(query)
    section = _extract_section_hint(query)

    raw: list[dict] = []

    def _good(results: list) -> bool:
        return len([r for r in results if r["score"] >= min_similarity]) >= 2

    if slug and section:
        raw = _run_query(embedding, top_k * 3,
                         {"$and": [{"slug": slug}, {"section": section}]})

    # Slug-only: if section filter returned too little (scheme has no matching-section chunks)
    if not _good(raw) and slug:
        raw = _run_query(embedding, top_k * 2, {"slug": slug})

    # Section-only: cross-scheme factual queries (no slug) or slug has no section content
    if not _good(raw) and section:
        raw = _run_query(embedding, top_k * 2, {"section": section})

    # Last resort: fully unfiltered
    if not _good(raw):
        raw = _run_query(embedding, top_k, None)

    # Apply similarity threshold
    raw = [r for r in raw if r["score"] >= min_similarity]

    # Deduplicate by first-100-char fingerprint (removes near-identical sibling chunks)
    seen: set[str] = set()
    deduped: list[dict] = []
    for r in raw:
        fp = r["text"][:100].strip()
        if fp not in seen:
            seen.add(fp)
            deduped.append(r)

    chunks = [
        {
            "text":        r["text"],
            "source_url":  r["meta"]["source_url"],
            "scheme_name": r["meta"]["scheme_name"],
            "section":     r["meta"]["section"],
            "fetch_date":  r["meta"]["fetch_date"],
            "score":       r["score"],
        }
        for r in deduped[:top_k]
    ]

    logger.info(
        f"Retrieved {len(chunks)} chunks "
        f"(scheme={slug or 'any'}, section={section or 'any'}) "
        f"for '{query[:60]}'"
    )
    return chunks
