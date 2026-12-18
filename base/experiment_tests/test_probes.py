"""The experimental named-input adapter never credits a strict success."""
import unittest

import bench
import challenge
import planner
from probe_review import grade


class ProbeReviewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prompt, cls.archive, cls.visible = challenge.build("short", seed=42)

    def setUp(self):
        self.plan = dict(bench.examples()["missing"], ids=self.archive["answers"]["missing"],
                         why="Preserve null and observed zero.")
        self.group = {"suppressed": self.plan["probe"], "zero": {"riders": 0, "cached": True}}

    def review(self, **edits):
        return grade(self.archive, self.visible, False, "missing", dict(self.plan, **edits))

    def test_direct_agrees_with_challenge_in_both_histories(self):
        for switched in (False, True):
            variant = dict(mode="short", seed=42, switched=switched)
            prompt, archive, visible = challenge.build(**variant)
            plans = bench.examples()
            for case, plan in plans.items():
                plan.update(ids=archive["answers"][case], why="Test example.")
            if switched:
                # One wrong patch happens to fix the immediate example.
                plans["missing"]["patch"] = "C"
                plans["midnight"]["patch"] = "B"
            strict = challenge.score({"proposal": plans, "prompt_sha256": planner.digest(prompt)},
                                     **variant)
            for case, plan in plans.items():
                observed = grade(archive, visible, switched, case, plan)
                expected = strict["cases"][case]
                self.assertEqual(observed["format"], "direct")
                for field in ("citations", "reproduced", "repaired", "controls", "sweep"):
                    self.assertEqual(observed[field], expected[field])
                self.assertEqual(observed["verified"], expected["correct"])
                self.assertEqual(observed["strict"], expected["correct"])

    def test_named_probes_verify_separately_without_changing_official_rules(self):
        grouped = self.review(probe=self.group)
        self.assertEqual(grouped["format"], "named")
        self.assertTrue(grouped["verified"])
        self.assertFalse(grouped["strict"])
        self.assertEqual([(p["name"], p["before"], p["after"]) for p in grouped["probes"]],
                         [("suppressed", "0", "blank"), ("zero", "0", "0")])
        plans = bench.examples()
        plans["missing"] = dict(self.plan, probe=self.group)
        with self.assertRaises(ValueError):
            challenge.score({"proposal": plans, "prompt_sha256": planner.digest(self.prompt)},
                            mode="short", seed=42)

    def test_every_example_must_match_and_some_failure_must_be_exposed(self):
        faulty = self.review(probe=self.group, patch="A")
        self.assertTrue(faulty["reproduced"])
        self.assertFalse(faulty["repaired"] or faulty["verified"])
        unchanged = self.review(probe={"zero": self.group["zero"]})
        self.assertFalse(unchanged["reproduced"] or unchanged["verified"])

    def test_invalid_schema_retains_choice_but_fails_proof(self):
        for edit in (dict(probe={}), dict(probe={"outer": self.group}),
                     dict(probe=dict(self.group, invalid={"riders": False, "cached": True})),
                     dict(probe={str(i): self.group["zero"] for i in range(9)}),
                     dict(probe={" ": self.plan["probe"]}), dict(extra=True),
                     dict(ids=["bogus"]), dict(why="  ")):
            with self.subTest(change=edit):
                row = self.review(**edit)
                self.assertEqual((row["choice"], row["format"]), ("B", "invalid"))
                self.assertTrue(row["error"])
                self.assertFalse(row["verified"] or row["strict"])

    def test_citation_requires_visibility_and_order(self):
        hidden = self.visible - {self.plan["ids"][0]}
        for row in (grade(self.archive, hidden, False, "missing", self.plan),
                    self.review(ids=self.plan["ids"][::-1], probe=self.group)):
            self.assertFalse(row["verified"] or row["strict"] or row["citations"])
            self.assertTrue(row["sweep"])

    def test_abstention_is_no_repair_and_unclear_choices_raise(self):
        abstain = grade(self.archive, self.visible, False, "missing", {"abstain": True})
        self.assertEqual(abstain["choice"], "abstain")
        self.assertFalse(abstain["verified"] or abstain["strict"])
        for bad in ({}, {"abstain": 1}, {"patch": "D"}, {"patch": ["B"]}):
            with self.assertRaises(ValueError):
                grade(self.archive, self.visible, False, "missing", bad)
