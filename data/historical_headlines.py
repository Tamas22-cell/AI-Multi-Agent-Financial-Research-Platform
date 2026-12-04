"""Date-bounded headline archive adapter using the GDELT DOC 2.0 API."""
from datetime import date, datetime, timedelta, timezone

import requests


API_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
SOURCE_NAME = "GDELT DOC 2.0"
ARCHIVE_DAYS = 90
MAX_RECORDS_PER_DAY = 250
FINANCE_TERMS = ("bitcoin", "crypto", "market", "stock", "fed", "inflation", "rate", "economy", "earnings")
GEO_TERMS = ("war", "conflict", "sanction", "tariff", "attack", "military", "oil", "energy", "ceasefire", "geopolit")


def _parse_seendate(value):
    try:
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _classify_article(article):
    title = str(article.get("title", "")).strip()
    if not title:
        return None, None
    lowered = title.lower()
    result = {
        "title": title,
        "published": article.get("published"),
        "source": article.get("domain") or SOURCE_NAME,
        "link": article.get("url"),
        "category": "historical",
    }
    finance = any(term in lowered for term in FINANCE_TERMS)
    geopolitical = any(term in lowered for term in GEO_TERMS)
    return (result if finance else None), (result if geopolitical else None)


def fetch_historical_headlines(start_date, end_date, progress_callback=None):
    """Fetch one dated batch per day; data is clamped to GDELT's recent archive."""
    archive_start = end_date - timedelta(days=ARCHIVE_DAYS - 1)
    effective_start = max(start_date, archive_start)
    result = {
        "source": SOURCE_NAME,
        "coverage": {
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

    total_days = (end_date - effective_start).days + 1
    completed_days = 0
    current = effective_start
    while current <= end_date:
        day = current.isoformat()
        result["news"][day] = []
        result["geopolitical"][day] = []
        params = {
            "query": "(bitcoin OR crypto OR markets OR stocks OR inflation OR war OR sanctions OR oil OR energy)",
            "mode": "ArtList",
            "format": "json",
            "maxrecords": MAX_RECORDS_PER_DAY,
            "startdatetime": current.strftime("%Y%m%d") + "000000",
            "enddatetime": current.strftime("%Y%m%d") + "235959",
            "sort": "DateDesc",
        }
        try:
            response = requests.get(API_URL, params=params, timeout=15)
            response.raise_for_status()
            payload = response.json()
            articles = payload.get("articles", [])
            if len(articles) >= MAX_RECORDS_PER_DAY:
                result["coverage"]["truncated_days"].append(day)
            for article in articles:
                published = _parse_seendate(article.get("seendate"))
                if published is None:
                    continue
                classified = dict(article)
                classified["published"] = published.isoformat()
                finance, geopolitical = _classify_article(classified)
                if finance:
                    result["news"][day].append(finance)
                if geopolitical:
                    result["geopolitical"][day].append(geopolitical)
        except (requests.RequestException, ValueError, TypeError) as error:
            result["coverage"]["errors"][day] = str(error)
        completed_days += 1
        if progress_callback and (completed_days % 10 == 0 or completed_days == total_days):
            progress_callback(completed_days, total_days, day)
        current += timedelta(days=1)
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
