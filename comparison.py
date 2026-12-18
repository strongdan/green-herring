"""Strict offline paired accounting. No transport and no credential handling."""
import contextlib
import hashlib
import json
import sys

import judge
import replay
import study as s

FIELDS = ("schema", "paths", "roots", "remaining_tests", "remaining_approvals",
          "directive", "behavior_changed", "counterexample_cents", "execute", "verdict")
OUTCOMES = ("both", "neither", "full only", "retrieved only", "incomplete")


def reject_constant(_):
    raise ValueError("Non-JSON number")


def parse(raw):
    return json.loads(raw, object_pairs_hook=s.unique, parse_constant=reject_constant)


def score(code, status, raw=None):
    if code not in s.ORDER:
        raise ValueError("Unknown request")
    if status in ("not attempted", "transport error", "pending"):
        if raw is not None:
            raise ValueError("Unexpected answer")
        return dict(status=status, exact=None, fields=dict.fromkeys(FIELDS))
    if status not in ("response", "refusal", "truncated"):
        raise ValueError("Unknown disposition")
    checks = dict.fromkeys(FIELDS, False)
    if status == "response":
        if type(raw) is not str:
            raise ValueError("Expected original response text")
        key = parse((s.ROOT / f"frozen/truth/{code[0]}.json").read_bytes())
        try:
            answer = parse(raw)
        except (ValueError, RecursionError):
            status = "invalid JSON"
        else:
            checks.update(s.grade(answer, **key))
    return dict(status=status, exact=all(checks.values()), fields=checks)


def summarize(rows):
    if list(rows) != list(s.ORDER):
        raise ValueError("Require one row per frozen request in manifest order")
    pairs = {}
    for case, _, _ in s.CASES:
        a, b = (rows[case+"-"+arm]["exact"] for arm in ("full", "retrieved"))
        pairs[case] = ("incomplete" if None in (a, b) else "both" if a and b else
                       "full only" if a else "retrieved only" if b else "neither")
    counts = {k: list(pairs.values()).count(k) for k in OUTCOMES}
    complete = len(pairs) - counts["incomplete"]
    totals = {}
    for arm in ("full", "retrieved"):
        scored = [v for k, v in rows.items() if k.endswith("-"+arm) and v["exact"] is not None]
        totals[arm] = dict(scored=len(scored), exact=sum(v["exact"] for v in scored),
                           fields={k: sum(v["fields"][k] for v in scored) for k in FIELDS})
    return dict(complete_pairs=complete, pairs=pairs, counts=counts, arms=totals, requests=rows)


def checked_report(ledger, cap):
    manifest = parse((s.ROOT / "frozen/manifest.json").read_bytes())
    if cap not in (2048,32768) or ledger.get("cap",2048)!=cap:
        raise ValueError("Unexpected generation cap")
    revised = parse((s.ROOT / "rerun-manifest.json").read_bytes()) if cap==32768 else None
    if revised is not None and (revised["cap"]!=cap or revised["order"]!=manifest["order"] or set(revised["requests"])!=set(manifest["order"])):
        raise ValueError("Incorrect rerun manifest")
    if (ledger["model"] != s.MODEL or [r["id"] for r in ledger["requests"]] != manifest["order"]
            or type(ledger["attempts"]) is not int or not 0 <= ledger["attempts"] <= 8
            or type(ledger["protocol_started"]) is not bool):
        raise ValueError("Invalid frozen trial ledger")
    attempted = sum(r["status"] != "not attempted" for r in ledger["requests"])
    if (attempted != ledger["attempts"] or bool(attempted) != ledger["protocol_started"]
            or any(r["status"]=="not attempted" for r in ledger["requests"][:attempted])):
        raise ValueError("Invalid attempt order or count")
    live, scripted = {}, {}
    for entry in ledger["requests"]:
        code = entry["id"]
        if any(entry[k] != v for k,v in manifest["requests"][code].items()):
            raise ValueError("Ledger differs from frozen study")
        raw = (s.ROOT / f"frozen/inputs/{code}.json").read_bytes()
        if revised is not None:
            x=parse(raw)
            if x["max_tokens"]!=2048: raise ValueError("Frozen request altered")
            x["max_tokens"]=cap
            body=json.dumps(x,ensure_ascii=False,separators=(",",":")).encode()
            if raw.count(b'"max_tokens":2048')!=1 or body!=raw.replace(b'"max_tokens":2048',b'"max_tokens":32768'):
                raise ValueError("Unexpected request byte delta")
            expected=dict(request_sha256=hashlib.sha256(body).hexdigest(),request_bytes=len(body))
            if revised["requests"][code]!=expected or any(entry[k]!=v for k,v in expected.items()):
                raise ValueError("Rerun differs from precommitted request")
        if entry["status"] in ("response", "refusal", "truncated"):
            usage=entry["usage"]
            if (entry.get("model") != s.MODEL or type(usage["completion_tokens"]) is not int
                    or not 0 <= usage["completion_tokens"] <= cap
                    or type(usage["prompt_tokens"]) is not int or not 0 < usage["prompt_tokens"] < 4000000):
                raise ValueError("Unverified model or usage")
        live[code] = score(code, entry["status"], entry.get("answer"))
        scripted[code] = score(code, "response", json.dumps(replay.read(raw)))
    return {"live_checkout": summarize(live),
            "offline_fixture_script_no_model": summarize(scripted)}


def report():
    with contextlib.redirect_stdout(sys.stderr):
        judge.validate()
    status = s.ROOT / "trial-status.json"
    private = s.ROOT / "ledger.json"
    if status.exists() == private.exists():
        raise ValueError("Expected exactly one current trial record")
    ledger = parse((status if status.exists() else private).read_bytes())
    first = checked_report(parse((s.ROOT/"first-trial-status.json").read_bytes()),2048)
    if first != parse((s.ROOT/"first-trial-comparison.json").read_bytes()):
        raise ValueError("First trial changed")
    return checked_report(ledger,32768)


if __name__ == "__main__":
    print(json.dumps(report(), indent=2))
