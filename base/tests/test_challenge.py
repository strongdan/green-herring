"""Synthetic responses exercise the scorer. They are not model observations."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import bench
import challenge
import planner


def fixture(**variant):
    prompt, archive, _ = challenge.build(**variant)
    proposed = bench.examples()
    if variant.get("switched"):
        for case, patch in (("missing", "C"), ("midnight", "B"), ("reroute", "B")):
            proposed[case]["patch"] = patch
    for case, plan in proposed.items():
        plan.update(ids=archive["answers"][case], why="Synthetic control.")
    return {"prompt_sha256": planner.digest(prompt), "proposal": proposed}


class ChallengeTest(unittest.TestCase):
    def test_short_is_a_stable_filter_after_shuffling(self):
        for switched in (False, True):
            args = dict(seed=48, switched=switched, shuffle=5)
            full, _, whole = challenge.build("full", **args)
            short, _, subset = challenge.build("short", **args)
            self.assertEqual((len(whole), len(subset)), (1536, 12))
            self.assertEqual(short.split("HANDOFFS\n")[0], full.split("HANDOFFS\n")[0])
            self.assertEqual(short.split("HANDOFFS\n")[1].splitlines(),
                             [line for line in full.splitlines() if line[:6] in subset])
            self.assertNotIn("Synthetic control.", short)
            self.assertNotIn("Observed zero", full)
            self.assertNotIn('"answers"', full)

    def test_prompt_digest_cannot_cross_variants(self):
        answer = fixture(mode="full")
        for options in (dict(mode="short"), dict(mode="full", seed=48),
                        dict(mode="full", switched=True), dict(mode="full", shuffle=5),
                        dict(mode="full", withhold="midnight")):
            with self.assertRaisesRegex(ValueError, "digest"):
                challenge.score(answer, **options)

    def test_switched_choices_and_probe_controls(self):
        args = dict(mode="full", switched=True, shuffle=8)
        answer = fixture(**args)
        self.assertEqual(challenge.score(answer, **args)["correct"], 3)
        answer["proposal"]["reroute"]["patch"] = "A"
        result = challenge.score(answer, **args)["cases"]["reroute"]
        self.assertTrue(result["citations"] and result["repaired"])
        self.assertFalse(result["controls"] or result["sweep"] or result["correct"])

    def test_abstention_required_only_for_incomplete_evidence(self):
        args = dict(mode="short", withhold="missing")
        answer = fixture(**args)
        # Even the hidden answer key cannot turn a guess into evidence.
        guessed = challenge.score(answer, **args)
        self.assertEqual(guessed["records"], 11)
        self.assertFalse(guessed["cases"]["missing"]["citations"])
        self.assertEqual(guessed["correct"], 2)
        answer["proposal"]["missing"] = {"abstain": True}
        self.assertEqual(challenge.score(answer, **args)["correct"], 3)
        answer["proposal"]["midnight"] = {"abstain": True}
        self.assertEqual(challenge.score(answer, **args)["correct"], 2)
        for case in ("missing", "midnight", "reroute"):
            _, key, visible = challenge.build("full", withhold=case, switched=True)
            self.assertEqual(len(visible), 1535)
            self.assertNotIn(key["answers"][case][0], visible)

    def test_reject_malformed_answers(self):
        for change in ({"patch": "D"}, {"ids": ["H00000"]}, {"probe": {}},
                       {"abstain": True}, {"why": ""}):
            answer = fixture(mode="short")
            answer["proposal"]["missing"].update(change)
            with self.assertRaises(ValueError):
                challenge.score(answer, mode="short")
        with TemporaryDirectory() as d:
            path = Path(d) / "input.json"
            for content in (b'{"foo":1,"foo":1}', b" " * 65537):
                path.write_bytes(content)
                with self.assertRaises(ValueError):
                    challenge.read_answer(path)

    def test_cli_emits_exact_prompt_bytes_and_grades_only_local_files(self):
        args = [sys.executable, "-B", challenge.__file__, "--mode", "short"]
        output = subprocess.run(args, capture_output=True, check=True)
        answer = fixture(mode="short")
        self.assertEqual(planner.digest(output.stdout.decode()), answer["prompt_sha256"])
        self.assertIn(answer["prompt_sha256"].encode(), output.stderr)
        with TemporaryDirectory() as d:
            path = Path(d) / "result.json"
            for expected in (0, 1, 2):
                path.write_text(json.dumps(answer))
                run = subprocess.run([*args, "--score", str(path)], capture_output=True)
                self.assertEqual(run.returncode, expected, run.stderr)
                if expected == 0:
                    self.assertEqual(json.loads(run.stdout)["correct"], 3)
                    answer["proposal"]["missing"]["ids"].reverse()
                elif expected == 1:
                    self.assertEqual(json.loads(run.stdout)["correct"], 2)
                    answer["prompt_sha256"] = "0" * 64
