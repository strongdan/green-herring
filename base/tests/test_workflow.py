import json
import unittest
import unittest.mock as mock

import history
import green_herring as app
import planner


class TestReplay(unittest.TestCase):
    def setUp(self):
        self.record = app.parse((app.BASE / "capture.json").read_text(encoding="utf8"))

    def test_reference(self):
        with mock.patch.object(app.subprocess, "run", side_effect=AssertionError("offline")):
            data = app.replay(self.record)
            self.assertEqual(1536, data["records"])
            self.assertEqual(77724, data["tokens"])
            self.assertEqual(len(data["cases"]), 3)
            for case in data["cases"]:
                self.assertEqual([key for key in case["options"] if app.approved(case,key)], [case["patch"]])
            self.assertNotIn("__PAYLOAD__", app.render(data))

    def test_probe_only_is_not_enough(self):
        for case in app.replay(self.record)["cases"]:
            rejected = [p for p, r in case["options"].items()
                        if r["repaired"] and not app.approved(case, p)]
            self.assertTrue(rejected, case["case"])

    def test_false_evidence_holds_good_repair(self):
        self.record["proposal"]["midnight"]["ids"][0] = "H00000"
        case = app.replay(self.record)["cases"][1]
        self.assertFalse(case["verified"])
        self.assertFalse(app.approved(case, case["patch"]))

    def test_missing_case_and_invalid_option(self):
        p = self.record["proposal"]
        p["missing"]["patch"] = "exec"
        with self.assertRaises(ValueError):
            app.replay(self.record)
        del p["missing"]
        with self.assertRaises(ValueError):
            app.replay(self.record)

    def test_drift(self):
        self.record["seed"] += 1
        with self.assertRaises(ValueError):
            app.replay(self.record)

    def test_html_escaping(self):
        self.record["proposal"]["missing"]["why"] = "</script><script>alert(1)</script>"
        html = app.render(app.replay(self.record))
        self.assertNotIn("<script>alert",html)
        self.assertIn(r"\u003c/script>",html)

    def test_no_request(self):
        with mock.patch.object(app.subprocess, "run") as run:
            with self.assertRaisesRegex(ValueError, "Offline edition"):
                app.request(41, 512, self.record["model"])
            run.assert_not_called()

    def test_invalid_events(self):
        for s in ('{"type":"error"}','{"type":"tool_use"}'):
            with self.assertRaises(ValueError):
                app.receipt(1, 8, app.MODELS[0], "test", s)
        with self.assertRaises(ValueError):
            app.parse('{"ids":[],"ids":[]}')

    def test_coverage_counts(self):
        self.assertEqual(app.compare(self.record,32)[1],dict(recent=0,lexical=1,full=3))
        self.assertEqual(app.compare(self.record,192)[1],dict(recent=0,lexical=3,full=3))
