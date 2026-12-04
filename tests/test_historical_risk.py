from datetime import date

import pandas as pd
from unittest import TestCase

from historical_backtest import _future_risk_target, _geopolitical_prediction, _risk_horizon_summary


class HistoricalRiskEvaluationTest(TestCase):
    def test_geopolitical_escalation_maps_to_high_risk_state(self):
        self.assertEqual(_geopolitical_prediction("bearish"), "high")
        self.assertEqual(_geopolitical_prediction("neutral"), "low")
        self.assertEqual(_geopolitical_prediction("bullish"), "low")

    def test_next_trading_day_target_uses_one_forward_close(self):
        dates = pd.to_datetime(["2026-01-01", "2026-01-02"])
        histories = {
            "SPY": pd.DataFrame({"Close": [100.0, 96.0]}, index=dates),
            "QQQ": pd.DataFrame({"Close": [100.0, 101.0]}, index=dates),
            "BTC-USD": pd.DataFrame({"Close": [100.0, 104.0]}, index=dates),
            "ETH-USD": pd.DataFrame({"Close": [100.0, 100.0]}, index=dates),
        }

        target = _future_risk_target(histories, date(2026, 1, 1), 1)

        self.assertIsNotNone(target)
        self.assertEqual(target["future_avg_absolute_return"], 0.0225)
        self.assertTrue(target["high_risk"])

    def test_summary_reports_majority_baseline_and_balanced_accuracy(self):
        rule = "test target rule"
        records = [
            {"prediction": "high", "target": {"high_risk": True, "target_rule": rule}},
            {"prediction": "high", "target": {"high_risk": False, "target_rule": rule}},
            {"prediction": "low", "target": {"high_risk": True, "target_rule": rule}},
            {"prediction": "low", "target": {"high_risk": False, "target_rule": rule}},
        ]

        summary = _risk_horizon_summary(records)

        self.assertEqual(summary["accuracy_pct"], 50.0)
        self.assertEqual(summary["majority_class_baseline_accuracy_pct"], 50.0)
        self.assertEqual(summary["balanced_accuracy_pct"], 50.0)
        self.assertEqual(summary["precision_pct"], 50.0)
        self.assertEqual(summary["recall_pct"], 50.0)
        self.assertEqual(summary["label"], rule)

    def test_empty_summary_has_no_accuracy_or_baseline(self):
        summary = _risk_horizon_summary([])

        self.assertEqual(summary["evaluated"], 0)
        self.assertIsNone(summary["accuracy_pct"])
        self.assertIsNone(summary["majority_class_baseline_accuracy_pct"])
