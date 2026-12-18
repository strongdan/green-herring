import unittest
from xml.etree import ElementTree as ET

import junit_report
import green_herring as ns


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.a, self.b = [ns.parse((ns.BASE / path).read_text(encoding="utf8"))
                          for path in ("capture.json","switch.json")]

    def test_verified_dual_run(self):
        root = ET.fromstring(junit_report.report(ns.paired(self.a,self.b)))
        self.assertEqual(root.get("tests"), "54")
        self.assertEqual(root.get("failures"), "0")
        self.assertEqual(len(root.findall("./testsuite/testcase")),54)
        self.assertEqual([s.get("name") for s in root],["original","switched"])

    def test_unverified_evidence_forces_hold(self):
        self.a["proposal"]["missing"]["ids"] = []
        self.a["proposal"]["missing"]["why"] = "private text must not be emitted"
        xml = junit_report.report(ns.replay(self.a))
        self.assertNotIn("private text",xml)
        root = ET.fromstring(xml)
        self.assertEqual(root.get("failures"), "1")
        self.assertEqual(root.get("tests"), "27")
        self.assertIn("evidence chain",root.find(".//failure").get("message"))

    def test_apparently_good_patch_fails_control(self):
        self.a["proposal"]["missing"]["patch"] = "A"
        root = ET.fromstring(junit_report.report(ns.replay(self.a)))
        self.assertEqual(root.get("failures"), "2")
        self.assertIn("Observed zero",root.find(".//failure").get("message"))
