"""Bind external replay decisions to the exact bytes and revision read by the worker."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

import history
import green_herring as ns


class ReplaySnapshots(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.first = root / "private-record.json"
        self.other = root / "private-alternate.json"
        self.archive = root / "private-comparison.json"
        self.html = root / "report.html"
        self.xml = root / "report.xml"
        for source, dest in (("capture.json", self.first), ("switch.json", self.other)):
            dest.write_bytes((ns.BASE / source).read_bytes().replace(b"\n", b"\r\n"))
        self.archive.write_bytes(json.dumps(history.build()["records"]).encode() + b"\r\n")

    def replay(self, *options):
        argv = ["replay", "--capture", str(self.first), "--html", str(self.html),
                "--junit", str(self.xml), *map(str, options)]
        with patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
            return ns.main()

    def check_digest(self, suite, key, path):
        expected = hashlib.sha256(path.read_bytes()).hexdigest()
        xml = ET.parse(self.xml)
        node = xml.find(f"./testsuite[@name='{suite}']/properties/property[@name='{key}']")
        self.assertEqual(node.get("value"), expected)
        self.assertIn(expected, self.html.read_text(encoding="utf8"))
        for output in (self.html, self.xml):
            self.assertNotIn(path.name, output.read_text(encoding="utf8"))

    def test_exact_comparison_and_receipt_hashes(self):
        self.assertEqual(self.replay("--against", self.archive), 0)
        self.check_digest("original", "receipt_sha256", self.first)
        self.check_digest("original", "against_sha256", self.archive)

    def test_paired_receipt_hashes(self):
        self.assertEqual(self.replay("--with-switch", self.other), 0)
        self.check_digest("original", "receipt_sha256", self.first)
        self.check_digest("switched", "receipt_sha256", self.other)

    def check_hold(self):
        self.assertEqual(self.xml.read_bytes(), ns.HOLD_XML.encode())
        self.assertEqual(self.html.read_bytes(), ns.HOLD_HTML.encode())

    def change_before_publication(self, change, *options):
        # Change the input after the final bundled manifest read, with no sleep or race.
        real_lock = ns.check_lock
        calls = 0

        def check():
            nonlocal calls
            calls += 1
            lock = real_lock()
            if calls == 2:
                change()
            return lock

        with patch.object(ns, "check_lock", check), self.assertRaisesRegex(ValueError, "input"):
            self.replay(*options)
        self.assertEqual(calls, 2)
        self.check_hold()

    def test_current_archive_switch_holds_this_run(self):
        replacement = json.dumps(history.build(switched=True)["records"]).encode()
        self.change_before_publication(lambda: self.archive.write_bytes(replacement),
                                       "--against", self.archive)

    def test_current_archive_deletion_holds_this_run(self):
        self.change_before_publication(self.archive.unlink, "--against", self.archive)

    def test_receipt_whitespace_edit_holds_this_run(self):
        self.change_before_publication(lambda: self.first.write_bytes(self.first.read_bytes() + b" "))

    def test_same_bytes_in_replaced_switched_receipt_hold_this_run(self):
        replacement = self.other.with_suffix(".new")
        replacement.write_bytes(self.other.read_bytes())
        self.change_before_publication(lambda: replacement.replace(self.other),
                                       "--with-switch", self.other)

    def test_change_between_final_writes_resets_both_reports(self):
        write_report = ns.write_report

        def write(path, text):
            write_report(path, text)
            if path == self.html and text != ns.HOLD_HTML:
                self.first.unlink()

        with patch.object(ns, "write_report", write), self.assertRaisesRegex(ValueError, "input"):
            self.replay()
        self.check_hold()

    def test_nonregular_and_oversized_inputs_rejected(self):
        with self.assertRaises(ValueError):
            ns.read_receipt(self.first.parent)
        for raw in (b" " * 65536 + b"{}", b" " * (4 * 65536 + 1)):
            self.first.write_bytes(raw)
            with self.assertRaisesRegex(ValueError, "too large"):
                ns.read_receipt(self.first)


if __name__ == "__main__":
    unittest.main()
