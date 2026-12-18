"""Verify replay against independent locked truth and exercise failure modes."""
import json
import study as s
import replay
import witness as w

def run():
    if not __debug__:
        raise SystemExit("No optimized Python")
    s.verify()
    domain=range(10001)
    assert [c for c in domain if w.checkout(c)!=w.reference("lake",c)]==[5000]
    assert all(w.checkout(c)==w.reference("pine",c) for c in domain)
    for c in [0,4900,4999,5000,5001,5100,10000]:
        print(c,w.checkout(c),w.reference("pine",c),w.reference("lake",c))
    for code in s.ORDER:
        raw=(s.ROOT/"frozen/inputs"/(code+".json")).read_bytes()
        a=replay.read(raw)
        truth=json.loads((s.ROOT/"frozen/truth"/(code[0]+".json")).read_bytes())
        def passed(obj):
            return all(s.grade(obj,**truth).values())
        assert passed(a)
        for k in a:
            assert not passed({i:v for i,v in a.items() if i!=k})
        assert not passed(dict(a,extra=True))
        assert not passed(dict(a,paths=[p[::-1] for p in a["paths"]]))
        assert not passed(dict(a,paths=a["paths"]+[a["paths"][0]]))
        assert not passed(dict(a,roots=a["roots"]*2))
        assert not passed(dict(a,remaining_tests=[]))
        assert not passed(dict(a,behavior_changed=int(a["behavior_changed"])))
        for c in (True,5000.0,4999,5001,-1,10001):
            assert not passed(dict(a,counterexample_cents=c))
        if code[0] in "bd":
            assert len(a["roots"])==2 and len(a["remaining_approvals"])==1
            assert not passed(dict(a,roots=a["roots"][:1],remaining_approvals=[]))
        else:
            assert len(a["roots"])==1 and not a["remaining_approvals"]
        print(code,"synthetic replay PASS",len(a["paths"]),len(a["roots"]),a["verdict"])
    try:
        json.loads('{"a":1,"a":2}',object_pairs_hook=s.unique)
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate accepted")

if __name__=="__main__":
    run()
