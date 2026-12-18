"""The page must show the actual recorded prompt archive, never supplied private edits."""
import json
from pathlib import Path
import unittest

import history
import green_herring as ns

BASE = Path(__file__).resolve().parents[1]


class ArchivePage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pair = ns.paired(*[ns.read_receipt(BASE / p) for p in ("capture.json","switch.json")])

    def test_restore_exact_synthetic_histories(self):
        left=self.pair["archive"]
        right=self.pair["other"]
        self.assertEqual(left, history.build()["records"])
        self.assertNotIn("archive",right)
        self.assertEqual(set(right["replacements"]),set(self.pair["edits"]))
        switched=[right["replacements"].get(r["id"], r) for r in left]
        self.assertEqual(switched, history.build(switched=True)["records"])

    def test_trace_keeps_both_rules(self):
        for a,b in zip(self.pair["cases"],self.pair["other"]["cases"],strict=True):
            ids={r["id"] for c in (a,b) for r in c["evidence"]}
            self.assertEqual(len(ids),4)
            self.assertEqual(a["linked"],sorted(ids))
            self.assertEqual(b["linked"],sorted(ids))

    def test_single_recording_keeps_its_own_full_archive(self):
        for name, switched in (("capture.json",False),("switch.json",True)):
            data=ns.replay(ns.read_receipt(BASE/name))
            self.assertEqual(data["archive"],history.build(switched=switched)["records"])
            self.assertNotIn('other',data)
            self.assertIn('id="inspector"',ns.render(data))

    def test_external_content_stays_private(self):
        current=history.build()["records"]
        current[0]["text"]="MARKER private edit"
        result=ns.replay(ns.read_receipt(BASE/"capture.json"),current)
        self.assertNotIn("MARKER private edit",json.dumps(result))
        self.assertTrue(all(case["changed"]==1 and not case["verified"] for case in result["cases"]))

if __name__=="__main__":
    unittest.main()
