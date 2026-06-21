"""Test the new cascaded retrieve() function end-to-end."""
import sys, os
sys.stdout.reconfigure(encoding="utf-8")
os.environ.setdefault("PYTHONWARNINGS", "ignore")
from dotenv import load_dotenv; load_dotenv()

from app.retriever import retrieve, _extract_section_hint, resolve_scheme

QUERIES = [
    ("What is the expense ratio of HDFC Mid Cap Fund?",           "expense_ratio",        "mid-cap"),
    ("What is the exit load on HDFC Defence Fund?",               "exit_load",            "defence"),
    ("Who manages HDFC Gold ETF Fund of Fund?",                   "fund_management",      "gold-etf"),
    ("What is the benchmark of HDFC Large Cap Fund?",             "benchmark",            "large-cap"),
    ("What is the tax treatment for HDFC Small Cap Fund?",        "tax",                  "small-cap"),
    ("What is the minimum SIP for HDFC Large Cap Fund?",          "minimum_investment",   "large-cap"),
    ("What is the investment objective of HDFC Defence Fund?",    "investment_objective", "defence"),
    ("Tell me about HDFC AMC fund house",                         "fund_house",           None),
]

print("=== Cascaded retriever test (new retrieve() with section-aware filtering) ===\n")
sec_hit  = 0
slug_hit = 0

for q, exp_sec, exp_slug in QUERIES:
    section_hint = _extract_section_hint(q)
    slug_hint    = resolve_scheme(q)
    chunks = retrieve(q, top_k=3)

    top_sec  = chunks[0]["section"] if chunks else "NO_RESULT"
    top_slug = chunks[0]["source_url"] if chunks else ""
    sec_ok   = top_sec == exp_sec
    slug_ok  = exp_slug is None or (exp_slug in top_slug if top_slug else False)

    if sec_ok:  sec_hit  += 1
    if slug_ok: slug_hit += 1

    flag = "OK" if (sec_ok and slug_ok) else "MISS"
    print(f"[{flag}] {q[:60]}")
    print(f"     hint=({slug_hint or 'any'}, {section_hint or 'any'})")
    print(f"     top_sec={top_sec:<22} exp={exp_sec}")
    print(f"     top_slug={'...' + top_slug[-35:] if top_slug else 'NONE':<38} exp={exp_slug or 'any'}")
    for i, ch in enumerate(chunks):
        print(f"     [{i+1}] sec={ch['section']:<22} score={ch['score']}  {ch['text'][:70].replace(chr(10),' ')}")
    print()

n = len(QUERIES)
print(f"Section precision : {sec_hit}/{n}")
print(f"Slug precision    : {slug_hit}/{n}")
