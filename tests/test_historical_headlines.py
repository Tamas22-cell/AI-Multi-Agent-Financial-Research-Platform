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
    <title>Peace talks advance with new truce</title>
    <link>https://example.org/d</link>
    <pubDate>Thu, 03 Dec 2026 14:00:00 GMT</pubDate>
    <source url="https://example.org">Example World</source>
  </item>
  <item>
    <title>Forward guidance after award ceremony</title>
    <link>https://example.org/e</link>
    <pubDate>Thu, 03 Dec 2026 15:00:00 GMT</pubDate>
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
    def test_topic_queries_merge_duplicates_and_filter_future_articles(self):
        response = Mock()
        response.content = RSS_RESPONSE
        with patch("data.historical_headlines.requests.get", return_value=response) as get_request:
            archive = fetch_historical_headlines(date(2026, 12, 3), date(2026, 12, 3))

        self.assertEqual(get_request.call_count, 5)
        self.assertEqual(len(archive["news"]["2026-12-03"]), 1)
        self.assertEqual(len(archive["geopolitical"]["2026-12-03"]), 2)
        query_strings = [call.kwargs["params"]["q"] for call in get_request.call_args_list]
        self.assertTrue(any("geopolitical_escalation" in family for family in archive["coverage"]["query_families"]))
        self.assertTrue(any("geopolitical_deescalation" in family for family in archive["coverage"]["query_families"]))
        self.assertTrue(all(
            "after:2026-12-03" in query and "before:2026-12-04" in query
            for query in query_strings
        ))
        self.assertEqual(archive["coverage"]["errors"], {})
        self.assertEqual(archive["coverage"]["truncated_days"], [])
        self.assertEqual(archive["coverage"]["effective_days"], 1)
        self.assertEqual(archive["coverage"]["total_queries"], 5)
        self.assertEqual(archive["coverage"]["truncated_query_count"], 0)
        self.assertEqual(archive["coverage"]["unique_articles_by_agent"], {"news": 1, "geopolitical": 2})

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
