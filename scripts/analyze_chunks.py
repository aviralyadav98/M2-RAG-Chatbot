"""One-off analysis script — not part of the app."""
import chromadb
import collections
import sys
import os
sys.stdout.reconfigure(encoding="utf-8")

c = chromadb.PersistentClient("./data/index")
col = c.get_collection("mf_faq")
res = col.get(include=["documents", "metadatas"])

by_section = collections.defaultdict(list)
for d, m in zip(res["documents"], res["metadatas"]):
    slug_short = m["slug"].replace("hdfc-", "")[:28]
    by_section[m["section"]].append((len(d), d, slug_short))

for sec in ["exit_load", "benchmark", "fund_management", "tax", "expense_ratio", "overview"]:
    items = sorted(by_section[sec], key=lambda x: x[0])
    print("=== " + sec + " ===")
    picks = [items[0], items[len(items)//2], items[-1]]
    for ln, text, slug in picks:
        print("  [" + slug + "] len=" + str(ln))
        print("  " + text[:220].replace("\n", " "))
        print()
