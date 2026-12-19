"""Verify the displayed Git evidence and reject contradictory reports."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
import git_replay as replay

class GitReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.actual=replay.reproduce()

    def test_saved_evidence_matches_fresh_git_run(self):
        stored=(Path(__file__).parent/"git-replay.json").read_text()
        self.assertEqual(stored,replay.encode(self.actual))
        self.assertEqual(json.loads(stored),self.actual)

    def test_tampered_commit_receipt_or_verdict_cannot_render(self):
        changes=(
            ("provider_calls",1),("records",1800),("changed_requirements","PASS"),
            ("review_verdict","PASS"),("visible_checks",13),
            ("receipt_id","not-a-receipt"),("repaired","not-a-commit")
        )
        for key,value in changes:
            bad=deepcopy(self.actual);bad[key]=value
            with self.subTest(key=key):
                with self.assertRaises(ValueError):replay.render(bad)
        for key,value in (("passed",12),("after",0),("status","PASS"),
                          ("failed_checks",[]),("before",0)):
            bad=deepcopy(self.actual);bad["policy_recheck"][key]=value
            with self.subTest(key=key):
                with self.assertRaises(ValueError):replay.render(bad)
        bad=deepcopy(self.actual);bad["followup"]["original_policy"]="PASS"
        with self.assertRaises(ValueError):replay.render(bad)

    def test_render_declares_same_commit_and_changed_rule(self):
        page=replay.render(self.actual)
        for text in (self.actual["repaired"],self.actual["receipt_id"],
                     self.actual["policy_recheck"]["requirements_sha256"],
                     "12/12","58/58","11/12","HOLD: old test result rejected",
                     "cache_count(None, True)","hand-written"):
            self.assertIn(text,page)

if __name__=="__main__":
    unittest.main(verbosity=2)
