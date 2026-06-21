import logging
import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

load_dotenv()

from ingestion.fetch import fetch_all
from ingestion.parse import parse_scheme, save_processed
from ingestion.chunk import chunk_documents
from ingestion.index import build_index

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)

PROCESSED_DIR = Path(os.getenv("PROCESSED_DATA_DIR", "./data/processed"))
CHROMA_DIR    = os.getenv("CHROMA_PERSIST_DIR", "./data/index")


def load_corpus_config(path: str = "config/corpus.yaml") -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def run_ingestion() -> dict:
    config       = load_corpus_config()
    schemes      = config["schemes"]
    chunk_cfg    = config.get("chunking", {})
    scheme_index = {s["slug"]: s for s in schemes}

    logger.info(f"Starting ingestion for {len(schemes)} schemes")

    fetch_results  = fetch_all(schemes)
    fetched_slugs  = {r["slug"] for r in fetch_results}
    errors         = [s["slug"] for s in schemes if s["slug"] not in fetched_slugs]

    all_chunks = []
    for result in fetch_results:
        slug   = result["slug"]
        scheme = scheme_index[slug]
        docs   = parse_scheme(
            slug=slug, html=result["html"], fetch_date=result["fetch_date"],
            scheme_name=scheme["scheme_name"], source_url=scheme["source_url"],
        )
        save_processed(slug, docs, PROCESSED_DIR)
        all_chunks.extend(chunk_documents(
            docs,
            chunk_size=chunk_cfg.get("chunk_size", 400),
            chunk_overlap=chunk_cfg.get("chunk_overlap", 40),
        ))

    if all_chunks:
        build_index(all_chunks, CHROMA_DIR)

    summary = {"fetched": len(fetch_results), "chunks": len(all_chunks), "errors": errors}
    logger.info(f"Ingestion complete: {summary}")
    return summary


if __name__ == "__main__":
    run_ingestion()
