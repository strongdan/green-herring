"""Savant plans, Snap advises, and local tests decide. Offline edition."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from queue import SimpleQueue, Empty
import sys
from threading import Thread

import challenge
import comparison
import experiment as exp
import green_herring as replay
import history
import probe_review
import subq_client
import run_store
import workflow_junit
import verification

BASE = Path(__file__).resolve().parent
LOCK = BASE / "workflow-lock.json"
EXAMPLE = BASE / "workflow-capture.json"
CODE = ("workflow.py", "release-lock.json", "experiment.py", "comparison.py",
        "subq_client.py", "probe_review.py", "run_store.py", "workflow_junit.py")
FORMAT = "green-herring/1"
DEFAULT_SEED = 43


class Hold(Exception):
    """Only fixed local messages may cross the CLI boundary."""


def manifest():
    files = [BASE / name for name in CODE] + sorted((BASE / "workflow_tests").glob("*.py"))
    return {p.relative_to(BASE).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def check_worker():
    verification.check_lock()
    raw = LOCK.read_bytes()
    if manifest() != json.loads(raw, object_pairs_hook=challenge._unique):
        raise Hold("Workflow files differ from their manifest")
    return hashlib.sha256(raw).hexdigest()


def check_cases():
    """Each independently specified verification task must run exactly once."""
    cases = exp.CASES
    if not cases or len(cases) != len(verification.COUNTS) or set(cases) != verification.COUNTS.keys():
        raise Hold("Required task inventory is empty, incomplete or inconsistent")


def prepare(seed, switched=False, *, current=None):
    """The current file is only a local comparison. Never forward its contents."""
    check_cases()
    if type(seed) is not int or not 0 <= seed < 2**31 or type(switched) is not bool:
        raise Hold("Invalid archive selection")
    full, archive, visible = challenge.build("full", seed=seed, switched=switched)
    short, second, linked = challenge.build("short", seed=seed, switched=switched)
    rows = [r for r in archive["records"] if r["id"] in visible]
    if current is not None and history.changed_ids(rows, current):
        raise Hold("Current handoffs differ from the planning archive")
    links = exp.inspect_links(rows, archive["targets"])
    if not all(x["complete"] for x in links.values()):
        raise Hold("Incomplete or ambiguous handoff chain")
    wanted = {r["id"] for x in links.values() for r in x["links"]}
    if (linked != wanted or not linked <= visible
            or second["targets"] != archive["targets"]
            or [r for r in second["records"] if r["id"] in linked]
            != [r for r in rows if r["id"] in wanted]):
        raise Hold("Shortlist does not match the archive")
    # Make the single example format explicit on new requests. The benchmark
    # keeps its original wording and still supports inspecting grouped tests.
    full = full.replace("Supply named JSON inputs exposing a failure of the original function.",
                        "For probe, give exactly ONE flat object of function arguments matching "
                        "the interface, with no example names or wrappers. The example must "
                        "expose a failure of the original function.")
    bodies = {"savant": exp.request_body("savant", full, seed),
              "snap": exp.request_body("snap", short, seed)}
    identity = dict(format=FORMAT, seed=seed, switched=switched,
                    archive_sha256=exp.sha(exp.encode(rows)))
    meta = {m: dict(model=exp.MODELS[m], records=len(visible if m == "savant" else linked),
                    request_sha256=exp.sha(exp.encode(body))) for m, body in bodies.items()}
    return dict(archive=archive, visible=visible, identity=identity, bodies=bodies, meta=meta)


def validated(entry, model, context):
    meta = context["meta"][model]
    challenge._fields(entry, (*meta, "input_tokens", "output_tokens", "seconds", "answer"))
    if any(type(entry[k]) is not type(v) or entry[k] != v for k, v in meta.items()):
        raise ValueError("Wrong request")
    for key in ("input_tokens", "output_tokens"):
        minimum = 0 if key == "output_tokens" and model == "snap" else 1
        if type(entry[key]) is not int or entry[key] < minimum:
            raise ValueError("Invalid usage")
    if type(entry["seconds"]) not in (float, int) or not 0 <= entry["seconds"] <= 86400:
        raise ValueError("Invalid duration")
    challenge._fields(entry["answer"], exp.CASES)
    if model == "snap":
        for choice in entry["answer"].values():
            comparison.check_snap(choice)
    return entry["answer"]


def advice(context, entry):
    """A missing, stale or invalid second opinion is never a veto or a plan."""
    try:
        return validated(entry, "snap", context)
    except (ValueError, TypeError, OverflowError, KeyError):
        return {}


def collect(context, key, request=subq_client.request, *, checkpoint=None):
    """Start both requests independently. Savant never sees Snap's response."""
    if not key:
        raise Hold("Live mode requires SUBQ_API_KEY")
    bucket = SimpleQueue()

    def fetch(model):
        body = context["bodies"][model]
        result = request(model, body, key)
        challenge._fields(result, ("answer", "input_tokens", "output_tokens", "seconds"))
        entry = dict(context["meta"][model], **result)
        validated(entry, model, context)
        return entry

    def get_opinion():
        try:
            bucket.put(fetch("snap"))
        except Exception:
            bucket.put(None)

    try:
        Thread(target=get_opinion, daemon=True).start()
    except (RuntimeError, OSError):
        bucket.put(None)
    try:
        plan = fetch("savant")
    except Exception:
        raise Hold("Savant did not return a complete usable plan") from None
    if checkpoint is not None:
        # Persist the only mandatory response before waiting for advisory data.
        checkpoint(dict(context["identity"], savant=plan, snap=None))
    try:
        opinion = bucket.get(timeout=0.25)
    except Empty:
        opinion = None
    return dict(context["identity"], savant=plan, snap=opinion)


def decide(context, record):
    """Validate all three planner proposals before attaching any second opinion."""
    check_cases()
    identity = context["identity"]
    if type(record) is not dict or record.keys() - {"snap"} != {*identity, "savant"}:
        raise Hold("Invalid capture fields")
    if any(type(record[k]) is not type(v) or record[k] != v for k, v in identity.items()):
        raise Hold("Archive identity mismatch")
    try:
        plans = validated(record["savant"], "savant", context)
    except (ValueError, TypeError, KeyError):
        raise Hold("Invalid Savant capture or request identity") from None
    results = {}
    for case in exp.CASES:
        try:
            grade = probe_review.grade(context["archive"], context["visible"],
                                       identity["switched"], case, plans[case])
        except (ValueError, TypeError, KeyError):
            raise Hold("Invalid Savant proposal or verifier output") from None
        checks = {name: grade[name] is True for name in
                  ("citations", "reproduced", "repaired", "controls", "sweep")}
        # An abstention cannot verify a repair. Require exact function arguments
        # on the operational path, even if a grouped example passes in the study.
        passed = grade["strict"] is True and all(checks.values())
        reason = grade["error"]
        if grade["format"] == "abstain":
            reason = "Planner abstained"
        elif grade["format"] == "named":
            reason = "Expected a single direct probe"
        results[case] = dict(savant=grade["choice"], status="PASS" if passed else "HOLD",
                             reason=reason, checks=checks,
                             controls_passed=5 if checks["controls"] else None,
                             sweep_passed=verification.COUNTS[case] if checks["sweep"] else None)

    status = "PASS" if all(r["status"] == "PASS" for r in results.values()) else "HOLD"
    opinions = advice(context, record.get("snap"))
    for case, row in results.items():
        signal = opinions.get(case)
        choice = signal["choice"] if signal else None
        row.update(snap=choice, confidence=signal["confidence"] if signal else None,
                   advice=("unavailable" if not signal else "abstained" if choice == "abstain"
                           else "agreed" if row["savant"] == choice else "disagreed"))
    return dict(identity, status=status, authority="local verification", cases=results)


def _unchanged(lock, snapshots):
    if check_worker() != lock:
        raise Hold("Workflow changed during verification")
    replay._check_inputs(snapshots)


def _preflight(context, lock, against):
    requests = {}
    for model, body in context["bodies"].items():
        size = len(exp.encode(body).encode("utf-8"))
        if size > subq_client.MAX_REQUEST_BYTES:
            raise Hold("Request exceeds the provider client size limit")
        requests[model] = dict(context["meta"][model], bytes=size)
    return dict(context["identity"], source="preflight", status="READY", requests=requests,
                workflow_sha256=lock, against_sha256=against, provider_calls=0)


def _paired(args, current, lock, against, snapshots):
    if args.live or not args.resume:
        raise Hold("Offline edition")
    attempt = run_store.Attempt(args.resume)
    with attempt.locked(resume=True):
        seed, switched = attempt.load_request()
        context = prepare(seed, switched, current=current)
        saved = attempt.load(context, lock, against)
        report = decide(context, saved)
        _unchanged(lock, snapshots)
        digest = attempt.publish(saved, resume=True)
        _unchanged(lock, snapshots)
        attempt.check()
    return dict(report, source="resume", workflow_sha256=lock,
                receipt_sha256=digest, against_sha256=against)


def run(args):
    lock = check_worker()
    snapshots = {}
    current = None
    if args.against:
        current = json.loads(replay._input_text(args.against, 8_000_000, snapshots),
                             object_pairs_hook=challenge._unique)
        if type(current) is not list or not current:
            raise Hold("Expected a nonempty list of handoffs")
    against = snapshots[args.against].digest if args.against else None
    if args.preflight:
        if args.save:
            run_store.Attempt(args.save).check_unused()
        context = prepare(args.seed, args.switched, current=current)
        preview = _preflight(context, lock, against)
        _unchanged(lock, snapshots)
        return preview
    if args.live or args.resume:
        return _paired(args, current, lock, against, snapshots)
    path = args.capture or EXAMPLE
    record = replay.read_receipt(path, snapshots)
    context = prepare(record["seed"], record["switched"], current=current)
    report = decide(context, record)
    report.update(source="replay", workflow_sha256=lock,
                  receipt_sha256=snapshots[path].digest, against_sha256=against)
    _unchanged(lock, snapshots)
    return report


def summary(report):
    if report["status"] == "READY":
        lines = [f'Green Herring · preflight · seed {report["seed"]}']
        for row in report["requests"].values():
            lines.append(f'{row["model"]} · {row["records"]:,} records · {row["bytes"]:,} bytes')
        return "\n".join([*lines, "READY · 0 provider calls · no repairs verified"])
    if "cases" not in report:
        return "HOLD · " + report["reason"]
    if report["against_sha256"] is not None:
        scope = "Checked against supplied handoffs · SHA-256 " + report["against_sha256"]
    elif report["source"] == "replay":
        scope = "Historical replay · capture only · no current handoffs supplied"
    else:
        scope = "Generated handoffs only · no current handoffs supplied"
    lines = [f'Green Herring · {report["source"]} · seed {report["seed"]}', scope,
             "Savant 1.4 plans from 1,536 records · Snap 1.3 advises from 12 linked records"]
    for name, row in report["cases"].items():
        snap = row["snap"] or "unavailable"
        opinion = f'{snap} ({row["advice"]})' if row["snap"] else snap
        result = row["reason"] or f'5 controls · {row["sweep_passed"]:,} sweep inputs'
        lines.append(f'{name} · Savant {row["savant"]} · Snap {opinion} · {result} · {row["status"]}')
    lines.append(f'Local verification · {report["status"]}')
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    source = p.add_mutually_exclusive_group()
    source.add_argument("--capture", type=Path, help="Replay a paired workflow capture")
    source.add_argument("--live", action="store_true", help="Disabled in the offline edition")
    source.add_argument("--resume", type=Path, help="Recover a saved run offline at its original capture path")
    source.add_argument("--preflight", action="store_true", help="Check local inputs without sending requests")
    p.add_argument("--seed", type=int, help="Synthetic archive seed for live mode (default 43)")
    p.add_argument("--switched", action="store_true", help="Change the three live transfer policies")
    p.add_argument("--against", type=Path, help="Check current handoffs locally before proceeding")
    p.add_argument("--save", type=Path, help="Unused path for a live capture")
    output = p.add_mutually_exclusive_group()
    output.add_argument("--junit", action="store_true", help="Write JUnit results to stdout")
    output.add_argument("--json", action="store_true", help="Print a machine-readable verdict")
    args = p.parse_args(argv)
    if args.live and not args.save:
        p.error("--live requires --save")
    if args.preflight and args.junit:
        p.error("Preflight cannot issue a JUnit verdict")
    if not (args.live or args.preflight) and (args.save or args.seed is not None or args.switched):
        p.error("--save, --seed and --switched require --live or --preflight")
    if args.seed is None:
        args.seed = DEFAULT_SEED
    try:
        report = run(args)
    except (Hold, run_store.StoreError) as exc:
        report = dict(status="HOLD", reason=str(exc))
    except (Exception, KeyboardInterrupt, SystemExit):
        report = dict(status="HOLD", reason="Invalid input, changed files or interrupted verification")
    if args.junit:
        xml, passed = workflow_junit.export(report)
        print(xml, end="")
        return 0 if passed else 1
    print(exp.encode(report) if args.json else summary(report))
    return 0 if report["status"] in ("PASS", "READY") else 1


if __name__ == "__main__":
    sys.exit(main())
