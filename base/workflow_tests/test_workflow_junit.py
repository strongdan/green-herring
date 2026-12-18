"""The paired JUnit export follows the local verdict independent of advice."""
from copy import deepcopy
import unittest
from xml.etree import ElementTree as ET

import workflow
import workflow_junit


class WorkflowJUnitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.context = workflow.prepare(43)
        cls.record = workflow.replay.read_receipt(workflow.EXAMPLE)
        cls.report = workflow.decide(cls.context, cls.record)

    def check_xml(self, report, total=18, failures=0):
        xml = workflow_junit.render(report)
        self.assertNotIn("private", xml)
        root = ET.fromstring(xml)
        for node in (root, root.find("testsuite")):
            self.assertEqual(node.get("tests"), str(total))
            self.assertEqual(node.get("failures"), str(failures))
            self.assertEqual(len(node.findall(".//failure")), failures)
        tests = root.findall("./testsuite/testcase")
        self.assertEqual(len(tests), total)
        self.assertEqual(len({(t.get("classname"), t.get("name")) for t in tests}), total)
        return root

    def test_properties_and_advisory_labels(self):
        result = deepcopy(self.report)
        hashes = dict(workflow_sha256="c"*64, receipt_sha256="d"*64, against_sha256="e"*64)
        result.update(hashes)
        for row, advice in zip(result["cases"].values(), ("disagreed", "abstained", "unavailable")):
            row["advice"] = advice
        root = self.check_xml(result)
        props = {p.get("name"): p.get("value") for p in root.findall(".//property")}
        self.assertEqual(props, dict(hashes, seed="43", switched="false",
                                     archive_sha256=result["archive_sha256"],
                                     **{"snap.missing": "disagreed", "snap.midnight": "abstained",
                                        "snap.reroute": "unavailable"}))
        result["against_sha256"] = None
        result["cases"]["missing"]["advice"] = "private\x00"
        self.assertIsNone(self.check_xml(result).find(".//property[@name='against_sha256']"))

    def test_wrong_repair_exposes_both_failures_and_case_hold(self):
        record = deepcopy(self.record)
        record["savant"]["answer"]["missing"]["patch"] = "A"
        report = workflow.decide(self.context, record)
        report["cases"]["missing"]["reason"] = "private <input>"
        root = self.check_xml(report, failures=3)
        failed = {t.get("name") for t in root.findall(".//testcase") if t.find("failure") is not None}
        self.assertEqual(failed, {"five controls pass", "regression sweep passes",
                                  "single direct probe and eligible repair"})

    def test_grouped_probe_cannot_earn_clean_xml(self):
        record = deepcopy(self.record)
        plan = record["savant"]["answer"]["missing"]
        plan["probe"] = {"one": plan["probe"]}
        report = workflow.decide(self.context, record)
        self.assertTrue(all(report["cases"]["missing"]["checks"].values()))
        self.check_xml(report, failures=1)

    def test_incomplete_or_inconsistent_reports_fail_closed(self):
        for report in (None, {}, {"status": "HOLD", "reason": "private\x00"},
                       dict(self.report, cases={}), dict(self.report, status="HOLD"),
                       dict(self.report, seed=False), dict(self.report, workflow_sha256="private")):
            self.check_xml(report, total=1, failures=1)
        row = self.report["cases"]["missing"]
        for change in (dict(status="HOLD"), dict(savant="abstain"), dict(controls_passed=5.0),
                       dict(sweep_passed=1), dict(checks=dict(row["checks"], repaired=1)),
                       dict(checks=dict(row["checks"], citations=False))):
            with self.subTest(change=change):
                bad = deepcopy(self.report)
                bad["cases"]["missing"].update(change)
                self.check_xml(bad, total=1, failures=1)
