import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import bench
import properties


class PropertySweepTest(unittest.TestCase):
    def test_only_each_policy_winner_survives(self):
        for case, winners, total in (
            ("missing", ("B", "C"), 20_002),
            ("midnight", ("C", "B"), 1_926),
            ("reroute", ("A", "B"), 890),
        ):
            for switched in (False, True):
                for choice in "ABC":
                    with self.subTest(case=case, switched=switched, choice=choice):
                        result = properties.sweep(case, choice, switched)
                        if choice == winners[switched]:
                            self.assertEqual(result, {"passed": True, "count": total, "example": ""})
                        else:
                            self.assertFalse(result["passed"])
                            self.assertIn("expected", result["example"])
                            self.assertTrue(1 <= result["count"] <= total)

    def test_count_seven_regression_escapes_controls_but_fails_sweep(self):
        def defective(riders, cached):
            if riders == 7 and cached:
                return "9"
            return bench.ridership_B(riders, cached)

        for name, args, expected in bench._CONTROLS["missing"]:
            self.assertEqual(defective(*args), expected, name)
        with patch.dict(bench._CASES["missing"][3], {"B": ("Injected defect", defective)}):
            result = properties.sweep("missing", "B", False)
        self.assertEqual(result, {
            "passed": False, "count": 18,
            "example": """{"cached": true, "riders": 7} expected '7', got '9'""",
        })

    def test_every_ridership_value_is_exercised_in_both_cache_modes(self):
        samples = {(p["riders"], p["cached"]) for p in properties._ridership()}
        for cached in (False, True):
            self.assertEqual({v for v, flag in samples if flag == cached}, set(range(10_000)) | {None})

    def test_every_offset_straddles_both_cutoffs_on_leap_rollover(self):
        samples = {(p["utc"], p["offset"]) for p in properties._dates()}
        for offset in range(-12, 15):
            for cutoff in (datetime(2024, 3, 1, 4) - timedelta(hours=offset), datetime(2024, 3, 1, 12)):
                for minute in (-1, 0, 1):
                    stamp = (cutoff + timedelta(minutes=minute)).strftime("%Y-%m-%dT%H:%MZ")
                    self.assertIn((stamp, offset), samples)

    def test_logs_include_every_length_and_interleaved_late_replay(self):
        logs = [p["events"] for p in properties._logs()]
        self.assertEqual({len(rows) for rows in logs}, set(range(1, 9)))
        self.assertIn([
            bench._event("T7", 1, "A"), bench._event("T8", 9, "C"),
            bench._event("T7", 10, "B"), bench._event("T7", 1, "A")
        ], logs)

    def test_candidate_exception_preserves_original_input(self):
        def broken(events):
            events.clear()
            raise RuntimeError("candidate exception")

        with patch.dict(bench._CASES["reroute"][3], {"A": ("Injected defect", broken)}):
            result = properties.sweep("reroute", "A", False)
        self.assertFalse(result["passed"])
        self.assertEqual(result["count"], 1)
        self.assertIn('"trip": "T7"', result["example"])
        self.assertIn("raised RuntimeError", result["example"])

    def test_invalid_arguments_and_empty_sweep_are_rejected(self):
        for args in (("other", "A", False), ([], "A", False), ("missing", "D", True),
                     ("missing", {}, True), ("midnight", "C", 0), ("reroute", "A", "False")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                properties.sweep(*args)
        with patch.dict(properties._PROBES, {"missing": lambda: ()}), self.assertRaises(ValueError):
            properties.sweep("missing", "B", False)


if __name__ == "__main__":
    unittest.main()
