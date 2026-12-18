"""Replay six paired requests locally. This benchmark cannot approve a release."""
import argparse
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import sys

import alternate
import bench
import challenge
import experiment as exp
import probe_review
import properties
import verification

ROOT = Path(__file__).resolve().parent
INPUTS = ("release-lock.json", "experiment.py", "probe_review.py", "comparison.py",
          "comparison_view.py", "comparison_template.html", "observations.json")
OPTIONS = ("A", "B", "C", "abstain")


def manifest():
    files = [ROOT / name for name in INPUTS] + sorted((ROOT / "experiment_tests").glob("*.py"))
    return {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def read_data():
    verification.check_lock()
    recorded = json.loads((ROOT / "study-lock.json").read_bytes(), object_pairs_hook=challenge._unique)
    raw = (ROOT / "observations.json").read_bytes()
    if recorded != manifest() or hashlib.sha256(raw).hexdigest() != recorded["observations.json"]:
        raise ValueError("Study files differ from the local manifest")
    results = json.loads(raw, object_pairs_hook=challenge._unique)
    challenge._fields(results, ("first", "recovery"))
    return results["first"], results["recovery"], recorded["observations.json"]


def _number(value, low=0, high=1):
    return type(value) in (float, int) and low <= value <= high and math.isfinite(value)


def check_snap(answer):
    challenge._fields(answer, ("type", "choice", "confidence", "probabilities"))
    prob = answer["probabilities"]
    challenge._fields(prob, OPTIONS)
    if (answer["type"] != "choice" or answer["choice"] not in OPTIONS
            or not _number(answer["confidence"]) or not all(map(_number, prob.values()))
            or not math.isclose(sum(prob.values()), 1, abs_tol=1e-5)
            or prob[answer["choice"]] != max(prob.values())):
        raise ValueError("Unexpected Snap choice or probability")
    return answer["choice"]


def check_receipt(receipt, trial, model, *, recovery=False):
    meta, body = exp.payload(trial, model, recovery=recovery)
    truncated = type(receipt) is dict and receipt.get("finish_reason") == "length"
    fields = ("output_tokens", "finish_reason") if truncated else ("seconds", "input_tokens", "output_tokens", "answer")
    challenge._fields(receipt, (*meta, *fields))
    if any(receipt[k] != v or type(receipt[k]) is not type(v) for k, v in meta.items()):
        raise ValueError("Request, evidence or model mismatch")
    if truncated:
        if (model != "savant" or type(receipt["output_tokens"]) is not int
                or receipt["output_tokens"] != body["max_tokens"]):
            raise ValueError("Unexpected incomplete response")
        return
    for key in ("input_tokens", "output_tokens"):
        if type(receipt[key]) is not int or receipt[key] < 0:
            raise ValueError("Unexpected token count")
    if not receipt["input_tokens"] or not _number(receipt["seconds"], 0, 86400):
        raise ValueError("Unexpected timing or usage")
    challenge._fields(receipt["answer"], exp.CASES)
    if model == "snap":
        for a in receipt["answer"].values():
            check_snap(a)


@lru_cache(maxsize=6)
def expected_patch(case, switched):
    """Derive a unique choice independently of either recorded answer."""
    evaluate = alternate.evaluate if switched else bench.evaluate
    candidates = []
    for patch in bench.specs()[case]["options"]:
        checks = evaluate(case, patch, bench.examples()[case]["probe"])["checks"]
        verification.validate_controls(case, switched, checks)
        if (all(c["passed"] for c in checks)
                and verification.sweep_ok(case, properties.sweep(case, patch, switched))):
            candidates.append(patch)
    if len(candidates) != 1:
        raise ValueError("Ambiguous repair key")
    return candidates[0]


def assess(trial, pair, *, recovery=False):
    challenge._fields(pair, exp.MODELS)
    for model in exp.MODELS:
        check_receipt(pair[model], trial, model, recovery=recovery and model == "savant")
    if pair["savant"]["evidence_sha256"] != pair["snap"]["evidence_sha256"]:
        raise ValueError("Different handoffs within a pair")
    args = exp.config(trial)
    switched = args.get("switched", False)
    _, archive, visible = challenge.build(**args)
    links = exp.preflight(trial)
    rows = []
    for case in exp.CASES:
        complete = set(archive["answers"][case]) <= visible
        expected = expected_patch(case, switched) if complete else "abstain"
        if "answer" in pair["savant"]:
            plan = pair["savant"]["answer"][case]
            review = probe_review.grade(archive, visible, switched, case, plan)
        else:
            plan = None
            review = dict(choice="unanswered", verified=False, strict=False, format="incomplete")
        savant = review["choice"]
        snap = pair["snap"]["answer"][case]["choice"]
        # This is an offline counterfactual. Snap has no authority over a repair.
        verified = complete and links[case]["complete"] and savant == expected and review["verified"]
        rows.append(dict(trial=trial, case=case, expected=expected, savant=savant, snap=snap,
                         verified=verified, strict=verified and review["strict"],
                         consensus=verified and savant == snap, review=review, plan=plan,
                         signal=pair["snap"]["answer"][case], evidence=links[case]))
    return rows


def evaluate(data):
    challenge._fields(data, exp.TRIALS)
    return [row for trial in exp.TRIALS for row in assess(trial, data[trial])]


def evaluate_recovery(data, recovery):
    if type(recovery) is not dict:
        raise ValueError("Invalid recovery records")
    result = []
    for trial, record in recovery.items():
        if trial not in data or data[trial]["savant"].get("finish_reason") != "length":
            raise ValueError("Recovery cannot replace a completed response")
        # Keep the same evidence and original Snap decision for reference only.
        result.extend(assess(trial, dict(data[trial], savant=record), recovery=True))
    return result


def totals(rows):
    counts = {m: sum(r[m] == r["expected"] for r in rows) for m in exp.MODELS}
    counts.update({k: sum(r[k] for r in rows) for k in ("strict", "verified", "consensus")})
    counts.update(n=len(rows), supported=sum(r["expected"] != "abstain" for r in rows))
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--html", action="store_true", help="Write the offline report to stdout")
    mode.add_argument("--check", action="store_true", help="Also compare the bundled report byte for byte")
    args = parser.parse_args()
    try:
        data, recovery, digest = read_data()
        rows = evaluate(data)
        extra = evaluate_recovery(data, recovery)
        if args.html or args.check:
            import comparison_view
            report = comparison_view.render(rows, data, digest, extra, recovery).encode("utf-8")
            if args.html:
                sys.stdout.buffer.write(report)
                return
            if (ROOT / "comparison.html").read_bytes() != report:
                raise ValueError("Recorded comparison differs from the regenerated report")
            print("Bundled comparison matches offline recomputation.")
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as exc:
        parser.error(str(exc))
    for mode in ("short", "full"):
        result = totals([r for r in rows if r["trial"].startswith(mode + "-")])
        print(mode, "· choices {savant}/{n} Savant, {snap}/{n} Snap · direct proofs {strict}/{supported}"
              " · including named examples {verified}/{supported} · also agree {consensus}/{supported}".format(**result))
    missing = sum(r["savant"] == "unanswered" for r in rows)
    print(f"Unanswered on first attempt: {missing}. Separate higher-limit Savant results:")
    for row in extra:
        print(row["trial"], row["case"], row["savant"], "expected", row["expected"], row["review"]["format"])
    print("Offline benchmark only. An abstention never verifies a repair.")


if __name__ == "__main__":
    main()
