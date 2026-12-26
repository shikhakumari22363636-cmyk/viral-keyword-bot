"""Lightweight, offline relevance classifier for saved discovery seeds.

The statistical model is trained on labelled headline examples at import time.
Entity checks remain mandatory: a topical article about another person is not a match.
No API key, network call, or large model download is required.
"""
import math
import re
from collections import Counter

POSITIVE = [
    "Celebrity viral video sparks controversy online",
    "New leaked video of singer circulates on social media",
    "Actor responds after video clip goes viral",
    "Influencer addresses scandal following viral footage",
    "Watch video of public incident drawing widespread attention",
    "Creator comments on leaked recording and controversy",
    "Viral clip shows celebrity in public argument",
    "Video of star sparks debate across social media",
    "Footage of influencer trends after online controversy",
    "Adult creator responds to OnlyFans video controversy",
]
NEGATIVE = [
    "Celebrity biography age net worth and career",
    "Star shares new photos from holiday",
    "Influencer reveals fashion collection",
    "Actor cast in upcoming television series",
    "Singer releases new album and tour dates",
    "Celebrity relationship timeline explained",
    "Career history of popular internet personality",
    "How to download video editing software",
    "Another star involved in unrelated scandal",
    "Interview with influencer about fitness routine",
    "Latest celebrity family news and lifestyle",
    "Video game update and technology industry news",
]
GENERIC = {"viral", "video", "videos", "clip", "clips", "leak", "leaked",
           "scandal", "news", "latest", "breaking", "watch", "footage",
           "of", "the", "and", "a", "an", "de", "la", "trending"}
VIDEO = re.compile(r"\b(video|videos|clip|clips|footage|filmed|recording|watch|livestream)\b", re.I)
WORD = re.compile(r"[^\W_]+", re.UNICODE)


def tokens(value):
    return [w.casefold() for w in WORD.findall(value) if len(w) > 2]


def _train():
    counts = [Counter(), Counter()]
    totals = [0, 0]
    for label, examples in enumerate((NEGATIVE, POSITIVE)):
        for example in examples:
            counts[label].update(tokens(example))
            totals[label] += len(tokens(example))
    return counts, totals, len(set(counts[0]) | set(counts[1]))


_COUNTS, _TOTALS, _VOCAB = _train()


def relevance_probability(headline):
    """Laplace-smoothed multinomial naive Bayes score, not a fact check."""
    words = tokens(headline)
    if not words:
        return 0.0
    scores = []
    for label in (0, 1):
        score = math.log(0.5)
        for word in words:
            if word in _COUNTS[0] or word in _COUNTS[1]:
                score += math.log((_COUNTS[label][word] + 1) / (_TOTALS[label] + _VOCAB))
        scores.append(score)
    diff = max(-50, min(50, scores[1] - scores[0]))
    return 1 / (1 + math.exp(-diff))


def relevant_to_seed(headline, seed, topic_check):
    """Conservative identity and video check, then a small ML classifier."""
    if not headline or not topic_check(headline):
        return False
    if not seed:
        return True  # Global discovery feed: no named entity to verify.
    names = list(dict.fromkeys(t for t in tokens(seed) if t not in GENERIC))
    headline_words = set(tokens(headline))
    if names and not all(t in headline_words for t in names[:3]):
        return False
    if VIDEO.search(seed) and not VIDEO.search(headline):
        return False
    # A clear topic plus matching entity/video is strong evidence.
    # Statistical score vetoes only obvious generic biographies and lifestyle items.
    return relevance_probability(headline) >= 0.12


def self_test():
    topic = lambda s: bool(re.search(r"\b(video|clip|scandal|footage)\b", s, re.I))
    assert relevant_to_seed("Mika Lafuente viral video sparks controversy", "Mika Lafuente Video", topic)
    assert not relevant_to_seed("Bryce Hall video sparks controversy", "Mika Lafuente Video", topic)
    assert not relevant_to_seed("Mika Lafuente biography and career", "Mika Lafuente Video", topic)
    assert not relevant_to_seed("Mika Lafuente scandal discussed", "Mika Lafuente Video", topic)
    assert relevant_to_seed("Kayla Nicole viral video draws attention", "Kayla Nicole Video", topic)
    assert not relevant_to_seed("Kayla Jones viral video draws attention", "Kayla Nicole Video", topic)
