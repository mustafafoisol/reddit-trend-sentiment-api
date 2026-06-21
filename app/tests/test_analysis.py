"""Unit tests for the pure analysis helpers (no network, no containers)."""
from src.analysis import analyze_sentiment, extract_keywords


def test_positive_scores_higher_than_negative():
    """A clearly positive sentence outscores a clearly negative one."""
    positive = analyze_sentiment("I love this, it is wonderful and amazing!")
    negative = analyze_sentiment("I hate this, it is awful and terrible.")
    assert positive > negative


def test_extract_keywords_drops_stopwords_and_counts():
    """Stopwords and short tokens are dropped; counts are correct."""
    texts = [
        "the cat and the dog",
        "cat cat dog bird",
    ]
    result = dict(extract_keywords(texts))
    # "the" and "and" are stopwords and must be absent.
    assert "the" not in result
    assert "and" not in result
    assert result["cat"] == 3
    assert result["dog"] == 2
    assert result["bird"] == 1


def test_extract_keywords_respects_top_n():
    """top_n limits how many pairs come back."""
    texts = ["alpha beta gamma delta epsilon zeta"]
    result = extract_keywords(texts, top_n=2)
    assert len(result) == 2
