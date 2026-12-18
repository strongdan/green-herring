"""Build the offline walkthrough from the model captures, Git replay and synthetic trials."""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bench
import comparison
import context_pair
from examples import replay_patch
import history
import history_trial
import properties
import routing
import review_report
import repair_benchmark
import matched_trials
import workflow_demo


ROOT = Path(__file__).resolve().parent
TASKS = ("missing", "midnight", "reroute")


def linked(archive, ids):
    rows = {r["id"]: r for r in archive["records"]}
    return [rows[rid] for rid in ids]


def bulletins():
    """Resolve each view independently. Withholding must not leak the omitted text."""
    variants = []
    for options in ({}, {"flip": "window"}, {"withhold": "window"}):
        prompt, archive, visible = history_trial.build(**options)
        key = archive["answers"]["window"]
        ids = key["ids"]
        complete = set(ids) <= visible
        probe = dict(ids=ids, patch=key["patch"], input=[5, 7]) if complete else dict(abstain=True)
        result = history_trial._check("window", probe, key, visible, "withhold" in options)
        if not result["correct"]:
            raise ValueError("Invalid reference answer for the window exercise")
        rows = linked(archive, [rid for rid in ids if rid in visible])
        variants.append(dict(rows=rows, decision=result["decision"], seconds=result.get("proposed"),
                             records=len(visible)))
    original, flipped, removed = variants
    if ([v["seconds"] for v in variants] != [3, 5, None]
            or [v["records"] for v in variants] != [7168, 7168, 7167]
            or original["rows"][:-1] != flipped["rows"][:-1]
            or original["rows"][:-1] != removed["rows"]
            or original["rows"][-1]["id"] != flipped["rows"][-1]["id"]
            or "orders SWAP" not in original["rows"][-1]["text"]
            or "orders KEEP" not in flipped["rows"][-1]["text"]):
        raise ValueError("Review the window exercise against its source records")
    return variants


def comparison_view():
    data, recovery, _ = comparison.read_data()
    rows = comparison.evaluate(data)
    extra = comparison.evaluate_recovery(data, recovery)

    def missing_rule(group, trial):
        return next(row for row in group if row["case"] == "midnight" and row["trial"] == trial)

    if (missing_rule(extra, "short-withheld")["savant"] != "B"
            or missing_rule(rows, "short-withheld")["snap"] != "B"
            or missing_rule(rows, "full-withheld")["savant"] != "abstain"):
        raise ValueError("Expected the school calendar comparison")
    card = routing.scorecard()
    routes = [routing.recommend(card, **policy) for policy in ({}, {"max_records": 12}, {"local_only": True})]
    split = {}
    for view in ("short", "full"):
        subset = [r for r in rows if r["trial"].startswith(view + "-")]
        complete = [r for r in subset if not r["trial"].endswith("-withheld")]
        withheld = [r for r in subset if r["trial"].endswith("-withheld")]
        split[view] = dict(complete=comparison.totals(complete), withheld=comparison.totals(withheld),
                           unanswered=sum(r["savant"] == "unanswered" for r in withheld))
    retry = comparison.totals(extra)
    if (any(s["complete"]["savant"] != s["complete"]["n"] or s["complete"]["n"] != 6
            for s in split.values()) or split["short"]["unanswered"] != 3
            or retry["n"] != 3 or retry["savant"] != 2):
        raise ValueError("Revisit the recorded tie and separate retry")
    return dict(split=split, retry=retry, scores=card["scores"], routes=[dict(planner=r["planner"], advisor=r["advisor"]) for r in routes])


def invoice_view():
    """Recompute the second domain with the same Git worker. Send only counts to the page."""
    bench = repair_benchmark.run()
    if bench["outcome"] != "REPRODUCED":
        raise ValueError("Review the labeled repair benchmark")
    cases = {row["fixture"]: row["review"] for row in bench["fixtures"]}
    out = {key: bench[key] for key in ("false_approvals", "invalid", "unnecessary_holds", "valid", "unresolved", "total")}
    for name in ("asymmetric", "signed", "recheck", "revised"):
        checks = cases["invoice." + name]["checks"]
        out[name] = dict(passed=sum(c["candidate_passed"] for c in checks), total=len(checks))
    if (cases["invoice.stale"]["status"] != "HOLD"
            or not any(c["id"] == "credit5" and not c["candidate_passed"]
                       for c in cases["invoice.asymmetric"]["checks"])):
        raise ValueError("Review invoice replay")
    return out


def studies():
    reports = []
    for options in ({}, {"compact": True}, {"pilot": True}):
        study = matched_trials.run(**options)
        methods = {}
        for name, summary in study["by_method"].items():
            group = [r for r in study["trials"] if r["method"] == name]
            methods[name] = dict(total=len(group), correct=summary["local_correct"],
                                 largest=max(row["body_bytes"] for row in group))
        reports.append(dict(methods=methods, cap=study["client_limit_bytes"],
                            total=study["overall"]["trials"], **study["capacity"]))
    return reports


def evidence():
    pairs = list(workflow_demo.scenarios())
    sample, result = pairs[0]
    workflow_demo.changed_panel(sample)
    if [r["status"] for _, r in pairs] != ["PASS", "PASS", "PASS", "HOLD"]:
        raise ValueError("Unexpected replay decisions")
    original = history.build(sample["seed"])
    changed = history.build(sample["seed"], switched=True)
    ids = history.changed_ids(original["records"], changed["records"])
    chains = []
    for task in TASKS:
        answer = sample["savant"]["answer"][task]
        if answer["ids"] != original["answers"][task]:
            raise ValueError("Planner citations do not match the archive")
        case = result["cases"][task]
        chains.append(dict(rows=linked(original, answer["ids"]),
                           alternate=linked(changed, changed["answers"][task]),
                           patch=case["savant"], advice=case["snap"], probe=answer["probe"],
                           sweep=case["sweep_passed"], controls=case["controls_passed"]))
    with TemporaryDirectory() as directory:
        patch = replay_patch.replay(Path(directory).resolve())
    wrong = pairs[-1][1]["cases"]["missing"]
    zero = bench.evaluate("missing", wrong["savant"], dict(cached=True, riders=0))
    sweep = properties.sweep("missing", wrong["savant"], False)
    if (wrong["reason"] != "Control failed" or zero["after"] != "blank" or zero["expected"] != "0"
            or sweep["passed"] or sweep["count"] != 4 or sum(c["sweep"] for c in chains) != 22818
            or patch["status"] != "PASS" or patch["policy_recheck"]["status"] != "HOLD"
            or patch["choices"] != {k: c["patch"] for k, c in zip(TASKS, chains)}
            or sample["savant"]["records"] != len(original["records"])
            or ids != ["H00523", "H00691", "H00818"]):
        raise ValueError("Review the walkthrough against the recorded evidence")
    return dict(handoffs=len(original["records"]), short=sample["snap"]["records"],
                input_tokens=sample["savant"]["input_tokens"], chains=chains, patch=patch,
                changed=ids, wrong=dict(status=wrong["status"], count=sweep["count"],
                                        savant=wrong["savant"], snap=wrong["snap"], output=zero["after"]),
                studies=studies(), invoices=invoice_view(), example=review_report.sample(), benchmark=comparison_view(), variants=bulletins(),
                visibility=history_trial.compare(), pair=context_pair.report())


def render():
    template = (ROOT / "index_template.html").read_text(encoding="utf-8")
    body = json.dumps(evidence(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if template.count("@@DATA@@") != 1:
        raise ValueError("Missing data slot")
    return template.replace("@@DATA@@", body.replace("<", r"\u003c")).encode("utf-8")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    output = render()
    if args.check:
        if output != (ROOT / "index.html").read_bytes():
            raise SystemExit("HOLD · Rebuild the walkthrough and review its evidence")
        print("PASS · Walkthrough matches the replay and benchmark")
    else:
        sys.stdout.buffer.write(output)
