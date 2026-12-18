"""Check the evidence shipped in the walkthrough without installing a browser."""
import json
from pathlib import Path
import unittest

from examples import replay_patch
import history
import history_trial


class WalkthroughTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        page = Path(__file__).resolve().parents[1] / "index.html"
        payload = page.read_text("utf-8").split('id="evidence">')[1].split("</script>")[0]
        cls.data = json.loads(payload)

    def test_recorded_and_alternate_citations_are_exact(self):
        for switched, name in [(False, "rows"), (True, "alternate")]:
            archive = history.build(43, switched=switched)
            rows = {r["id"]: r for r in archive["records"]}
            for chain, task in zip(self.data["chains"], ("missing", "midnight", "reroute"), strict=True):
                self.assertEqual(chain[name], [rows[key] for key in archive["answers"][task]])
        self.assertEqual(sum(c["sweep"] for c in self.data["chains"]), 22818)
        self.assertEqual(self.data["input_tokens"], 77128)

    def test_bulletin_is_resolved_again_for_every_state(self):
        options = ({}, {"flip": "window"}, {"withhold": "window"})
        for params, card, seconds in zip(options, self.data["variants"], (3, 5, None), strict=True):
            _, archive, visible = history_trial.build(**params)
            rows = {r["id"]: r for r in archive["records"]}
            ids = archive["answers"]["window"]["ids"]
            self.assertEqual(card["rows"], [rows[key] for key in ids if key in visible])
            self.assertEqual(card["seconds"], seconds)
            self.assertEqual(card["records"], len(visible))
        self.assertNotIn("R60231", json.dumps(self.data["variants"][-1]))

    def test_changed_rule_and_adapted_patch_have_separate_receipts(self):
        proof = self.data["patch"]
        self.assertEqual(proof["receipt_id"], replay_patch.PRIMARY)
        self.assertEqual(proof["independent_receipt"], replay_patch.INDEPENDENT)
        self.assertEqual(proof["policy_recheck"]["passed"], 11)
        self.assertEqual(proof["policy_recheck"]["failed_checks"], ["riders-None-True"])
        self.assertEqual(proof["policy_recheck"]["status"], "HOLD")
        followup = proof["followup"]
        self.assertEqual((followup["status"], followup["original_policy"]), ("PASS", "HOLD"))
        self.assertNotEqual(followup["repaired"], proof["repaired"])
        self.assertNotEqual(followup["receipt_id"], proof["receipt_id"])
        self.assertNotEqual(followup["independent_receipt"], proof["independent_receipt"])
