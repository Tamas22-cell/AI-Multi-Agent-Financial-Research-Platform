"""Date-filtered historical headline search via the platform's existing Google News RSS source.

This is a best-effort search index, not a complete or licensed news archive.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone

import feedparser
import requests


API_URL = "https://news.google.com/rss/search"
SOURCE_NAME = "Google News RSS date-filtered search"
ARCHIVE_DAYS = 90
MAX_RECORDS_PER_DAY = 100
SEARCH_TERMS = (
    "bitcoin OR crypto OR markets OR stocks OR inflation OR Fed OR rates "
    "OR war OR conflict OR sanctions OR tariffs OR oil OR energy OR geopolitics"
)
FINANCE_TERMS = ("bitcoin", "crypto", "market", "stock", "fed", "inflation", "rate", "economy", "earnings")
GEO_TERMS = ("war", "conflict", "sanction", "tariff", "attack", "military", "oil", "energy", "ceasefire", "geopolit")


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
    geopolitical = any(term in lowered for term in GEO_TERMS)
    return (result if finance else None), (result if geopolitical else None)


def fetch_historical_headlines(start_date, end_date, progress_callback=None):
    """Fetch one date-bounded RSS search per day, retaining publication timestamps."""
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
            "max_records_per_day": MAX_RECORDS_PER_DAY,
            "truncated_days": [],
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
        params = {
            "q": (
                f"({SEARCH_TERMS}) after:{current.isoformat()} "
                f"before:{next_day.isoformat()}"
            ),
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

            articles = []
            news_rows = []
            geopolitical_rows = []
            for entry in feed.entries:
                title = str(entry.get("title", "")).strip()
                published = _parse_published(entry)
                if not title or published is None:
                    continue
                # Enforce the date window locally; the search operator alone is not
                # trusted to keep every returned result within the requested day.
                if not (current.date() <= published.date() < next_day.date()):
                    continue
                source_info = entry.get("source") or {}
                article = {
                    "title": title,
                    "published": published.isoformat(),
                    "source": source_info.get("title") if isinstance(source_info, dict) else None,
                    "link": entry.get("link"),
                }
                articles.append(article)
                finance, geopolitical = _classify_article(article)
                if finance:
                    news_rows.append(finance)
                if geopolitical:
                    geopolitical_rows.append(geopolitical)
            return (
                day,
                news_rows,
                geopolitical_rows,
                len(feed.entries) >= MAX_RECORDS_PER_DAY,
                None,
            )
        except (requests.RequestException, ValueError, TypeError) as error:
            return day, [], [], False, str(error)

    completed_days = 0
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [executor.submit(fetch_day, item) for item in days]
        for future in as_completed(futures):
            day, news_rows, geopolitical_rows, truncated, error = future.result()
            result["news"][day] = news_rows
            result["geopolitical"][day] = geopolitical_rows
            if truncated:
                result["coverage"]["truncated_days"].append(day)
            if error:
                result["coverage"]["errors"][day] = error
            completed_days += 1
            if progress_callback and (
                completed_days % 10 == 0 or completed_days == len(days)
            ):
                progress_callback(completed_days, len(days), day)
    result["coverage"]["truncated_days"].sort()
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
