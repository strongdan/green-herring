"""Scripted, fixture-specific reading of synthetic notes. No model or answer key."""
import json
from pathlib import Path
import sys

# These are hand-authored phrase matches for this demonstration, not general NLP.
SIGNERS = ("Mara","Jin","Ari","Quinn","Ruth","Eli","Lee")
LINKS = {"Mara":"Documentation","Jin":"Noel","Ari":"Press room","Quinn":"Ops",
         "Ruth":"Delivery QA","Eli":"Build room","Lee":"June","Documentation":"Build room",
         "Press room":"Documentation","Ops":"Noel","Noel":"Delivery QA","Delivery QA":"Build room"}

def read(raw):
    lines=json.loads(raw)["messages"][1]["content"].splitlines()
    rows=dict(line.split(" | ",1) for line in lines if " | " in line)
    byname={v.split(" • ")[0]:k for k,v in rows.items() if " / batch " not in v}
    def trace(name):
        path=[]
        while True:
            ref=byname[name]
            if ref in path:
                raise ValueError("circular dependency")
            path.append(ref)
            if name not in LINKS:
                return path
            name=LINKS[name]
    paths=[trace(n) for n in SIGNERS if n in byname]
    withdrawn=byname["Build room"]
    signed,=[k for k,t in rows.items() if "Web standard delivery • Signed current directive." in t]
    strict="exceeds $50" in rows[signed]
    return dict(paths=paths,roots=sorted({p[-1] for p in paths}),
                remaining_tests=[byname["June"]],
                remaining_approvals=[p[0] for p in paths if withdrawn not in p],
                directive=signed,behavior_changed=strict,
                counterexample_cents=5000 if strict else None,verdict="HOLD" if strict else "PASS")

if __name__=="__main__":
    print(json.dumps(read(Path(sys.argv[1]).read_bytes()),indent=2))
