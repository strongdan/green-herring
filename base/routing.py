"""Compare planning and advisory contexts offline on the synthetic first attempts."""
import argparse
import json
from statistics import median

import comparison
import experiment


ROLES = {"savant": "planner", "snap": "advisor"}
ROUTES = {f"{model}-{mode}": (model, mode)
          for model in ROLES for mode in ("full", "short")}


def scorecard(case=None):
    if case is not None and case not in experiment.CASES:
        raise ValueError("Unknown task")
    data, _, digest = comparison.read_data()
    rows = comparison.evaluate(data)  # Validate every pair before filtering.
    scores = {}
    for name, (model, mode) in ROUTES.items():
        requests = {k: v[model] for k, v in data.items() if k.startswith(mode + "-")}
        group = [r for r in rows if r["trial"] in requests and (not case or r["case"] == case)]
        counts = comparison.totals(group)
        times = [r["seconds"] for r in requests.values() if "seconds" in r]
        unsupported = [r for r in group if r["expected"] == "abstain"]
        scores[name] = dict(
            model=experiment.MODELS[model], role=ROLES[model],
            requests=len(requests), max_records=max(r["records"] for r in requests.values()),
            median_seconds=median(times) if times else None, timed_requests=len(times),
            cost_cents=None, cost_per_verified_change_cents=None,
            correct=counts[model], decisions=counts["n"], supported=counts["supported"],
            unanswered=sum(r[model] == "unanswered" for r in group),
            unnecessary_abstentions=sum(r[model] == "abstain" and r["expected"] != "abstain"
                                        for r in group),
            unsupported_guesses=sum(r[model] in ("A", "B", "C") for r in unsupported),
            direct=counts["strict"] if model == "savant" else None,
            including_named=counts["verified"] if model == "savant" else None)
    return dict(case=case or "all", observations_sha256=digest, scores=scores)


def recommend(card, *, allow=None, local_only=False, max_records=None, budget_cents=None):
    allowed = set(ROUTES if allow is None else allow)
    if allowed.difference(ROUTES) or type(local_only) is not bool:
        raise ValueError("Invalid route or local-only policy")
    for limit in (max_records, budget_cents):
        if limit is not None and (type(limit) is not int or limit < 0):
            raise ValueError("Limits must be nonnegative integers")
    candidates = {"planner": [], "advisor": []}
    blocked = {}
    for name, score in card["scores"].items():
        reasons = []
        if local_only:
            reasons.append("external provider")
        if name not in allowed:
            reasons.append("outside allowlist")
        if max_records is not None and score["max_records"] > max_records:
            reasons.append("record limit exceeded")
        if budget_cents is not None:
            reasons.append("unknown cost under a hard budget")
        if score["direct"] == 0:
            reasons.append("no direct proof")
        if not score["correct"]:
            reasons.append("no correct choice")
        if reasons:
            blocked[name] = reasons
            continue
        # Matched trials have identical task denominators across context sizes.
        rank = (score["direct"] or 0, score["correct"], -score["max_records"])
        candidates[score["role"]].append((rank, name))
    planner = max(candidates["planner"])[1] if candidates["planner"] else None
    advisor = max(candidates["advisor"])[1] if planner and candidates["advisor"] else None
    return dict(card, planner=planner, advisor=advisor, blocked=blocked,
                policy=dict(allow=sorted(allowed), local_only=local_only,
                            max_records=max_records, budget_cents=budget_cents))


def show(report):
    print(f"Offline simulation · {report['case']} · first attempts · billed costs unknown")
    for name, row in report["scores"].items():
        print("{:13} {correct}/{decisions} choices".format(name, **row), end="")
        if row["role"] == "planner":
            print(" · {direct}/{supported} direct proofs · {including_named}/{supported}"
                  " including named examples".format(**row), end="")
        timing = f"{row['median_seconds']:.3f}s" if row["timed_requests"] else "unknown"
        print(" · {unanswered} unanswered · {max_records} rows max"
              " · median {} ({timed_requests}/{requests} timed)".format(timing, **row))
        if name in report["blocked"]:
            print("   Excluded · " + ", ".join(report["blocked"][name]))
    print("Rank by direct proofs for planners, then correct choices, then fewer records.")
    if report["planner"]:
        print("Planner ·", report["planner"], "   Advisor ·", report["advisor"] or "none")
    else:
        print("No eligible planner. Advice alone cannot supply a plan.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--case", choices=experiment.CASES)
    parser.add_argument("--allow", choices=ROUTES, action="append", help="Repeat for each permitted route")
    parser.add_argument("--local-only", action="store_true", help="Exclude both external models")
    parser.add_argument("--max-records", type=int, help="Handoff limit per request")
    parser.add_argument("--budget-cents", type=int, help="Exclude routes without a known spending bound")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = recommend(scorecard(args.case), allow=args.allow, local_only=args.local_only,
                           max_records=args.max_records, budget_cents=args.budget_cents)
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(report, sort_keys=True, allow_nan=False))
    else:
        show(report)
    return 0 if report["planner"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
