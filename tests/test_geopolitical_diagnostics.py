from datetime import date
from unittest import TestCase

from historical_backtest import _geopolitical_signal_diagnostic


class GeopoliticalSignalDiagnosticTest(TestCase):
    def test_keeps_signal_evidence_and_deduplicated_headline_titles(self):
        diagnostic = _geopolitical_signal_diagnostic(
            date(2026, 12, 4),
            "bearish",
            0.21,
            0.85,
            {
                "processed_headlines": 2,
                "escalation_headlines": 2,
                "deescalation_headlines": 0,
                "geopolitical_balance": -1.0,
                "raw_news": "not copied into summary evidence",
            },
            [
                {"title": "War declared"},
                {"title": "war declared"},
                {"title": "Ceasefire talks"},
            ],
        )

        self.assertEqual(diagnostic["signal_date"], "2026-12-04")
        self.assertEqual(diagnostic["signal"], "bearish")
        self.assertEqual(diagnostic["headline_count"], 3)
        self.assertEqual(
            diagnostic["headline_titles_sample"],
            ["War declared", "Ceasefire talks"],
        )
        self.assertEqual(diagnostic["evidence"]["escalation_headlines"], 2)
        self.assertEqual(diagnostic["evidence"]["geopolitical_balance"], -1.0)
        self.assertNotIn("raw_news", diagnostic["evidence"])
