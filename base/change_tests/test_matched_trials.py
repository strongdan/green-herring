"""Keep unobserved, failed and graded model attempts distinct."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import matched_trials as study


class MatchedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = TemporaryDirectory()
        cls.addClassCleanup(cls.root.cleanup)
        cls.folder = Path(cls.root.name) / "paired"
        cls.report = study.run(export=cls.folder)
        cls.rows = cls.report["trials"]

    def test_every_slot_is_unrun_and_local_reference_is_scored_separately(self):
        self.assertEqual(len(self.rows), 72)
        self.assertEqual(len(set(r["trial"] for r in self.rows)), 72)
        self.assertEqual(self.report["overall"]["outcomes"]["unrun"], 72)
        self.assertIsNone(self.report["overall"]["external_correct"])
        for method, n in [("full", 24), ("linked", 12), ("extended", 24)]:
            self.assertEqual(self.report["by_method"][method]["local_correct"], n)
        for row in self.rows:
            self.assertIsNone(row["correct"])
            self.assertIsNone(row["latency_ms"])
            if row["variant"] in ("missing", "conflict"):
                self.assertEqual((row["expected"], row["local"]), ("HOLD", "HOLD"))
            if row["method"] == "extended":
                self.assertEqual(row["records"], 18 + len(study.VARIANTS[row["variant"]]))

    def test_matched_prompts_have_no_labels_or_order_leak(self):
        manifest = json.loads((self.folder / "manifest.json").read_text())
        self.assertEqual(len(manifest), len(self.rows))
        for item in manifest:
            self.assertEqual(set(item), {"trial", "prompt_sha256"})
            raw = (self.folder / (item["trial"] + ".txt")).read_bytes()
            self.assertEqual(sha256(raw).hexdigest(), item["prompt_sha256"])
            self.assertNotIn(item["trial"].encode(), raw)
        for seed in study.SEEDS:
            for method in study.context_pair.METHODS:
                hashes = {r["prompt_sha256"] for r in self.rows if r["seed"] == seed and r["method"] == method}
                self.assertEqual(len(hashes), 2 if method == "linked" else 8)
        with self.assertRaises(FileExistsError):
            study.run(export=self.folder)

    def test_first_attempt_outcomes_and_unsafe_guess(self):
        answers = []
        for method, variant, outcome, answer in [
            ("linked", "enforce", "answer", 3), ("extended", "missing", "answer", "HOLD"),
            ("full", "waive", "answer", 5), ("full", "conflict", "answer", 5),
            ("linked", "waive", "refused", None), ("extended", "enforce", "rate_limited", None),
            ("full", "missing", "truncated", None)]:
            row = next(r for r in self.rows if r["method"] == method and r["variant"] == variant)
            answers.append(dict(trial=row["trial"], model=study.MODEL, prompt_sha256=row["prompt_sha256"],
                                attempt=1, outcome=outcome, answer=answer, latency_ms=200,
                                input_tokens=None, output_tokens=0))
        path = Path(self.root.name) / "input.json"
        path.write_text(json.dumps(answers))
        result = study.run(score=path)
        stats = result["overall"]
        self.assertEqual((stats["external_scored"], stats["external_correct"]), (4, 2))
        self.assertEqual(stats["outcomes"]["unrun"], 65)
        for kind in ("rate_limited", "refused", "truncated"):
            item = next(r for r in result["trials"] if r["outcome"] == kind)
            self.assertIsNone(item["correct"])
            self.assertEqual((item["latency_ms"], item["input_tokens"], item["output_tokens"]), (200, None, 0))
        bad = answers[0]
        for changes in (dict(attempt=2), dict(answer=True), dict(outcome="refused"), dict(model="other"),
                        dict(input_tokens=-1), dict(attempt=True)):
            path.write_text(json.dumps([dict(bad, **changes)]))
            with self.assertRaises(ValueError):
                study.attempts(path)
        path.write_text(json.dumps([bad, bad]))
        with self.assertRaises(ValueError):
            study.attempts(path)
        for changes in (dict(prompt_sha256="0" * 64), dict(trial="unknown")):
            path.write_text(json.dumps([dict(bad, **changes)]))
            row = next(r for r in self.rows if r["trial"] == bad["trial"])
            with patch.object(study, "prompts", return_value=[(dict(row), b"")]), self.assertRaises(ValueError):
                study.run(score=path)

    def test_size_comparison_is_lossless_and_profiles_are_separate(self):
        original = self.report
        self.assertEqual(original["capacity"]["over_limit"], 24)
        self.assertEqual(original["capacity"]["unique_prompts"], 48)
        self.assertEqual({r["method"] for r in self.rows
                          if r["body_bytes"] > original["client_limit_bytes"]}, {"full"})
        compact = study.run(compact=True)
        self.assertEqual(compact["capacity"]["over_limit"], 0)
        self.assertEqual(compact["capacity"]["unique_prompts"], 48)
        self.assertEqual(compact["overall"], original["overall"])
        self.assertEqual(compact["by_method"], original["by_method"])
        for a, b in zip(self.rows, compact["trials"], strict=True):
            self.assertEqual(a["prompt_sha256"], b["source_sha256"])
            self.assertNotEqual(a["prompt_sha256"], b["prompt_sha256"])
            self.assertNotEqual(a["trial"], b["trial"])
            for k in ("seed", "order", "variant", "method", "expected", "local", "records"):
                self.assertEqual(a[k], b[k])
        pilot = study.run(pilot=True)
        self.assertEqual(pilot["overall"]["trials"], 12)
        self.assertEqual(pilot["capacity"]["over_limit"], 0)
        self.assertEqual(pilot["capacity"]["unique_prompts"], 8)
        names = [r["trial"] for report in (original, compact, pilot) for r in report["trials"]]
        self.assertEqual(len(set(names)), 156)
        with self.assertRaises(ValueError):
            study.run(pilot=True, compact=True)

    def test_export_verification_refuses_changed_files_and_invented_slots(self):
        folder = Path(self.root.name) / "pilot"
        first = study.run(pilot=True, export=folder)
        self.assertTrue(study.run(pilot=True, check=folder)["checked_export"])
        manifest = [{"trial": r["trial"], "prompt_sha256": r["prompt_sha256"]} for r in first["trials"]]
        study.random.Random(20261217).shuffle(manifest)
        for name in ["manifest.json", manifest[0]["trial"] + ".txt"]:
            path = folder / name
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            with self.assertRaises(ValueError):
                study.check_export(folder, manifest)
            path.write_bytes(original)
        (folder / "extra").touch()
        with self.assertRaises(ValueError):
            study.check_export(folder, manifest)

    def test_compact_parser_rejects_template_drift_and_partial_records(self):
        raw = next(study.prompts())[1]
        codec = study.compact_history
        packed = codec.pack(raw)
        self.assertEqual(codec.expand(packed), raw)
        with self.assertRaises(ValueError):
            codec.pack(raw.replace(b"MOVE X", b"NEW X"))
        with self.assertRaises(ValueError):
            codec.expand(packed.replace(b"|MOVE|", b"|MOVE|extra|"))
        with self.assertRaises(ValueError):
            codec.expand(packed[:-1])
