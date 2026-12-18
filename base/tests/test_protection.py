"""Exercise the offline CLI in isolated copies, including destructive path cases."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET


BASE = Path(__file__).resolve().parents[1]


class ReportProtectionTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.app = Path(temporary.name)
        for source in (*BASE.glob("*.py"), BASE / "template.html",
                       BASE / "capture.json", BASE / "switch.json"):
            shutil.copyfile(source, self.app / source.name)
        (self.app / "tests").mkdir()
        for source in (BASE / "tests").glob("*.py"):
            shutil.copyfile(source, self.app / "tests" / source.name)
        self._lock()

    def _lock(self):
        lock = self._run("verification.py")
        self.assertEqual(lock.returncode, 0, lock.stderr)
        (self.app / "release-lock.json").write_bytes(lock.stdout)

    def _run(self, *args):
        return subprocess.run([sys.executable, "-B", "-E", "-s", *args],
                              cwd=self.app, capture_output=True, timeout=30)

    def _check_hold(self, invalidate):
        # An external replay input can go stale independently of the lock.
        receipt = self.app / "record.json"
        shutil.copyfile(self.app / "capture.json", receipt)
        html, xml = self.app / "result.html", self.app / "result.xml"
        command = ("green_herring.py", "--capture", receipt.name,
                   "--html", html.name, "--junit", xml.name)
        before = self._run(*command)
        self.assertEqual(before.returncode, 0, before.stderr)
        passing = html.read_text(encoding="utf8")
        self.assertTrue(passing)
        self.assertEqual(ET.parse(xml).getroot().get("failures"), "0")

        invalidate()
        after = self._run(*command)
        self.assertNotEqual(after.returncode, 0)
        held = html.read_text(encoding="utf8")
        # The passing HTML also mentions "Hold release" in its JavaScript.
        self.assertNotEqual(held, passing)
        self.assertIn("<h1>Hold release</h1>", held)
        self.assertGreater(int(ET.parse(xml).getroot().attrib["failures"]), 0)
        return after

    def test_stale_prompt_replaces_both_passing_reports(self):
        def stale_prompt():
            path = self.app / "record.json"
            record = json.loads(path.read_bytes())
            record["prompt_sha256"] = "0" * 64
            path.write_text(json.dumps(record), encoding="utf8")

        self._check_hold(stale_prompt)

    def test_importable_source_change_replaces_both_passing_reports(self):
        def change_source():
            with (self.app / "bench.py").open("a", encoding="utf8") as source:
                source.write("\nBENCH_REVISION = 2\n")

        self._check_hold(change_source)

    def test_removed_test_replaces_both_passing_reports(self):
        self._check_hold((self.app / "tests" / "test_bench.py").unlink)

    def test_missing_helper_replaces_both_passing_reports(self):
        self._check_hold((self.app / "verification.py").unlink)

    def test_missing_manifest_replaces_both_passing_reports(self):
        self._check_hold((self.app / "release-lock.json").unlink)

    def test_broken_manifest_replaces_both_passing_reports(self):
        self._check_hold(lambda: (self.app / "release-lock.json").write_bytes(b"{"))

    def test_syntax_error_even_with_matching_manifest(self):
        def break_xml_helper():
            (self.app / "junit_report.py").write_bytes(b"def report(:\n")
            self._lock()  # Force a real import failure, not just a digest mismatch.

        result = self._check_hold(break_xml_helper)
        self.assertIn(b"SyntaxError", result.stderr)

    def test_missing_dependency_even_with_matching_manifest(self):
        def break_worker_import():
            (self.app / "bench.py").write_bytes(b"import nonexistent_nightshift_dependency\n")
            self._lock()

        result = self._check_hold(break_worker_import)
        self.assertIn(b"ModuleNotFoundError", result.stderr)

    def test_early_success_exit_is_an_incomplete_run(self):
        def stop_during_sweep():
            (self.app / "properties.py").write_bytes(b"def sweep(*args): raise SystemExit(0)\n")
            self._lock()

        result = self._check_hold(stop_during_sweep)
        self.assertIn(b"Verification interrupted", result.stderr)

    def test_failed_final_xml_write_rolls_back_html(self):
        # Inject one filesystem failure after the first final rename.
        result = self._run("-c", """
import green_herring as ns
write = ns.write_report
def fail_second_report(path, text):
    if path.name == "result.xml" and text != ns.HOLD_XML:
        raise OSError("failed final XML write")
    write(path, text)
ns.write_report = fail_second_report
raise SystemExit(ns.main())
""", "--capture", "capture.json", "--html", "result.html", "--junit", "result.xml")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"failed final XML write", result.stderr)
        self.assertIn(b"<h1>Hold release</h1>", (self.app / "result.html").read_bytes())
        self.assertEqual(ET.parse(self.app / "result.xml").getroot().get("failures"), "1")

    def test_html_cannot_replace_unused_receipt_or_template(self):
        for name in ("switch.json", "template.html"):
            with self.subTest(name=name):
                original = (self.app / name).read_bytes()
                result = self._run("green_herring.py", "--capture", "capture.json", "--html", name)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual((self.app / name).read_bytes(), original)

    def test_html_cannot_replace_aliases_of_unused_receipt(self):
        receipt = self.app / "switch.json"
        original = receipt.read_bytes()
        for kind in ("symlink", "hardlink"):
            with self.subTest(kind=kind):
                alias = self.app / f"{kind}.html"
                if kind == "symlink":
                    alias.symlink_to(receipt)
                else:
                    alias.hardlink_to(receipt)
                result = self._run("green_herring.py", "--capture", "capture.json", "--html", alias.name)
                self.assertNotEqual(result.returncode, 0)
                self.assertTrue(alias.samefile(receipt))
                self.assertEqual(receipt.read_bytes(), original)

    def test_keep_bundled_evidence_and_docs(self):
        for name in ("LICENSE", "EVALUATION.md", "replay.html", "checks.xml", "evaluation.py",
                     "Green-Herring-Demo.mp4", "challenge.py", "nightshift.py", "demo.png", "examples/browser-test.py"):
            with self.subTest(name=name):
                path = self.app / name
                if not path.exists():
                    path.parent.mkdir(exist_ok=True)
                    path.write_bytes(b"protected")
                original = path.read_bytes()
                result = self._run("green_herring.py", "--capture", "capture.json", "--html", name)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(path.read_bytes(), original)

    def test_external_replay_defaults_preserve_bundled_html(self):
        bundled = self.app / "replay.html"
        bundled.write_bytes(b"bundled")
        result = self._run("green_herring.py", "--capture", "capture.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(bundled.read_bytes(), b"bundled")
        self.assertIn(b"Green Herring", (self.app / "result.html").read_bytes())

    def test_html_and_junit_cannot_share_a_destination(self):
        report = self.app / "existing.html"
        report.write_bytes(b"existing content")
        result = self._run("green_herring.py", "--capture", "capture.json",
                           "--html", report.name, "--junit", report.name)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(report.read_bytes(), b"existing content")


if __name__ == "__main__":
    unittest.main()
