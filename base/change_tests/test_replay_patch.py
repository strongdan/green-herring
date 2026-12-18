"""Reproduce the recorded Git objects and fail closed on drift in any stage."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from examples import replay_patch as demo


class PatchReplayTest(unittest.TestCase):
    def command(self, status):
        output = StringIO()
        with redirect_stdout(output):
            code = demo.main(["--json"])
        report = json.loads(output.getvalue())
        self.assertEqual(report["status"], status, report)
        self.assertEqual(code, int(status == "HOLD"))
        return report

    def test_recorded_commit_and_both_receipts_reproduce(self):
        report = self.command("PASS")
        self.assertEqual((report["format"], report["operation"], report["outcome"]),
                         ("green-herring/verdict/1", "replay", "complete"))
        self.assertEqual(report["review_verdict"], "HOLD")
        self.assertEqual(report["evidence_scope"], "recorded-patch-under-simulated-policy")
        self.assertEqual(report["provider_calls"], 0)
        self.assertEqual(report["records"], 1536)
        self.assertEqual(report["choices"], report["advice"])
        self.assertEqual(report["failed_checks"],
                         ["riders-0-True", "date-600--8", "date-719--8", "date-1020-9"])
        self.assertEqual(report["repaired"], "f97df240b813fc4b3012311f15e73dc5f0e7a16c")
        self.assertEqual((report["visible_checks"], report["independent_checks"]), (12, 58))
        self.assertEqual(report["receipt_id"], demo.PRIMARY)
        self.assertEqual(report["independent_receipt"], demo.INDEPENDENT)
        self.assertEqual(report["changed_requirements"], "HOLD")
        self.assertEqual(report["followup"], {
            "source": "offline fixture", "status": "PASS", "original_policy": "HOLD",
            "visible_checks": 12, "independent_checks": 58,
            "repaired": "07d9e9e910ecae2adc977e78cf5d75af1004ed0b",
            "receipt_id": "b9769a7b983738757e6fcae286450b2439077924f657522d55c7ca401e4e1199",
            "independent_receipt": "67174ea02147592686f87a2f7cf6e53111b05a308d6a57a78c50d01eb5922598",
        })
        self.assertEqual(report["policy_recheck"], {
            "status": "HOLD", "passed": 11, "total": 12, "failed_checks": ["riders-None-True"],
            "before": None, "after": -1,
            "requirements_sha256": "7f769f8c1753a7bce433bfe7f79c220f81f43163e90d4d0a5ea4de70f84b49b4",
        })

    def test_changed_policy_junit_reports_all_checks_and_exits_held(self):
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(demo.main(["--junit"]), 1)
        suite = ET.fromstring(out.getvalue())
        self.assertEqual((suite.get("tests"), suite.get("failures")), ("12", "1"))
        self.assertEqual(len(suite.findall("testcase")), 12)
        self.assertEqual([row.get("name") for row in suite.findall("testcase[failure]")], ["riders-None-True"])
        for hidden in ("counts.py", "service.py", "expected", "return riders"):
            self.assertNotIn(hidden, out.getvalue())

    def test_70_distinct_inputs_cover_both_sides_of_every_local_cutoff(self):
        supplied = demo.policy()["checks"]
        withheld = demo.policy(unseen=True)["checks"]
        self.assertEqual((len(supplied), len(withheld)), (12, 58))
        targets = {(row["function"], *row["args"]) for row in supplied + withheld}
        self.assertEqual(len(targets), 70)
        for offset in range(-12, 15):
            for minute in (239, 240):
                self.assertIn(("day_shift", (minute - 60 * offset) % 1440, offset), targets)

    def test_wrong_four_failures_stop_before_patch_application(self):
        verify = demo.git_change.Review.verify_change

        def swapped(review):
            report = verify(review)
            for row in report["checks"][:2]:
                row["candidate_passed"] = not row["candidate_passed"]
            return report

        with (patch.object(demo.git_change.Review, "verify_change", swapped),
              patch.object(demo, "reconstruct") as apply):
            self.assertIn("four failures", self.command("HOLD")["reason"])
            apply.assert_not_called()

    def test_fresh_policy_check_requires_exact_failure_and_full_coverage(self):
        cases = demo.policy()["checks"]
        rows = [dict(id=row["id"], file=row["file"], function=row["function"], command="python_returns",
                     baseline_passed=False, candidate_passed=i != 0) for i, row in enumerate(cases)]
        swapped = [dict(rows[0], candidate_passed=True), dict(rows[1], candidate_passed=False), *rows[2:]]
        for report in [dict(status="PASS", checks=rows), demo.git_change.hold("unavailable"),
                       dict(status="HOLD", checks=rows[:-1]), dict(status="HOLD", checks=swapped),
                       dict(status="HOLD", checks=rows[:-1] + [rows[1]])]:
            with self.subTest(report=report), self.assertRaises(demo.TrialError):
                demo._expect_failures(report, cases, ["riders-None-True"], "unexpected result")

    def test_text_distinguishes_successful_replay_from_changed_policy(self):
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(demo.main([]), 0)
        self.assertIn("Fresh check · HOLD · 11/12 passed · riders-None-True returned blank, expected -1",
                      out.getvalue())
        self.assertIn("original patch on HOLD under new rule", out.getvalue())
        self.assertIn("follow-up on HOLD under old rule", out.getvalue())

    def test_followup_requires_fresh_verification_in_both_directions(self):
        verify = demo.git_change.Review.verify_change

        def no_failure(review):
            if (review.base == demo.REPAIRED and review.requirements.name == "checks.json"):
                return dict(status="PASS")
            return verify(review)

        with patch.object(demo.git_change.Review, "verify_change", no_failure):
            self.assertIn("incompatible with the old rule", self.command("HOLD")["reason"])

    def test_patch_drift_stops_before_git(self):
        with TemporaryDirectory() as tmp:
            changed = Path(tmp) / "different.patch"
            changed.write_bytes(demo.PATCH.read_bytes() + b"\n")
            with patch.object(demo, "PATCH", changed), patch.object(demo, "create_project") as create:
                self.assertIn("patch changed", self.command("HOLD")["reason"])
                create.assert_not_called()

    def test_an_unrelated_hold_cannot_pass_as_a_stale_receipt(self):
        review = demo.git_change.Review
        with (patch.object(review, "inspect_evidence", return_value=demo.git_change.hold("missing")),
              patch.object(demo.git_change, "Review", wraps=review) as opened):
            self.assertIn("stale receipt", self.command("HOLD")["reason"])
            # The saved receipt was the final review. No fresh policy test may precede it.
            self.assertEqual([len(call.args) for call in opened.call_args_list], [4, 4, 4, 5])

    def test_mismatching_independent_receipt_never_passes(self):
        with patch.object(demo, "INDEPENDENT", "e" * 64):
            self.assertIn("independent receipt", self.command("HOLD")["reason"])
