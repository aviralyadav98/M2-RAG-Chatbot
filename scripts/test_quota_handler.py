"""Verify the quota-error path in generator and main without running uvicorn."""
import sys, os
sys.stdout.reconfigure(encoding="utf-8")
os.environ.setdefault("PYTHONWARNINGS", "ignore")
sys.path.insert(0, ".")
from dotenv import load_dotenv; load_dotenv()

from app.generator import generate
from app.retriever import retrieve

q = "What is the expense ratio of HDFC Mid Cap Fund Direct Growth?"
chunks = retrieve(q)
print(f"Retrieved {len(chunks)} chunks")

try:
    answer = generate(q, chunks)
    print("Answer:", answer[:120])
except Exception as e:
    code   = getattr(e, "code", None)
    in_str = "429" in str(e)[:10]
    print(f"Exception: {type(e).__name__}")
    print(f"  code attr   : {code!r}")
    print(f"  '429' in str: {in_str}")
    print(f"  is_quota    : {code == 429 or in_str}")
    print(f"  str[:60]    : {str(e)[:60]}")
