"""SpaceX headlines and event coverage for the research report."""

from urllib.parse import urlencode

from data.news_data import _fetch_feed, _parse_entry_date


def get_spacex_news():
    query = urlencode({"q": 'SpaceX (launch OR mission OR Starship OR Starlink)'})
    url = f"https://news.google.com/rss/search?{query}"

    try:
        feed, provider, provider_failures = _fetch_feed(url)
    except Exception as error:
        return {
            "status": "unavailable",
            "items": [],
            "source": "Bing News RSS with Google News RSS fallback",
            "source_errors": str(error),
        }

    items = []
    seen = set()
    for entry in feed.entries:
        title = str(entry.get("title", "")).strip()
        link = str(entry.get("link", "")).strip()
        published = _parse_entry_date(entry)
        if not title or not link.startswith(("https://", "http://")):
            continue
        if title.casefold() in seen:
            continue
        seen.add(title.casefold())

        publisher = None
        for source_key in ("news_source", "source", "news:source"):
            source_value = entry.get(source_key)
            if isinstance(source_value, dict):
                publisher = source_value.get("title") or source_value.get("value")
            elif source_value:
                publisher = str(source_value)
            if publisher:
                break

        items.append({
            "title": title,
            "source": publisher or provider,
            "published": published,
            "link": link,
        })

    items.sort(key=lambda item: item["published"] or "", reverse=True)
    return {
        "status": "ok" if items else "empty",
        "items": items[:8],
        "source": provider,
        "source_errors": "; ".join(provider_failures) if provider_failures else "none",
    }
