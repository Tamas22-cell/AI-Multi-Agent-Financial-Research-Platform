from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch
from urllib.error import URLError

from data.daily_history import select_daily_history


class DailyHistoryTest(TestCase):
    def setUp(self):
        today = datetime.now(timezone.utc).date()
        self.recent = today.isoformat()
        self.old = (today - timedelta(days=7)).isoformat()

    def primary(self, timestamp):
        bars = [{"datetime": timestamp, "close": 100}] * 8
        return {"source": "Twelve Data", "bars": bars}

    def test_request_timeout_uses_yahoo(self):
        with patch("data.twelvedata_provider.urlopen", side_effect=URLError(TimeoutError())) as request:
            with patch.dict("os.environ", {"TWELVE_DATA_API_KEY": "fixture"}):
                result = select_daily_history(
                    "BTC/USD", lambda: ([{"close": 101}], self.recent), crypto=True
                )
        self.assertEqual(request.call_args.kwargs["timeout"], 10)
        self.assertEqual(result[1:], ("Yahoo Finance fallback", self.recent, "recent"))

    def test_stale_primary_yields_to_recent_yahoo(self):
        with patch("data.daily_history.get_daily_history", return_value=self.primary(self.old)):
            result = select_daily_history(
                "BTC/USD", lambda: ([{"close": 101}], self.recent), crypto=True
            )
        self.assertEqual(result[1:], ("Yahoo Finance fallback", self.recent, "recent"))

    def test_stale_primary_remains_marked_if_yahoo_has_no_data(self):
        with patch("data.daily_history.get_daily_history", return_value=self.primary(self.old)):
            result = select_daily_history("BTC/USD", lambda: None, crypto=True)
        self.assertEqual(result[1:], ("Twelve Data", self.old, "stale"))
