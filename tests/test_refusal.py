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
