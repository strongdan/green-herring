"""A passing repair cannot compensate for a changed handoff."""
from copy import deepcopy
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

import bench
import history
import junit_report
import green_herring as ns
import planner
import verification


class HistoryDriftTest(unittest.TestCase):
    def setUp(self):
        self.original, self.switched = [ns.parse((ns.BASE/n).read_text())
                                        for n in ("capture.json", "switch.json")]
        self.archive = history.build()
        self.rows = self.archive["records"]

    def test_missing_citation_even_if_answer_key_matches(self):
        ids = self.archive["answers"]["missing"]
        row = next(r for r in self.rows if r["id"] == ids[1])
        self.rows.remove(row)
        self.assertFalse(history.verify(self.archive, "missing", ids))
        self.rows.extend([row, row])
        self.assertFalse(history.verify(self.archive, "missing", ids))

    def test_bad_current_inputs(self):
        for current in (self.rows[:-1], self.rows[::-1], [self.rows[1], *self.rows[1:]],
                        [dict(self.rows[0], text=None), *self.rows[1:]], {}, "string"):
            with self.assertRaises(ValueError):
                history.changed_ids(self.rows, current)

    def test_one_changed_uncited_record_holds_archive_without_echoing_text(self):
        new = deepcopy(self.rows)
        new[0]["text"] = "private text should not be logged"
        data = ns.replay(self.original, new)
        self.assertTrue(all(not c["verified"] and not c["stale"] for c in data["cases"]))
        self.assertNotIn(new[0]["text"], ns.render(data))
        self.assertNotIn(new[0]["text"], junit_report.report(data))

    def test_identical_current_history(self):
        data = ns.replay(self.original, self.rows)
        self.assertTrue(all(ns.approved(c, c["patch"]) for c in data["cases"]))

    def test_cross_history_blocks_release_even_when_all_code_tests_pass(self):
        for record, current in [(self.original, history.build(switched=True)["records"]),
                                (self.switched, self.rows)]:
            data = ns.replay(record, current)
            for c in data["cases"]:
                self.assertEqual(c["stale"], [c["evidence"][1]["id"]])
                self.assertFalse(ns.approved(c, c["patch"]))
                self.assertTrue(ns.approved(dict(c, verified=True), c["patch"]))
            xml = ET.fromstring(junit_report.report(data))
            self.assertEqual((xml.get("tests"), xml.get("failures")), ("27", "3"))
            self.assertEqual({t.get("name") for t in xml.findall(".//testcase[failure]")},
                             {"evidence chain matches"})

    def test_transfer_ids_match_cases_for_nonchronological_seed(self):
        for record, switched in [(self.original, False), (self.switched, True)]:
            archive = history.build(seed=42, switched=switched)
            record.update(seed=42, prompt_sha256=planner.digest(planner.prompt(archive)))
            for case, plan in record["proposal"].items():
                plan["ids"] = archive["answers"][case]
        data = ns.paired(self.original, self.switched)
        self.assertNotEqual(data["edits"], sorted(data["edits"]))
        for run in (data, data["other"]):
            for c, mid in zip(run["cases"], data["edits"], strict=True):
                self.assertEqual(c["evidence"][1]["id"], mid)
                sim = c["simulation"]
                self.assertEqual(history.changed_ids(c["evidence"], sim["evidence"]), [mid])
                self.assertFalse(ns.approved({**c, **sim}, c["patch"]))

    def test_fewer_repeated_and_unexpected_controls_cannot_pass(self):
        controls = list(bench._CONTROLS["missing"])
        for replacement in ([], controls[:-1], [controls[0]] * 5,
                            [("other", *controls[0][1:]), *controls[1:]]):
            with patch.dict(bench._CONTROLS, {"missing": replacement}), self.assertRaises(ValueError):
                ns.replay(self.original)

    def test_no_vacuous_success_in_final_check(self):
        case = ns.replay(self.original)["cases"][0]
        selected = case["options"][case["patch"]]
        selected["sweep"]["count"] -= 1
        self.assertFalse(ns.approved(case, case["patch"]))
        selected["sweep"]["count"] += 1
        selected["checks"] = []
        self.assertFalse(ns.approved(case, case["patch"]))

    def test_short_sweep_rejected(self):
        with patch("properties.sweep", return_value=dict(count=1, passed=True, example="")):
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                ns.replay(self.original)

    def test_release_matches_files(self):
        self.assertEqual(len(verification.check_lock()), 64)
