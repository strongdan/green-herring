"""Independent checks of public retrieval and local scoring."""

import unittest

import evaluation as ev
import history


class VisibilityTests(unittest.TestCase):
    def test_lexical_ranking_keeps_identifiers_and_breaks_ties_by_order(self):
        docs = [{"id": str(i), "text": text} for i, text in enumerate(
            ("Kite-1234.", "Kite.1234.", "Kite.1234."))]
        self.assertEqual(ev.BM25(docs).ranked("missing KITE.1234"), ["1", "2", "0"])

    def test_opposing_specs_stay_in_the_same_shortlist(self):
        for seed in (41, 52):
            original, changed = (history.build(seed, 64, switched=x) for x in (False, True))
            for key, cue in original["targets"].items():
                both = set(original["answers"][key]) | set(changed["answers"][key])
                self.assertEqual(len(both), 4)
                for archive in original, changed:
                    self.assertEqual(ev.follow(archive["records"], cue), both)

    def test_link_lookup_does_not_jump_over_a_missing_transfer(self):
        a = history.build(71, 16)
        _, migration, qa = a["answers"]["missing"]
        rows = [row for row in a["records"] if row["id"] != migration]
        self.assertEqual(ev.follow(rows, a["targets"]["missing"]), {qa})

    def test_report_counts_both_histories_and_deduplicates_records(self):
        result = ev.summarize([41])
        self.assertEqual(result["BM25 top 32"]["covered"], 3)
        self.assertEqual(result["BM25 top 32"]["all_covered"], 0)
        self.assertEqual(result["BM25 top 32"]["distinct"], 174)
        for label, n in (("Follow IDs", 12), ("All records", 1536)):
            self.assertEqual(result[label], dict(targets=6, covered=6, releases=2,
                                                  all_covered=2, distinct=n * 2))
