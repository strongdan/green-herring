import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

import challenge
import comparison
import comparison_view
import experiment as exp


class EvidenceTest(unittest.TestCase):
    def test_same_evidence_in_both_requests(self):
        for t in exp.TRIALS:
            s, planner = exp.payload(t, "savant")
            c, classifier = exp.payload(t, "snap")
            self.assertEqual(s["evidence_sha256"], c["evidence_sha256"])
            self.assertEqual(planner["messages"][0]["content"], challenge.TASK + classifier["state"])
            self.assertNotEqual(s["request_sha256"], c["request_sha256"])
            self.assertNotIn('"answers"', classifier["state"])
            self.assertNotIn("probe", classifier["questions"]["missing"]["criteria"])

    def test_preflight_reads_only_visible_links(self):
        for t in exp.TRIALS:
            preflight = exp.preflight(t)
            for case, result in preflight.items():
                good = not (case == "midnight" and t.endswith("withheld"))
                self.assertEqual(result["complete"], good)
                self.assertEqual(len(result["links"]), 4 if good else 3)
        _, archive, visible = challenge.build("short", seed=42)
        rows = [r.copy() for r in archive["records"] if r["id"] in visible]
        for role in ("qa", "migration", "spec"):
            bad = [r for r in rows if r["role"] != role]
            self.assertFalse(any(v["complete"] for v in exp.inspect_links(bad, archive["targets"]).values()))
        with self.assertRaises(ValueError):
            exp.inspect_links(rows + rows[:1], archive["targets"])
        extra = dict(rows[0], id="H99999")
        self.assertFalse(exp.inspect_links(rows + [extra], archive["targets"])["midnight"]["complete"])

    def test_default_cli_emits_nothing_if_a_rule_is_absent(self):
        cmd = [sys.executable, "-B", str(Path(exp.__file__)), "short-withheld", "snap"]
        held = subprocess.run(cmd, capture_output=True)
        self.assertEqual((held.returncode, held.stdout), (1, b""))
        self.assertIn(b"midnight", held.stderr)
        trial = subprocess.run(cmd + ["--allow-incomplete"], capture_output=True, check=True)
        info, body = exp.payload("short-withheld", "snap")
        self.assertEqual(exp.sha(trial.stdout.decode()), info["request_sha256"])
        self.assertEqual(json.loads(trial.stdout), body)


class ComparisonTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.recovery, cls.digest = comparison.read_data()
        cls.rows = comparison.evaluate(cls.data)

    def test_derive_key_without_model_responses(self):
        for switched, answer in [(False, "BCA"), (True, "CBB")]:
            self.assertEqual("".join(comparison.expected_patch(k, switched) for k in exp.CASES), answer)

    def test_all_requests_required_and_no_surplus_trials(self):
        for bad in (dict(self.data, extra={}), {}, dict(self.data, **{"short-original": {}})):
            with self.assertRaises(ValueError):
                comparison.evaluate(bad)

    def test_identity_is_bound_to_variant_model_and_request(self):
        item = self.data["short-original"]["savant"]
        for trial, model in [("full-original", "savant"), ("short-original", "snap"),
                             ("short-withheld", "savant"), ("short-switched", "savant")]:
            with self.assertRaises(ValueError):
                comparison.check_receipt(item, trial, model)
        for key, value in (("request_sha256", "a"*64), ("evidence_sha256", "a"*64), ("input_tokens", True),
                           ("records", 12.0), ("output_tokens", -1), ("seconds", float("inf"))):
            with self.assertRaises(ValueError):
                comparison.check_receipt(dict(item, **{key: value}), "short-original", "savant")

    def test_invalid_snap_fields_rejected(self):
        signal = self.data["short-original"]["snap"]["answer"]["missing"]
        for edit in (dict(choice="D"), dict(confidence=True), dict(confidence=float("nan")),
                     dict(choice="abstain"), dict(extra=1), dict(probabilities={"B": 1}),
                     dict(probabilities=dict(signal["probabilities"], A=0.9))):
            with self.assertRaises(ValueError):
                comparison.check_snap(dict(signal, **edit))

    def test_no_release_credit_for_hidden_policy_even_on_agreement(self):
        pair = copy.deepcopy(self.data["short-withheld"])
        pair["savant"] = dict(self.data["short-switched"]["savant"], **exp.payload("short-withheld", "savant")[0])
        row = comparison.assess("short-withheld", pair)[1]
        self.assertEqual(row["savant"], row["snap"])
        self.assertEqual(row["expected"], "abstain")
        self.assertFalse(row["verified"] or row["strict"] or row["consensus"])

    def test_recorded_comparison_preserves_denominators(self):
        self.assertEqual(len(self.rows), 18)
        for label, snap_hits in (("short-", 8), ("full-", 2)):
            subset = [r for r in self.rows if r["trial"].startswith(label)]
            stats = comparison.totals(subset)
            self.assertEqual((stats["snap"], stats["n"], stats["supported"]), (snap_hits, 9, 8))
            self.assertLessEqual(stats["strict"], stats["verified"])
            self.assertLessEqual(stats["consensus"], stats["verified"])

    def test_incomplete_request_cannot_receive_credit(self):
        empty = [r for r in self.rows if r["trial"] == "short-withheld"]
        self.assertEqual(len(empty), 3)
        self.assertTrue(all(r["savant"] == "unanswered" and not r["verified"] for r in empty))
        bad = dict(self.data["short-withheld"]["savant"], answer={})
        with self.assertRaises(ValueError):
            comparison.check_receipt(bad, "short-withheld", "savant")

    def test_recovery_bound_to_original_gap_and_higher_limit(self):
        rows = copy.deepcopy(self.rows)
        extra = comparison.evaluate_recovery(self.data, self.recovery)
        self.assertEqual(self.rows, rows)
        self.assertEqual(len(extra), 3 * len(self.recovery))
        with self.assertRaises(ValueError):
            comparison.evaluate_recovery(self.data, {"full-original": self.recovery["short-withheld"]})
        with self.assertRaises(ValueError):
            comparison.check_receipt(self.recovery["short-withheld"], "short-withheld", "savant")

    def test_first_pass_scores_and_unsupported_retry(self):
        self.assertEqual(comparison.totals(self.rows),
                         dict(n=18, supported=16, savant=14, snap=10, verified=13, strict=7, consensus=8))
        extra = comparison.evaluate_recovery(self.data, self.recovery)
        self.assertEqual([r["verified"] for r in extra], [True, False, True])
        self.assertEqual(extra[1]["savant"], extra[1]["snap"])
        self.assertEqual(extra[1]["expected"], "abstain")
        self.assertFalse(extra[1]["evidence"]["complete"])
        self.assertFalse(extra[1]["review"]["citations"])

    def test_report_escapes_captured_text(self):
        row = copy.deepcopy(self.rows[0])
        row["plan"]["why"] = "</p><script>bad()</script>"
        row["review"]["probes"][0]["name"] = "<b>label</b>"
        panel = comparison_view.proof(row)
        self.assertNotIn("<script>", panel)
        self.assertIn("&lt;script&gt;", panel)
        self.assertIn("&lt;b&gt;label&lt;/b&gt;", panel)

    def test_duplicate_json_keys_fail(self):
        with self.assertRaises(ValueError):
            json.loads('{"snap":1,"snap":2}', object_pairs_hook=challenge._unique)
