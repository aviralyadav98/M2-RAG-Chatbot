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
