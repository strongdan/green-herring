"""The demo, external planner format and CI must agree about one committed repair."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


class DemoTest(unittest.TestCase):
    def test_same_commit_and_receipt_across_interfaces(self):
        with TemporaryDirectory(prefix="green herring ") as temp:
            demo, fixture = Path(temp) / "review", Path(temp) / "plan.json"

            def run(script, *args, code=0):
                proc = subprocess.run([sys.executable, "-B", ROOT / script, *args], cwd=temp,
                                      timeout=30, capture_output=True)
                self.assertEqual(proc.returncode, code, proc.stdout[:300] + proc.stderr[:300])
                return proc.stdout

            def review(*args, code=0):
                return json.loads(run("examples/git_demo.py", "--json", *args, code=code))

            preview = review("--preflight")
            self.assertEqual(preview["status"], "READY")
            report = review("--keep", demo)
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(preview["candidate"], report["candidate"])
            self.assertEqual(report["provider_calls"], 0)
            self.assertEqual([r["baseline_passed"] for r in report["checks"]],
                             [False, False, False, True])
            saved = demo / "receipt.json"
            self.assertEqual(review("--keep", demo, code=1)["status"], "HOLD")
            self.assertEqual(json.loads(saved.read_bytes()), report)

            example = json.loads(run("plan_adapter.py", "--export-example"))
            example["advisor"]["choices"]["missing"] = "A"
            fixture.write_text(json.dumps(example), encoding="utf-8")
            self.assertEqual(review("--plan", fixture), report)
            example["planner"]["answer"]["missing"]["patch"] = "A"
            fixture.write_text(json.dumps(example), encoding="utf-8")
            self.assertEqual(review("--plan", fixture, code=1)["status"], "HOLD")

            xml = run("git_change.py", "--repo", demo / "repo", "--base", "HEAD~1",
                      "--requirements", demo / "requirements.json", "--receipt", saved, "--junit")
            suite = ET.fromstring(xml)
            self.assertEqual((suite.get("tests"), suite.get("failures")), ("4", "0"))
            self.assertEqual(suite.find("./properties/property[@name='receipt_id']").get("value"),
                             report["receipt_id"])
