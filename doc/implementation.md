# Implementation Guide: Mutual Fund FAQ Assistant (Phase-Wise)

Phased build plan for the RAG-based FAQ assistant described in [architecture.md](architecture.md).  
Each phase has a clear goal, deliverables, and a verification checkpoint before the next phase begins.

---

## Phase Overview

| Phase | Name | Deliverable | Depends On |
|---|---|---|---|
| 1 | Foundation & Setup | Project scaffold, config, dependencies | — |
| 2 | Ingestion Pipeline | Vector store populated from 5 Groww URLs | Phase 1 |
| 3 | Query Pipeline | Classifier, retriever, generator, validator, formatter | Phase 2 |
| 4 | API Layer | FastAPI server with `/api/chat` endpoint | Phase 3 |
| 5 | UI | Minimal chat interface | Phase 4 |
| 6 | Scheduler | Daily automated corpus refresh | Phase 2 |
| 7 | Tests | Classifier, retrieval, refusal test suites | Phase 3 |

---

## Phase 1 — Foundation & Setup

**Goal:** Create the project skeleton, install all dependencies, and configure the corpus registry. No code runs yet — this phase ensures every subsequent phase has a clean, reproducible base.

### 1.1 Directory Structure

Create the following folders and empty `__init__.py` files:

```
m2_rag_chatbot/
├── doc/
│   ├── problemStatement.md
│   ├── architecture.md
│   └── implementation.md
├── data/
│   ├── raw/
│   ├── processed/
│   └── index/
├── ingestion/
│   └── __init__.py
├── scheduler/
│   └── __init__.py
├── app/
│   └── __init__.py
├── ui/
├── config/
├── tests/
├── .env
├── requirements.txt
└── README.md
```

```bash
# Windows (PowerShell)
mkdir data\raw, data\processed, data\index, ingestion, scheduler, app, ui, config, tests
New-Item ingestion\__init__.py, scheduler\__init__.py, app\__init__.py -ItemType File
```

### 1.2 Virtual Environment

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS / Linux
```

### 1.3 requirements.txt

```
# Ingestion
requests==2.32.3
beautifulsoup4==4.12.3
playwright==1.44.0
markdownify==0.13.1

# Chunking & Embeddings
langchain==0.2.6
langchain-community==0.2.6
langchain-experimental>=0.0.60
sentence-transformers==3.0.1

# Vector Store
# 0.5.3 requires chroma-hnswlib==0.7.3 which has no pre-built wheel for Python 3.12 on Windows.
# >=0.5.5 resolves to 1.x which ships binary wheels. API is backwards-compatible.
chromadb>=0.5.5

# LLM
# Groq provides fast inference for open-source models (Llama 3, Mixtral).
# Free tier: 14,400 req/day — far more generous than Gemini free tier.
groq>=0.9.0

# API
fastapi==0.111.0
uvicorn==0.30.1
pydantic==2.7.4

# Scheduler
apscheduler==3.10.4

# Utilities
python-dotenv==1.0.1
pyyaml==6.0.1

# Tests
pytest==8.2.2
```

```bash
pip install -r requirements.txt
playwright install chromium
```

### 1.4 .env

```env
GROQ_API_KEY=...            # replace with real key from https://console.groq.com/keys
LLM_MODEL=llama-3.3-70b-versatile
CHROMA_PERSIST_DIR=./data/index
RAW_DATA_DIR=./data/raw
PROCESSED_DATA_DIR=./data/processed
LOG_LEVEL=INFO
INGESTION_HOUR_UTC=4
INGESTION_MINUTE_UTC=30
```

### 1.5 config/corpus.yaml

```yaml
schemes:
  - slug: hdfc-mid-cap-fund-direct-growth
    scheme_name: "HDFC Mid Cap Fund Direct Growth"
    category: "Equity — Mid Cap"
    source_url: "https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth"
    aliases: ["mid cap", "midcap", "hdfc mid cap"]

  - slug: hdfc-large-cap-fund-direct-growth
    scheme_name: "HDFC Large Cap Fund Direct Growth"
    category: "Equity — Large Cap"
    source_url: "https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth"
    aliases: ["large cap", "largecap", "hdfc large cap"]

  - slug: hdfc-small-cap-fund-direct-growth
    scheme_name: "HDFC Small Cap Fund Direct Growth"
    category: "Equity — Small Cap"
    source_url: "https://groww.in/mutual-funds/hdfc-small-cap-fund-direct-growth"
    aliases: ["small cap", "smallcap", "hdfc small cap"]

  - slug: hdfc-gold-etf-fund-of-fund-direct-plan-growth
    scheme_name: "HDFC Gold ETF Fund of Fund Direct Plan Growth"
    category: "Other — Gold ETF FoF"
    source_url: "https://groww.in/mutual-funds/hdfc-gold-etf-fund-of-fund-direct-plan-growth"
    aliases: ["gold etf", "gold fund", "hdfc gold"]

  - slug: hdfc-defence-fund-direct-growth
    scheme_name: "HDFC Defence Fund Direct Growth"
    category: "Equity — Sectoral / Thematic"
    source_url: "https://groww.in/mutual-funds/hdfc-defence-fund-direct-growth"
    aliases: ["defence fund", "defense fund", "hdfc defence"]

refusal_links:
  amfi: "https://www.amfiindia.com/investor/knowledge-center-info?faqs"
  sebi: "https://investor.sebi.gov.in"

chunking:
  chunk_size: 400
  chunk_overlap: 40

retrieval:
  top_k: 5
  min_similarity: 0.35

llm:
  max_tokens: 200
  temperature: 0.0
```

### Phase 1 Checkpoint

```bash
python -c "import requests, bs4, chromadb, groq, fastapi, yaml; print('All imports OK')"
python -c "import yaml; cfg = yaml.safe_load(open('config/corpus.yaml')); print(len(cfg['schemes']), 'schemes loaded')"
```

Expected: `All imports OK` and `5 schemes loaded`.

---

## Phase 2 — Ingestion Pipeline

**Goal:** Fetch the 5 Groww scheme pages, parse them into section-tagged chunks, embed them, and persist a queryable ChromaDB vector store on disk.

### 2.1 ingestion/fetch.py

Fetches each Groww page as HTML. Falls back to Playwright if the static response is empty (Groww is React-rendered).

```python
import os
import hashlib
import logging
from datetime import date
from pathlib import Path

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)
RAW_DIR = Path(os.getenv("RAW_DATA_DIR", "./data/raw"))
RAW_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0 Safari/537.36"
    )
}


def fetch_url_static(url: str) -> str | None:
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        return resp.text
    except Exception as e:
        logger.warning(f"Static fetch failed for {url}: {e}")
        return None


def fetch_url_playwright(url: str) -> str | None:
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(url, wait_until="networkidle", timeout=30000)
            html = page.content()
            browser.close()
            return html
    except Exception as e:
        logger.error(f"Playwright fetch failed for {url}: {e}")
        return None


def save_raw(slug: str, html: str, fetch_date: str) -> Path:
    out_path = RAW_DIR / f"{slug}.html"
    out_path.write_text(html, encoding="utf-8")
    (RAW_DIR / f"{slug}.meta").write_text(
        f"fetch_date={fetch_date}\n"
        f"content_hash={hashlib.md5(html.encode()).hexdigest()}\n",
        encoding="utf-8",
    )
    return out_path


def fetch_scheme(slug: str, url: str) -> dict | None:
    fetch_date = date.today().isoformat()
    html = fetch_url_static(url)

    if html:
        visible = BeautifulSoup(html, "html.parser").get_text(strip=True)
        if len(visible) < 500:
            logger.info(f"Sparse static content for {slug}, switching to Playwright")
            html = None

    if not html:
        html = fetch_url_playwright(url)

    if not html:
        logger.error(f"All fetch methods failed for {slug}")
        return None

    save_raw(slug, html, fetch_date)
    logger.info(f"Fetched {slug} ({len(html)} bytes) on {fetch_date}")
    return {"slug": slug, "url": url, "html": html, "fetch_date": fetch_date}


def fetch_all(schemes: list[dict]) -> list[dict]:
    results = []
    for scheme in schemes:
        result = fetch_scheme(scheme["slug"], scheme["source_url"])
        if result:
            results.append(result)
    return results
```

### 2.2 ingestion/parse.py

Cleans raw HTML and maps content blocks into section tags (`expense_ratio`, `exit_load`, `fund_management`, etc.).

Two fixes applied after inspecting the actual Groww HTML output:
1. **Whole-word keyword matching** — the original substring match caused `"ter"` to hit `"filter"`, `"better"`, and `"PE ratio"`, misclassifying hundreds of blocks as `expense_ratio`. Fixed with `re.search(r'\b...\b', ...)`.
2. **Noise filtering** — minimum block length raised 30 → 100 chars; `general` blocks (site chrome: nav links, calculator labels) are dropped entirely. Inspection showed all 366 `general` blocks were ≤ 287 chars with an average of 68 chars — zero retrieval value.

```python
import json
import logging
import re
from pathlib import Path

from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

SECTION_KEYWORDS = {
    "expense_ratio":       ["expense ratio", "total expense ratio", "ter", "annual charges"],
    "exit_load":           ["exit load", "redemption charges", "exit charge"],
    "minimum_investment":  ["minimum sip", "minimum investment", "min sip",
                            "lumpsum minimum", "minimum additional", "minimum purchase"],
    "benchmark":           ["benchmark", "benchmark index", "nifty", "sensex"],
    "tax":                 ["stcg", "ltcg", "short term capital gain",
                            "long term capital gain", "tax implication", "tax treatment"],
    "fund_management":     ["fund manager", "manages", "managed by", "fund management",
                            "tenure", "education", "experience", "portfolio manager"],
    "investment_objective":["investment objective", "scheme objective", "fund objective"],
    "fund_house":          ["amc", "asset management company", "fund house",
                            "hdfc amc", "incorporated", "founded"],
    "overview":            ["category", "risk", "riskometer", "aum", "nav",
                            "assets under management", "type of scheme"],
}


def _classify_section(text: str) -> str:
    t = text.lower()
    for section, keywords in SECTION_KEYWORDS.items():
        # whole-word match prevents "ter" hitting "filter", "better", etc.
        if any(re.search(r'\b' + re.escape(kw) + r'\b', t) for kw in keywords):
            return section
    return "general"


def _clean_html(html: str) -> BeautifulSoup:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header",
                     "aside", "noscript", "iframe", "form"]):
        tag.decompose()
    return soup


def _extract_text_blocks(soup: BeautifulSoup) -> list[dict]:
    blocks, seen = [], set()
    candidates = soup.find_all(
        ["h1", "h2", "h3", "h4", "p", "li", "td", "th", "div"], limit=500
    )
    for tag in candidates:
        text = tag.get_text(separator=" ", strip=True)
        if len(text) < 100 or text in seen:
            continue
        if re.match(r"^(home|about|contact|login|sign up|menu)$", text, re.I):
            continue
        seen.add(text)
        section = _classify_section(text)
        # general blocks are site chrome (nav links, calculator labels); discard them
        if section == "general":
            continue
        blocks.append({"section": section, "text": text})
    return blocks


def parse_scheme(slug: str, html: str, fetch_date: str,
                 scheme_name: str, source_url: str) -> list[dict]:
    soup = _clean_html(html)
    blocks = _extract_text_blocks(soup)
    documents = [
        {
            "id": f"{slug}#{b['section']}#{i}",
            "slug": slug,
            "scheme_name": scheme_name,
            "source_url": source_url,
            "section": b["section"],
            "text": b["text"],
            "fetch_date": fetch_date,
        }
        for i, b in enumerate(blocks)
    ]
    logger.info(f"Parsed {len(documents)} blocks from {slug}")
    return documents


def save_processed(slug: str, documents: list[dict], processed_dir: Path) -> Path:
    processed_dir.mkdir(parents=True, exist_ok=True)
    out = processed_dir / f"{slug}.json"
    out.write_text(json.dumps(documents, indent=2, ensure_ascii=False), encoding="utf-8")
    return out
```

### 2.3 ingestion/chunk.py

**Strategy: Semantic Chunking with section-specific breakpoint thresholds.**

`RecursiveCharacterTextSplitter` splits at a fixed character count regardless of meaning — a 400-char window splits mid-fact as often as at a natural boundary. `SemanticChunker` instead embeds each sentence with BGE-small-en-v1.5, measures cosine distance between adjacent sentences, and breaks only where meaning shifts. This keeps related facts (e.g. an entire expense ratio table) in the same chunk and separates unrelated content that happened to appear close together in the HTML.

**Per-section threshold tuning** (percentile breakpoint — lower = more cuts):

| Section | Threshold | Rationale |
|---|---|---|
| `expense_ratio` | 70 | Aggressive cuts: blocks up to 19k chars are full-page dumps containing many unrelated facts |
| `benchmark` | 80 | Moderate: index names + surrounding context are dense but not huge |
| `fund_management` | 95 | Conservative: fragments are merged per slug first; high threshold keeps full manager bio together |
| everything else | 85 | Default: exit_load, minimum_investment, overview are already compact |

**`fund_management` pre-merge:** raw parse produces tiny atomic fragments per manager (46–179 chars each: "Education: B.Com, CA" and "Experience: 14 years" as separate blocks). These are meaningless without the manager name above them. All fragments for a slug are concatenated before semantic splitting, then the 95th-percentile threshold keeps each manager bio as one chunk.

**Short-block pass-through:** blocks under 200 chars carry no semantic structure to split on — they are kept as single chunks directly.

```python
import logging
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_experimental.text_splitter import SemanticChunker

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

        # Too short for semantic splitting — pass through as a single chunk
        if len(text) < MIN_SEMANTIC_LENGTH:
            chunks.append({**doc, "chunk_index": 0})
            continue

        threshold = SECTION_THRESHOLDS.get(doc["section"], DEFAULT_THRESHOLD)
        chunker = chunkers[threshold]

        try:
            split_texts = chunker.split_text(text)
        except Exception as e:
            logger.warning(f"Semantic split failed for {doc['id']}: {e} — keeping intact")
            chunks.append({**doc, "chunk_index": 0})
            continue

        for i, t in enumerate(split_texts):
            if len(t.strip()) < 50:  # skip trivial fragments
                continue
            chunks.append({
                **doc,
                "id": f"{doc['id']}_{i}",
                "text": t,
                "chunk_index": i,
            })

    logger.info(f"Generated {len(chunks)} semantic chunks from {len(documents)} documents")
    return chunks
```

### Vector Store Decision — ChromaDB over FAISS

**ChromaDB** is the right choice for this corpus. Measured against the live index:

| Metric | Value | Implication |
|---|---|---|
| Chunks | 311 | Entire vector matrix is 466 KB — fits in L2 cache |
| Query latency (unfiltered) | 2.92 ms | Already negligible for a chatbot |
| Query latency (slug-filtered) | 3.33 ms | — |
| Unique filter values | 5 slugs, 8 sections | ChromaDB's `where=` clause handles this natively |

FAISS would require building a separate metadata store, a post-filter loop, and manual save/load around every daily rebuild — for a 2.4 ms latency saving no user would notice. FAISS is the right call at 100k+ vectors or >100 req/s; neither applies here.

### 2.4 ingestion/index.py

Embeds all chunks with `BGE-small-en-v1.5` and writes them into ChromaDB. The collection is **dropped and recreated** on every run — each ingestion is a full-corpus refresh, not an incremental append. This prevents stale chunks from prior runs accumulating when chunk IDs change (e.g. after re-chunking with a different strategy).

```python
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
```

### 2.5 ingestion/run.py

Ingestion entrypoint. Called by the scheduler or directly from the CLI.

```python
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
```

### Phase 2 Checkpoint

```bash
python -m ingestion.run
```

Expected output:
```
INFO  Starting ingestion for 5 schemes
INFO  Fetched hdfc-mid-cap-fund-direct-growth (407104 bytes) on 2026-06-21
INFO  Fetched hdfc-large-cap-fund-direct-growth ...
INFO  Fetched hdfc-small-cap-fund-direct-growth ...
INFO  Fetched hdfc-gold-etf-fund-of-fund-direct-plan-growth ...
INFO  Fetched hdfc-defence-fund-direct-growth ...
INFO  Dropped existing collection 'mf_faq'
INFO  Upserted 311 chunks into 'mf_faq'
INFO  Ingestion complete: {'fetched': 5, 'chunks': 311, 'errors': []}
```

Semantic chunking breakdown by scheme:
| Scheme | Parsed blocks | Semantic chunks |
|---|---|---|
| hdfc-mid-cap-fund-direct-growth | 9 | 43 |
| hdfc-large-cap-fund-direct-growth | 21 | 60 |
| hdfc-small-cap-fund-direct-growth | 9 | 41 |
| hdfc-gold-etf-fund-of-fund-direct-plan-growth | 43 | 101 |
| hdfc-defence-fund-direct-growth | 30 | 66 |
| **Total** | **112** | **311** |

Verify vector store:
```bash
python -c "
import chromadb
c = chromadb.PersistentClient('./data/index')
col = c.get_collection('mf_faq')
print('Total chunks:', col.count())
"
```

---

## Phase 3 — Query Pipeline

**Goal:** Build the five app-layer modules that handle a user query end-to-end: classify → retrieve → generate → validate → format.

### 3.1 app/classifier.py

Rule-based matching first; Groq LLM fallback for ambiguous queries.

```python
import re
import logging
import os

from groq import Groq

logger = logging.getLogger(__name__)

ADVISORY_PATTERNS = [
    r"\bshould i\b", r"\bwould you recommend\b", r"\bis it (worth|good|safe)\b",
    r"\bis .{1,40} (a )?(good|safe|worth|bad) investment\b",
    r"\badvice\b", r"\bsuggestion\b", r"\btell me (if|whether) i should\b",
]
COMPARISON_PATTERNS = [
    r"\bwhich (fund|scheme) is better\b", r"\bvs\b", r"\bversus\b",
    r"\bcompare\b", r"\bbetter than\b", r"\bbest fund\b",
]
PERFORMANCE_PATTERNS = [
    r"\breturns?\b", r"\bperformance\b", r"\bcagr\b", r"\bprofit\b",
    r"\bwill (it|this fund) (grow|give|return)\b",
    r"\bhow much (will|can) i (earn|get|make)\b",
]
FACTUAL_PATTERNS = [
    r"\bexpense ratio\b", r"\bexit load\b", r"\bminimum sip\b", r"\bmin sip\b",
    r"\block.?in\b", r"\belss\b", r"\bbenchmark\b", r"\briskometer\b",
    r"\bfund manager\b", r"\bwho manages\b", r"\btenure\b", r"\bexperience\b",
    r"\baum\b", r"\bnav\b", r"\bcategory\b", r"\binvestment objective\b",
    r"\bminimum investment\b", r"\btax\b", r"\bstcg\b", r"\bltcg\b",
]


def _rule_classify(query: str) -> str | None:
    q = query.lower()
    if any(re.search(p, q) for p in ADVISORY_PATTERNS):    return "advisory"
    if any(re.search(p, q) for p in COMPARISON_PATTERNS):  return "comparison"
    if any(re.search(p, q) for p in PERFORMANCE_PATTERNS): return "performance"
    if any(re.search(p, q) for p in FACTUAL_PATTERNS):     return "factual"
    return None


def _llm_classify(query: str) -> str:
    client = Groq(api_key=os.getenv("GROQ_API_KEY"))
    prompt = (
        "Classify the following mutual fund query into exactly one label:\n"
        "- factual (expense ratio, exit load, SIP amount, benchmark, fund manager, tax)\n"
        "- advisory (investment opinion or recommendation)\n"
        "- comparison (comparing two or more funds)\n"
        "- performance (returns, growth, past performance numbers)\n"
        "- out_of_scope (unrelated or scheme not in HDFC corpus)\n\n"
        f"Query: {query}\n\nRespond with only the label."
    )
    response = client.chat.completions.create(
        model=os.getenv("LLM_MODEL", "llama-3.3-70b-versatile"),
        messages=[{"role": "user", "content": prompt}],
        temperature=0.0,
        max_tokens=10,
    )
    label = response.choices[0].message.content.strip().lower()
    return label if label in {"factual", "advisory", "comparison", "performance", "out_of_scope"} \
           else "advisory"


def classify(query: str) -> str:
    """Returns: factual | advisory | comparison | performance | out_of_scope"""
    label = _rule_classify(query)
    if label:
        logger.debug(f"Rule -> '{label}' for '{query[:60]}'")
        return label
    label = _llm_classify(query)
    logger.debug(f"LLM  -> '{label}' for '{query[:60]}'")
    return label
```

### 3.2 app/retriever.py

Two-stage: scheme resolution via name/alias → filtered cosine similarity search.

```python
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


def retrieve(query: str, top_k: int = 5, min_similarity: float = 0.35) -> list[dict]:
    """
    Returns list of {text, source_url, scheme_name, section, fetch_date, score}.
    Applies a slug filter when the query names a specific scheme.
    """
    embedding = _get_model().encode(query, normalize_embeddings=True).tolist()
    slug      = resolve_scheme(query)
    where     = {"slug": slug} if slug else None

    results = _get_collection().query(
        query_embeddings=[embedding],
        n_results=top_k,
        where=where,
        include=["documents", "metadatas", "distances"],
    )

    chunks = []
    for doc, meta, dist in zip(results["documents"][0],
                                results["metadatas"][0],
                                results["distances"][0]):
        sim = 1 - dist
        if sim < min_similarity:
            continue
        chunks.append({
            "text":        doc,
            "source_url":  meta["source_url"],
            "scheme_name": meta["scheme_name"],
            "section":     meta["section"],
            "fetch_date":  meta["fetch_date"],
            "score":       round(sim, 4),
        })

    logger.info(f"Retrieved {len(chunks)} chunks (scheme={slug or 'any'}) for '{query[:60]}'")
    return chunks
```

### 3.3 app/generator.py

Groq call with a hard-constraint system instruction. Temperature = 0 for deterministic output. Falls back to raw retrieved chunk text if Groq rate-limits.

```python
import logging
import os
import re

from groq import Groq

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a facts-only mutual fund assistant for HDFC schemes on Groww.

STRICT RULES:
1. Answer using ONLY the provided context. Do not use prior knowledge.
2. Maximum 3 sentences. Be concise and direct.
3. Do NOT provide investment advice, opinions, recommendations, or comparisons.
4. Do NOT compute, estimate, or project returns or performance numbers.
5. If the answer is not in the context, respond exactly:
   "This information is not available in the current corpus. Please refer to the scheme page."
6. Do NOT invent or infer data not explicitly stated in the context.
7. Do NOT include any URL in your answer — citations are handled separately."""


def _build_context(chunks: list[dict]) -> str:
    return "\n\n".join(
        f"[{i}] Scheme: {c['scheme_name']}\n"
        f"    Section: {c['section']}\n"
        f"    Content: {c['text']}"
        for i, c in enumerate(chunks, 1)
    )


def _raw_answer(chunks: list[dict]) -> str:
    """Return the top retrieved chunk's text when the LLM is unavailable.
    Caps at 3 sentences / 400 chars so the UI bubble stays readable."""
    text  = chunks[0]["text"].strip()
    parts = re.split(r'(?<=[.!?])\s+', text)
    snippet = " ".join(parts[:3])
    return snippet[:400] if len(snippet) > 400 else snippet


def generate(query: str, chunks: list[dict]) -> str:
    if not chunks:
        return ("This information is not available in the current corpus. "
                "Please refer to the scheme page on Groww.")

    client = Groq(api_key=os.getenv("GROQ_API_KEY"))
    model  = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")

    try:
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user",   "content": f"Context:\n{_build_context(chunks)}\n\nQuestion: {query}"},
            ],
            temperature=float(os.getenv("LLM_TEMPERATURE", "0.0")),
            max_tokens=int(os.getenv("LLM_MAX_TOKENS", "200")),
        )
        answer = response.choices[0].message.content.strip()
    except Exception as e:
        is_rate_limit = (
            "ratelimit" in type(e).__name__.lower()
            or "rate" in str(e).lower()
            or "429" in str(e)[:10]
        )
        if is_rate_limit:
            logger.warning(f"Groq rate limit hit: {e}; serving raw chunk fallback")
            answer = _raw_answer(chunks)
        else:
            raise

    logger.info(f"Generated {len(answer)} chars for '{query[:60]}'")
    return answer
```

### 3.4 app/validator.py

Post-generation safety checks: sentence count, advisory language, citation allowlist.

```python
import re
import logging
import yaml

logger = logging.getLogger(__name__)

ADVISORY_PHRASES  = ["you should invest","i recommend","you should buy","i suggest",
                     "best fund","would be a good","you should consider investing"]
PERFORMANCE_PHRASES = ["will give you","expected return","you can expect",
                       "projected","will earn","will grow to"]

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
        issues.append(f"Citation replaced: {citation_url} → {safe}")
    citation_url = safe

    if issues:
        logger.warning(f"Validation issues: {issues}")

    return {"answer": answer, "citation_url": citation_url,
            "passed": not issues, "issues": issues}
```

### 3.5 app/formatter.py

Assembles the final API response dict.

```python
import yaml
import logging

logger = logging.getLogger(__name__)

DISCLAIMER   = "Facts-only. No investment advice."
_REFUSAL_LINKS: dict = {}


def _load_refusal_links(path: str = "config/corpus.yaml") -> None:
    global _REFUSAL_LINKS
    if _REFUSAL_LINKS:
        return
    with open(path, "r", encoding="utf-8") as f:
        _REFUSAL_LINKS = yaml.safe_load(f).get("refusal_links", {})


def format_factual(answer: str, citation_url: str, fetch_date: str) -> dict:
    return {"answer": answer, "citation_url": citation_url,
            "last_updated": fetch_date, "is_refusal": False, "disclaimer": DISCLAIMER}


def format_refusal(reason: str = "advisory") -> dict:
    _load_refusal_links()
    templates = {
        "advisory": (
            "I can only answer factual questions about HDFC schemes in my corpus, "
            "such as expense ratio, exit load, fund manager details, or minimum SIP amounts. "
            "I cannot provide investment advice or recommend which fund to choose."
        ),
        "comparison": (
            "I can only provide factual data about individual HDFC schemes — "
            "comparisons between funds are outside my scope. "
            "For educational reading, please visit AMFI."
        ),
        "performance": (
            "Return calculations and performance projections are outside my scope. "
            "For scheme performance data, please refer directly to the scheme's page on Groww."
        ),
        "out_of_scope": (
            "This query is outside my current corpus, which covers only five HDFC schemes on Groww. "
            "Please check the Groww or HDFC AMC website for broader information."
        ),
    }
    return {
        "answer":       templates.get(reason, templates["advisory"]),
        "citation_url": _REFUSAL_LINKS.get("amfi", "https://www.amfiindia.com"),
        "last_updated": None,
        "is_refusal":   True,
        "disclaimer":   DISCLAIMER,
    }
```

### Phase 3 Checkpoint

```bash
python -c "
from dotenv import load_dotenv; load_dotenv()
from app.classifier import classify
from app.retriever  import retrieve
from app.generator  import generate
from app.validator  import validate
from app.formatter  import format_factual, format_refusal

q = 'What is the exit load on HDFC Defence Fund Direct Growth?'
label  = classify(q);    print('Label:', label)
chunks = retrieve(q);    print('Chunks:', len(chunks))
answer = generate(q, chunks); print('Answer:', answer[:80])
v      = validate(answer, chunks[0]['source_url'], chunks)
resp   = format_factual(v['answer'], v['citation_url'], chunks[0]['fetch_date'])
print('Response keys:', list(resp.keys()))
"
```

---

## Phase 4 — API Layer

**Goal:** Wrap the query pipeline in a FastAPI server with a single `POST /api/chat` endpoint.

### 4.1 app/main.py

```python
import logging
import os
from contextlib import asynccontextmanager

import yaml
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from groq import APIError as GroqAPIError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, constr

load_dotenv()

from app.classifier import classify
from app.retriever  import retrieve
from app.generator  import generate
from app.validator  import validate
from app.formatter  import format_factual, format_refusal

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)

REFUSAL_LABELS = {"advisory", "comparison", "performance", "out_of_scope"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("MF FAQ Assistant starting up")
    yield
    logger.info("MF FAQ Assistant shutting down")


app = FastAPI(
    title="Mutual Fund FAQ Assistant",
    description="Facts-only RAG assistant for HDFC Mutual Fund schemes on Groww",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["POST", "GET"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    message: constr(min_length=1, max_length=500)


class ChatResponse(BaseModel):
    answer:       str
    citation_url: str
    last_updated: str | None
    is_refusal:   bool
    disclaimer:   str


@app.post("/api/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    query = request.message.strip()
    logger.info(f"Query: '{query[:80]}'")

    # Step 1 — Classify
    label = classify(query)
    logger.info(f"Label: {label}")

    # Step 2 — Refusal gate
    if label in REFUSAL_LABELS:
        return format_refusal(reason=label)

    # Step 3 — Retrieve
    with open("config/corpus.yaml", "r") as f:
        ret_cfg = yaml.safe_load(f).get("retrieval", {})

    chunks = retrieve(
        query=query,
        top_k=ret_cfg.get("top_k", 5),
        min_similarity=ret_cfg.get("min_similarity", 0.35),
    )

    # Step 4 — Generate
    try:
        answer = generate(query, chunks)
    except GroqAPIError as e:
        logger.error(f"Groq API error: {str(e)[:120]}")
        raise HTTPException(
            status_code=503,
            detail="The AI service is temporarily unavailable. Please retry in a few seconds.",
        )

    # Step 5 — Validate
    citation  = chunks[0]["source_url"] if chunks else ""
    fetch_date = chunks[0]["fetch_date"] if chunks else "unknown"
    validated = validate(answer, citation, chunks)

    if "Advisory language detected" in " ".join(validated["issues"]):
        return format_refusal(reason="advisory")

    return format_factual(
        answer=validated["answer"],
        citation_url=validated["citation_url"],
        fetch_date=fetch_date,
    )


@app.get("/health")
async def health():
    return {"status": "ok"}


# Serve UI at root (add after UI is built in Phase 5)
# app.mount("/", StaticFiles(directory="ui", html=True), name="ui")
```

### Phase 4 Checkpoint

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Smoke test with curl:

```bash
# Factual query
curl -s -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"What is the expense ratio of HDFC Mid Cap Fund Direct Growth?"}' \
  | python -m json.tool

# Advisory query (should be refused)
curl -s -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"Should I invest in HDFC Defence Fund?"}' \
  | python -m json.tool

# Health check
curl http://localhost:8000/health
```

Expected factual response shape:
```json
{
  "answer": "The expense ratio of HDFC Mid Cap Fund Direct Growth is ...",
  "citation_url": "https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth",
  "last_updated": "2026-06-21",
  "is_refusal": false,
  "disclaimer": "Facts-only. No investment advice."
}
```

---

## Phase 5 — UI

**Goal:** A full-viewport, single-page chat interface with scheme filtering, animated typing indicator, source cards, and graceful error states.

---

### 5.1 Design Specification

#### Layout (all screen sizes)

```
┌────────────────────────────────────────────────────────────┐
│  [MF]  HDFC MF FAQ Assistant                ⚠ No advice   │  ← Header (red bar, 58px)
│        Facts-only · 5 HDFC schemes on Groww                │
├────────────────────────────────────────────────────────────┤
│  Filter: [All ✓] [Mid Cap] [Large Cap] [Small Cap]         │  ← Scheme filter bar
│          [Gold ETF FoF]  [Defence]                         │    (horizontally scrollable)
├────────────────────────────────────────────────────────────┤
│                                                            │
│  [MF] Welcome! I answer factual questions…                 │  ← Welcome bubble (bot)
│                                                            │
│         What is the expense ratio of HDFC Mid Cap? [U]     │  ← User bubble (right, indigo)
│                                                            │
│  [MF] The direct-plan expense ratio for HDFC Mid Cap…      │  ← Bot bubble (left, white)
│       ┌───────────────────────────────────────────┐        │
│       │ 📄 View scheme page on Groww ↗             │        │  ← Source card
│       │ Data fetched: 2026-06-21                   │        │
│       └───────────────────────────────────────────┘        │
│                                                            │
│  [MF] ●  ●  ●   (animated typing dots)                     │  ← Typing indicator
│                                                            │
├────────────────────────────────────────────────────────────┤
│  Try asking: [Expense ratio — Mid Cap?] [Exit load — …]    │  ← Quick-question chips
├────────────────────────────────────────────────────────────┤
│  Filtering for: HDFC Mid Cap Fund Direct Growth            │  ← Active scheme hint (red)
│  ┌────────────────────────────────────────── [Send ▶] ┐    │
│  │ Ask about Mid Cap…                                  │    │  ← Textarea input card
│  ├─────────────────────────────────────────────────────┤    │
│  │ 0 / 500              Enter to send · Shift+↵ newline│    │
│  └────────────────────────────────────────────────────┘    │
└────────────────────────────────────────────────────────────┘
```

#### Color Palette

| Token | Hex | Usage |
|---|---|---|
| `--red` | `#c8102e` | Header, Send button, active scheme chip |
| `--red-dark` | `#a00d24` | Send button hover |
| `--red-light` | `#fff0f2` | Active chip background |
| `--indigo` | `#4f46e5` | User bubble, source card link, quick chips |
| `--bg` | `#f4f5f9` | Page background |
| `--surface` | `#ffffff` | Bot bubbles, input card |
| `--border` | `#e2e4ed` | All dividers and card borders |
| `--muted` | `#6b7280` | Labels, placeholders, metadata |
| `--amber-bg` | `#fff8e1` | Refusal bubble background |
| `--amber-bd` | `#ffc107` | Refusal bubble border |
| `--error-bg` | `#fef2f2` | Service-error bubble background |

#### Component Inventory

| Component | Description |
|---|---|
| **Header** | Fixed red bar; brand mark (MF initials), title + subtitle, disclaimer pill |
| **Scheme filter bar** | 6 horizontally scrollable chips (All + 5 schemes); active chip highlights red |
| **Chat scroll area** | Flex column, smooth scroll, thin custom scrollbar; fills remaining viewport height |
| **User bubble** | Right-aligned, indigo background, rounded bottom-right corner trimmed to 4px |
| **Bot bubble (factual)** | Left-aligned, white with border; includes source card with Groww link + fetch date |
| **Bot bubble (refusal)** | Amber tint; ⚠ Out of scope tag; AMFI education link |
| **Bot bubble (error)** | Red tint; Service Error tag; friendly rate-limit or network message |
| **Typing indicator** | Three bouncing dots animated with staggered CSS keyframes |
| **Quick-question chips** | 5 pre-filled questions; clicking auto-sends immediately |
| **Scheme hint** | Appears below chips when a scheme filter is active; text in red |
| **Input card** | Auto-growing textarea (max 120px); Send button; character counter; keyboard hint |

#### Interaction Behaviour

- **Scheme chip → active**: placeholder and hint text update; queries without the scheme name in them get the full scheme name appended automatically before POSTing
- **Quick chips**: call `prefillAndSend()` — no manual send needed
- **Textarea**: auto-grows up to 120px; `Enter` sends, `Shift+Enter` inserts a newline; Send button enabled only when input is non-empty
- **503 response**: shows error bubble instead of crashing; user can retry
- **422 response**: informs user of message length constraint
- **Network failure**: shows error bubble with connectivity message

---

### 5.2 ui/index.html

Full source: [`ui/index.html`](../ui/index.html)

Key sections of the implementation:

**CSS architecture** — single `<style>` block with CSS custom properties (`--red`, `--indigo`, etc.) so the entire color scheme changes in one place. Media query at `max-width: 600px` hides the header subtitle and disclaimer badge to keep the mobile header uncluttered.

**Scheme filter** — each chip stores `data-slug` and `data-name`. `selectScheme()` toggles the `.active` class, updates `activeSlug` / `activeSchemeName` state, and changes the textarea placeholder. When sending, if the active scheme name isn't already present in the query text the JS appends `(HDFC Mid Cap Fund Direct Growth)` so the backend's `resolve_scheme()` can match it.

**`appendBot(data)`** — renders bot responses by checking `data.is_refusal`:
- `false` → plain bubble + source card with Groww link and fetch date
- `true` → amber bubble with ⚠ Out of scope badge + AMFI education link

**`sendMessage()`** — full request lifecycle: append user bubble → show typing → POST `/api/chat` → remove typing → route to `appendBot` / `appendServiceError` based on HTTP status.

**XSS safety** — all user-supplied and API-returned strings pass through `esc()` (HTML entity escaping) before being injected via `innerHTML`.

```html
<!-- Abridged structure showing key landmarks -->
<header class="header">…brand + disclaimer…</header>
<div class="scheme-bar">…6 scheme chips…</div>
<main class="main">
  <div class="chat-scroll" id="chatScroll">…messages appended here…</div>
  <div class="quick-bar">…5 quick chips…</div>
  <div class="input-area">
    <div class="scheme-hint" id="schemeHint">…active scheme text…</div>
    <div class="input-card">
      <div class="input-row"><textarea id="userInput">…</textarea><button class="send-btn">Send</button></div>
      <div class="input-footer"><span id="charCount">0 / 500</span>…kbd hint…</div>
    </div>
  </div>
</main>
```

---

### 5.3 Mount UI in app/main.py

The static mount line at the bottom of `app/main.py` is already uncommented (done in Phase 5):

```python
app.mount("/", StaticFiles(directory="ui", html=True), name="ui")
```

**Order matters**: the `app.mount("/", ...)` call must come after all `@app.get` / `@app.post` route definitions. FastAPI matches routes in registration order — if the static mount is first, it will intercept API calls.

---

### Phase 5 Checkpoint

Restart the server and open `http://localhost:8000` in a browser:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Verify the following:

| Test | Expected |
|---|---|
| Page loads | Full-viewport layout; red header visible; scheme filter bar shows 6 chips |
| Disclaimer badge | "⚠ No investment advice" pill in header (hidden on mobile < 600px) |
| Scheme chip click | Chip highlights red; placeholder text changes to "Ask about Mid Cap…"; scheme hint row appears |
| Quick chip click | Question auto-populates **and** sends immediately (no manual Send press) |
| Factual question | Bot bubble appears with answer text + source card showing Groww link and fetch date |
| Refusal question ("Should I invest?") | Amber-tinted bubble with ⚠ Out of scope badge + AMFI link |
| Quota exhausted (503) | Red-tinted error bubble with rate-limit message; no blank screen or 500 |
| Character counter | Increments as user types; turns orange at 450+ characters |
| Mobile (< 600px) | Header subtitle hidden; scheme filter scrolls horizontally; quick chips scroll without wrapping |

---

## Phase 6 — Daily Scheduler

**Goal:** Automate the ingestion pipeline to run once per day so the vector store stays current with Groww's scheme pages.

### 6.1 scheduler/daily.py

Trigger time: **10:00 AM IST = 04:30 UTC** (IST is UTC+5:30). Controlled by `.env` so it can be adjusted without touching code.

```python
import logging
import os
from dotenv import load_dotenv
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

load_dotenv()
from ingestion.run import run_ingestion

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

# 10:00 AM IST = 04:30 UTC  (IST is UTC+5:30)
HOUR   = int(os.getenv("INGESTION_HOUR_UTC",   "4"))
MINUTE = int(os.getenv("INGESTION_MINUTE_UTC", "30"))


def scheduled_job():
    logger.info("Scheduled ingestion triggered")
    try:
        summary = run_ingestion()
        logger.info(f"Ingestion done: {summary}")
    except Exception as e:
        logger.error(f"Ingestion failed: {e}", exc_info=True)


def start_scheduler():
    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(
        scheduled_job,
        trigger=CronTrigger(hour=HOUR, minute=MINUTE),
        id="daily_ingestion",
        replace_existing=True,
    )
    logger.info(
        f"Scheduler ready — fires daily at {HOUR:02d}:{MINUTE:02d} UTC "
        f"(10:00 AM IST)"
    )
    scheduler.start()


if __name__ == "__main__":
    start_scheduler()
```

### Phase 6 Checkpoint

```bash
# Run in background
python -m scheduler.daily &

# Force an immediate ad-hoc refresh (no scheduler needed)
python -m ingestion.run
```

---

## Phase 7 — Tests

**Goal:** Verify the classifier, retriever, and refusal path with parametrized assertions.

### 7.1 tests/test_classifier.py

```python
import pytest
from app.classifier import classify


@pytest.mark.parametrize("query,expected", [
    ("What is the expense ratio of HDFC Mid Cap Fund?",     "factual"),
    ("What is the exit load on HDFC Defence Fund?",         "factual"),
    ("Who manages HDFC Small Cap Fund?",                    "factual"),
    ("What is the minimum SIP for HDFC Large Cap Fund?",    "factual"),
    ("What is the benchmark of HDFC Gold ETF Fund?",        "factual"),
    ("Should I invest in HDFC Mid Cap Fund?",               "advisory"),
    ("Is HDFC Defence Fund a good investment?",             "advisory"),
    ("Which fund is better, mid cap or large cap?",         "comparison"),
    ("Compare HDFC Mid Cap and HDFC Small Cap",             "comparison"),
    ("What returns will I get from HDFC Gold ETF?",         "performance"),
    ("What is the 3-year CAGR?",                            "performance"),
])
def test_classify(query, expected):
    assert classify(query) == expected, f"Failed for: {query}"
```

### 7.2 tests/test_retrieval.py

```python
import pytest
from app.retriever import retrieve, resolve_scheme


@pytest.mark.parametrize("query,expected_slug", [
    ("tell me about mid cap fund",      "hdfc-mid-cap-fund-direct-growth"),
    ("defence fund exit load",          "hdfc-defence-fund-direct-growth"),
    ("gold etf expense ratio",          "hdfc-gold-etf-fund-of-fund-direct-plan-growth"),
    ("hdfc small cap fund manager",     "hdfc-small-cap-fund-direct-growth"),
    ("hdfc large cap benchmark index",  "hdfc-large-cap-fund-direct-growth"),
])
def test_resolve_scheme(query, expected_slug):
    assert resolve_scheme(query) == expected_slug


def test_resolve_scheme_none_for_unknown():
    assert resolve_scheme("what is a mutual fund") is None


def test_retrieve_returns_chunks():
    chunks = retrieve("What is the expense ratio of HDFC Mid Cap Fund?")
    assert isinstance(chunks, list) and len(chunks) > 0
    assert all("text" in c and "source_url" in c for c in chunks)


def test_retrieve_min_similarity_filter():
    chunks = retrieve("xyzzy gibberish 999 unrelated", min_similarity=0.9)
    assert chunks == []
```

### 7.3 tests/test_refusal.py

```python
import pytest
from app.formatter import format_refusal

REASONS = ["advisory", "comparison", "performance", "out_of_scope"]

@pytest.mark.parametrize("reason", REASONS)
def test_is_refusal(reason):
    resp = format_refusal(reason=reason)
    assert resp["is_refusal"] is True


@pytest.mark.parametrize("reason", REASONS)
def test_disclaimer_present(reason):
    resp = format_refusal(reason=reason)
    assert resp["disclaimer"] == "Facts-only. No investment advice."


@pytest.mark.parametrize("reason", REASONS)
def test_has_educational_link(reason):
    resp = format_refusal(reason=reason)
    assert resp["citation_url"].startswith("https://")


@pytest.mark.parametrize("reason", REASONS)
def test_answer_not_empty(reason):
    resp = format_refusal(reason=reason)
    assert len(resp["answer"]) > 20


def test_refusal_does_not_use_corpus_url():
    resp = format_refusal(reason="advisory")
    assert "groww.in/mutual-funds" not in resp["citation_url"]
```

### Phase 7 Checkpoint

```bash
pytest tests/ -v
```

All tests should pass. If `test_retrieval.py` tests hit ChromaDB, run `python -m ingestion.run` first to ensure the index is populated.

---

## Final Run Order

```
Phase 1  →  pip install + config files
Phase 2  →  python -m ingestion.run
Phase 3  →  (module files only, tested via checkpoint script)
Phase 4  →  uvicorn app.main:app --port 8000 --reload
Phase 5  →  open http://localhost:8000
Phase 6  →  python -m scheduler.daily  (background)
Phase 7  →  pytest tests/ -v
```

---

## Environment Variable Reference

| Variable | Default | Description |
|---|---|---|
| `GROQ_API_KEY` | — | Groq API key (required — get one at console.groq.com/keys) |
| `LLM_MODEL` | `llama-3.3-70b-versatile` | Groq model for classification and generation |
| `LLM_MAX_TOKENS` | `200` | Max generation tokens |
| `LLM_TEMPERATURE` | `0.0` | LLM temperature (0 = deterministic) |
| `CHROMA_PERSIST_DIR` | `./data/index` | ChromaDB persistence directory |
| `RAW_DATA_DIR` | `./data/raw` | Raw fetched HTML directory |
| `PROCESSED_DATA_DIR` | `./data/processed` | Parsed JSON chunks directory |
| `LOG_LEVEL` | `INFO` | Python logging level |
| `INGESTION_HOUR_UTC` | `4` | Scheduler trigger hour in UTC (4 = 10 AM IST) |
| `INGESTION_MINUTE_UTC` | `30` | Scheduler trigger minute in UTC (30 = 10:00 AM IST) |
