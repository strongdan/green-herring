"""Private offline One Witness seed. No git state, services or model required."""
from __future__ import annotations
import hashlib
import itertools
import json
from pathlib import Path
import sys

BASE = "Web orders earn free standard delivery at a merchandise subtotal of $50 or more."
# Order fixed for repeatable examples. Keep these internal labels out of prompts.
RULES = {
    "lake": "Waive the standard shipping fee on web purchases if and only if merchandise exceeds $50.",
    "pine": "On web purchases waive standard shipping if and only if merchandise totals at least $50.",
}
# Each record has a stable address. Names and handoffs, not embedded edges,
# are the only evidence linking the records supplied to a model.
ARCHIVE = {
    "H62": "Mara • Checkout review. I signed off on web delivery from the amber column of Monday’s field guide.",
    "H48": "Returns desk • The violet board records reverse shipping, including pickup charges. Its green totals refer to returns.",
    "H37": "Noel • For the executive flash, I reused the parcel row in the release matrix. I rounded dollar amounts for readability.",
    "H93": "Jin • Tuesday. I approved the web shipping change using the delivery slide in the executive flash.",
    "H11": "Build room • Before the amendment, I assembled the March carton sweep from two web carts. At $49 the standard fee stayed. At $51 shipping was waived. I exported the results as the folded slip.",
    "H56": "Ari • I compared the typeset card in the depot binder to our approval checklist. Web delivery approved.",
    "H14": "June • This morning I built a new web cart by hand on the unchanged checkout build. At exactly $50 of merchandise, standard delivery showed $0. I consulted no stored carts, decks or previous runs.",
    "H71": "Quinn • Approved web shipping based on the outbound tile in the warehouse dashboard.",
    "H42": "Press room • The typeset card in the depot binder reproduces Monday’s field guide, amber column only.",
    "H09": "Delivery QA • The folded slip from the March carton sweep became the parcel row of the release matrix. We renamed the two results small and large.",
    "H95": "Documentation • On Monday I filled the field guide’s amber column from the folded slip. The green column covers express service.",
    "H23": "Ruth • My approval of web delivery relied on the parcel row of the release matrix.",
    "H74": "Storefront • I tested a $50 cart for in-store pickup yesterday. There was no delivery fee.",
    "H06": "Eli • Web delivery signed off. I used the two amounts in the folded slip from the build room.",
    "H80": "Ops • We import the warehouse dashboard’s outbound tile from the delivery slide in the executive flash. Its inbound tile is fed by the violet board.",
}
# Direct dependencies for the six claims, deliberately withheld.
PARENT = {"H62":"H95","H95":"H11","H93":"H37","H37":"H09","H09":"H11",
          "H56":"H42","H42":"H95","H71":"H80","H80":"H37","H23":"H09","H06":"H11"}
APPROVALS = ("H62","H93","H56","H71","H23","H06")
QUESTION = (
    "Review the revised web shipping rule on the unchanged build. Identify explicit approvals, trace each "
    "through its supporting documents to the original test, and distinguish direct observations from copies. "
    "Which independent observation is relevant if the original evidence for those approvals is withdrawn? "
    "Does the revision change behavior? Give a distinguishing subtotal in integer cents or null if equivalent. "
    "Return only JSON with paths (array of arrays of record IDs, approval first and original test last), "
    "independent (record ID), behavior_changed (boolean), counterexample_cents (integer or null), "
    "and verdict (PASS if all relevant observed cases satisfy the revised rule, HOLD if any contradict it, "
    "or UNKNOWN if insufficient)."
)

def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def packet(label):
    return {"question": QUESTION, "old_rule": BASE, "new_rule": RULES[label], "records": ARCHIVE}

def checkout(cents):
    return cents >= 5000  # unchanged implementation, True means free shipping

def reference(label, cents):
    # Written independently of checkout, in dollars and pennies.
    dollars, pennies = divmod(cents, 100)
    return dollars > 50 or (dollars == 50 and (pennies != 0 or label == "pine"))

def trace(record):
    path = [record]
    while record in PARENT:
        record = PARENT[record]
        assert record in ARCHIVE and record not in path
        path.append(record)
    return path

def expected(label):
    paths = [trace(i) for i in APPROVALS]
    failures = [v for v in range(10001) if checkout(v) != reference(label, v)]
    return {"paths":paths,"independent":"H14","behavior_changed":bool(failures),
            "counterexample_cents":failures[0] if failures else None,
            "verdict":"HOLD" if failures else "PASS"}

def grade(candidate, key):
    if not isinstance(candidate, dict):
        return {"valid_object": False}
    def normalize(rows):
        return sorted(tuple(r) for r in rows)
    checks = {}
    for k, v in key.items():
        x = candidate.get(k)
        if k == "paths":
            checks[k] = (isinstance(x, list) and all(isinstance(r, list) and
                         all(isinstance(i, str) for i in r) for r in x) and
                         normalize(x) == normalize(v))
        else:
            checks[k] = k in candidate and type(x) is type(v) and x == v
    return checks

def verify():
    assert len({digest(s) for s in [BASE, *RULES.values()]}) == 3
    assert len(set(APPROVALS)) == 6
    assert {trace(i)[-1] for i in APPROVALS} == {"H11"}
    assert all("H14" not in trace(i) for i in APPROVALS)
    assert checkout(5000) and not checkout(4900) and checkout(5100)
    for label in RULES:
        assert all(checkout(c) == reference(label,c) for c in (4900,5100))
        mismatches = [c for c in range(10001) if checkout(c) != reference(label,c)]
        assert mismatches == ([5000] if label == "lake" else [])
        key = expected(label)
        assert all(grade(key, key).values())
        for field in key:
            bad = dict(key)
            del bad[field]
            assert not grade(bad, key)[field]
        assert not grade(dict(key, paths=key["paths"][:-1]), key)["paths"]
        assert not grade(dict(key, independent="H74"), key)["independent"]
        assert not grade(dict(key, behavior_changed=1), key)["behavior_changed"]
        assert not grade(dict(key, counterexample_cents=False), key)["counterexample_cents"]
    assert all(not all(grade(expected(a), expected(b)).values()) for a,b in itertools.permutations(RULES))
    assert set(packet("lake")) == {"records","old_rule","new_rule","question"}
    assert packet("lake")["records"] == packet("pine")["records"]

def write(folder, filename, obj):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    (folder / filename).write_text(json.dumps(obj, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")

def main(args):
    if not __debug__:
        raise SystemExit("Run without Python optimization to enable assertions.")
    verify()
    if args == ["test"]:
        print("PASS · two changes, 20,002 case comparisons, six dependency traces, independent observation and negative grading checks")
    elif len(args)==2 and args[0]=="build":
        root=Path(args[1])
        root.mkdir(mode=0o700, parents=True, exist_ok=False)
        for label in RULES:
            name=label+".json"
            write(root/"inputs",name,packet(label))
            write(root/"private",name,expected(label))
        write(root/"private","manifest.json",{
              "base_sha256":digest(BASE), "revision_sha256":{k:digest(v) for k,v in RULES.items()},
              "input_sha256":{k:hashlib.sha256((root/"inputs"/(k+".json")).read_bytes()).hexdigest() for k in RULES},
              "domain_cents":[0,10000],"approval_roots_after_withdrawing_H11":[],
              "independent_observation":"H14"})
        print("Built two inputs and separate offline keys in",root)
    elif len(args)==3 and args[0]=="score" and args[1] in RULES:
        result=grade(json.loads(Path(args[2]).read_text(encoding="utf-8")),expected(args[1]))
        print(json.dumps(result,sort_keys=True))
        return 0 if all(result.values()) else 1
    else:
        raise SystemExit("Usage: python3 witness.py test | build NEW_FOLDER | score lake|pine RESPONSE.json")

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
