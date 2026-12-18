"""Policy simulations run against the pinned, first-attempt comparison."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import unittest
from unittest.mock import patch

import routing


class RoutingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.card = routing.scorecard()

    def test_first_attempts_only_and_advice_has_no_proofs(self):
        report = routing.recommend(self.card)
        self.assertEqual((report["planner"], report["advisor"]), ("savant-full", "snap-short"))
        expected = {"savant-full": (8, 4, 7), "savant-short": (6, 3, 6),
                    "snap-full": (2, None, None), "snap-short": (8, None, None)}
        for name, target in expected.items():
            row = report["scores"][name]
            self.assertEqual((row["correct"], row["direct"], row["including_named"]), target)
            self.assertEqual((row["decisions"], row["supported"], row["requests"]), (9, 8, 3))
            self.assertIsNone(row["cost_cents"])
        short = report["scores"]["savant-short"]
        self.assertEqual((short["unanswered"], short["timed_requests"]), (3, 2))
        self.assertAlmostEqual(short["median_seconds"], 72.267)
        self.assertEqual(report["scores"]["snap-short"]["unsupported_guesses"], 1)
        self.assertEqual(report["scores"]["savant-full"]["unnecessary_abstentions"], 1)

    def test_eligibility_precedes_rank_and_advice_is_optional(self):
        self.assertEqual(routing.recommend(self.card, max_records=12)["planner"], "savant-short")
        self.assertIsNone(routing.recommend(self.card, max_records=11)["planner"])
        report = routing.recommend(self.card, allow=["savant-full"])
        self.assertEqual((report["planner"], report["advisor"]), ("savant-full", None))
        for allowed in ([], ["snap-short"]):
            report = routing.recommend(self.card, allow=allowed)
            self.assertEqual((report["planner"], report["advisor"]), (None, None))

    def test_unknown_cost_fails_even_a_large_ceiling_and_no_external_fallback(self):
        for policy in (dict(budget_cents=0), dict(budget_cents=10**8), dict(local_only=True)):
            report = routing.recommend(self.card, **policy)
            self.assertEqual(set(report["blocked"]), set(routing.ROUTES))
            self.assertIsNone(report["planner"])

    def test_reject_invalid_limits_and_unknown_routes(self):
        for policy in (dict(max_records=True), dict(budget_cents=-1), dict(allow=["other"]),
                       dict(local_only=1), dict(budget_cents=1.5)):
            with self.assertRaises(ValueError):
                routing.recommend(self.card, **policy)

    def test_task_tie_favors_fewer_rows_and_zero_accuracy_advisor_is_excluded(self):
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(routing.main(["--json", "--case", "reroute"]), 0)
        report = json.loads(output.getvalue())
        self.assertEqual(report["planner"], "savant-short")
        self.assertEqual(report["scores"]["savant-full"]["decisions"], 3)
        self.assertIn("snap-full", report["blocked"])

    def test_cli_distinguishes_policy_block_from_bad_evidence(self):
        output = StringIO()
        with redirect_stdout(output), patch.object(routing, "scorecard", return_value=self.card):
            self.assertEqual(routing.main(["--local-only"]), 1)
        self.assertIn("No eligible planner", output.getvalue())
        with patch.object(routing.comparison, "read_data", side_effect=ValueError("changed")):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
                routing.main(["--json"])
        self.assertEqual(error.exception.code, 2)
