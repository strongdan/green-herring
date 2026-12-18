"""Pairing, malformed outputs and false success controls, entirely local."""
import itertools
import json
import comparison as c
import study as s

if not __debug__:
    raise SystemExit("Disable optimization")
live, offline = c.report().values()
assert sum(live["counts"].values())==4
assert live["complete_pairs"] == 4-live["counts"]["incomplete"]
assert offline["complete_pairs"] == offline["counts"]["both"] == 4
assert all(v["scored"] <= 4 and v["exact"] <= v["scored"] for v in live["arms"].values())
for arm in offline["arms"].values():
    assert arm["scored"] == arm["exact"] == 4 and set(arm["fields"].values()) == {4}
for code in s.ORDER:
    key = c.parse((s.ROOT / f"frozen/truth/{code[0]}.json").read_bytes())["key"]
    raw = json.dumps(key)
    for broken in ("", raw+raw, "[]", "null", "NaN", raw[:-1], "Here: "+raw,
                   '{"roots":[],'+raw[1:], "["*2000+"]"*2000, '{"a":Infinity}'):
        assert c.score(code, "response", broken)["exact"] is False
    for reason in ("refusal", "truncated"):
        assert c.score(code, reason, raw)["exact"] is False
    for reason in ("transport error", "pending", "not attempted"):
        result = c.score(code, reason)
        assert result["exact"] is None and set(result["fields"].values()) == {None}
    for field in key:
        partial = c.score(code, "response", json.dumps({**key, field: {}}))
        assert not partial["exact"] and not partial["fields"][field]
    assert c.score(code, "response", json.dumps({**key,"paths":key["paths"][::-1]}))["exact"]
    rows = offline["requests"].copy()
    rows[code] = c.score(code, "transport error")
    assert c.summarize(rows)["complete_pairs"] == 3
for a,b in itertools.product((True,False,None),repeat=2):
    rows = offline["requests"].copy()
    for arm,outcome in (("full",a),("retrieved",b)):
        code = "a-"+arm
        if outcome is not True:
            rows[code] = c.score(code,"refusal" if outcome is False else "transport error")
    report = c.summarize(rows)
    expected = {(True, True):"both",(False, False):"neither",
                (True, False):"full only",(False, True):"retrieved only"}
    assert report["pairs"]["a"] == expected.get((a,b),"incomplete")
    assert sum(report["counts"].values()) == 4
for bad in ({},dict(reversed(list(rows.items()))),{**rows,"unexpected":{}}):
    try:
        c.summarize(bad)
    except ValueError:
        continue
    else:
        raise AssertionError("Accepted incorrect request order or set")
# The run uses a distinct committed generation allowance, not altered frozen inputs.
import copy
ledger=c.parse(((s.ROOT/"trial-status.json") if (s.ROOT/"trial-status.json").exists() else (s.ROOT/"ledger.json")).read_bytes())
for tamper in ("cap","request_sha256","prompt_sha256","request_bytes"):
    bad=copy.deepcopy(ledger)
    if tamper=="cap": bad["cap"]=2048
    else:
        row=bad["requests"][0]
        row[tamper]=("0"*64 if tamper.endswith("sha256") else row[tamper]+1)
    try: c.checked_report(bad,32768)
    except ValueError: pass
    else: raise AssertionError("Accepted tampered rerun "+tamper)
assert c.checked_report(c.parse((s.ROOT/"first-trial-status.json").read_bytes()),2048)==c.parse((s.ROOT/"first-trial-comparison.json").read_bytes())
print("PASS · 8 envelopes, 9 pair states, 3 request set/order controls, 4 altered rerun commitments, preserved first trial")
