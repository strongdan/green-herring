import re
import unittest

import bench
import history


class ArchiveTest(unittest.TestCase):
    def test_seed_controls_shuffle_and_aliases(self):
        baseline = history.build()
        self.assertEqual(baseline, history.build(41, 512))
        other = history.build(42)
        self.assertNotEqual(baseline["answers"], other["answers"])
        self.assertNotEqual(baseline["targets"], other["targets"])

    def test_phase_order_and_sizes(self):
        for size in (3, 4, 5, 6, 11, 512, 4096):
            archive = history.build(size=size)
            self.assertEqual(archive["targets"].keys(), bench.specs().keys())
            self.assertEqual(archive["answers"].keys(), bench.specs().keys())
            ids = [r["id"] for r in archive["records"]]
            self.assertEqual(len(set(ids)), size * 3)
            self.assertEqual(ids, sorted(ids))
            for case, chain in archive["answers"].items():
                self.assertEqual(chain, sorted(chain))
                self.assertTrue(history.verify(archive, case, chain))
                self.assertNotRegex(archive["targets"][case], r"H\d{5}")

    def test_targets_trace_to_one_policy_despite_shared_legacy_name(self):
        expected = {
            "missing": "Leave suppressed (null) counts blank",
            "midnight": "Apply the supplied offset to UTC first",
            "reroute": "highest revision per stable trip",
        }
        # Recover the chain *from public records*, then compare with the key.
        for seed in range(10):
            archive = history.build(seed, 64)
            for case, target in archive["targets"].items():
                def matching(role, fragment):
                    return [row for row in archive["records"]
                            if row["role"] == role and fragment in row["text"]]

                alias = target.split()[1]
                qa, = matching("qa", alias)
                transfer = re.search(r"X\d{4}", qa["text"]).group()
                migration, = matching("migration", transfer)
                legacy = re.search(r"\w+-\d{4}", migration["text"]).group()
                policies = matching("spec", legacy)
                self.assertEqual(len(policies), 2)
                origin, = [original for pair in history._COHORTS for original, desc in pair
                           if desc in migration["text"]]
                spec, = [r for r in policies if origin in r["text"]]
                self.assertIn(expected[case], spec["text"])
                evidence = [spec["id"], migration["id"], qa["id"]]
                self.assertTrue(history.verify(archive, case, evidence))
                other, = [r for r in policies if r != spec]
                self.assertFalse(history.verify(archive, case, [other["id"], *evidence[1:]]))

    def test_reject_incomplete_misordered_or_cross_case_citations(self):
        archive = history.build()
        a, b, c = archive["answers"]["missing"]
        for ids in ([c, b, a], [a, b, c, c], [a, b], [], [a, b, False],
                    (a, b, c), None, archive["answers"]["reroute"]):
            self.assertFalse(history.verify(archive, "missing", ids))
        self.assertFalse(history.verify(archive, "unknown", [a, b, c]))

    def test_reject_bad_parameters(self):
        for size in (None, 2.9, 2, 4097):
            with self.assertRaises(ValueError):
                history.build(size=size)
        with self.assertRaises(ValueError):
            history.build(seed=True)


if __name__ == "__main__":
    unittest.main()
