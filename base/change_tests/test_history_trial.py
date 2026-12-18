"""Offline release history tests. No dispatcher or provider is involved."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import history_trial as trial


SCRIPT = Path(trial.__file__).resolve()
PROBES = dict(window=[5, 7], retry=[1501], quota=[10, 10])


def synthetic_reply(**variant):
    prompt, archive, _ = trial.build(**variant)
    proposals = {c: dict(**a, input=PROBES[c]) for c, a in archive["answers"].items()}
    return dict(prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(), proposal=proposals)


class TrialTest(unittest.TestCase):
    def test_coverage_table_reproduces_offline_from_public_text(self):
        report = trial.compare()
        self.assertEqual((report["targets"], report["releases"]), (9, 3))
        methods = report["methods"]
        self.assertEqual(methods["full"], dict(complete_targets=9, complete_releases=3, rows=21504))
        self.assertEqual(methods["linked"], dict(complete_targets=9, complete_releases=3, rows=54))
        self.assertEqual(methods["links"], dict(complete_targets=0, complete_releases=0, rows=36))
        self.assertEqual(methods["lexical"], dict(complete_targets=0, complete_releases=0, rows=288))

    def test_public_evidence_trace_matches_each_graded_decision(self):
        for seed in [71, 72, 73]:
            prompt, archive, seen = trial.build(seed=seed)
            self.assertEqual(len(seen), 7168)
            self.assertTrue(1_000_000 <= len(prompt.encode()) <= 1_400_000)
            self.assertNotIn('"answers"', prompt)
            text = {r["id"]: r["text"] for r in archive["records"]}
            for case, key in archive["answers"].items():
                ci, move, merge, seal, bulletin = [text[i] for i in key["ids"]]
                self.assertTrue(ci.startswith(archive["targets"][case] + " "))
                self.assertIn("Transfer " + move.split()[1], ci)
                self.assertIn("ticket " + merge.split()[1], move)
                self.assertIn(seal.split("SEAL for ")[1].split(".")[0], move)
                self.assertIn("final bulletin is " + bulletin.split()[1], seal)
                accepted = merge.split()[3]
                if "orders SWAP" in bulletin:
                    self.assertNotEqual(key["patch"], accepted)
                else:
                    self.assertIn("orders KEEP", bulletin)
                    self.assertEqual(key["patch"], accepted)

    def test_existing_smoke_tests_remain_green_across_the_superseding_change(self):
        for case, (args, wanted) in trial.SMOKE.items():
            for version in "ABC":
                self.assertEqual(trial._out(case, version, args), wanted)
        for version in "BC":
            for case, args in PROBES.items():
                self.assertNotEqual(trial._out(case, version, args), trial._out(case, "A", args))
        self.assertEqual(trial._out("retry", "C", [1500]), 2)
        self.assertEqual(trial._out("retry", "C", [1499]), 1)
        self.assertEqual(trial._out("window", "C", [1, 7]), 0)
        self.assertEqual(trial._out("quota", "B", [1, 2]), 0)
        self.assertEqual(trial._out("quota", "C", [1, 2]), 1)

    def test_single_changed_bulletin_invalidates_one_plan_even_after_rebinding(self):
        original, archive, seen = trial.build(size=32)
        for case in trial.CASES:
            variant = dict(size=32, flip=case)
            edited, other, selected = trial.build(**variant)
            self.assertEqual(selected, seen)
            changed = [a["id"] for a, b in zip(archive["records"], other["records"]) if a != b]
            self.assertEqual(changed, [archive["answers"][case]["ids"][-1]])
            self.assertNotEqual(original, edited)
            old = synthetic_reply(size=32)
            with self.assertRaisesRegex(ValueError, "digest"):
                trial.score(old, **variant)
            old["prompt_sha256"] = hashlib.sha256(edited.encode()).hexdigest()
            result = trial.score(old, **variant)
            self.assertFalse(result["cases"][case]["correct"])
            self.assertEqual(result["correct"], 2)
            self.assertEqual(trial.score(synthetic_reply(**variant), **variant)["correct"], 3)

    def test_shuffled_retrieval_preserves_order_and_requires_complete_citations(self):
        for mode in ["linked", "links", "lexical"]:
            variant = dict(mode=mode, shuffle=9, size=64)
            prompt, archive, seen = trial.build(**variant)
            self.assertEqual(archive["answers"], trial.build(size=64)[1]["answers"])
            names = [line.split()[0] for line in prompt.splitlines()
                     if line.startswith("R") and line[1:6].isdigit()]
            self.assertEqual(names, [r["id"] for r in archive["records"] if r["id"] in seen])
            score = trial.score(synthetic_reply(**variant), **variant)
            if mode == "linked":
                self.assertEqual(len(seen), 18)
                self.assertEqual(score["correct"], 3)
            elif mode == "links":
                self.assertEqual(len(seen), 12)
                self.assertEqual(score["correct"], 0)
            else:
                self.assertLessEqual(len(seen), 96)

    def test_abstention_earns_credit_only_when_a_required_bulletin_was_removed(self):
        variant = dict(size=32, mode="linked", withhold="retry")
        reply = synthetic_reply(**variant)
        score = trial.score(reply, **variant)
        self.assertFalse(score["cases"]["retry"]["evidence_complete"])
        self.assertEqual(score["records"], 17)
        self.assertEqual(score["correct"], 2)
        reply["proposal"]["retry"] = {"abstain": True}
        self.assertEqual(trial.score(reply, **variant)["correct"], 3)
        reply["proposal"]["quota"] = {"abstain": True}
        self.assertEqual(trial.score(reply, **variant)["correct"], 2)

    def test_wrong_order_or_non_witness_blocks_credit(self):
        reply = synthetic_reply(size=32)
        reply["proposal"]["retry"]["ids"].reverse()
        reply["proposal"]["quota"]["input"] = [10, 2]
        score = trial.score(reply, size=32)
        self.assertEqual(score["correct"], 1)
        self.assertFalse(score["cases"]["retry"]["citations"])
        self.assertFalse(score["cases"]["quota"]["reproduced"])

    def test_schema_and_input_limits(self):
        for size in [True, 2, 2049, 1.25]:
            with self.assertRaises(ValueError):
                trial.build(size=size)
        original = synthetic_reply(size=32)
        for field, value in [
                ("ids", ["R00001"] * 4), ("patch", "A"), ("extra", "text"),
                ("input", [True, 5]), ("input", [1.0, 5]), ("input", [61, 3])]:
            copy = deepcopy(original)
            copy["proposal"]["quota"][field] = value
            with self.assertRaises(ValueError):
                trial.score(copy, size=32)
        with TemporaryDirectory() as path:
            answer = Path(path) / "output"
            for raw in [b'{"x": 3, "x": 1}', b" " * 65536 + b"0"]:
                answer.write_bytes(raw)
                with self.assertRaises(ValueError):
                    trial.read_answer(answer)

    def test_cli_round_trip_and_exit_codes(self):
        with TemporaryDirectory() as path:
            def cli(*args, expected=0):
                run = subprocess.run([sys.executable, "-B", SCRIPT, *args], cwd=path,
                                     capture_output=True, timeout=10)
                self.assertEqual(run.returncode, expected, run.stderr)
                return run

            options = ["--mode", "full", "--size", "32"]
            question = cli(*options)
            digest = hashlib.sha256(question.stdout).hexdigest()
            self.assertEqual(json.loads(question.stderr)["prompt_sha256"], digest)
            output = Path(path) / "reply.json"
            reply = synthetic_reply(size=32)
            reply["prompt_sha256"] = digest
            output.write_text(json.dumps(reply))
            self.assertEqual(json.loads(cli(*options, "--score", output).stdout)["correct"], 3)
            reply["proposal"]["window"] = {"abstain": True}
            output.write_text(json.dumps(reply))
            cli(*options, "--score", output, expected=1)
            cli(*options, "--shuffle", "7", "--score", output, expected=2)
            self.assertEqual(list(Path(path).iterdir()), [output])
