import logging
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_experimental.text_splitter import SemanticChunker

from ingestion.parse import _classify_section  # re-label sub-chunks by actual content

logger = logging.getLogger(__name__)

EMBED_MODEL_NAME = "BAAI/bge-small-en-v1.5"
DISCARD_SECTIONS = {"general"}

# Percentile breakpoint thresholds — lower = more splits, higher = fewer (preserves context)
SECTION_THRESHOLDS: dict[str, int] = {
    "expense_ratio":   70,  # aggressive: 16-19k page dumps need many clean cuts
    "benchmark":       80,  # moderate: index names + surrounding context are dense
    "fund_management": 95,  # conservative: keep full manager bio in one chunk
}
DEFAULT_THRESHOLD = 85

# Blocks shorter than this carry no semantic structure to split on
MIN_SEMANTIC_LENGTH = 200


def _build_chunkers(embeddings: HuggingFaceEmbeddings) -> dict[int, SemanticChunker]:
    thresholds = set(SECTION_THRESHOLDS.values()) | {DEFAULT_THRESHOLD}
    return {
        t: SemanticChunker(
            embeddings,
            breakpoint_threshold_type="percentile",
            breakpoint_threshold_amount=t,
        )
        for t in thresholds
    }


def _merge_fund_management(documents: list[dict]) -> tuple[list[dict], list[dict]]:
    """
    Concatenate per-slug fund_management fragments before chunking.
    Raw parse produces tiny atoms (46-179 chars) like "Education: B.Com, CA" and
    "Experience: 14 years" — meaningless without the manager name above them.
    Merging restores full per-manager bio context.
    """
    fm_by_slug: dict[str, dict] = {}
    rest: list[dict] = []
    for doc in documents:
        if doc["section"] != "fund_management":
            rest.append(doc)
            continue
        entry = fm_by_slug.setdefault(doc["slug"], {"base": doc, "texts": []})
        entry["texts"].append(doc["text"])

    merged = [
        {**entry["base"], "text": " ".join(entry["texts"])}
        for entry in fm_by_slug.values()
    ]
    return merged, rest


def _make_chunk(doc: dict, text: str, chunk_index: int, suffix: str = "") -> dict:
    """Build a chunk dict, re-classifying section from actual text content."""
    true_section = _classify_section(text)
    # Fall back to parent section only when the sub-chunk has no recognisable keywords
    # (avoids inheriting a wrong parent label like expense_ratio for tax content)
    section = true_section if true_section != "general" else doc["section"]
    return {
        **doc,
        "id": f"{doc['id']}{suffix}",
        "text": text,
        "section": section,
        "chunk_index": chunk_index,
    }


def chunk_documents(documents: list[dict],
                    chunk_size: int = 400,
                    chunk_overlap: int = 40) -> list[dict]:
    embeddings = HuggingFaceEmbeddings(
        model_name=EMBED_MODEL_NAME,
        model_kwargs={"device": "cpu"},
        encode_kwargs={"normalize_embeddings": True},
    )
    chunkers = _build_chunkers(embeddings)

    fm_docs, other_docs = _merge_fund_management(documents)
    all_docs = fm_docs + other_docs

    chunks: list[dict] = []
    for doc in all_docs:
        if doc["section"] in DISCARD_SECTIONS:
            continue

        text = doc["text"].strip()
        if not text:
            continue

        # Too short for semantic splitting — re-classify and pass through
        if len(text) < MIN_SEMANTIC_LENGTH:
            chunks.append(_make_chunk(doc, text, 0))
            continue

        threshold = SECTION_THRESHOLDS.get(doc["section"], DEFAULT_THRESHOLD)
        chunker = chunkers[threshold]

        try:
            split_texts = chunker.split_text(text)
        except Exception as e:
            logger.warning(f"Semantic split failed for {doc['id']}: {e} — keeping intact")
            chunks.append(_make_chunk(doc, text, 0))
            continue

        for i, t in enumerate(split_texts):
            if len(t.strip()) < 50:  # skip trivial fragments
                continue
            chunks.append(_make_chunk(doc, t, i, suffix=f"_{i}"))

    label_counts: dict[str, int] = {}
    for ch in chunks:
        label_counts[ch["section"]] = label_counts.get(ch["section"], 0) + 1
    logger.info(f"Generated {len(chunks)} semantic chunks from {len(documents)} documents | "
                f"sections: {label_counts}")
    return chunks
