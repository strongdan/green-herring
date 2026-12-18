"""One offline replay per transit case, using only locked local candidates."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
CASES = ("missing", "midnight", "reroute")


def load():
    # Call judge.validate() before loading the preserved modules.
    sys.path.insert(0, str(ROOT / "base"))
    try:
        import challenge
        import probe_review
        import bench
    finally:
        sys.path.pop(0)
    capture = json.loads((ROOT / "base/workflow-capture.json").read_bytes())
    _, archive, visible = challenge.build("full", seed=capture["seed"], switched=capture["switched"])
    rows = [r for r in archive["records"] if r["id"] in visible]
    raw = json.dumps(rows, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    if (capture["switched"] is not False or len(rows) != 1536 or
            len(visible) != capture["savant"]["records"] or
            hashlib.sha256(raw).hexdigest() != capture["archive_sha256"]):
        raise ValueError("Recorded archive mismatch")
    return capture, archive, visible, bench, probe_review


def replay(context, case, choice=None, *, plan_override=None):
    capture, archive, visible, bench, grader = context
    original = capture["savant"]["answer"][case]
    plan = original if plan_override is None else plan_override
    choice = plan["patch"] if choice is None else choice
    grade = grader.grade(archive, visible, False, case, dict(plan, patch=choice))
    if not grade["citations"] or len(grade["probes"]) != 1:
        raise ValueError("Invalid citations or example")
    row = bench.evaluate(case, choice, plan["probe"])
    candidate = bench._CASES[case][3][choice][1]
    failures = []
    for name, args, wanted in bench._CONTROLS[case]:
        actual = candidate(*args)
        if actual != wanted:
            failures.append(dict(name=name, args=args, actual=actual, required=wanted))
    if [f["name"] for f in failures] != [c["name"] for c in row["checks"] if not c["passed"]]:
        raise ValueError("Control mismatch")
    return dict(choice=choice, recorded=choice == original["patch"], diff=row["diff"],
                sample=row["after"], expected=row["expected"], before=row["before"],
                matched=row["repaired"], failures=failures, controls=len(row["checks"]),
                sweep=grade["sweep"], passed=grade["strict"] and grade["verified"])


def command(case, choice=None):
    context = load()
    result = replay(context, case, choice)
    plan = context[0]["savant"]["answer"][case]
    notes = {r["id"]: r["text"] for r in context[1]["records"]}
    print("Recorded Savant test ·", case, "· proposal", plan["patch"])
    for i in plan["ids"]:
        print(i, notes[i])
    print("Input", json.dumps(plan["probe"]))
    print("Checking", result["choice"], "(recorded)" if result["recorded"] else "(local alternative)")
    print(result["diff"])
    print("Original", result["before"], "· required", result["expected"], "· returned", result["sample"])
    for f in result["failures"]:
        print("Failed", f["name"], json.dumps(f["args"]), "· required", f["required"], "· returned", f["actual"])
    print("Controls passed", result["controls"]-len(result["failures"]), "of", result["controls"])
    print("Regression sweep", "passed" if result["sweep"] else "failed")
    print("PASS" if result["passed"] else "HOLD")
    return int(not result["passed"])
