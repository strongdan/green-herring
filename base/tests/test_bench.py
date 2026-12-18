import itertools
import unittest

import bench


class ReleaseBenchTest(unittest.TestCase):
    def test_every_example_reproduces_and_repairs(self):
        outcomes = {
            "missing": ("0", "blank"),
            "midnight": ("2026-07-11", "2026-07-10"),
            "reroute": ("A × 1 · B × 1", "B × 1"),
        }
        self.assertEqual(outcomes.keys(), bench.specs().keys())
        for key, (original, corrected) in outcomes.items():
            result = bench.evaluate(key, **bench.examples()[key])
            self.assertEqual((result["before"], result["after"]), (original, corrected))
            self.assertEqual(result["expected"], corrected)
            self.assertTrue(result["reproduced"] and result["repaired"])
            self.assertEqual(len(result["checks"]), 5)
            self.assertTrue(all(check["passed"] for check in result["checks"]))
            self.assertIn("\n-", result["diff"])
            self.assertIn("\n+", result["diff"])

    def test_exactly_one_candidate_survives_each_suite(self):
        for case, spec in bench.specs().items():
            plan = bench.examples()[case]
            winners, false_fixes = [], []
            for key in spec["options"]:
                result = bench.evaluate(case, key, plan["probe"])
                if result["repaired"]:
                    if all(item["passed"] for item in result["checks"]):
                        winners.append(key)
                    else:
                        false_fixes.append(key)
            self.assertEqual(winners, [plan["patch"]])
            self.assertTrue(false_fixes, case)

    def test_no_credit_for_non_reproducer(self):
        for count in (0, 1, 9999):
            result = bench.evaluate("missing", "B", {"riders": count, "cached": True})
            self.assertFalse(result["reproduced"] or result["repaired"])
            self.assertEqual(result["after"], str(count))

    def test_service_day_edges(self):
        for instant, offset, expected in [
            ("2000-01-01T00:00Z", -12, "1999-12-31"),
            ("2099-12-31T23:59Z", 14, "2100-01-01"),
            ("2028-03-01T03:59Z", 0, "2028-02-29"),
            ("2028-03-01T04:00Z", 0, "2028-03-01"),
        ]:
            result = bench.evaluate("midnight", "C", {"utc": instant, "offset": offset})
            self.assertEqual(result["after"], expected)
            self.assertEqual(result["expected"], expected)

    def test_route_invariant_under_permutation_and_replay(self):
        changes = [
            {"trip": "T1", "rev": 1, "route": "R1"},
            {"trip": "T1", "rev": 9, "route": "R2"},
            {"trip": "T1", "rev": 10, "route": "R9"},
            {"trip": "T2", "rev": 1, "route": "R9"},
        ]
        for sequence in itertools.permutations(changes):
            result = bench.evaluate("reroute", "A", {"events": list(sequence) * 2})
            self.assertEqual(result["before"], "R1 × 1 · R2 × 1 · R9 × 2")
            self.assertEqual(result["expected"], "R9 × 2")
            self.assertTrue(result["repaired"])

    def test_rejects_invalid_proposals(self):
        event = {"trip": "A", "rev": 1, "route": "N"}
        for case, patch, probe in [
            ([], "A", {}), ("absent", "A", {}), ("missing", {}, {}),
            ("missing", "Q", {"riders": None, "cached": True}),
            ("missing", "B", {"riders": 0, "cached": 1}),
            ("missing", "B", {"riders": False, "cached": True}),
            ("missing", "B", {"riders": -1, "cached": True}),
            ("missing", "B", {"riders": 10_000, "cached": True}),
            ("missing", "B", {"riders": None, "cached": True, "other": 1}),
            ("midnight", "C", {"utc": "2026-02-29T01:00Z", "offset": 2}),
            ("midnight", "C", {"utc": "2026-01-10T10:00Z", "offset": -13}),
            ("midnight", "C", {"utc": "2026-01-10T10:00Z", "offset": 15}),
            ("midnight", "C", {"utc": "2026-01-10T10:00Z", "offset": False}),
            ("midnight", "C", {"utc": "2026-01-10T1:00Z", "offset": 1}),
            ("midnight", "C", {"utc": "2026-01-10T24:00Z", "offset": 1}),
            ("reroute", "A", {"events": []}),
            ("reroute", "A", {"events": [event] * 9}),
            ("reroute", "A", {"events": [event, {**event, "route": "S"}]}),
            ("reroute", "A", {"events": [{**event, "trip": "TRIP-01"}]}),
            ("reroute", "A", {"events": [{**event, "rev": True}]}),
            ("reroute", "A", {"events": [{**event, "route": "1234567"}]}),
            ("reroute", "A", {"events": [{**event, "route": "N\n"}]}),
        ]:
            with self.subTest(case=case, patch=patch, probe=probe):
                with self.assertRaises(ValueError):
                    bench.evaluate(case, patch, probe)


if __name__ == "__main__":
    unittest.main()
