"""Offline adversarial checks for each illustrative requirement."""
import itertools,json,subprocess,sys,unittest
from pathlib import Path
import scenarios as s

class Requirements(unittest.TestCase):
    def test_domain_sizes(self):
        self.assertEqual({k:len(v) for k,v in s.CASES.items()},
                         dict(permissions=56,billing=16,privacy=40,reporting=78))
        for k,rows in s.CASES.items():
            with self.subTest(k=k):
                keys=[json.dumps(r["input"],sort_keys=True) for r in rows]
                self.assertEqual(len(keys),len(set(keys)))
    def test_original_suites_and_relevant_failures(self):
        for k,want in dict(permissions=(53,6),billing=(14,4),privacy=(33,3),reporting=(28,4)).items():
            rows=s.assess(k,"current","current");old=[r for r in rows if r["existing"]]
            with self.subTest(k=k):
                self.assertEqual(sum(r["passed"] for r in rows),want[0])
                self.assertEqual(len(old),want[1]);self.assertTrue(all(r["passed"] for r in old))
    def test_partial_fixes_are_not_passes(self):
        for k,want in dict(permissions=54,billing=15,privacy=37,reporting=38).items():
            with self.subTest(k=k):
                self.assertEqual(sum(r["passed"] for r in s.assess(k,"partial","current")),want)
    def test_fixed_matches_and_unsafe_does_not(self):
        for k in s.META:
            with self.subTest(k=k):
                self.assertTrue(all(r["passed"] for r in s.assess(k,"fixed","current")))
                self.assertTrue(any(not r["passed"] for r in s.assess(k,"unsafe","current")))
    def test_harmless_rewording_byte_equal_results(self):
        for k,v in itertools.product(s.META,s.VARIANTS):
            self.assertEqual(s.assess(k,v,"current"),s.assess(k,v,"reworded"))
    def test_historical_changes_expected_behavior_not_code(self):
        for k,v in itertools.product(s.META,s.VARIANTS):
            a=s.assess(k,v,"current");b=s.assess(k,v,"historical")
            self.assertEqual([x["actual"] for x in a],[x["actual"] for x in b])
            self.assertNotEqual([x["expected"] for x in a],[x["expected"] for x in b])
    def test_revocation_paths(self):
        for path in s.PATHS[1:]:
            c=s.p(path,False)
            self.assertTrue(s.authorize(c,"current"))
            self.assertFalse(s.permission_rule(c,"current"))
            self.assertTrue(s.permission_rule(c,"historical"))
            self.assertFalse(s.authorize(c,"fixed"))
            self.assertEqual(s.authorize(c,"partial"),path!="session")
        self.assertFalse(s.authorize(s.p("login",False),"current"))
        self.assertFalse(s.permission_rule(s.p("login",False),"historical"))
    def test_access_defense_and_legitimate_users(self):
        for path in s.PATHS:
            self.assertTrue(s.authorize(s.p(path),"fixed"))
            self.assertFalse(s.authorize(s.p(path,valid=False),"fixed"))
            self.assertFalse(s.authorize(s.p(path,tenant=False),"fixed"))
        self.assertFalse(s.authorize(s.p("api",issued=False),"fixed"))
    def test_effective_entitlement(self):
        for c,expected in [(s.b(True,False),0),(s.b(False,True),800),
                           (s.b(True,True,False),0),(s.b(True,True,True,True),0)]:
            self.assertEqual(s.addon_charge(c,"fixed"),expected)
            self.assertEqual(s.billing_rule(c,"current"),expected)
        self.assertEqual(s.addon_charge(s.b(False,True),"partial"),0)
        self.assertEqual(s.billing_rule(s.b(True,False),"historical"),800)
    def test_deletion_copies_and_hold(self):
        for store in s.STORES:
            for hold in (False,True):
                expected=store=="restricted-archive" and hold
                c=s.d(store,hold=hold)
                self.assertEqual(s.retain_copy(c,"fixed"),expected)
                self.assertEqual(s.privacy_rule(c,"current"),expected)
            self.assertTrue(s.retain_copy(s.d(store,deleted=False),"fixed"))
            self.assertFalse(s.retain_copy(s.d(store,hold=True,exists=False),"fixed"))
        self.assertFalse(s.retain_copy(s.d("restricted-archive",hold=True),"unsafe"))
    def test_duplicate_and_distinct_equal_refunds(self):
        one=s.r(s.event("A",1500),s.event("A",1500,"payments"))
        two=s.r(s.event("A",1500),s.event("B",1500,"payments"))
        self.assertEqual(s.net_sales(one,"fixed"),8500)
        self.assertEqual(s.net_sales(two,"fixed"),7000)
        self.assertEqual(s.net_sales(one,"current"),7000)
        self.assertEqual(s.net_sales(two,"partial"),8500)
        self.assertEqual(s.report_rule(one,"current"),8500)
        self.assertEqual(s.report_rule(two,"current"),7000)
    def test_revision_and_event_order(self):
        c=s.r(s.event("A",1000),s.event("A",2000,"payments",2),s.event("B",1500))
        for seq in itertools.permutations(c["events"]):
            data={**c,"events":list(seq)}
            self.assertEqual(s.net_sales(data,"fixed"),6500)
            self.assertEqual(s.report_rule(data,"current"),6500)
        void=s.r(s.event("A",1000),s.event("A",1000,"payments",2,"voided"))
        self.assertEqual(s.net_sales(void,"fixed"),10000)
        self.assertEqual(s.report_rule(void,"current"),10000)
    def test_original_tests_keep_their_meaning_under_all_policies(self):
        for key in s.META:
            _, rule = s.FUNCTIONS[key]
            for item in s.CASES[key]:
                if item["existing"]:
                    self.assertEqual(len({rule(item["input"],p) for p in s.POLICIES}),1,
                                     (key,item["label"]))
    def test_conflicting_refund_revisions_rejected_in_either_order(self):
        amount_conflict=(s.event("A",1000),s.event("A",2000,"payments"))
        status_conflict=(s.event("A",1000),s.event("A",1000,"payments",status="voided"))
        for events in (amount_conflict,status_conflict):
            for order in itertools.permutations(events):
                for v in s.VARIANTS:
                    with self.assertRaisesRegex(ValueError,"Conflicting refund"):
                        s.net_sales(s.r(*order),v)
                for p in s.POLICIES:
                    with self.assertRaisesRegex(ValueError,"Conflicting refund"):
                        s.report_rule(s.r(*order),p)
        identical=s.r(s.event("A",1000),s.event("A",1000,"payments"))
        self.assertEqual(s.net_sales(identical,"fixed"),9000)
        self.assertEqual(s.report_rule(identical,"current"),9000)
    def test_latest_nonsettled_revision_excludes_earlier_settled_amount(self):
        for status in ('pending','voided'):
            case=s.r(s.event("A",1000),s.event("A",2000,"ledger",2,status))
            for p in s.POLICIES:
                self.assertEqual(s.report_rule(case,p),10000)
            self.assertEqual(s.net_sales(case,"fixed"),10000)
    def test_invalid_user_selections(self):
        for k,v,p in (("none","fixed","current"),("permissions","unknown","current"),
                      ("permissions","fixed","unknown")):
            with self.assertRaises(ValueError):
                s.assess(k,v,p)
        root=Path(__file__).parent
        for arg in ('--scenario','--version','--policy'):
            proc=subprocess.run([sys.executable,"-B","scenarios.py",arg,"unknown"],
                                cwd=root,capture_output=True,text=True)
            self.assertEqual(proc.returncode,2)
    def test_cli_parity_all_settings(self):
        root=Path(__file__).parent
        for k,v,p in itertools.product(s.META,s.VARIANTS,s.POLICIES):
            proc=subprocess.run([sys.executable,"-B","scenarios.py","--scenario",k,"--version",v,"--policy",p,"--json"],
                                cwd=root,capture_output=True,text=True)
            expected=s.assess(k,v,p)
            self.assertEqual(proc.returncode,int(any(not r["passed"] for r in expected)))
            self.assertEqual(json.loads(proc.stdout),expected)

if __name__=="__main__":unittest.main(verbosity=2)
