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
