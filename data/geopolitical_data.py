import feedparser
import requests
from datetime import datetime, timezone
from urllib.parse import parse_qs, quote_plus, urlsplit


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
    query = parse_qs(urlsplit(url).query).get("q", [""])[0]
    bing_url = (
        "https://www.bing.com/news/search?q="
        + quote_plus(query)
        + "&format=rss&setmkt=en-US"
    )
    failures = []

    for provider, feed_url in (("Bing News RSS", bing_url), ("Google News RSS", url)):
        try:
            response = requests.get(feed_url, headers=HEADERS, timeout=(4, 10))
            response.raise_for_status()
            if b"<item" not in response.content[:10000].lower():
                raise ValueError("response was not RSS")
            feed = feedparser.parse(response.content)
            if getattr(feed, "bozo", False) and not feed.entries:
                raise ValueError("invalid or empty RSS response")
            if not feed.entries:
                raise ValueError("RSS contained no entries")
            return feed, provider, failures
        except requests.HTTPError as error:
            status = error.response.status_code if error.response is not None else "HTTP"
            failures.append(f"{provider}: HTTP {status}")
        except requests.RequestException as error:
            failures.append(f"{provider}: {type(error).__name__}")
        except Exception as error:
            failures.append(f"{provider}: {type(error).__name__}")

    raise RuntimeError("; ".join(failures) or "No RSS provider returned data")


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
            feed, provider, provider_failures = _fetch_feed(url)
            if provider_failures:
                errors.extend(f"{category} fallback: {failure}" for failure in provider_failures)
            for entry in feed.entries[:10]:
                title = str(entry.get("title", "")).strip()
                if not title:
                    continue
                key = title.casefold()
                if key in seen:
                    continue
                seen.add(key)

                publisher = None
                for source_key in ("news_source", "source", "news:source"):
                    source_value = entry.get(source_key)
                    if isinstance(source_value, dict):
                        publisher = source_value.get("title") or source_value.get("value")
                    elif source_value:
                        publisher = str(source_value)
                    if publisher:
                        break
                headlines.append({
                    "category": category,
                    "title": title,
                    "source": publisher or provider,
                    "published": _parse_date(entry),
                    "link": entry.get("link"),
                })
        except requests.HTTPError as error:
            status = error.response.status_code if error.response is not None else "HTTP"
            errors.append(f"{category}: HTTP {status}")
        except requests.RequestException as error:
            errors.append(f"{category}: {error}")
        except Exception as error:
            errors.append(f"{category}: {error}")

    result = {
        "headlines": headlines[:50],
        "source": "Bing News RSS with Google News RSS fallback",
        "source_errors": "; ".join(errors) if errors else "none",
    }
    if not headlines:
        result["error"] = "No usable geopolitical headlines returned"
    return result
