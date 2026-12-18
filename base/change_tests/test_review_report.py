"""Exercise the offline wizard, reviewed inputs, aliases and historical snapshots."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from examples.git_demo import git_command
import git_change as worker
import review_report as report


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.repo = self.root / "project"
        self.repo.mkdir()
        git_command(self.repo, "init", "-q", "-b", "main", "--template=", "--object-format=sha1")
        self.file = "private-project.json"
        self.id = "private-condition"
        self.prev = self.root / "prior.json"
        self.receipt = self.root / "receipt.json"
        self.rules = self.root / "current.json"
        self.out = self.root / "snapshot.json"
        for mark in ("old", "new"):
            self.commit(mark)
        self.base = git_command(self.repo, "rev-parse", "HEAD~1")
        self.target = git_command(self.repo, "rev-parse", "HEAD")
        self.check = dict(id=self.id, path=["private-key"], file=self.file, equals="private-new")
        self.control = dict(id="control", path=["mode"], file=self.file, equals=1)
        self.write(self.prev, self.check, self.control)
        self.write(self.rules, self.check, self.control)
        self.review_old = ["--previous-policy", self.prev, "--previous-receipt", self.receipt]
        self.export = ["export", "--repo", self.repo, "--base", self.base,
                       "--requirements", self.rules, "--out", self.out]

    def commit(self, mark):
        (self.repo / self.file).write_text(json.dumps({"private-key": "private-" + mark, "mode": 1}))
        git_command(self.repo, "add", self.file)
        git_command(self.repo, "commit", "-qm", "Edit setting")

    def write(self, path, *checks):
        path.write_text(json.dumps(dict(version=1, checks=checks)))

    def previous(self):
        previous = worker.Review(self.repo, self.base, self.prev, self.target).verify_change()
        self.assertEqual(previous["status"], "PASS")
        worker._save(self.receipt, previous)

    def cli(self, *argv, answers="", status=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err), patch("sys.stdin", StringIO(answers)):
            code = report.main([str(a) for a in argv])
        self.assertEqual(code, status, out.getvalue() + err.getvalue())
        if "--show-map" not in argv:
            self.assertNotIn("private-", out.getvalue() + err.getvalue())
        return out.getvalue(), err.getvalue()

    def read(self):
        self.assertLessEqual(self.out.stat().st_size, 32768)
        raw = self.out.read_text()
        self.assertNotIn("private-", raw)
        self.assertNotIn(str(self.root), raw)
        data = json.loads(raw)
        self.assertEqual(set(data), set(report.IDENTITY) | {"format", "status", "checks", "previous"})
        self.assertEqual(data["format"], report.FORMAT)
        for check in data["checks"]:
            self.assertEqual(set(check), {"id", "file", "baseline_passed", "candidate_passed"})
        return data

    def test_sample_changes_exactly_one_rule(self):
        with patch("socket.socket.connect", side_effect=AssertionError("Unexpected network")):
            _, names = self.cli("sample", "--out", self.out, "--show-map")
        self.assertIn("check-001 riders-None-True file-001 counts.py", names)
        data = self.read()
        self.assertEqual(data["status"], "HOLD")
        self.assertEqual(len(data["checks"]), 12)
        self.assertEqual(sum(c["candidate_passed"] for c in data["checks"]), 11)
        self.assertEqual(data["previous"]["changes"], [dict(kind="changed", file="file-001", id="check-001")])
        self.assertNotIn("counts.py", self.out.read_text())

    def test_export_preserves_aliases_and_omits_private_inputs(self):
        self.previous()
        self.commit("newer")
        self.write(self.rules, dict(self.check, equals="private-unmet"), dict(self.control, id="replacement"))
        _, names = self.cli(*self.export, *self.review_old, "--show-map", status=1)
        self.assertIn("check-001 private-condition file-001 private-project.json", names)
        self.assertNotIn("private-unmet", names)
        actual = self.read()
        self.assertEqual(actual["status"], "HOLD")
        self.assertEqual(actual["previous"]["candidate"], self.target)
        self.assertNotEqual(actual["candidate"], self.target)
        self.assertEqual(actual["previous"]["changes"], [
            dict(id="check-001", file="file-001", kind="changed"),
            dict(id="check-002", file="file-001", kind="added"),
            dict(id="check-003", file="file-001", kind="removed")])

    def test_verifier_drift_and_whitespace_are_separate_from_rule_changes(self):
        self.previous()
        prior = json.loads(self.receipt.read_bytes())
        prior.pop("receipt_id")
        prior["verifier_sha256"] = "e" * 64
        prior["receipt_id"] = worker.digest(prior)
        self.receipt.write_text(worker.encode(prior))
        self.cli(*self.export, *self.review_old)
        actual = self.read()
        self.assertEqual(actual["previous"]["changes"], [])
        self.assertNotEqual(actual["previous"]["verifier_sha256"], actual["verifier_sha256"])
        self.assertEqual(actual["previous"]["requirements_sha256"], actual["requirements_sha256"])
        self.out.unlink()
        self.write(self.rules, self.control, self.check)
        self.cli(*self.export, *self.review_old)
        actual = self.read()
        self.assertEqual(actual["previous"]["changes"], [])
        self.assertNotEqual(actual["previous"]["requirements_sha256"], actual["requirements_sha256"])

    def test_type_change_is_a_changed_rule(self):
        self.previous()
        self.write(self.rules, self.check, dict(self.control, equals=True))
        self.cli(*self.export, *self.review_old, status=1)
        data = self.read()
        self.assertEqual(data["previous"]["changes"], [dict(id="check-002", file="file-001", kind="changed")])

    def test_forged_or_mismatched_previous_receipt_never_yields_export(self):
        self.previous()
        self.cli(*self.export, *self.review_old[:2], status=2)
        self.cli(*self.export, *self.review_old[2:], status=2)
        original = self.prev.read_bytes()
        self.prev.write_bytes(original + b"\n")
        self.cli(*self.export, *self.review_old, status=2)
        self.prev.write_bytes(original)
        receipt = json.loads(self.receipt.read_bytes())
        receipt["checks"][0]["candidate_passed"] = False
        self.receipt.write_text(worker.encode(receipt))
        self.cli(*self.export, *self.review_old, status=2)
        receipt.pop("receipt_id")
        receipt["receipt_id"] = worker.digest(receipt)
        self.receipt.write_text(worker.encode(receipt))
        self.cli(*self.export, *self.review_old, status=2)
        self.assertFalse(self.out.exists())

    def test_diagnostic_hold_has_no_fictional_test_results(self):
        self.write(self.rules, dict(self.check, path=["unknown"]))
        self.cli(*self.export, status=2)
        self.assertFalse(self.out.exists())
        self.write(self.rules, self.check)
        self.cli(*self.export)
        first = self.out.read_bytes()
        self.cli(*self.export, status=2)
        self.assertEqual(self.out.read_bytes(), first)
        self.assertIsNone(self.read()["previous"])
        self.assertEqual(worker.Review(self.repo, self.base, self.rules, self.target,
                                       self.out).inspect_evidence()["status"], "HOLD")

    def test_independent_draft_baseline_approval_and_receipt(self):
        draft = self.root / "draft.json"
        args = ["draft", "--repo", self.repo, "--base", self.base, "--file", self.file, "--out", draft]
        self.cli(*args, answers='["private-key"]\n"private-old"\n\n', status=2)
        self.cli(*args, answers='["private-key"]\n\n', status=2)
        self.assertFalse(draft.exists())
        with patch.object(report.git, "_files", wraps=report.git._files) as source:
            self.cli(*args, answers='["private-key"]\n"private-new"\n["mode"]\n1\n\n')
        self.assertEqual(source.call_count, 1)
        self.assertEqual(source.call_args.args[1], self.base)
        self.assertEqual(json.loads(draft.read_bytes())["baseline_failed"], ["check-001"])
        self.assertEqual(worker.Review(self.repo, self.base, draft).verify_change()["status"], "HOLD")
        approve = ["approve", "--draft", draft, "--out", self.root / "trusted.json", "--confirm"]
        raw = draft.read_bytes()
        digest = sha256(raw).hexdigest()
        draft.write_bytes(raw + b"\n")
        self.cli(*approve, digest, status=2)
        self.assertFalse(approve[-2].exists())
        draft.write_bytes(raw)
        self.cli(*approve, digest)
        result = worker.Review(self.repo, self.base, approve[-2]).verify_change()
        self.assertEqual(result["status"], "PASS")
        worker._save(self.receipt, result)
        replay = worker.Review(self.repo, self.base, approve[-2], self.target, self.receipt).inspect_evidence()
        self.assertEqual(replay, result)

    def test_python_draft_handles_zero_and_null_as_distinct(self):
        file = self.repo / "cache.py"
        for implementation in ("x or 0", "x"):
            file.write_text("def cache(x):\n    return " + implementation + "\n")
            git_command(self.repo, "add", file.name)
            git_command(self.repo, "commit", "-qm", "Cache change")
        draft = self.root / "draft.json"
        self.cli("draft", "--repo", self.repo, "--base", "HEAD~1", "--file", file.name,
                 "--function", "cache", "--out", draft, answers="[null]\nnull\n[0]\n0\n\n")
        self.assertEqual(json.loads(draft.read_bytes())["baseline_failed"], ["check-001"])
        self.cli("approve", "--draft", draft, "--confirm", sha256(draft.read_bytes()).hexdigest(),
                 "--out", self.out)
        review = worker.Review(self.repo, "HEAD~1", self.out)
        self.assertEqual(review.verify_change()["status"], "PASS")
