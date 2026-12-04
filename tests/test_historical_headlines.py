from datetime import date
from unittest import TestCase
from unittest.mock import Mock, patch

from data.historical_headlines import fetch_historical_headlines, headlines_as_of


RSS_RESPONSE = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <item>
    <title>Bitcoin markets rally</title>
    <link>https://example.com/a</link>
    <pubDate>Thu, 03 Dec 2026 12:00:00 GMT</pubDate>
    <source url="https://example.com">Example Finance</source>
  </item>
  <item>
    <title>Ceasefire talks after oil disruption</title>
    <link>https://example.org/b</link>
    <pubDate>Thu, 03 Dec 2026 13:00:00 GMT</pubDate>
    <source url="https://example.org">Example World</source>
  </item>
  <item>
    <title>Bitcoin market next day</title>
    <link>https://example.net/c</link>
    <pubDate>Fri, 04 Dec 2026 12:00:00 GMT</pubDate>
    <source url="https://example.net">Example Later</source>
  </item>
</channel></rss>
"""


class HistoricalHeadlineTest(TestCase):
    def test_archive_maps_dated_articles_to_agent_topics_and_filters_future(self):
        response = Mock()
        response.content = RSS_RESPONSE
        with patch("data.historical_headlines.requests.get", return_value=response) as get_request:
            archive = fetch_historical_headlines(date(2026, 12, 3), date(2026, 12, 3))
        self.assertEqual(len(archive["news"]["2026-12-03"]), 1)
        self.assertEqual(len(archive["geopolitical"]["2026-12-03"]), 1)
        self.assertIn("after:2026-12-03", get_request.call_args.kwargs["params"]["q"])
        self.assertIn("before:2026-12-04", get_request.call_args.kwargs["params"]["q"])
        self.assertEqual(archive["coverage"]["errors"], {})

    def test_as_of_window_excludes_future_days(self):
        data = {
            "news": {
                "2026-12-02": [{"title": "past"}],
                "2026-12-03": [{"title": "signal day"}],
                "2026-12-04": [{"title": "future"}],
            }
        }
        rows = headlines_as_of(data, "news", date(2026, 12, 3), lookback_days=2)
        self.assertEqual([row["title"] for row in rows], ["past", "signal day"])
