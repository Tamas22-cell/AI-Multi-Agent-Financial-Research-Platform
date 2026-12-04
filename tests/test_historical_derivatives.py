from datetime import date, datetime, time, timedelta, timezone
from unittest import TestCase
from unittest.mock import Mock, patch

import requests

from data.historical_derivatives import (
    _fetch_paginated,
    _get_json,
    _open_interest_start_ms,
    build_historical_derivatives_snapshot,
)


class HistoricalDerivativesTest(TestCase):
    def make_history(self, signal_date):
        as_of = datetime.combine(
            signal_date,
            time.max,
            tzinfo=timezone.utc,
        )
        as_of_ms = int(as_of.timestamp() * 1000)
        hour_ms = as_of_ms - as_of_ms % (60 * 60 * 1000)
        funding = {}
        open_interest = {}
        for symbol in ("BTCUSDT", "ETHUSDT"):
            funding[symbol] = [
                {
                    "fundingTime": as_of_ms - (7 - index) * 8 * 60 * 60 * 1000,
                    "fundingRate": str(index * 0.0001),
                }
                for index in range(8)
            ]
            funding[symbol].append({
                "fundingTime": as_of_ms + 1,
                "fundingRate": "100",
            })
            open_interest[symbol] = [
                {
                    "timestamp": hour_ms - (24 - index) * 60 * 60 * 1000,
                    "sumOpenInterest": str(100 + index),
                }
                for index in range(25)
            ]
            open_interest[symbol].append({
                "timestamp": as_of_ms + 1,
                "sumOpenInterest": "999999",
            })
        return {
            "source": "fixture",
            "funding": funding,
            "open_interest": open_interest,
        }

    def test_http_error_preserves_exchange_error_message(self):
        response = Mock()
        response.raise_for_status.side_effect = requests.HTTPError("400 Client Error")
        response.text = '{"code": -4165, "msg": "start time outside retention"}'

        with patch("data.historical_derivatives.requests.get", return_value=response):
            with self.assertRaisesRegex(requests.HTTPError, "-4165"):
                _get_json("https://example.test/open-interest", {})

    def test_open_interest_request_stays_inside_retention_window(self):
        now_ms = 1_800_000_000_000
        requested_start_ms = 0

        safe_start = _open_interest_start_ms(requested_start_ms, now_ms)

        one_day_ms = 24 * 60 * 60 * 1000
        self.assertEqual(safe_start, now_ms - 29 * one_day_ms)
        self.assertGreater(safe_start, now_ms - 30 * one_day_ms)

    def test_snapshot_uses_only_observations_available_as_of_signal_date(self):
        signal_date = date(2026, 1, 2)
        snapshot = build_historical_derivatives_snapshot(
            self.make_history(signal_date),
            signal_date,
        )

        self.assertIsNotNone(snapshot)
        self.assertEqual(snapshot["BTCUSDT"]["funding_rate_pct"], 0.07)
        self.assertEqual(snapshot["BTCUSDT"]["oi_change_1h_pct"], 0.81)
        self.assertEqual(snapshot["BTCUSDT"]["oi_change_24h_pct"], 24.0)
        self.assertEqual(snapshot["summary"]["avg_funding_rate_pct"], 0.07)

    def test_snapshot_is_unavailable_without_complete_oi_history(self):
        history = self.make_history(date(2026, 1, 2))
        history["open_interest"]["ETHUSDT"] = []

        self.assertIsNone(
            build_historical_derivatives_snapshot(
                history,
                date(2026, 1, 2),
            )
        )

    def test_funding_pagination_advances_past_last_timestamp(self):
        response_one = Mock()
        response_one.json.return_value = [
            {"fundingTime": 10, "fundingRate": "0.1"},
            {"fundingTime": 20, "fundingRate": "0.2"},
        ]
        response_two = Mock()
        response_two.json.return_value = [
            {"fundingTime": 30, "fundingRate": "0.3"},
        ]

        with patch(
            "data.historical_derivatives.requests.get",
            side_effect=[response_one, response_two],
        ) as get:
            result = _fetch_paginated(
                "https://example.test/funding",
                {"symbol": "BTCUSDT", "startTime": 10, "endTime": 40},
                "fundingTime",
                2,
            )

        self.assertEqual([row["fundingTime"] for row in result], [10, 20, 30])
        self.assertEqual(get.call_args_list[1].kwargs["params"]["startTime"], 21)
