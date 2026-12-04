"""SpaceX headlines and event coverage for the research report."""

from urllib.error import URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen

import feedparser

from data.news_data import _parse_entry_date


def get_spacex_news():
    query = urlencode({"q": 'SpaceX (launch OR mission OR Starship OR Starlink)'})
    url = f"https://news.google.com/rss/search?{query}"
    try:
        with urlopen(url, timeout=10) as response:
            feed = feedparser.parse(response.read(1_000_000))
    except (URLError, OSError):
        return {"status": "unavailable", "items": []}

    if feed.bozo and not feed.entries:
        return {"status": "unavailable", "items": []}

    items = []
    seen = set()
    for entry in feed.entries:
        title = entry.get("title", "").strip()
        link = entry.get("link", "")
        published = _parse_entry_date(entry)
        if not title or not published or not link.startswith(("https://", "http://")):
            continue
        if title.casefold() in seen:
            continue
        seen.add(title.casefold())
        items.append({
            "title": title,
            "source": entry.get("source", {}).get("title") or urlsplit(url).hostname,
            "published": published,
            "link": link,
        })

    items.sort(key=lambda item: item["published"], reverse=True)
    return {"status": "ok" if items else "empty", "items": items[:8]}
