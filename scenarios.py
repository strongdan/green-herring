"""Green Herring's synthetic, executable requirement checks.

No live systems, arbitrary-code execution, model calls or real user data.
Each implementation is intentionally bounded to the example's input domain.
The oracle is independent of the implementation student selects.
"""
from __future__ import annotations
import argparse, inspect, itertools, json
from dataclasses import dataclass, asdict

PATHS=("login","session","api","export-job")
STORES=("profile","cache","search","export","restricted-archive")
VARIANTS=("current","partial","fixed","unsafe")
POLICIES=("current","reworded","historical")
B=(False,True)

# The code being reviewed. Keep these independent of the requirement oracle.
def authorize(case, version):
    if version == "unsafe":
        return False
    if not case["valid"] or not case["tenant"]:
        return False
    if case["path"] == "login":
        return case["grant"]
    if not case["issued"]:
        return False
    if version == "fixed" or (version == "partial" and case["path"] == "session"):
        return case["grant"]
    return True  # Old issued credentials still work.

def addon_charge(case, version):
    if version == "unsafe" or not case["used"] or case["posted"]:
        return 0
    if version == "fixed":
        premium = case["effective"]
    elif version == "partial":
        premium = case["opening"] and case["effective"]
    else:
        premium = case["opening"]
    return 800 if premium else 0

def retain_copy(case, version):
    if not case["exists"]:
        return False
    if not case["deleted"]:
        return True
    if version == "unsafe":
        return False
    if version == "fixed":
        return case["store"] == "restricted-archive" and case["hold"]
    if version == "partial":
        return case["store"] not in ("profile","cache","search")
    return case["store"] != "profile"

def check_refund_revisions(events):
    """Same ID and revision must describe one event, not conflicting payloads."""
    seen = {}
    for e in events:
        key = (e["id"], e["revision"])
        payload = (e["amount"], e["status"])
        if key in seen and seen[key] != payload:
            raise ValueError("Conflicting refund records for the same ID and revision")
        seen[key] = payload

def net_sales(case, version):
    events = case["events"]
    check_refund_revisions(events)
    if version == "unsafe":
        return case["sales"]
    if version == "fixed":
        latest = {}
        for event in events:
            key = event["id"]
            if key not in latest or event["revision"] > latest[key]["revision"]:
                latest[key] = event
        refunds = [e["amount"] for e in latest.values() if e["status"] == "settled"]
    else:
        refunds = [e["amount"] for e in events if e["status"] == "settled"]
        if version == "partial":
            refunds = set(refunds)  # Incorrect: two different refunds may have equal amounts.
    return case["sales"] - sum(refunds)

# Independent rule evaluator: explicitly enumerated admissible states, not
# branches copied from the implementation. Historical is a real rule change;
# reworded uses the identical semantics.
def permission_rule(c, policy):
    permitted = {("login",True,False,True,True)}
    for path in PATHS[1:]:
        permitted.add((path,True,True,True,True))
        if policy == "historical":
            permitted.add((path,False,True,True,True))
    return (c["path"],c["grant"],c["issued"],c["valid"],c["tenant"]) in permitted

def billing_rule(c, policy):
    allowed = {(True,True,False)}
    entitled = c["opening"] if policy=="historical" else c["effective"]
    return 800 * int((entitled,c["used"],c["posted"]) in allowed)

def privacy_rule(c, policy):
    if policy == "historical":
        removed = {"profile"} if c["deleted"] else set()
    else:
        removed = set(STORES) if c["deleted"] else set()
        if c["hold"]:
            removed.discard("restricted-archive")
    return c["exists"] and c["store"] not in removed

def report_rule(c, policy):
    check_refund_revisions(c["events"])
    eligible = [e for e in c["events"] if policy!="historical" or e["source"]=="ledger"]
    # Rule: one finalized adjustment per refund ID, using its highest revision.
    total = 0
    for id in {e["id"] for e in eligible}:
        history = [e for e in eligible if e["id"]==id]
        newest = sorted(history,key=lambda e:e["revision"])[-1]
        if newest["status"]=="settled":
            total += newest["amount"]
    return c["sales"]-total

def p(path,grant=True,issued=True,valid=True,tenant=True):
    return dict(path=path,grant=grant,issued=False if path=="login" else issued,valid=valid,tenant=tenant)
def b(opening,effective,used=True,posted=False):
    return dict(opening=opening,effective=effective,used=used,posted=posted)
def d(store,deleted=True,hold=False,exists=True):
    return dict(store=store,deleted=deleted,hold=hold,exists=exists)
def event(id,amount,source="ledger",revision=1,status="settled"):
    return dict(id=id,amount=amount,source=source,revision=revision,status=status)
def r(*events):
    return dict(sales=10000,events=list(events))

def uniq(inputs):
    seen=set();out=[]
    for c in inputs:
        k=json.dumps(c,sort_keys=True)
        if k not in seen:
            seen.add(k);out.append(c)
    return out

# Named cases appear first in the demo; the generated domain also includes
# every combination of the specified Boolean input fields. Financial reporting
# includes a fixed suite plus systematic event combinations, not exhaustive.
def build_cases():
    permission=[
        ("New login after suspension",p("login",False),True),
        ("Existing web session after suspension",p("session",False),False),
        ("Issued API token after suspension",p("api",False),False),
        ("Queued export executes after suspension",p("export-job",False),False),
        ("Legitimate active session",p("session"),True),
        ("Expired token",p("api",valid=False),True),
        ("Token scoped to another tenant",p("api",tenant=False),True),
        ("Token issued without permission",p("api",issued=False),True),
        ("New login with active grant",p("login"),True),
    ]
    billing=[
        ("Premium add-on after downgrade",b(True,False),False),
        ("Premium add-on after upgrade",b(False,True),False),
        ("Premium account with usage",b(True,True),True),
        ("Basic account",b(False,False),True),
        ("No add-on usage",b(True,True,False),True),
        ("Charge already posted",b(True,True,True,True),True),
    ]
    privacy=[
        ("Deleted profile",d("profile"),True),
        ("Deleted account in cached copy",d("cache"),False),
        ("Deleted account in search index",d("search"),False),
        ("Deleted account in generated export",d("export"),False),
        ("Restricted archive, active hold",d("restricted-archive",hold=True),False),
        ("Restricted archive, no hold",d("restricted-archive"),False),
        ("Active account remains",d("profile",deleted=False),True),
        ("No copy exists",d("export",exists=False),True)
    ]
    reporting=[
        ("Single settled refund",r(event("R1",2000)),True),
        ("Same refund in two feeds",r(event("R1",2000),event("R1",2000,"payments")),False),
        ("Two distinct equal refunds",r(event("R1",2000),event("R2",2000)),False),
        ("Refund amount corrected",r(event("R1",1000),event("R1",2000,"payments",2)),False),
        ("Settled refund later voided",r(event("R1",2000),event("R1",2000,"payments",2,"voided")),False),
        ("Payment-feed-only settled refund",r(event("R1",2000,"payments")),False),
        ("Two distinct refunds",r(event("R1",1000),event("R2",2000)),True),
        ("Pending refund",r(event("R1",2000,status="pending")),True),
        ("No refund",r(),True)
    ]
    genp=[p("login",grant,False,valid,tenant) for grant,valid,tenant in itertools.product(B,repeat=3)]
    genp += [p(path,grant,issued,valid,tenant) for path,grant,issued,valid,tenant in itertools.product(PATHS[1:],B,B,B,B)]
    genb=[b(*args) for args in itertools.product(B,repeat=4)]
    gend=[d(*args) for args in itertools.product(STORES,B,B,B)]
    genr=[]
    for amount,other,status,source in itertools.product((1000,2000),(1000,2000),("pending","settled","voided"),("ledger","payments")):
        genr.extend([r(event("R1",amount),event("R1",amount,"payments")),
                     r(event("R1",amount),event("R2",other,source,status=status)),
                     r(event("R1",amount),event("R1",other,source,2,status)),
                     r(event("R1",amount),event("R1",other,source,2,status),event("R2",other))])
    def combine(named,generated):
        known={json.dumps(c,sort_keys=True) for _,c,_ in named}
        return [dict(label=label,input=c,existing=existing,show=True) for label,c,existing in named]+[
            dict(label=f"Generated case {i+1}",input=c,existing=False,show=False)
            for i,c in enumerate(uniq(generated)) if json.dumps(c,sort_keys=True) not in known]
    return dict(permissions=combine(permission,genp),billing=combine(billing,genb),
                privacy=combine(privacy,gend),reporting=combine(reporting,genr))

META={
 "permissions":{
  "name":"Access & permissions","question":"Permission revocation",
  "description":"In the original code, login checks the current grant. Existing sessions, API tokens and queued exports do not.",
  "rules":{"current":"After suspension, deny new logins and every existing access path immediately. Valid, correctly scoped credentials also need a current grant.",
           "reworded":"If an account loses its grant, deny access at login, session use, API use and export execution. Credentials must be valid and scoped to the tenant.",
           "historical":"Earlier rule: new logins check the current grant. Valid, correctly scoped credentials issued with permission can work until they expire."},
  "sources":[["AC-03","Original authentication ticket","The first release checked permission at login."],["AC-17","Security requirement","Revoking a grant must deny access immediately across existing sessions and API credentials."],["AC-31","Background worker note","Queued exports must check the account's current grant at execution, not at submission."],["AC-42","Wording-only clarification","Current grant is required on every access path. Validity and tenant scope still apply."]],
  "variants":{"current":"Current: cached grant","partial":"Partial fix: sessions only","fixed":"Fix: recheck every path","unsafe":"Negative control: deny all"},
  "format":"access","risk":"Old credentials can still expose data after suspension."},
 "billing":{
  "name":"Subscription billing","question":"Subscription add-on billing",
  "description":"The invoice job uses the plan at period opening, not the plan effective on the service day.",
  "rules":{"current":"Charge $8 for a used, unposted premium add-on only if the plan effective on the service day is premium.",
           "reworded":"Charge $8 for actual add-on use on a day when the premium plan was effective, provided the charge has not already been posted.",
           "historical":"Earlier rule: charge $8 for actual, unposted add-on use if the plan was premium at the start of the billing period."},
  "sources":[["BL-04","Original invoice job","The invoice read the plan at period opening."],["BL-19","Plan-change decision","Upgrades and downgrades take effect on the recorded service day."],["BL-28","Billing integration","A posted charge must not be posted again. No usage means no charge."],["BL-35","Wording-only clarification","Use the effective plan rather than the opening snapshot."]],
  "variants":{"current":"Current: opening plan","partial":"Partial fix: downgrade only","fixed":"Fix: effective plan","unsafe":"Negative control: never charge"},
  "format":"money","risk":"Customers can be charged for time outside their premium entitlement."},
 "privacy":{
  "name":"Data deletion","question":"Account deletion",
  "description":"The delete endpoint removes the profile but not cached, indexed or exported copies. This fixture has a restricted-archive hold exception.",
  "rules":{"current":"On deletion, remove every existing copy except the restricted archive if an explicit hold applies. Preserve active accounts. Never create missing copies.",
           "reworded":"Keep active accounts and do not create missing copies. Erase all existing copies for a deleted account unless the copy is in the restricted archive under an active hold.",
           "historical":"Earlier prototype rule: remove only the primary profile on deletion. Preserve active accounts and never create missing copies. This is not a privacy recommendation."},
  "sources":[["DP-02","Original delete endpoint","The first version deleted the primary profile."],["DP-15","Export and index inventory","Account data is also copied into cache, search and generated exports."],["DP-27","Deletion requirement","Erase all ordinary copies. An explicit hold permits retention only in the restricted archive."],["DP-38","Wording-only clarification","An ordinary export is not the restricted archive."]],
  "variants":{"current":"Current: profile only","partial":"Partial fix: profile, cache, index","fixed":"Fix: all copies, honor hold","unsafe":"Negative control: erase held archive"},
  "format":"retention","risk":"Personal data remains in ordinary copies after deletion."},
 "reporting":{
  "name":"Refund reporting","question":"Refund reconciliation",
  "description":"The original report adds refunds from two feeds, including duplicates and superseded revisions. Each refund ID and revision must have a consistent amount and status.",
  "rules":{"current":"For each refund ID, use the highest revision from either feed. Subtract its amount from sales only if that revision is settled.",
           "reworded":"Net sales equal sales minus settled refunds, one per ID. Use the status and amount from the highest revision across both feeds.",
           "historical":"Earlier report: use only the ledger feed. For each refund ID, subtract its highest revision amount only if that revision is settled."},
  "sources":[["FR-05","Original ledger report","Monthly net sales previously read only the ledger."],["FR-18","New feed integration","Payment-feed refunds can duplicate ledger events. Stable refund IDs identify the same refund."],["FR-23","Correction protocol","The highest revision determines whether a refund is settled or voided and its amount."],["FR-39","Wording-only clarification","Equal refund amounts do not identify the same refund."]],
  "variants":{"current":"Current: sum every event","partial":"Partial fix: dedupe amounts","fixed":"Fix: latest refund ID","unsafe":"Negative control: ignore refunds"},
  "format":"money","risk":"Reported net sales can be understated or overstated."}
}
FUNCTIONS={"permissions":(authorize,permission_rule),"billing":(addon_charge,billing_rule),"privacy":(retain_copy,privacy_rule),"reporting":(net_sales,report_rule)}
CASES=build_cases()

def assess(scenario,version,policy):
    if scenario not in FUNCTIONS or version not in VARIANTS or policy not in POLICIES:
        raise ValueError("Unknown scenario, version or policy")
    code,rule=FUNCTIONS[scenario]
    result=[]
    for row in CASES[scenario]:
        data=row["input"];actual=code(data,version);expected=rule(data,policy)
        result.append(dict(**row,actual=actual,expected=expected,passed=actual==expected))
    return result

def fmt(scenario,value):
    mode=META[scenario]["format"]
    if mode=="access":return "Allow" if value else "Deny"
    if mode=="retention":return "Retain" if value else "Remove"
    return f"${value/100:,.2f}"

def payload():
    return {key:{**META[key],"cases":CASES[key],"code":(inspect.getsource(check_refund_revisions)+"\n" if key=="reporting" else "")+inspect.getsource(FUNCTIONS[key][0])}
            for key in META}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--scenario",choices=META,default="permissions")
    ap.add_argument("--version",choices=VARIANTS,default="current")
    ap.add_argument("--policy",choices=POLICIES,default="current")
    ap.add_argument("--json",action="store_true")
    a=ap.parse_args(); rows=assess(a.scenario,a.version,a.policy)
    misses=[row for row in rows if not row["passed"]]; old=[row for row in rows if row["existing"]]
    if a.json:
        print(json.dumps(rows,ensure_ascii=False))
    else:
        print(f"{'HOLD' if misses else 'PASS'}: {len(rows)-len(misses)}/{len(rows)} checks match: existing suite {sum(row['passed'] for row in old)}/{len(old)}")
        print(META[a.scenario]["rules"][a.policy])
        for row in misses[:6]:
            print(f"{row['label']}: code {fmt(a.scenario,row['actual'])}, required {fmt(a.scenario,row['expected'])}")
            print(json.dumps(row["input"]))
    return int(bool(misses))
if __name__=="__main__":
    raise SystemExit(main())
