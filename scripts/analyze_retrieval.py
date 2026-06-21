"""Retrieval quality probe — not part of the app."""
import sys, os
sys.stdout.reconfigure(encoding="utf-8")
os.environ.setdefault("PYTHONWARNINGS", "ignore")

from dotenv import load_dotenv
load_dotenv()

from sentence_transformers import SentenceTransformer
import chromadb
from chromadb.config import Settings
import collections

model = SentenceTransformer("BAAI/bge-small-en-v1.5")
client = chromadb.PersistentClient(
    path="./data/index",
    settings=Settings(anonymized_telemetry=False),
)
col = client.get_collection("mf_faq")

QUERIES = [
    # (question, expected_section, expected_slug_fragment)
    ("What is the expense ratio of HDFC Mid Cap Fund?",           "expense_ratio",  "mid-cap"),
    ("What is the exit load on HDFC Defence Fund?",               "exit_load",      "defence"),
    ("Who manages HDFC Gold ETF Fund of Fund?",                   "fund_management","gold-etf"),
    ("What is the benchmark of HDFC Large Cap Fund?",             "benchmark",      "large-cap"),
    ("What is the tax treatment for HDFC Small Cap Fund?",        "tax",            "small-cap"),
    ("What is the minimum SIP for HDFC Large Cap Fund?",          "exit_load",      "large-cap"),
    ("What is the investment objective of HDFC Defence Fund?",    "investment_objective", "defence"),
    ("Tell me about HDFC AMC fund house",                         "fund_house",     None),
]

print("=== Retrieval quality probe (top-5, unfiltered) ===\n")
section_hit  = 0
slug_hit     = 0
score_above  = 0

for q, exp_sec, exp_slug in QUERIES:
    emb = model.encode(q, normalize_embeddings=True).tolist()
    res = col.query(query_embeddings=[emb], n_results=5,
                    include=["documents", "metadatas", "distances"])
    top_sec   = res["metadatas"][0][0]["section"]
    top_slug  = res["metadatas"][0][0]["slug"]
    top_score = round(1 - res["distances"][0][0], 3)
    scores    = [round(1 - d, 3) for d in res["distances"][0]]
    sec_ok    = top_sec == exp_sec
    slug_ok   = exp_slug is None or exp_slug in top_slug

    if sec_ok:  section_hit  += 1
    if slug_ok: slug_hit     += 1
    if top_score >= 0.6: score_above += 1

    flag = "" if (sec_ok and slug_ok) else " <-- MISS"
    print(f"Q: {q[:60]}")
    print(f"   top_sec={top_sec:<22} exp={exp_sec:<22} {'OK' if sec_ok else 'MISS'}")
    print(f"   top_slug={top_slug[:35]:<36} {'OK' if slug_ok else 'MISS'}")
    print(f"   scores={scores}{flag}")
    print()

n = len(QUERIES)
print(f"Section precision : {section_hit}/{n}")
print(f"Slug precision    : {slug_hit}/{n}")
print(f"Score >= 0.6      : {score_above}/{n}")

# --- Score distribution across all 311 chunks (intra-section spread) ---
print()
print("=== Score spread: how tight is each section's embedding cluster? ===")
all_docs = col.get(include=["documents","metadatas","embeddings"])
import numpy as np

by_section = collections.defaultdict(list)
for emb, meta in zip(all_docs["embeddings"], all_docs["metadatas"]):
    by_section[meta["section"]].append(emb)

for sec, embs in sorted(by_section.items()):
    mat = np.array(embs)
    centroid = mat.mean(axis=0)
    centroid /= np.linalg.norm(centroid)
    sims = mat @ centroid
    print(f"  {sec:<25} n={len(embs):>3}  "
          f"avg_sim={sims.mean():.3f}  min={sims.min():.3f}  max={sims.max():.3f}  "
          f"std={sims.std():.3f}")
