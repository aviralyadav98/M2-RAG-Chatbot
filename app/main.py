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
    citation   = chunks[0]["source_url"] if chunks else ""
    fetch_date = chunks[0]["fetch_date"] if chunks else "unknown"
    validated  = validate(answer, citation, chunks)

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


app.mount("/", StaticFiles(directory="ui", html=True), name="ui")
