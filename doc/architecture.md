# Architecture: Mutual Fund FAQ Assistant

This document describes the system architecture for a facts-only, RAG-based FAQ assistant scoped to five HDFC Mutual Fund scheme pages on Groww. It is derived from [problemStatement.md](problemStatement.md).

---

## 1. Design Goals

| Goal | Architectural Implication |
|---|---|
| Facts-only answers | Retrieval grounded in corpus; LLM constrained by system prompt and post-generation validation |
| Source-backed responses | Every answer carries exactly one citation URL from the active corpus |
| Compliance | Advisory/comparison queries are classified and refused before or instead of retrieval |
| Accuracy over intelligence | Prefer retrieved text over model inference; narrow corpus (5 URLs) reduces hallucination risk |
| Transparency | Fixed response format: ≤ 3 sentences + citation + `Last updated from sources: <date>` footer |
| Privacy | Stateless chat; no PII collection or persistence |

---

## 2. High-Level Architecture

```
┌────────────────────────────────────────────────────────────────────────────┐
│                          OFFLINE PIPELINE                                  │
│                                                                            │
│  Daily Trigger ──► Ingestion & Crawler ──► Cleaner / Section Parser       │
│                                                                            │
│               ──► Chunker ──► Embedding Service ──► Index Builder         │
│                                    │                        │              │
│                             Vector Store         Scheme Metadata Index     │
└────────────────────────────────────────────────────────────────────────────┘

┌────────────────────────────────────────────────────────────────────────────┐
│                          ONLINE (REQUEST) PATH                             │
│                                                                            │
│                        ┌─────────────────────┐                            │
│  Web UI (Chat)  ──────►│  API Gateway /       │                            │
│  + Disclaimer          │  Chat Controller     │                            │
│                        └──────────┬──────────┘                            │
│                                   │                                        │
│                        ┌──────────▼──────────┐                            │
│                        │  Query Classifier    │                            │
│                        │ (Factual/Advisory/   │                            │
│                        │  Comparison/Perf/OOS)│                            │
│                        └──────┬───────┬───────┘                           │
│                               │       │                                    │
│                    [Advisory/ │       │ [Factual]                          │
│                    Comparison]│       │                                    │
│                               ▼       ▼                                    │
│                        Refusal     RAG Orchestrator                        │
│                        Handler     │                                       │
│                           │        ├──► Retriever (Vector + Metadata)     │
│                           │        │        │                              │
│                           │        │        ▼                              │
│                           │        ├──► LLM (Constrained Generation)      │
│                           │        │        │                              │
│                           │        │        ▼                              │
│                           │        └──► Output Validator                  │
│                           │                 │                              │
│                           └────────►  Response Formatter                  │
│                                            │                               │
│                                            ▼                               │
│                                     Web UI (Chat)                          │
└────────────────────────────────────────────────────────────────────────────┘
```

**Request path (online):** User question → classify → retrieve relevant chunks → generate grounded answer → validate → format → display.

**Index path (offline):** A daily scheduler triggers the ingestion pipeline → fetch 5 Groww pages → parse into structured sections → chunk → embed → persist to vector store and metadata index.

---

## 3. System Components

### 3.1 Presentation Layer (Minimal UI)

A lightweight single-page chat interface using Groww's mutual fund detail pages as reference context.

**Responsibilities:**

- Display welcome message and disclaimer: `"Facts-only. No investment advice."`
- Show three clickable example questions covering scheme facts and fund management
- Accept free-text user queries
- Render assistant replies with citation link and last-updated footer
- Never prompt for or accept PII (PAN, Aadhaar, account numbers, OTP, email, phone)

**Suggested example questions:**
- What is the expense ratio of HDFC Mid Cap Fund Direct Growth?
- What is the exit load on HDFC Defence Fund Direct Growth?
- Who manages HDFC Gold ETF Fund of Fund Direct Plan Growth?

---

### 3.2 Application Layer

#### Chat Controller

- Exposes a single endpoint: `POST /api/chat`
- Accepts `{ "message": string }` only — no session identifiers tied to identity
- Routes to classifier, then RAG or refusal path
- Returns structured JSON for the UI to render:

```json
{
  "answer": "The expense ratio of HDFC Mid Cap Fund Direct Growth is 0.73%.",
  "citation_url": "https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth",
  "last_updated": "2026-05-29",
  "is_refusal": false,
  "disclaimer": "Facts-only. No investment advice."
}
```

#### Query Classifier

Runs before retrieval to enforce compliance.

| Class | Examples | Action |
|---|---|---|
| Factual | Expense ratio, exit load, min SIP, benchmark, fund manager name / tenure / experience | Proceed to RAG |
| Advisory | "Should I invest?", "Is this a good fund?" | Refusal handler |
| Comparison | "Which fund is better?", "Mid cap vs large cap?" | Refusal handler |
| Performance-seeking | "What returns will I get?", "Compare 3Y returns" | Refusal or link-only response to scheme page |
| Out of scope | Schemes not in corpus, unrelated topics | Polite refusal with scope explanation |

**Implementation options (in order of simplicity):**
1. Rule-based keyword / pattern matcher for advisory and comparison phrases
2. Lightweight LLM classification with a fixed label set
3. Hybrid: rules first, LLM fallback for ambiguous cases

#### Refusal Handler

Produces a polite, templated response when classification blocks RAG:

- States the facts-only limitation
- Does not retrieve or invent fund data
- Includes one educational link (AMFI or SEBI):
  - [AMFI — Mutual Funds](https://www.amfiindia.com)
  - [SEBI — Investor Education](https://investor.sebi.gov.in)

#### RAG Orchestrator

Coordinates retrieval, prompt assembly, generation, and validation for factual queries.

#### Response Formatter

Enforces the output contract:

- Maximum 3 sentences in the answer body
- Exactly one `citation_url` (must match one of the 5 corpus URLs when answering from corpus)
- Footer: `Last updated from sources: <date>` — where `<date>` comes from chunk metadata (page fetch / parse timestamp), not model inference

---

### 3.3 Retrieval Layer

#### Corpus (Active)

| Scheme | Source URL |
|---|---|
| HDFC Mid Cap Fund Direct Growth | https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth |
| HDFC Large Cap Fund Direct Growth | https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth |
| HDFC Small Cap Fund Direct Growth | https://groww.in/mutual-funds/hdfc-small-cap-fund-direct-growth |
| HDFC Gold ETF Fund of Fund Direct Plan Growth | https://groww.in/mutual-funds/hdfc-gold-etf-fund-of-fund-direct-plan-growth |
| HDFC Defence Fund Direct Growth | https://groww.in/mutual-funds/hdfc-defence-fund-direct-growth |

#### Scheme Metadata Index

A small lookup table (JSON or embedded DB) keyed by scheme name / slug:

```json
{
  "slug": "hdfc-mid-cap-fund-direct-growth",
  "scheme_name": "HDFC Mid Cap Fund Direct Growth",
  "category": "Equity — Mid Cap",
  "source_url": "https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth",
  "last_fetched_at": "2026-05-29"
}
```

Used to:
- Resolve which scheme the user is asking about
- Pre-filter retrieval to a single scheme when detected
- Attach the correct citation URL

#### Vector Store

Stores embedded text chunks with rich metadata:

| Metadata Field | Purpose |
|---|---|
| `source_url` | Citation link |
| `scheme_name` | Scheme disambiguation |
| `section` | e.g. `expense_ratio`, `exit_load`, `fund_management`, `benchmark` |
| `last_updated` | Footer date |
| `chunk_text` | Raw passage for grounding |

Recommended stores for a lightweight build: **Chroma**, **FAISS**, or **LanceDB** (local, file-backed).

#### Retriever

Two-stage retrieval for better precision on a small corpus:

1. **Scheme resolution** — Match user query to one of five schemes via slug, name, or alias (e.g. "mid cap", "defence fund")
2. **Semantic search** — Top-k chunks (k = 3–5) filtered by `source_url` or `scheme_name`, optionally boosted by `section` if query intent is detected (e.g. "fund manager" → boost `fund_management`)

Because the corpus is tiny (~5 pages), a hybrid approach is viable: metadata filter first, then vector similarity within that subset.

---

### 3.4 Generation Layer

#### LLM (Constrained Generation)

The model receives:
- **System prompt:** facts-only, no advice, use only provided context, max 3 sentences
- **Retrieved chunks** with source URLs and dates
- **User question**

Hard rules in the prompt:
- Answer only from retrieved context; if context is insufficient, say so and point to the scheme page
- Do not compare funds or compute returns
- Do not recommend buy / sell / hold
- Include no more than one URL in the answer (formatter extracts citation separately)

#### Output Validator

Post-generation checks before returning to the user:

| Check | Failure Action |
|---|---|
| Answer ≤ 3 sentences | Truncate or regenerate |
| Citation URL in allowlist | Replace with best matching corpus URL from retrieved chunks |
| No advisory language detected | Route to refusal template |
| Grounding: key facts appear in retrieved chunks | Regenerate or fallback to link-only response |
| Performance numbers not quoted (unless user asked for link) | Strip or refuse |

---

### 3.5 Offline Ingestion Pipeline

Triggered once per day by the scheduler (see §3.6), or on manual CLI trigger — never on every user query.

```
Daily Scheduler
    │
    ▼
Fetch 5 Groww URLs
    │
    ▼
Parse HTML / Markdown
    │
    ▼
Extract Sections
    │
    ▼
Chunk Text
    │
    ▼
Generate Embeddings
    │
    ├──► Upsert Vector Store
    │
    └──► Update Metadata Index
```

**Ingestion steps:**

1. **Fetch** — HTTP GET each corpus URL; store raw HTML or converted markdown with fetch timestamp
2. **Clean & parse** — Remove navigation, footers, and duplicate chrome; retain scheme-specific sections
3. **Section extraction** — Map content into logical blocks aligned with FAQ query types:

| Section Tag | Example Content |
|---|---|
| `overview` | Category, risk label, AUM, NAV date |
| `expense_ratio` | Expense ratio value and definition |
| `exit_load` | Load structure and effective dates |
| `minimum_investment` | Min SIP, first / second investment amounts |
| `benchmark` | Benchmark index name |
| `tax` | STCG / LTCG implications (factual only) |
| `fund_management` | Manager name, tenure, education, experience, other schemes managed |
| `investment_objective` | Stated objective from scheme description |
| `fund_house` | AMC name, website, incorporation date |

4. **Chunking** — Section-aware chunks (~200–400 tokens) with overlap only within the same section; keep fund manager bios intact in `fund_management` chunks
5. **Embed** — Use a consistent embedding model (e.g. `BGE-small-en-v1.5`, `nomic-embed-text`, or equivalent open-source model)
6. **Index** — Upsert into vector store; refresh `last_fetched_at` in metadata index

---

### 3.6 Daily Ingestion Scheduler

A dedicated scheduler component runs the full ingestion pipeline on a fixed daily cadence so the vector store and metadata index stay aligned with the latest Groww scheme pages.

**Responsibilities:**
- Trigger ingestion at a configured time each day (e.g. 02:00 UTC / off-peak hours)
- Invoke the ingestion entrypoint (`ingestion/run.py`) as a single atomic job
- Log start time, completion status, URLs fetched, and chunk count
- On failure, record error details and optionally retry once before alerting

**Implementation options:**

| Option | Use Case |
|---|---|
| Cron (Linux/macOS crontab or container cron) | Simple VM / bare-metal deployment |
| APScheduler (embedded in a worker process) | Single-process Python deployment |
| GitHub Actions scheduled workflow | Repo-hosted corpus refresh with no dedicated worker |
| Cloud scheduler (AWS EventBridge, GCP Cloud Scheduler) | Managed production environments |

**Scheduler flow:**

```
Every 24 hours
    │
    ▼
Daily Scheduler ──► Trigger ingestion job
                         │
                         ▼
                  Ingestion Pipeline
                  (Fetch, parse, chunk, embed)
                         │
                    ┌────┴────┐
                    ▼         ▼
             Vector Store   Metadata Index
             (upsert)       (refresh last_fetched_at)
                    │
                    ▼
             Success / failure status ──► Daily Scheduler
```

The online chat API is not blocked during ingestion; retrieval continues to serve the previous index until the new index is fully written and swapped in.

---

## 4. End-to-End Request Flow

```
User
 │
 │  Ask question
 ▼
Web UI
 │
 │  POST /api/chat
 ▼
Chat Controller
 │
 │  Classify query
 ▼
Query Classifier
 │
 ├──[Advisory or Comparison]──────────────────────────────────┐
 │                                                            │
 │  [Factual]                                                 │
 ▼                                                            ▼
RAG Orchestrator                                        Refusal Handler
 │                                                            │
 │  Resolve scheme + retrieve chunks                          │  Refusal + AMFI/SEBI link
 ▼                                                            │
Retriever                                                     │
 │                                                            │
 │  Top-k chunks + metadata                                   │
 ▼                                                            │
LLM                                                           │
 │                                                            │
 │  Draft answer                                              │
 ▼                                                            │
Output Validator                                              │
 │                                                            │
 │  Approved text + citation + date                           │
 ▼                                                            │
Response Formatter ◄────────────────────────────────────────── ┘
 │
 │  Structured response
 ▼
Web UI
 │
 │  Answer + citation + footer
 ▼
User
```

---

## 5. Data Model

#### Chunk Record (Vector Store Document)

```yaml
id: hdfc-mid-cap-fund-direct-growth#fund_management#0
text: |
  Chaitanya Choksi — Fund Manager, Feb 2023 - Present.
  Education: B.Com, CA. Experience: Prior to HDFC AMC...
scheme_name: HDFC Mid Cap Fund Direct Growth
source_url: https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth
section: fund_management
last_updated: "2026-05-29"
embedding: [ ... ]
```

#### Chat Request / Response (API Contract)

**Request:**
```json
{ "message": "Who manages HDFC Defence Fund?" }
```

**Response (factual):**
```json
{
  "answer": "HDFC Defence Fund Direct Growth is managed by Priya Ranjan (since Apr 2025), Dhruv Muchhal (since Jun 2023), and Rahul Baijal (since Apr 2025). Manager profiles and tenure are listed on the scheme page.",
  "citation_url": "https://groww.in/mutual-funds/hdfc-defence-fund-direct-growth",
  "last_updated": "2026-05-29",
  "is_refusal": false,
  "disclaimer": "Facts-only. No investment advice."
}
```

**Response (refusal):**
```json
{
  "answer": "I can only answer factual questions about HDFC schemes in my corpus, such as expense ratio, exit load, or fund manager details. I cannot provide investment advice or recommend which fund to choose.",
  "citation_url": "https://www.amfiindia.com/investor/knowledge-center-info?faqs",
  "last_updated": "2026-05-29",
  "is_refusal": true,
  "disclaimer": "Facts-only. No investment advice."
}
```

---

## 6. Query Routing Matrix

| User Intent | Classifier Label | Retrieval | Generation Behavior |
|---|---|---|---|
| Expense ratio of a named scheme | Factual | Filter by scheme → `expense_ratio` section | State ratio from chunk |
| Exit load | Factual | `exit_load` section | State load rules |
| Minimum SIP | Factual | `minimum_investment` section | State amounts |
| Benchmark | Factual | `benchmark` section | State index name |
| Fund manager / tenure / experience | Factual | `fund_management` section | List managers and bios factually |
| Should I invest? | Advisory | None | Refusal + AMFI/SEBI link |
| Which fund is better? | Comparison | None | Refusal + educational link |
| Expected returns / past performance comparison | Performance | None or link-only | Refuse calculation; cite scheme page URL only |
| Unknown scheme (not in corpus) | Out of scope | None | Explain limited corpus; list supported schemes |

---

## 7. Technology Stack

| Layer | Options | Rationale |
|---|---|---|
| Frontend | React / Next.js or plain HTML + JS | Minimal chat UI, fast to ship |
| Backend | Python (FastAPI) | Strong RAG ecosystem in Python |
| Embeddings | `BGE-small-en-v1.5` (local, sentence-transformers) | Free; sufficient for ~50–150 short factual chunks |
| Vector DB | ChromaDB (local persistent) | Metadata filtering, upsert, small corpus |
| LLM | Claude Haiku / claude-sonnet-4-6 via Anthropic SDK | Cost-effective for short answers; strong instruction-following |
| Ingestion | BeautifulSoup / Playwright + markdown converter | Parse Groww scheme pages |
| Config | Environment variables for API keys and corpus URLs | No secrets in repo |

---

## 8. Security, Privacy & Compliance

| Blocked / Not Stored | Allowed |
|---|---|
| PAN, Aadhaar, account #, OTP, email, phone | Anonymous factual questions |
| Investment advice generation | Corpus URLs only (5 Groww pages + AMFI/SEBI for refusals) |

- **Stateless API** — No user accounts, chat history persistence, or analytics tied to identity (optional ephemeral in-memory UI history is acceptable)
- **Input sanitization** — Reject or strip patterns resembling PII before LLM call
- **Allowlist citations** — Validator ensures answer citations are corpus URLs (or fixed AMFI/SEBI URLs for refusals)
- **No training on user data** — Queries are not used to fine-tune models in this phase
- **Rate limiting** — Basic per-IP limits to prevent abuse and cost overrun

---

## 9. Deployment Topology

**Development (local):**
```
[Browser] → [FastAPI :8000] → [Chroma (local disk)] → [LLM API]
                ↑
        [Daily Scheduler] → [Ingestion script (CLI)]
```

**Production (minimal):**
```
[Browser] → [Static UI (CDN/Vercel)] → [API (container/VM)] → [Vector DB volume]
                                              ↓
                                        [LLM provider]

[Daily Scheduler (cron / cloud scheduler / GitHub Actions)]
        ↓
[Ingestion worker] → rebuild index → Vector DB volume
```

- **Corpus refresh:** Scheduler triggers the ingestion pipeline once daily, rebuilding the vector store and metadata index from live Groww URLs
- **Manual re-run:** Available via CLI for ad-hoc refreshes outside the schedule
- **Environment separation:** Dev uses cached markdown snapshots; prod refreshes from live Groww URLs

---

## 10. Non-Functional Requirements

| Attribute | Target |
|---|---|
| Latency (p95) | < 5 s end-to-end (including LLM) |
| Availability | Best-effort for demo; no SLA in phase 1 |
| Corpus size | Fixed 5 URLs; ~50–150 chunks total |
| Ingestion cadence | Daily scheduler trigger (automatic corpus refresh) |
| Answer length | ≤ 3 sentences + 1 link + footer |
| Observability | Log query class, scheme resolved, retrieval scores, refusal rate (no PII) |

---

## 11. Known Limitations

| Limitation | Detail |
|---|---|
| Corpus scope | Only five HDFC schemes on Groww; no AMFI/SEBI document ingestion in this phase |
| Source freshness | Answers reflect the last successful daily ingestion run; intra-day Groww updates are picked up on the next scheduled run |
| Third-party source | Groww is used as reference context, not HDFC AMC primary documents (KIM/SID/factsheets) |
| No performance analytics | Return comparisons and projections are explicitly out of scope |
| Scheme disambiguation | Ambiguous queries (e.g. "HDFC fund expense ratio" without naming the scheme) may require clarification or return the most similar scheme |
| Fund management completeness | Manager data is limited to what appears on each Groww scheme page |
| Document download guides | Not in current corpus unless added to a future URL list |

---

## 12. Future Extensions (Out of Current Scope)

- Expand corpus to include official HDFC AMC KIM / SID / factsheet PDFs and AMFI/SEBI guidance pages
- Add clarification turn: *"Which scheme did you mean?"*
- Structured extraction cache (JSON facts per scheme) for numeric fields like expense ratio
- Multilingual support (Hindi)
- Admin dashboard for ingestion status and chunk inspection

---

## 13. Project Structure

```
m2_rag_chatbot/
├── docs/
│   ├── problemStatement.md
│   └── architecture.md
├── data/
│   ├── raw/                     # fetched HTML / markdown per URL
│   ├── processed/               # parsed sections & chunks
│   └── index/                   # vector store files
├── ingestion/
│   ├── fetch.py
│   ├── parse.py
│   ├── chunk.py
│   ├── index.py
│   └── run.py                   # ingestion entrypoint invoked by scheduler
├── scheduler/
│   └── daily.py                 # daily trigger (cron / APScheduler wrapper)
├── app/
│   ├── main.py                  # FastAPI entry
│   ├── classifier.py
│   ├── retriever.py
│   ├── generator.py
│   ├── validator.py
│   └── formatter.py
├── ui/
│   └── index.html               # minimal chat UI
├── config/
│   └── corpus.yaml              # 5 URLs + scheme metadata
├── tests/
│   ├── test_classifier.py
│   ├── test_retrieval.py
│   └── test_refusal.py
└── README.md
```

---

## 14. Summary

The Mutual Fund FAQ Assistant is a small-corpus, compliance-first RAG system. A query classifier gates advisory and comparison questions before retrieval. Factual questions — including fund management queries — flow through scheme-aware two-stage retrieval over five indexed Groww pages, grounded LLM generation, and a strict response formatter that enforces brevity, a single citation, and a last-updated footer. A daily scheduler triggers the offline ingestion pipeline to keep embeddings and metadata in sync with the defined corpus. The architecture prioritizes verifiability and refusal correctness over open-ended conversational ability.
