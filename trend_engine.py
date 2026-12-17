"""Market trend detection from cross-source coverage and editorial relevance."""
from collections import Counter
from datetime import datetime, timezone
import re


def _tokens(value):
    return set(re.findall(r"[a-z0-9]{3,}", str(value or "").casefold()))


def build_trend_report(articles, limit=8):
    """Build explainable trend signals without inventing market movements."""
    topic_counts = Counter()
    topic_sources = {}
    for article in articles or []:
        topics = article.get("matched_keywords") or []
        sources = article.get("coverage_sources") or [article.get("source", "")]
        for topic in topics:
            topic = str(topic).strip()
            if not topic:
                continue
            topic_counts[topic] += max(1, int(article.get("coverage_count", 1) or 1))
            topic_sources.setdefault(topic, set()).update(
                source for source in sources if source
            )

    trends = []
    for topic, count in topic_counts.most_common(limit):
        trends.append({
            "topic": topic,
            "coverage_count": count,
            "source_count": len(topic_sources.get(topic, set())),
            "sources": sorted(topic_sources.get(topic, set()))[:6],
        })
    return trends


def enrich_with_trend_signals(articles):
    """Add deterministic coverage and freshness scores to collected articles."""
    now = datetime.now(timezone.utc)
    for article in articles or []:
        coverage = max(1, int(article.get("coverage_count", 1) or 1))
        relevance = int(article.get("relevance_score", 0) or 0)
        freshness = 0
        published = article.get("published_time")
        try:
            dt = datetime.fromisoformat(published.replace("Z", "+00:00"))
            age_hours = max(0.0, (now - dt.astimezone(timezone.utc)).total_seconds() / 3600)
            freshness = max(0, int(24 - min(24, age_hours)))
        except (TypeError, ValueError, AttributeError):
            pass
        article["trend_score"] = min(150, relevance + min(30, (coverage - 1) * 8) + freshness)
        article["coverage_count"] = coverage
        article["coverage_sources"] = sorted(set(article.get("coverage_sources") or [article.get("source", "")]))
        article["trend_topics"] = list(article.get("matched_keywords") or [])[:6]
    return articles
