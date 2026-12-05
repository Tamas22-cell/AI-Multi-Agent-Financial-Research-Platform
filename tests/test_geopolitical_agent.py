from unittest import TestCase

from agents.geopolitical_agent import GeopoliticalAgent


class GeopoliticalAgentKeywordTest(TestCase):
    def setUp(self):
        self.agent = GeopoliticalAgent()

    def test_substrings_inside_forward_and_award_do_not_trigger_war(self):
        result = self.agent.analyze([
            {"title": "Forward guidance remains unchanged"},
            {"title": "Award winners announced today"},
        ])

        self.assertEqual(result["signal"], "neutral")
        self.assertEqual(result["score"], 0.5)
        self.assertEqual(result["evidence"]["escalation_headlines"], 0)


    def test_generic_mentions_and_one_trade_war_reference_stay_neutral(self):
        result = self.agent.analyze([
            {"title": "Unhinged for Canada to call dispute with U.S. a trade war, says Trump's tariff chief"},
            {"title": "Advancing conflict research and response through satellite-derived data"},
            {"title": "Advancing human control of military AI"},
            {"title": "Airman runs 2,977 miles honoring 9/11 victims - U.S. Department of War"},
        ])

        self.assertEqual(result["signal"], "neutral")
        self.assertEqual(result["score"], 0.5)
        self.assertEqual(result["evidence"]["escalation_headlines"], 0)
        self.assertEqual(result["evidence"]["matched_headline_samples"], [])

    def test_concrete_tariff_action_is_weak_evidence(self):
        result = self.agent.analyze([
            {"title": "New tariffs imposed on Canada"},
        ])

        self.assertEqual(result["signal"], "neutral")
        self.assertEqual(result["score"], 0.5)
        self.assertEqual(result["evidence"]["escalation_headlines"], 1)
        self.assertEqual(
            result["evidence"]["matched_headline_samples"][0]["matched_terms"]["escalation"],
            ["tariffs imposed"],
        )

    def test_complete_escalation_phrase_triggers_bearish_signal(self):
        result = self.agent.analyze([
            {"title": "War declared after missile attack"},
        ])

        self.assertEqual(result["signal"], "bearish")
        self.assertEqual(result["evidence"]["escalation_headlines"], 1)
        matched = result["evidence"]["matched_headline_samples"][0]["matched_terms"]
        self.assertIn("war declared", matched["severe_escalation"])
        self.assertIn("missile attack", matched["severe_escalation"])

    def test_complete_deescalation_phrase_is_recognized(self):
        result = self.agent.analyze([
            {"title": "Ceasefire agreement reached"},
        ])

        self.assertEqual(result["signal"], "bullish")
        self.assertEqual(result["evidence"]["deescalation_headlines"], 1)
