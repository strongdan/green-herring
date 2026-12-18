"""Exercise the local decision against independent, synthetic model responses."""
import unittest
from unittest.mock import patch

import bench
import properties
import workflow


def signal(choice):
    return dict(type="choice", choice=choice, confidence=1.0,
                probabilities={k: float(k == choice) for k in ("A", "B", "C", "abstain")})


class AuthorityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.context = workflow.prepare(42)

    def setUp(self):
        plans = bench.examples()
        for case, plan in plans.items():
            plan.update(ids=list(self.context["archive"]["answers"][case]), why="Synthetic control.")
        opinions = {case: signal(plan["patch"]) for case, plan in plans.items()}
        self.record = dict(
            self.context["identity"],
            savant=dict(self.context["meta"]["savant"], answer=plans,
                        input_tokens=9000, output_tokens=100, seconds=30),
            snap=dict(self.context["meta"]["snap"], answer=opinions,
                      input_tokens=500, output_tokens=0, seconds=1))
        self.plans, self.opinions = plans, opinions

    def decide(self, status):
        result = workflow.decide(self.context, self.record)
        self.assertEqual(result["status"], status)
        return result["cases"]

    def test_confident_dissent_and_abstention_never_veto_verified_repairs(self):
        self.opinions.update(missing=signal("A"), midnight=signal("abstain"))
        rows = self.decide("PASS")
        self.assertEqual(rows["missing"]["advice"], "disagreed")
        self.assertEqual(rows["missing"]["confidence"], 1.0)
        self.assertEqual(rows["midnight"]["advice"], "abstained")
        self.assertEqual(rows["reroute"]["advice"], "agreed")
        self.assertEqual(sum(r["sweep_passed"] for r in rows.values()), 22818)
        self.assertTrue(all(r["controls_passed"] == 5 for r in rows.values()))

    def test_missing_stale_or_invalid_advisor_is_unavailable(self):
        snap = self.record.pop("snap")
        bad = dict(self.opinions, missing=dict(signal("A"), confidence=True))
        for changes in ({}, dict(snap=None), dict(snap=dict(snap, answer=bad)),
                        dict(snap=dict(snap, request_sha256="0" * 64))):
            with self.subTest(fields=list(changes)):
                self.record.update(changes)
                rows = self.decide("PASS")
                self.assertTrue(all(r["advice"] == "unavailable" for r in rows.values()))

    def test_no_fallback_to_a_valid_advisor(self):
        savant = self.record.pop("savant")
        for changes in ({}, dict(savant=None), dict(savant=self.record["snap"]),
                        dict(savant=dict(savant, request_sha256="0" * 64)),
                        dict(savant=dict(savant, answer={"missing": self.plans["missing"]})),
                        dict(savant=dict(savant, answer=dict(self.plans, missing={"patch": "D"})))):
            with self.assertRaises(workflow.Hold):
                workflow.decide(self.context, dict(self.record, **changes))

    def test_abstention_or_malformed_probe_holds_the_entire_batch(self):
        plan = self.plans["missing"]
        for replacement in ({"abstain": True}, dict(plan, probe={"cached": True}),
                            dict(plan, probe={"wrapper": plan["probe"]})):
            self.plans["missing"] = replacement
            rows = self.decide("HOLD")
            self.assertEqual(rows["missing"]["status"], "HOLD")
            self.assertEqual(rows["reroute"]["status"], "PASS")

    def test_agreement_on_a_partial_repair_cannot_override_failed_controls(self):
        # Patch A fixes suppressed counts but silently erases measured zeroes.
        self.plans["missing"]["patch"] = "A"
        self.opinions["missing"] = signal("A")
        row = self.decide("HOLD")["missing"]
        self.assertEqual(row["advice"], "agreed")
        self.assertEqual(row["checks"], dict(citations=True, reproduced=True, repaired=True,
                                              controls=False, sweep=False))

    def test_changed_archive_or_wrong_citation_prevents_approval(self):
        with self.assertRaises(workflow.Hold):
            workflow.decide(self.context, dict(self.record, archive_sha256="0" * 64))
        rows = list(self.context["archive"]["records"])
        rows[0] = dict(rows[0], text="An unrelated record changed.")
        with self.assertRaises(workflow.Hold):
            workflow.prepare(42, current=rows)
        self.plans["missing"]["ids"][0] = self.plans["midnight"]["ids"][0]
        row = self.decide("HOLD")["missing"]
        self.assertFalse(row["checks"]["citations"])
        self.assertTrue(row["checks"]["sweep"])

    def test_a_short_sweep_and_a_missing_control_cannot_pass(self):
        with patch.object(properties, "sweep", return_value={"passed": True, "count": 1}):
            self.assertFalse(self.decide("HOLD")["missing"]["checks"]["sweep"])
        with patch.dict(bench._CONTROLS, missing=bench._CONTROLS["missing"][:-1]):
            with self.assertRaises(workflow.Hold):
                workflow.decide(self.context, self.record)

    def test_case_inventory_drift_after_preparation_cannot_pass(self):
        # Inject an internal fault. External answers alone cannot change this inventory.
        for cases in ((), ("missing",), (*workflow.exp.CASES, "missing")):
            with self.subTest(cases=cases), patch.object(workflow.exp, "CASES", cases):
                record = dict(self.record, savant=dict(self.record["savant"],
                              answer={case: self.plans[case] for case in cases}))
                with self.assertRaisesRegex(workflow.Hold, "Required task inventory"):
                    workflow.decide(self.context, record)
