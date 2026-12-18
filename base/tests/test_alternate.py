import unittest

import alternate
import bench


class AlternatePolicyTest(unittest.TestCase):
    def test_same_probe_changes_required_patch_and_result(self):
        examples = [
            ("missing", {"riders": None, "cached": True}, "B", "C", "blank", "-1"),
            ("midnight", {"utc": "2026-01-01T11:59Z", "offset": 2},
             "C", "B", "2026-01-01", "2025-12-31"),
            ("reroute", {"events": [
                {"trip": "T7", "rev": 2, "route": "S"},
                {"trip": "T7", "rev": 1, "route": "N"},
            ]}, "A", "B", "S × 1", "N × 1"),
        ]
        for case, probe, original, selected, first, second in examples:
            with self.subTest(case=case):
                self.assertEqual(bench.evaluate(case, original, probe)["expected"], first)
                winners = []
                for patch in bench.specs()[case]["options"]:
                    result = alternate.evaluate(case, patch, probe)
                    reference = bench.evaluate(case, patch, probe)
                    self.assertEqual(result.keys(), reference.keys())
                    for field in ("before", "after", "diff"):
                        self.assertEqual(result[field], reference[field])
                    self.assertEqual(result["expected"], second)
                    self.assertTrue(result["reproduced"])
                    self.assertEqual(len(result["checks"]), 5)
                    if all(check["passed"] for check in result["checks"]):
                        self.assertTrue(result["repaired"])
                        winners.append(patch)
                    if patch == original:
                        self.assertFalse(result["repaired"])
                self.assertEqual(winners, [selected])

    def test_oracle_matches_each_hand_checked_control(self):
        for case, checks in alternate._CONTROLS.items():
            for name, sample, expected in checks:
                with self.subTest(case=case, name=name):
                    self.assertEqual(alternate._expected(case, sample), expected)

    def test_matched_values_do_not_earn_repair_credit(self):
        for case, patch, probe in (
            ("missing", "C", {"riders": 0, "cached": True}),
            ("missing", "C", {"riders": None, "cached": False}),
            ("midnight", "B", {"utc": "2024-03-01T12:00Z", "offset": -12}),
            ("reroute", "B", {"events": [{"trip": "J1", "rev": 4, "route": "A"}]}),
        ):
            result = alternate.evaluate(case, patch, probe)
            self.assertFalse(result["reproduced"] or result["repaired"])
            self.assertEqual(result["after"], result["expected"])

    def test_in_order_example_alone_cannot_validate_last_arrival(self):
        probe = bench.examples()["reroute"]["probe"]
        wrong = alternate.evaluate("reroute", "A", probe)
        self.assertTrue(wrong["repaired"])
        self.assertFalse(all(check["passed"] for check in wrong["checks"]))

    def test_fixed_cutoff_ignores_all_valid_local_offsets(self):
        for offset in range(-12, 15):
            for time, expected in (("11:59", "2024-02-29"), ("12:00", "2024-03-01")):
                probe = {"utc": f"2024-03-01T{time}Z", "offset": offset}
                result = alternate.evaluate("midnight", "B", probe)
                self.assertEqual((result["expected"], result["after"]), (expected, expected))

    def test_strict_validation_still_applies(self):
        event = {"trip": "X", "rev": 2, "route": "A"}
        for case, patch, probe in (
            ("missing", "C", {"riders": -1, "cached": True}),
            ("midnight", "B", {"utc": "2026-01-01T12:00Z", "offset": 15}),
            ("reroute", "B", {"events": [event, {**event, "route": "B"}]}),
            ("missing", "Z", {"riders": None, "cached": True}),
        ):
            with self.assertRaises(ValueError):
                alternate.evaluate(case, patch, probe)


if __name__ == "__main__":
    unittest.main()
