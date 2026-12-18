"""Verify the paired contexts at the byte boundary as well as the policy decision."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import context_pair as pair


class ContextPairTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.targets, cls.histories = pair.histories()
        cls.extended = pair.prompt(cls.histories[0], cls.targets, "extended")[0]

    def test_one_changed_record_and_identical_linked_prompts(self):
        report = pair.report()
        self.assertEqual((report["position"], report["changed_rows"]), (3585, 1))
        self.assertEqual(report["row_id"], "D00001")
        for mode, count, expected in (("full", 7169, [3, 5]),
                                      ("linked", 18, [None, None]),
                                      ("extended", 19, [3, 5])):
            with self.subTest(mode=mode):
                method = report["methods"][mode]
                prompts = [pair.prompt(rows, self.targets, mode)[0] for rows in self.histories]
                self.assertEqual(method["prompt_sha256"], [sha256(p).hexdigest() for p in prompts])
                self.assertEqual(method["allocations"], expected)
                self.assertEqual(method["records"], count)
                self.assertEqual(prompts[0] == prompts[1], mode == "linked")
                if mode != "linked":
                    self.assertEqual(prompts[0].replace(b"ENFORCE the", b"WAIVE the"), prompts[1])
                for raw, text in zip(prompts, report["directives"]):
                    body = raw.split(b"\nARCHIVE\n")[1].splitlines()
                    self.assertEqual(len(body), count)
                    self.assertEqual(text.encode() in raw, mode != "linked")
                    if mode == "full":
                        self.assertEqual(body[report["position"] - 1], b"D00001 " + text.encode())

    def test_candidates_need_each_record_even_when_the_reserve_is_waived(self):
        for rows in self.histories:
            raw, _ = pair.prompt(rows, self.targets, "extended")
            for rid in (b"R94059", b"R84048", b"R93646", b"R88441", b"R60231", b"D00001"):
                line = next(line for line in raw.splitlines(True) if line.startswith(rid))
                self.assertIsNone(pair.resolve(raw.replace(line, b"")), rid)
                self.assertIsNone(pair.resolve(raw + line.replace(rid, b"R00000")), rid)

    def test_conflicting_or_invalid_directives_do_not_authorize_a_guess(self):
        conflict = b"D00002 DIRECTIVE for rural service. WAIVE the sealed shutdown policy.\n"
        self.assertIsNone(pair.resolve(self.extended + conflict))
        self.assertIsNone(pair.resolve(self.extended.replace(b"ENFORCE the", b"UNKNOWN the")))
        self.assertIsNone(pair.resolve(self.extended.replace(b"ENFORCE the", b"ENFORCE or WAIVE the")))
        self.assertIsNone(pair.resolve(self.extended.replace(b"for rural", b"for medical")))
        self.assertEqual(pair.resolve(self.extended + conflict.replace(b"rural", b"medical")), 3)

    def test_resolution_follows_text_even_when_ids_change_or_records_move(self):
        header, rows = self.extended.split(b"\nARCHIVE\n")
        reordered = header + b"\nARCHIVE\n" + b"\n".join(reversed(rows.splitlines()))
        self.assertEqual(pair.resolve(reordered.replace(b"D00001", b"R00001")), 3)
        self.assertEqual(pair.resolve(reordered.replace(b"N140770 orders SWAP", b"N140770 orders KEEP")), 5)
        self.assertEqual(pair.resolve(reordered.replace(b"T292619 accepted B", b"T292619 accepted C")), 5)
        self.assertIsNone(pair.resolve(reordered.replace(b"Summit region", b"Ridge region", 1)))

    def test_no_answer_key_or_special_directive_id_is_needed(self):
        archive = dict(records=self.histories[0][:3584] + self.histories[0][3585:], targets=self.targets)
        with patch.object(pair.trial, "build", return_value=("", archive, set())):
            self.assertEqual(pair.report()["methods"]["full"]["allocations"], [3, 5])
        renamed = [dict(r, id="R00001") if r["id"] == "D00001" else r for r in self.histories[0]]
        raw, count = pair.prompt(renamed, self.targets, "extended")
        self.assertEqual((count, pair.resolve(raw)), (19, 3))

    def test_cli_emits_only_the_hashed_bytes(self):
        script = Path(pair.__file__).resolve()
        run = subprocess.run([sys.executable, "-B", script, "--prompt", "extended", "--order", "ENFORCE"],
                             check=True, capture_output=True, timeout=10)
        self.assertEqual(run.stdout, self.extended)
        self.assertEqual(run.stderr, b"")
