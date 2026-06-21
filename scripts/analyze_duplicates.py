"""Check for near-duplicate chunks and score spread per query."""
import sys, os
sys.stdout.reconfigure(encoding="utf-8")
os.environ.setdefault("PYTHONWARNINGS", "ignore")
from dotenv import load_dotenv; load_dotenv()

from sentence_transformers import SentenceTransformer
import chromadb
from chromadb.config import Settings
import numpy as np

model = SentenceTransformer("BAAI/bge-small-en-v1.5")
client = chromadb.PersistentClient("./data/index",
                                   settings=Settings(anonymized_telemetry=False))
col = client.get_collection("mf_faq")

# How many chunks are near-duplicates? (cosine sim > 0.99 pair-wise)
all_data = col.get(include=["embeddings", "metadatas", "documents"])
embs  = np.array(all_data["embeddings"])
metas = all_data["metadatas"]
docs  = all_data["documents"]

# Pairwise similarity within same slug
dup_pairs = 0
slug_groups = {}
for i, m in enumerate(metas):
    slug_groups.setdefault(m["slug"], []).append(i)

for slug, idxs in slug_groups.items():
    mat = embs[idxs]
    sim = mat @ mat.T
    for i in range(len(idxs)):
        for j in range(i+1, len(idxs)):
            if sim[i,j] > 0.98:
                dup_pairs += 1

print(f"Near-duplicate pairs (sim>0.98) within same slug: {dup_pairs}")
print()

# Score gap: best match vs 2nd match for each query
queries = [
    ("What is the exit load on HDFC Defence Fund?",        "hdfc-defence-fund-direct-growth"),
    ("What is the benchmark of HDFC Large Cap Fund?",      "hdfc-large-cap-fund-direct-growth"),
    ("What is the tax treatment for HDFC Small Cap Fund?", "hdfc-small-cap-fund-direct-growth"),
    ("Who manages HDFC Gold ETF Fund of Fund?",            "hdfc-gold-etf-fund-of-fund-direct-plan-growth"),
]

print("=== Score gap between rank-1 and rank-2 (slug-filtered, top-10) ===")
for q, slug in queries:
    emb = model.encode(q, normalize_embeddings=True).tolist()
    res = col.query(query_embeddings=[emb], n_results=10,
                    where={"slug": slug},
                    include=["metadatas", "distances", "documents"])
    scores  = [round(1-d,3) for d in res["distances"][0]]
    sections= [m["section"] for m in res["metadatas"][0]]
    print(f"  Q: {q[:55]}")
    for i, (sc, sec, doc) in enumerate(zip(scores, sections, res["documents"][0])):
        print(f"    [{i+1}] {sec:<22} {sc}   {doc[:60].replace(chr(10),' ')}")
    print()
