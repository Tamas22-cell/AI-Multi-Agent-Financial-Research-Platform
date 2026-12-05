import feedparser
import requests
from datetime import datetime, timezone


HEADERS = {
    "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
    "User-Agent": "MultiAgentFinancialResearch/1.0 (+https://github.com/Tamas22-cell/AI-Multi-Agent-Financial-Research-Platform)",
}


def _parse_date(entry):
    try:
        if entry.get("published_parsed"):
            return datetime(
                *entry.published_parsed[:6],
                tzinfo=timezone.utc,
            ).isoformat()
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def _fetch_feed(url):
    response = requests.get(url, headers=HEADERS, timeout=(4, 10))
    response.raise_for_status()
    feed = feedparser.parse(response.content)
    if getattr(feed, "bozo", False) and not feed.entries:
        raise ValueError("invalid or empty RSS response")
    return feed


def get_geopolitical_data():
    feeds = [
        ("global", "https://news.google.com/rss/search?q=geopolitics"),
        ("war", "https://news.google.com/rss/search?q=war+conflict"),
        ("sanctions", "https://news.google.com/rss/search?q=sanctions"),
        ("energy", "https://news.google.com/rss/search?q=oil+geopolitics"),
        ("diplomacy", "https://news.google.com/rss/search?q=ceasefire+negotiations"),
    ]

    headlines = []
    errors = []
    seen = set()

    for category, url in feeds:
        try:
            feed = _fetch_feed(url)
            for entry in feed.entries[:10]:
                title = str(entry.get("title", "")).strip()
                if not title:
                    continue
                key = title.casefold()
                if key in seen:
                    continue
                seen.add(key)

                publisher = None
                try:
                    publisher = entry.get("source", {}).get("title")
                except (AttributeError, TypeError):
                    pass
                headlines.append({
                    "category": category,
                    "title": title,
                    "source": publisher or "Google News RSS",
                    "published": _parse_date(entry),
                    "link": entry.get("link"),
                })
        except requests.HTTPError as error:
            status = error.response.status_code if error.response is not None else "HTTP"
            errors.append(f"{category}: HTTP {status}")
        except requests.RequestException as error:
            errors.append(f"{category}: {type(error).__name__}")
        except Exception as error:
            errors.append(f"{category}: {type(error).__name__}")

    result = {
        "headlines": headlines[:50],
        "source": "Google News RSS",
        "source_errors": "; ".join(errors) if errors else "none",
    }
    if not headlines:
        result["error"] = "No usable geopolitical headlines returned"
    return result
