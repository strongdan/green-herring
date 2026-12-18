"""Generate one synthetic context experiment or score a saved answer offline."""
import argparse
import json
from pathlib import Path
import random
import re
import sys

import alternate
import bench
import evaluation
import history
import planner
import properties
import verification

TASK = """Use only the supplied handoffs. Do not use tools. Return one JSON object with
exactly three keys, missing, midnight and reroute. For each target follow the QA alias
to its transfer, then match the retired code AND the described service to its policy.
A shared code can have opposing rules. Cite IDs in spec, migration, QA order regardless
of where the rows appear. Choose the patch that fixes the entire rule, including edge
cases. Supply named JSON inputs exposing a failure of the original function.
For each target with enough evidence return exactly
{"ids":["Hnnnnn","Hnnnnn","Hnnnnn"],"patch":"A or B or C","probe":{},"why":"One sentence"}.
If the controlling policy is absent, return exactly {"abstain":true} for that target.
Do not infer a missing rule from a different service.
"""


def build(mode, seed=41, switched=False, shuffle=None, withhold=None):
    archive = history.build(seed, switched=switched)
    if mode not in ("full", "short") or (withhold is not None and withhold not in archive["targets"]):
        raise ValueError("Invalid context variant")
    hidden = archive["answers"][withhold][0] if withhold else None
    rows = [r for r in archive["records"] if r["id"] != hidden]
    # Shuffle once before filtering, keeping shared rows in exactly the same relative order.
    if shuffle is not None:
        random.Random(shuffle).shuffle(rows)
    if mode == "short":
        keep = set().union(*(evaluation.follow(rows, cue) for cue in archive["targets"].values()))
        rows = [r for r in rows if r["id"] in keep]
    prompt = (TASK + "\nTARGETS\n" + json.dumps(archive["targets"], ensure_ascii=False)
              + "\nINTERFACES\n" + json.dumps(bench.specs(), ensure_ascii=False, indent=1)
              + "\nHANDOFFS\n" + "".join(f"{r['id']} {r['role']} {r['text']}\n" for r in rows))
    return prompt, archive, {r["id"] for r in rows}


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate field")
    return result


def read_answer(path):
    with path.open("rb") as f:
        body = f.read(65537)
    if len(body) > 65536:
        raise ValueError("Answer too large")
    return json.loads(body.decode("utf-8"), object_pairs_hook=_unique)


def _fields(obj, fields):
    if type(obj) is not dict or obj.keys() != set(fields):
        raise ValueError("Unexpected answer fields")


def score(answer, **variant):
    prompt, archive, visible = build(**variant)
    digest = planner.digest(prompt)
    _fields(answer, ("prompt_sha256", "proposal"))
    if answer["prompt_sha256"] != digest:
        raise ValueError("Wrong prompt digest")
    proposals = answer["proposal"]
    _fields(proposals, archive["targets"])
    switched = variant.get("switched", False)
    evaluate = alternate.evaluate if switched else bench.evaluate
    outcomes = {}
    for case, plan in proposals.items():
        complete = set(archive["answers"][case]) <= visible
        if type(plan) is dict and plan.keys() == {"abstain"} and plan["abstain"] is True:
            outcomes[case] = {"decision": "abstain", "evidence_complete": complete,
                              "correct": not complete}
            continue
        _fields(plan, ("ids", "patch", "probe", "why"))
        ids = plan["ids"]
        if (type(ids) is not list or len(ids) != 3 or
                not all(type(i) is str and re.fullmatch(r"H[0-9]{5}", i) for i in ids) or
                type(plan["why"]) is not str or not 1 <= len(plan["why"].strip()) <= 800):
            raise ValueError("Invalid citation or explanation")
        patch = plan["patch"]
        result = evaluate(case, patch, plan["probe"])
        verification.validate_controls(case, switched, result["checks"])
        checks = {
            "citations": complete and history.verify(archive, case, ids),
            "reproduced": result["reproduced"],
            "repaired": result["repaired"],
            "controls": all(c["passed"] for c in result["checks"]),
            "sweep": verification.sweep_ok(case, properties.sweep(case, patch, switched)),
        }
        outcomes[case] = {"decision": "patch", "evidence_complete": complete,
                          **checks, "correct": all(checks.values())}
    return {"prompt_sha256": digest, "records": len(visible), "cases": outcomes,
            "correct": sum(c["correct"] for c in outcomes.values())}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode", choices=("full", "short"), required=True)
    p.add_argument("--seed", type=int, default=41)
    p.add_argument("--switched", action="store_true")
    p.add_argument("--shuffle", type=int, help="Seed for the order of evidence")
    p.add_argument("--withhold", choices=tuple(bench.specs()), help="Remove one controlling policy")
    p.add_argument("--score", type=Path, help="Read an answer envelope instead of emitting a prompt")
    variant = vars(p.parse_args())
    path = variant.pop("score")
    if path is None:
        prompt, _, visible = build(**variant)
        print(f"{len(visible)} records · SHA-256 {planner.digest(prompt)}", file=sys.stderr)
        sys.stdout.buffer.write(prompt.encode("utf-8"))
        return 0
    try:
        report = score(read_answer(path), **variant)
    except (OSError, ValueError, TypeError, RecursionError):
        p.error("Invalid answer file, proposal, probe or prompt digest")
    print(json.dumps(report, indent=2))
    return 0 if report["correct"] == 3 else 1


if __name__ == "__main__":
    raise SystemExit(main())
