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
