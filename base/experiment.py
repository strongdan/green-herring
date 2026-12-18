"""Create paired, synthetic SubQ requests. No network calls, keys or private data."""
import hashlib
import json
import sys
from collections import Counter

import bench
import challenge
import evaluation

SEED = 42
CASES = ("missing", "midnight", "reroute")
MODELS = {"savant": "subq-savant-1.4", "snap": "subq-snap-1.3"}
VARIANTS = {
    "original": {},
    "switched": {"switched": True},
    "withheld": {"withhold": "midnight"},
}
# Counterbalance which context length is tested first across the conditions.
TRIALS = ("short-original", "full-original", "full-switched", "short-switched",
          "short-withheld", "full-withheld")


def config(trial):
    if trial not in TRIALS:
        raise ValueError("Unknown trial")
    mode, condition = trial.split("-")
    return dict(mode=mode, seed=SEED, **VARIANTS[condition])


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def inspect_links(rows, targets):
    """A structural check for this two-policy fixture. Only public records enter."""
    index = {r["id"]: r for r in rows}
    if len(index) != len(rows) or set(targets) != set(CASES):
        raise ValueError("Ambiguous records or missing targets")
    result = {}
    for case in CASES:
        ids = evaluation.follow(rows, targets[case])
        links = [r for r in rows if r["id"] in ids]
        roles = Counter(r["role"] for r in links)
        distinct = len({r["text"] for r in links}) == 4
        ok = roles == {"spec": 2, "migration": 1, "qa": 1} and distinct
        result[case] = {"complete": ok, "links": links}
    return result


def preflight(trial):
    _, archive, visible = challenge.build(**config(trial))
    rows = [r for r in archive["records"] if r["id"] in visible]
    return inspect_links(rows, archive["targets"])


def payload(trial, model, *, recovery=False):
    """Both requests share the exact target, interface and handoff section."""
    prompt, _, visible = challenge.build(**config(trial))
    if recovery and (model != "savant" or not trial.endswith("-withheld")):
        raise ValueError("Recovery is for incomplete Savant trials only")
    body = request_body(model, prompt, SEED, recovery=recovery)
    shared = prompt.removeprefix(challenge.TASK)
    identity = {"trial": trial, "model": MODELS[model], "records": len(visible),
                "evidence_sha256": sha(shared), "request_sha256": sha(encode(body))}
    return identity, body


def request_body(model, prompt, seed, *, recovery=False):
    """Build a SubQ request from public prompt text, without sending it."""
    shared = prompt.removeprefix(challenge.TASK)
    if model == "savant":
        body = {"model": MODELS[model], "messages": [{"role": "user", "content": prompt}],
                "reasoning_effort": "high", "max_tokens": 24576 if recovery else 12288, "seed": seed}
    elif model == "snap":
        questions = {}
        for key, spec in bench.specs().items():
            questions[key] = {
                "type": "choice",
                "instructions": (f"For {key} ({spec['title']}), follow the QA alias to the transfer. "
                                 "Use both retired code and service description to identify the controlling policy. "
                                 "A competing policy can share a code. Pick the repair satisfying the whole rule. "
                                 "If the controlling policy is missing, abstain even if another policy is available."),
                "criteria": {**spec["options"], "abstain": "The evidence does not establish the controlling rule."},
            }
        body = {"model": MODELS[model], "state": shared, "questions": questions}
    else:
        raise ValueError("Unknown model")
    return body


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", choices=TRIALS)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("--allow-incomplete", action="store_true",
                        help="Explicitly reproduce a missing-evidence experiment")
    parser.add_argument("--recovery", action="store_true", help="Recreate the higher output limit")
    args = parser.parse_args()
    if args.recovery and (args.model != "savant" or not args.trial.endswith("-withheld")):
        parser.error("Recovery is for incomplete Savant trials only")
    blocked = [k for k, v in preflight(args.trial).items() if not v["complete"]]
    if blocked:
        print("Incomplete evidence for " + ", ".join(blocked), file=sys.stderr)
        if not args.allow_incomplete:
            sys.exit(1)
    meta, request = payload(args.trial, args.model, recovery=args.recovery)
    print(encode(meta), file=sys.stderr)
    sys.stdout.buffer.write(encode(request).encode("utf-8"))
