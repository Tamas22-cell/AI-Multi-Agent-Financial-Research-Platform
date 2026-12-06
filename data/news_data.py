import feedparser
import requests
from datetime import datetime, timezone
from urllib.parse import parse_qs, quote_plus, urlsplit


HEADERS = {
    "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
    "User-Agent": "MultiAgentFinancialResearch/1.0 (+https://github.com/Tamas22-cell/AI-Multi-Agent-Financial-Research-Platform)",
}


def _parse_entry_date(entry):
    for field in ("published_parsed", "updated_parsed"):
        value = getattr(entry, field, None)
        if value:
            try:
                return datetime(*value[:6], tzinfo=timezone.utc).isoformat()
            except (TypeError, ValueError, OverflowError):
                continue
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


def get_news_data():
    feeds = {
        "markets": "https://news.google.com/rss/search?q=financial+markets+stocks+bonds",
        "crypto": "https://news.google.com/rss/search?q=bitcoin+ethereum+crypto+markets",
        "macro": "https://news.google.com/rss/search?q=Fed+inflation+interest+rates+economy",
        "central_banks": "https://news.google.com/rss/search?q=Federal+Reserve+ECB+interest+rates",
        "commodities": "https://news.google.com/rss/search?q=oil+gold+commodities+markets",
        "geopolitics": "https://news.google.com/rss/search?q=war+sanctions+tariffs+geopolitical+markets",
    }

    headlines = []
    errors = []
    seen_titles = set()

    for category, url in feeds.items():
        try:
            feed, provider, provider_failures = _fetch_feed(url)
            if provider_failures:
                errors.extend(f"{category} fallback: {failure}" for failure in provider_failures)
            for entry in feed.entries[:10]:
                title = str(getattr(entry, "title", "")).strip()
                if not title:
                    continue
                normalized = title.casefold()
                if normalized in seen_titles:
                    continue
                seen_titles.add(normalized)

                source_name = None
                for source_key in ("news_source", "source", "news:source"):
                    source_value = entry.get(source_key)
                    if isinstance(source_value, dict):
                        source_name = source_value.get("title") or source_value.get("value")
                    elif source_value:
                        source_name = str(source_value)
                    if source_name:
                        break
                headlines.append({
                    "category": category,
                    "title": title,
                    "source": source_name or provider,
                    "published": _parse_entry_date(entry),
                    "link": getattr(entry, "link", None),
                })
        except requests.HTTPError as error:
            status = error.response.status_code if error.response is not None else "HTTP"
            errors.append(f"{category}: HTTP {status}")
        except requests.RequestException as error:
            errors.append(f"{category}: {error}")
        except Exception as error:
            errors.append(f"{category}: {error}")

    headlines.sort(
        key=lambda item: (item["published"] is not None, item["published"] or ""),
        reverse=True,
    )
    result = {
        "headlines": headlines[:50],
        "source": "Bing News RSS with Google News RSS fallback",
        "source_errors": "; ".join(errors) if errors else "none",
    }
    if not headlines:
        result["error"] = "No usable financial news headlines returned"
    return result
