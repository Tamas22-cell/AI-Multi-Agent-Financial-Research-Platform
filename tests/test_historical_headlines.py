from datetime import date
from unittest import TestCase
from unittest.mock import Mock, patch

from data.historical_headlines import fetch_historical_headlines, headlines_as_of


class HistoricalHeadlineTest(TestCase):
    def test_archive_maps_dated_articles_to_agent_topics(self):
        response = Mock()
        response.json.return_value = {
            "articles": [
                {"title": "Bitcoin markets rally", "seendate": "20261203T120000Z", "domain": "example.com", "url": "https://example.com/a"},
                {"title": "Ceasefire talks after oil disruption", "seendate": "20261203T130000Z", "domain": "example.org", "url": "https://example.org/b"},
            ]
        }
        with patch("data.historical_headlines.requests.get", return_value=response) as get_request:
            archive = fetch_historical_headlines(date(2026, 12, 3), date(2026, 12, 3))
        self.assertEqual(len(archive["news"]["2026-12-03"]), 1)
        self.assertEqual(len(archive["geopolitical"]["2026-12-03"]), 1)
        self.assertEqual(get_request.call_args.kwargs["params"]["startdatetime"], "20261203000000")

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
