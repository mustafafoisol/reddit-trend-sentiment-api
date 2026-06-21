"""Pure text-analysis helpers (no I/O, easy to unit-test)."""
import re
from collections import Counter

from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

# A small built-in stopword set is enough for keyword extraction.
_STOPWORDS = {
    "the", "and", "for", "are", "but", "not", "you", "all", "any", "can",
    "has", "had", "her", "his", "she", "him", "this", "that", "with",
    "from", "they", "them", "their", "have", "was", "were", "will",
    "would", "there", "here", "what", "when", "your", "yours", "about",
    "into", "than", "then", "out", "off", "who", "why", "how",
}

_TOKEN_RE = re.compile(r"\w+")
_analyzer = SentimentIntensityAnalyzer()


def analyze_sentiment(text: str) -> float:
    """Return the VADER compound sentiment score in [-1, 1]."""
    return _analyzer.polarity_scores(text)["compound"]


def extract_keywords(texts: list[str], top_n: int = 10) -> list[tuple[str, int]]:
    """Return the top_n (word, count) pairs across the given texts.

    Tokens are lowercased, split on word chars, then filtered to drop
    stopwords and anything shorter than three characters.
    """
    counts: Counter[str] = Counter()
    for text in texts:
        for token in _TOKEN_RE.findall(text.lower()):
            if len(token) >= 3 and token not in _STOPWORDS:
                counts[token] += 1
    return counts.most_common(top_n)
