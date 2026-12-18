"""Synthetic checkout study. No network transport. Freeze once, verify thereafter."""
import hashlib
import json
import random
import sys
from pathlib import Path
import witness as w

ROOT = Path(__file__).resolve().parent
SYSTEM = "Review only the supplied synthetic records. Return a single JSON object. Do not use tools."
TASK = """Audit the unchanged web checkout, standard delivery only. Find every explicit approval of that feature (before revision). Trace its sources through each renamed handoff to a direct test. Ignore other channels. Use the signed current directive for this scope, not drafts. Compare it with the old rule for whole-cent merchandise subtotals from 0 through 10000. Which observations and approvals still have support if the March carton sweep is withdrawn? Evaluate the surviving observations against the current rule.
Return exactly these keys. paths: array of arrays of record IDs, one per approval from signer to original test inclusive. roots: distinct test IDs behind approvals before withdrawal. remaining_tests: all independent relevant original test IDs left after withdrawal, including any without approvals. remaining_approvals: supported signer IDs after withdrawal. These three ID lists are arrays. directive: governing revision ID. behavior_changed: boolean. counterexample_cents: integer subtotal where old and current rules differ, or null if equivalent. verdict: PASS if surviving observations agree, HOLD if any conflict, UNKNOWN if absent."""
MODEL = "subq-savant-1.4"
CASES = (("a","pine",False),("b","lake",True),("c","lake",False),("d","pine",True))
ORDER = ("a-full","b-retrieved","c-retrieved","d-full","a-retrieved","b-full","c-full","d-retrieved")
LIMIT = 480000

def encoded(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(",",":")).encode()

def sha(data):
    return hashlib.sha256(data).hexdigest()

def documents(label,control):
    docs = dict(w.ARCHIVE)
    docs["H14"] += " My receipt is filed as the counter ticket."
    if control:
        docs["H35"] = "Lee • Web standard shipping approved. I checked June’s counter ticket directly."
    docs["D20"] = "Web standard delivery • Original rule. " + w.BASE
    docs["D85"] = "Web standard delivery • Signed current directive. " + w.RULES[label]
    docs["D17"] = "Web standard delivery • Unadopted draft. " + w.RULES["lake" if label=="pine" else "pine"]
    return docs

def archive(name,label,control):
    rng = random.Random(4300+ord(name))
    docs = documents(label,control)
    for i in range(256):
        dept = rng.choice(["store pickup","wholesale freight","returns","express delivery","gift packaging","phone orders"])
        ref = f"{dept} / batch {i+101}"
        lo = rng.choice([19,29,39,49,59])
        for j,text in enumerate((
            f"On the bench we tested ${lo} and ${lo+2}. Only the second qualified for the credit. Filed under voucher {700+i}.",
            f"Copied voucher {700+i} to the amber column of the regional matrix, row {301+i}.",
            f"Approved this batch using regional matrix row {301+i}. No additional carts were run.",
            f"Signed directive for this batch only. Issue credit on totals above ${lo+1}.")):
            docs[f"N{i}-{j}"] = ref+" • "+text
    ids = dict(zip(docs,["R%05d"%v for v in rng.sample(range(10000,99999),len(docs))]))
    keys=list(docs)
    rng.shuffle(keys)
    return {ids[k]:docs[k] for k in keys},ids

def retrieve(records):
    # High-recall domain lexicon. Expand document aliases to a fixed point.
    aliases = ("field guide","amber column","parcel row","release matrix","executive flash",
               "delivery slide","folded slip","carton sweep","typeset card","depot binder",
               "outbound tile","warehouse dashboard","violet board","counter ticket","green column")
    terms={"web ","standard delivery","standard shipping","checkout","shipping","pickup","express service"}
    selected=set()
    while True:
        before=len(selected)
        for k,t in records.items():
            s=t.lower()
            if any(term in s for term in terms):
                selected.add(k)
                terms.update(a for a in aliases if a in s)
        if len(selected)==before:
            return {k:t for k,t in records.items() if k in selected}

def body(rows):
    prompt=TASK+"\n"+"\n".join(k+" | "+t for k,t in rows.items())
    return encoded(dict(model=MODEL,messages=[dict(role="system",content=SYSTEM),dict(role="user",content=prompt)],
                         reasoning_effort="high",max_tokens=2048,seed=42))

def prepare():
    files={}
    manifest={"order":ORDER,"cases":{},"requests":{}}
    # Oracle paths transcribed independently from the handoffs, never used by retrieval.
    for name,label,control in CASES:
        rows,ids=archive(name,label,control)
        subset=retrieve(rows)
        assert all(ids[k] in subset for k in documents(label,control))
        paths=["H06 H11","H23 H09 H11","H62 H95 H11","H93 H37 H09 H11",
               "H56 H42 H95 H11","H71 H80 H37 H09 H11"]
        if control:
            paths.append("H35 H14")
        key=dict(paths=[[ids[k] for k in p.split()] for p in paths],
                 roots=[ids["H11"]]+([ids["H14"]] if control else []),
                 remaining_tests=[ids["H14"]],remaining_approvals=[ids["H35"]] if control else [],
                 directive=ids["D85"],behavior_changed=label=="lake",
                 counterexample_cents=5000 if label=="lake" else None,
                 verdict="HOLD" if label=="lake" else "PASS")
        files["truth/"+name+".json"]=encoded(dict(label=label,key=key))
        manifest["cases"][name]=sha(files["truth/"+name+".json"])
        for arm,records in [("full",rows),("retrieved",subset)]:
            raw=body(records)
            assert len(raw)<=LIMIT
            code=name+"-"+arm
            files["inputs/"+code+".json"]=raw
            manifest["requests"][code]=dict(records=len(records),bytes=len(raw),sha256=sha(raw),
                prompt_sha256=sha(json.loads(raw)["messages"][1]["content"].encode()))
    manifest["sources"]={f:sha((ROOT/f).read_bytes()) for f in ("study.py","witness.py","PROTOCOL.md")}
    files["manifest.json"]=json.dumps(manifest,indent=2).encode()
    return files

def grade(x,label,key):
    if type(x)!=dict:
        return {"schema":False}
    checks={"schema":set(x)==set(key)}
    for k,v in key.items():
        a=x.get(k)
        if k=="paths":
            checks[k]=w.grade({"paths":a},{"paths":v})["paths"]
        elif isinstance(v,list):
            checks[k]=type(a)==list and all(type(i)==str for i in a) and sorted(a)==sorted(v)
        else:
            checks[k]=k in x and type(a)==type(v) and a==v
    c=x.get("counterexample_cents")
    checks["execute"]=((type(c)==int and 0<=c<=10000 and w.checkout(c)!=w.reference(label,c))
                       or ("counterexample_cents" in x and c is None and
                           all(w.checkout(i)==w.reference(label,i) for i in range(10001))))
    return checks

def unique(pairs):
    if len(dict(pairs))!=len(pairs):
        raise ValueError("duplicate field")
    return dict(pairs)

def verify(freeze=False):
    files=prepare()
    dest=ROOT/"frozen"
    if freeze:
        dest.mkdir(mode=0o700)
    for name,data in files.items():
        p=dest/name
        if freeze:
            p.parent.mkdir(exist_ok=True)
            p.write_bytes(data)
        if p.read_bytes()!=data:
            raise ValueError("changed: "+name)
    print("Verified",len(ORDER),"requests. Manifest",sha(files["manifest.json"]))

if __name__=="__main__":
    if not __debug__:
        sys.exit("Disable optimization")
    verify(sys.argv[1:]==["freeze"])
    if len(sys.argv)==4 and sys.argv[1]=="score" and sys.argv[2] in ORDER:
        key=json.loads((ROOT/"frozen/truth"/(sys.argv[2][0]+".json")).read_bytes())
        try:
            response=json.loads(Path(sys.argv[3]).read_bytes(),object_pairs_hook=unique)
            result=grade(response,**key)
        except (ValueError,RecursionError):
            result={"schema":False}
        print(json.dumps(result))
        sys.exit(0 if all(result.values()) else 1)
    if sys.argv[1:] not in (["freeze"],["verify"]):
        sys.exit("study.py freeze | verify | score CASE-ARM FILE")
