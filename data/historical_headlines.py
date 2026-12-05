"""Date-filtered historical headline search via the platform's existing Google News RSS source.

This is a best-effort search index, not a complete or licensed news archive.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

import feedparser
import requests
import re


API_URL = "https://news.google.com/rss/search"
SOURCE_NAME = "Google News RSS date-filtered search"
ARCHIVE_DAYS = 90
MAX_RECORDS_PER_QUERY = 100
QUERY_FAMILIES = {
    "crypto": "bitcoin OR crypto OR ethereum OR \"digital assets\"",
    "equities": "stocks OR equities OR Nasdaq OR \"S&P 500\" OR earnings",
    "macro": "\"Federal Reserve\" OR Fed OR inflation OR \"interest rates\" OR Treasury OR dollar OR economy OR oil OR energy",
    "geopolitical_escalation": "war OR conflict OR sanctions OR tariff OR attack OR military OR blockade OR invasion OR missile OR \"trade war\"",
    "geopolitical_deescalation": "ceasefire OR \"peace deal\" OR \"peace agreement\" OR \"peace talks\" OR negotiation OR diplomacy OR truce OR withdrawal OR \"sanctions lifted\" OR \"sanctions eased\" OR \"tensions ease\" OR de-escalation",
}
FINANCE_TERMS = ("bitcoin", "crypto", "ethereum", "market", "stock", "equity", "nasdaq", "s&p 500", "fed", "inflation", "rate", "economy", "earnings", "treasury", "dollar")
GEO_TERMS = (
    "war", "conflict", "sanction", "tariff", "attack", "military", "missile",
    "blockade", "invasion", "ceasefire", "geopolit", "trade war", "peace",
    "negotiat", "diplom", "truce", "withdraw", "tension ease", "de-escalation",
    "deescalation", "oil disruption", "oil supply disruption", "gas disruption",
    "energy crisis", "pipeline attack", "pipeline disruption", "shipping disruption",
    "strait closure", "shipping attack", "oil sanctions", "energy sanctions",
)
GEO_STEMS = {"geopolit", "negotiat", "diplom", "withdraw"}


def _matches_term(text, term):
    """Match complete geopolitical words/phrases, with explicit stem exceptions."""
    suffix = r"\\w*" if term in GEO_STEMS else r"s?"
    pattern = r"(?<!\\w)" + re.escape(term).replace(r"\\ ", r"\\s+") + suffix + r"(?!\\w)"
    return re.search(pattern, text, re.IGNORECASE) is not None


def _parse_published(entry):
    for key in ("published_parsed", "updated_parsed"):
        parts = entry.get(key)
        if parts:
            try:
                return datetime(*parts[:6], tzinfo=timezone.utc)
            except (TypeError, ValueError):
                continue
    return None


def _classify_article(article):
    title = str(article.get("title", "")).strip()
    if not title:
        return None, None
    lowered = title.lower()
    result = {
        "title": title,
        "published": article.get("published"),
        "source": article.get("source") or SOURCE_NAME,
        "link": article.get("link"),
        "category": "historical_search",
    }
    finance = any(term in lowered for term in FINANCE_TERMS)
    geopolitical = any(_matches_term(lowered, term) for term in GEO_TERMS)
    return (result if finance else None), (result if geopolitical else None)


def _article_key(article):
    link = article.get("link")
    if link:
        return str(link).strip().lower()
    return (str(article.get("title", "")).strip().lower(), article.get("published"))


def fetch_historical_headlines(start_date, end_date, progress_callback=None):
    """Fetch date-bounded, topic-specific RSS searches and merge duplicate stories."""
    archive_start = end_date - timedelta(days=ARCHIVE_DAYS - 1)
    effective_start = max(start_date, archive_start)
    result = {
        "source": SOURCE_NAME,
        "coverage": {
            "source": SOURCE_NAME,
            "coverage_type": "partial search-index results; not a complete article archive",
            "requested_start": start_date.isoformat(),
            "requested_end": end_date.isoformat(),
            "effective_start": effective_start.isoformat(),
            "effective_end": end_date.isoformat(),
            "archive_days": ARCHIVE_DAYS,
            "query_families": list(QUERY_FAMILIES),
            "max_records_per_query": MAX_RECORDS_PER_QUERY,
            "effective_days": 0,
            "total_queries": 0,
            "unique_articles_by_agent": {"news": 0, "geopolitical": 0},
            "truncated_query_count": 0,
            "truncated_days": [],
            "truncated_queries": [],
            "errors": {},
        },
        "news": {},
        "geopolitical": {},
    }
    if effective_start > end_date:
        return result

    days = []
    current = effective_start
    while current <= end_date:
        day = current.isoformat()
        days.append((current, day))
        result["news"][day] = []
        result["geopolitical"][day] = []
        current += timedelta(days=1)

    def fetch_day(item):
        current, day = item
        next_day = current + timedelta(days=1)
        news_by_key = {}
        geopolitical_by_key = {}
        truncated = []
        errors = {}
        for family, terms in QUERY_FAMILIES.items():
            params = {
                "q": f"({terms}) after:{current.isoformat()} before:{next_day.isoformat()}",
                "hl": "en-US",
                "gl": "US",
                "ceid": "US:en",
            }
            try:
                response = requests.get(API_URL, params=params, timeout=(5, 12))
                response.raise_for_status()
                feed = feedparser.parse(response.content)
                if not feed.entries and getattr(feed, "bozo", False):
                    raise ValueError(str(getattr(feed, "bozo_exception", "Invalid RSS response")))

                if len(feed.entries) >= MAX_RECORDS_PER_QUERY:
                    truncated.append(f"{day}:{family}")

                for entry in feed.entries:
                    title = str(entry.get("title", "")).strip()
                    published = _parse_published(entry)
                    if not title or published is None:
                        continue
                    # Apply the date window locally; do not rely only on search operators.
                    if not (current <= published.date() < next_day):
                        continue
                    source_info = entry.get("source") or {}
                    article = {
                        "title": title,
                        "published": published.isoformat(),
                        "source": source_info.get("title") if isinstance(source_info, dict) else None,
                        "link": entry.get("link"),
                    }
                    finance, geopolitical = _classify_article(article)
                    key = _article_key(article)
                    if finance:
                        news_by_key[key] = finance
                    if geopolitical:
                        geopolitical_by_key[key] = geopolitical
            except (requests.RequestException, ValueError, TypeError) as error:
                errors[f"{day}:{family}"] = str(error)

        news_rows = sorted(news_by_key.values(), key=lambda row: (row.get("published") or "", row["title"].lower()))
        geopolitical_rows = sorted(geopolitical_by_key.values(), key=lambda row: (row.get("published") or "", row["title"].lower()))
        return day, news_rows, geopolitical_rows, truncated, errors

    completed_days = 0
    with ThreadPoolExecutor(max_workers=6) as executor:
        futures = [executor.submit(fetch_day, item) for item in days]
        for future in as_completed(futures):
            day, news_rows, geopolitical_rows, truncated, errors = future.result()
            result["news"][day] = news_rows
            result["geopolitical"][day] = geopolitical_rows
            result["coverage"]["truncated_queries"].extend(truncated)
            result["coverage"]["errors"].update(errors)
            completed_days += 1
            if progress_callback and (
                completed_days % 10 == 0 or completed_days == len(days)
            ):
                progress_callback(completed_days, len(days), day)

    result["coverage"]["effective_days"] = len(days)
    result["coverage"]["total_queries"] = len(days) * len(QUERY_FAMILIES)
    result["coverage"]["truncated_query_count"] = len(result["coverage"]["truncated_queries"])
    result["coverage"]["unique_articles_by_agent"] = {
        "news": sum(len(rows) for rows in result["news"].values()),
        "geopolitical": sum(len(rows) for rows in result["geopolitical"].values()),
    }
    result["coverage"]["truncated_queries"].sort()
    result["coverage"]["truncated_days"] = sorted({
        item.split(":", 1)[0] for item in result["coverage"]["truncated_queries"]
    })
    return result


def headlines_as_of(history, agent_key, signal_date, lookback_days=7):
    """Return only archived headlines dated within the trailing window."""
    if not history:
        return None
    start = signal_date - timedelta(days=lookback_days - 1)
    output = []
    cursor = start
    while cursor <= signal_date:
        output.extend(history.get(agent_key, {}).get(cursor.isoformat(), []))
        cursor += timedelta(days=1)
    return output or None
