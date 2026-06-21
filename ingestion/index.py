import logging
import os

import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)
EMBED_MODEL_NAME = "BAAI/bge-small-en-v1.5"
COLLECTION_NAME = "mf_faq"


def get_chroma_client(persist_dir: str) -> chromadb.ClientAPI:
    return chromadb.PersistentClient(
        path=persist_dir,
        settings=Settings(anonymized_telemetry=False),
    )


def reset_collection(client: chromadb.ClientAPI) -> chromadb.Collection:
    # Drop and recreate so stale chunks from prior runs don't accumulate.
    # Each ingestion is a full-corpus refresh, not an incremental append.
    try:
        client.delete_collection(COLLECTION_NAME)
        logger.info(f"Dropped existing collection '{COLLECTION_NAME}'")
    except Exception:
        pass
    return client.create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )


def build_index(chunks: list[dict], persist_dir: str) -> None:
    model = SentenceTransformer(EMBED_MODEL_NAME)
    client = get_chroma_client(persist_dir)
    collection = reset_collection(client)

    ids       = [c["id"] for c in chunks]
    texts     = [c["text"] for c in chunks]
    metadatas = [
        {
            "slug":        c["slug"],
            "scheme_name": c["scheme_name"],
            "source_url":  c["source_url"],
            "section":     c["section"],
            "fetch_date":  c["fetch_date"],
        }
        for c in chunks
    ]

    logger.info(f"Embedding {len(texts)} chunks with {EMBED_MODEL_NAME}…")
    embeddings = model.encode(texts, show_progress_bar=True, normalize_embeddings=True)
    collection.upsert(ids=ids, documents=texts,
                      embeddings=embeddings.tolist(), metadatas=metadatas)
    logger.info(f"Upserted {len(ids)} chunks into '{COLLECTION_NAME}'")
