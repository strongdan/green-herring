"""A fixture counts only if the expected review completed."""
from unittest.mock import patch
import unittest

import repair_benchmark as bench


class RepairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = bench.run()
        cls.results = {r["fixture"]: r["review"] for r in cls.report["fixtures"]}

    def test_actual_git_reviews_and_distinct_denominators(self):
        self.assertEqual(self.report["outcome"], "REPRODUCED", self.report)
        self.assertEqual([self.report[k] for k in ("valid", "invalid", "unresolved")], [4, 8, 0])
        self.assertEqual(set(self.results), set(bench.LABELS))
        for key, check in [("zero", "zero"), ("early", "minute239"), ("late", "minute240")]:
            rows = self.results["transit." + key]["checks"]
            self.assertEqual([c["id"] for c in rows if not c["candidate_passed"]], [check])

    def test_hand_checked_invoice_values_and_revised_ties(self):
        for revised, want in [(False, [0, 1, 2, 3, -1, -2, -3, -101]),
                              (True, [0, 0, 2, 2, 0, -2, -2, -100])]:
            policy = {c["args"][0]: c["equals"] for c in bench.invoice_policy(revised)}
            self.assertEqual([policy[n] for n in [0, 5, 15, 25, -5, -15, -25, -1005]], want)
        first, current = (self.results["invoice." + name] for name in ("signed", "revised"))
        self.assertEqual(first["base"], current["base"])
        self.assertNotEqual(first["requirements_sha256"], current["requirements_sha256"])
        for receipt in [first, current]:
            self.assertEqual(len(receipt["checks"]), 25)
            self.assertTrue(all(r["candidate_passed"] for r in receipt["checks"]))
        self.assertIn("requirements_sha256", self.results["invoice.stale"]["reason"])
        self.assertEqual(sum(not r["candidate_passed"] for r in self.results["invoice.recheck"]["checks"]), 8)

    def test_any_bad_approval_unnecessary_hold_or_incomplete_run_blocks_promotion(self):
        for key, override, counter in [
            ("invoice.unrelated", {"status": "PASS"}, "false_approvals"),
            ("transit.correct", self.results["transit.zero"], "unnecessary_holds"),
            ("invoice.stale", {"status": "HOLD", "reason": "worker unavailable"}, "unresolved"),
            ("invoice.signed", {"status": "PASS"}, "unresolved")]:
            report = bench.grade({**self.results, key: override})
            self.assertEqual((report["outcome"], report[counter]), ("BLOCKED", 1))
        with patch.object(bench, "git_command", side_effect=OSError):
            report = bench.run(invoice_only=True)
        self.assertEqual((report["outcome"], report["total"], report["unresolved"]), ("BLOCKED", 7, 7))
