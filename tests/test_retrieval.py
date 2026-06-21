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
