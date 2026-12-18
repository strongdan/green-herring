import json
import unittest

import bench
import history
import green_herring as ns
import planner


class SwitchedHistoryTests(unittest.TestCase):
    def test_three_public_differences(self):
        for seed in (1, 41, 71, 500):
            a, b = history.build(seed), history.build(seed, switched=True)
            self.assertEqual(a['targets'], b['targets'])
            different = [(x, y) for x,y in zip(a['records'], b['records']) if x != y]
            self.assertEqual(len(different), 3)
            for x,y in different:
                self.assertEqual(x['role'], 'migration')
                self.assertEqual(x['id'], y['id'])
                self.assertEqual(x['text'].split(" carries the ")[0],y['text'].split(" carries the ")[0])
                self.assertEqual(x['text'].split(" contract of ")[1],y['text'].split(" contract of ")[1])
            prompt1, prompt2 = (planner.prompt(i).splitlines() for i in (a,b))
            self.assertEqual(len(prompt1),len(prompt2))
            self.assertEqual(sum(x != y for x,y in zip(prompt1,prompt2)),3)
            for k in bench.specs():
                self.assertNotEqual(a['answers'][k][0],b['answers'][k][0])
                self.assertEqual(a['answers'][k][1:],b['answers'][k][1:])

    def test_switch_requires_pairs(self):
        for size in (3,4,5):
            with self.assertRaises(ValueError):
                history.build(size=size,switched=True)

    def test_transport_retries(self):
        events = [{"type":"step_start"}, {"type":"retry","error":{"type":"provider.transport"}},
                  {"type":"step_start"}, {"type":"text","part":{"text":"{}"}},
                  {"type":"step_finish","part":{"tokens":{"input":419,"output":5,
                      "reasoning":12,"cache":{"read":0,"write":0}}}}]
        def convert():
            return ns.receipt(41,512,ns.MODELS[0],"sample","\n".join(map(json.dumps,events)))
        self.assertEqual(convert()["transport_retries"],1)
        events.insert(1, {"type":"text","part":{"text":"fragment"}})
        with self.assertRaises(ValueError):
            convert()


class PairTests(unittest.TestCase):
    def setUp(self):
        self.first,self.second = (ns.parse((ns.BASE/name).read_text(encoding="utf8"))
                                  for name in ("capture.json","switch.json"))

    def test_scrambled_capture_cannot_pass(self):
        self.second.pop("switched")
        with self.assertRaises(ValueError):
            ns.replay(self.second)

    def test_compare_requires_match(self):
        with self.assertRaises(ValueError):
            ns.paired(self.second,self.first)
        for key,val in (("seed",8),("model",ns.MODELS[0]),("size",33)):
            with self.assertRaises(ValueError):
                ns.paired(self.first,{**self.second,key:val})

    def test_policy_transfer_changes_all_three(self):
        data=ns.paired(self.first,self.second)
        self.assertEqual(data['edits'],["H00524","H00625","H00965"])
        for a,b in zip(data['cases'],data['other']['cases']):
            self.assertNotEqual(a['cohort'],b['cohort'])
            self.assertNotEqual(a['patch'],b['patch'])
            for run, other in ((a,b),(b,a)):
                self.assertTrue(ns.approved(run,run['patch']))
                self.assertFalse(ns.approved(run,other['patch']))
                self.assertEqual(sum(ns.approved(run,k) for k in run['options']),1)

    def test_wrong_spec_blocks_passing_controls(self):
        self.second["proposal"]["missing"]["ids"][0]=self.first["proposal"]["missing"]["ids"][0]
        row=ns.replay(self.second)["cases"][0]
        self.assertTrue(all(c['passed'] for c in row['options'][row['patch']]['checks']))
        self.assertFalse(ns.approved(row,row['patch']))
