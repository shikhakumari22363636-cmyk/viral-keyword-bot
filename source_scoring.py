"""Conservative, explainable scoring of discovered news sources.

Scores describe technical usefulness, not factual truth or editorial trust.
"""
from urllib.parse import urlsplit
import re

BAD_HOST_HINTS = ("blogspot.", "wordpress.com", "linktr.ee", "tinyurl.", "bit.ly")
BAD_PATH_HINTS = ("/tag/", "/search", "/login", "/signup", "/privacy", "/terms")
CATEGORY_HINTS = ("/category/", "/news/", "/entertainment", "/celebrity", "/world", "/politics", "/sports")

def source_score(entry):
    """Return a 0..100 quality-of-extraction score with inspectable reasons."""
    if not isinstance(entry, dict):
        return 0, ["invalid record"]
    score = 25
    reasons = []
    feed = entry.get("feed") or ""
    category = entry.get("category_url") or ""
    article = entry.get("article") or ""
    url = category or article
    host = (urlsplit(url).hostname or entry.get("site") or "").lower()
    path = urlsplit(category).path.lower()
    if feed.startswith("https://") and entry.get("status") == "verified_feed":
        score += 30
        reasons.append("verified feed")
    if category.startswith("https://"):
        score += 20
        reasons.append("category URL")
    if any(x in path for x in CATEGORY_HINTS):
        score += 15
        reasons.append("recognizable section")
    if article.startswith("https://"):
        score += 10
        reasons.append("article URL")
    if any(x in host for x in BAD_HOST_HINTS):
        score -= 10
        reasons.append("host needs review")
    if any(x in path for x in BAD_PATH_HINTS):
        score -= 15
        reasons.append("weak section URL")
    if not host or not re.fullmatch(r"[a-z0-9.-]+", host):
        score -= 25
        reasons.append("invalid host")
    return max(0, min(100, score)), reasons

def prioritize_sources(registry):
    """Deduplicate by feed/category URL, preserving higher-scored entries."""
    best = {}
    for entry in registry:
        if not isinstance(entry, dict):
            continue
        url = entry.get("feed") or entry.get("category_url") or entry.get("article")
        if not url:
            continue
        score, reasons = source_score(entry)
        candidate = dict(entry)
        candidate["source_score"] = score
        candidate["score_reasons"] = reasons
        if url not in best or score > best[url]["source_score"]:
            best[url] = candidate
    return sorted(best.values(), key=lambda e: e["source_score"], reverse=True)
