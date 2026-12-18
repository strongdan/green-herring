"""Rehearse the public commands offline from outside the project."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ReplayScopeTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="handoff rehearsal ")
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)
        self.capture = ROOT / "workflow-capture.json"
        self.fixtures = {p: digest(p) for p in ROOT.glob("*.json")}

    def invoke(self, script, *args, code=0):
        env = os.environ.copy()
        env.pop("SUBQ_API_KEY", None)
        run = subprocess.run([sys.executable, "-B", str(ROOT / script), *map(str, args)],
                             cwd=self.cwd, env=env, capture_output=True, timeout=30)
        self.assertEqual(run.returncode, code, run.stdout[:500] + run.stderr[:500])
        self.assertEqual({p: digest(p) for p in ROOT.glob("*.json")}, self.fixtures)
        return run

    def test_a_historical_pass_cannot_clear_a_changed_handoff(self):
        current = self.cwd / "current.json"
        changed = self.cwd / "changed.json"
        for path, extras in [(current, []), (changed, ["--switched"])]:
            path.write_bytes(self.invoke("planner.py", "--records", "--seed", "43", *extras).stdout)
        empty = self.cwd / "empty.json"
        empty.write_text("[]", encoding="utf-8")
        inputs = {p: digest(p) for p in self.cwd.iterdir()}

        def check(path, code, status):
            against = ["--against", path] if path else []
            result = self.invoke("workflow.py", "--capture", self.capture, *against, "--json", code=code)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], status)
            self.assertEqual({p: digest(p) for p in self.cwd.iterdir()}, inputs)
            return payload

        preview_args = ("--preflight", "--seed", "43", "--save", self.cwd / "unused.json",
                        "--json", "--against")
        preview = json.loads(self.invoke("workflow.py", *preview_args, current).stdout)
        self.assertEqual((preview["status"], preview["provider_calls"]), ("READY", 0))
        self.assertEqual(preview["against_sha256"], inputs[current])
        self.assertNotIn("cases", preview)
        self.assertEqual({p: digest(p) for p in self.cwd.iterdir()}, inputs)

        matched = check(current, 0, "PASS")
        self.assertEqual(matched["against_sha256"], inputs[current])
        self.assertEqual(matched["receipt_sha256"], self.fixtures[self.capture])
        self.assertEqual(set(matched["cases"]), {"missing", "midnight", "reroute"})
        stale = check(changed, 1, "HOLD")
        self.assertEqual(stale["reason"], "Current handoffs differ from the planning archive")
        blocked = json.loads(self.invoke("workflow.py", *preview_args, changed, code=1).stdout)
        self.assertEqual(blocked, stale)
        historical = check(None, 0, "PASS")
        self.assertEqual(historical, dict(matched, against_sha256=None))
        self.assertEqual(check(changed, 1, "HOLD"), stale)
        self.assertEqual(check(empty, 1, "HOLD")["reason"], "Expected a nonempty list of handoffs")
        self.assertEqual(check(current, 0, "PASS"), matched)

        self.assertIn(b"capture only", self.invoke("workflow.py", "--capture", self.capture).stdout)
        self.assertIn(b"supplied handoffs", self.invoke("workflow.py", "--capture", self.capture,
                                                       "--against", current).stdout)
        bad = self.invoke("workflow.py", "--against", code=2)
        self.assertIn(b"--against", bad.stderr)
        self.assertFalse(bad.stdout)
        self.assertEqual({p: digest(p) for p in self.cwd.iterdir()}, inputs)
