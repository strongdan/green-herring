"""Green Herring — bind a planning receipt to a release and replay it offline."""
import argparse
from collections import namedtuple
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile

# Keep preflight self-contained. A missing or invalid worker must not
# prevent replacement of an earlier success with a pending hold.
BASE = Path(__file__).resolve().parent
LOCK = BASE / "release-lock.json"
FILES = ("alternate.py", "bench.py", "challenge.py", "green_herring.py", "evaluation.py", "history.py", "junit_report.py", "nightshift.py",
         "planner.py", "properties.py", "verification.py", "template.html",
         "capture.json", "switch.json")
MODELS = ("opencode/subq-savant-1.4-free", "subq/subq-savant-1.4")


def _unique(pairs):
    obj = {}
    for k, value in pairs:
        if k in obj:
            raise ValueError("Duplicate input field")
        obj[k] = value
    return obj


def parse(text):
    if len(text) > 65536:
        raise ValueError("Oversized plan")
    return json.loads(text, object_pairs_hook=_unique)


_Input = namedtuple("_Input", "limit digest version")


def _version(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _snapshot(path, limit):
    """Bind the digest to exactly what we parse, before decoding or newline conversion."""
    def opener(name, flags):
        return os.open(name, flags | getattr(os, "O_NONBLOCK", 0))

    try:
        with open(path, "rb", opener=opener) as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("Use regular files for replay inputs")
            # At most four UTF-8 bytes per character. Preserve the JSON character limits.
            if info.st_size > 4 * limit:
                raise ValueError("Replay input is too large")
            raw = stream.read(info.st_size + 1)
            if (len(raw) != info.st_size or _version(os.fstat(stream.fileno())) != _version(info)
                    or _version(path.stat()) != _version(info)):
                raise ValueError("Replay input changed while reading")
    except OSError as exc:
        raise ValueError("A replay input is unavailable") from exc
    return raw, _Input(limit, hashlib.sha256(raw).hexdigest(), _version(info))


def _input_text(path, limit, snapshots):
    raw, identity = _snapshot(path, limit)
    text = raw.decode("utf8")
    if len(text) > limit:
        raise ValueError("Replay input is too large")
    if snapshots is not None and snapshots.setdefault(path, identity) != identity:
        raise ValueError("Replay input changed during verification")
    return text


def _check_inputs(snapshots):
    for path, expected in snapshots.items():
        if _snapshot(path, expected.limit)[1] != expected:
            raise ValueError("Replay input changed during verification")


def read_receipt(path, snapshots=None):
    return parse(_input_text(path, 65536, snapshots))


def receipt(seed, size, model, prompt, output):
    """Keep the text answer and token counts. Drop local paths and session metadata."""
    events = [json.loads(s) for s in output.splitlines() if s.strip()]
    retries = 0
    # A connection may drop before the CLI receives a text answer. Never
    # splice partial answers from separate attempts or accept tool calls.
    while ([e["type"] for e in events[:2]] == ["step_start", "retry"]
           and events[1].get("error", {}).get("type") == "provider.transport"):
        retries += 1
        events = events[2:]
    if [e["type"] for e in events] != ["step_start", "text", "step_finish"]:
        raise ValueError("Expected one OpenCode step without tools. Check your provider and quota.")
    tokens = events[2]["part"]["tokens"]
    usage = {k: tokens[k] for k in ("input", "output", "reasoning")}
    usage["cache"] = {k: tokens["cache"][k] for k in ("read", "write")}
    body = events[1]["part"]["text"].strip()
    if body.startswith("```json") and body.endswith("```"):
        body = body[7:-3].strip()
    import planner
    result = dict(seed=seed, size=size, model=model, prompt_sha256=planner.digest(prompt),
                  usage=usage, proposal=parse(body))
    if retries:
        result["transport_retries"] = retries
    return result


def request(seed, size, model, *, switched=False):
    raise ValueError("Offline edition")


def approved(case, patch):
    import verification
    result = case["options"][patch]
    return (case["verified"] and result["reproduced"] and result["repaired"]
            and len(result["checks"]) == 5
            and len({c["name"] for c in result["checks"]}) == 5
            and all(check["passed"] is True for check in result["checks"])
            and verification.sweep_ok(case["case"], result["sweep"]))


def replay(record, current=None):
    import evaluation
    import alternate
    import bench
    import history
    import planner
    import properties
    import verification

    archive = history.build(record["seed"], record["size"], switched=record.get("switched", False))
    evaluate = alternate.evaluate if record.get("switched") else bench.evaluate
    expected_hash = planner.digest(planner.prompt(archive))
    if expected_hash != record["prompt_sha256"]:
        raise ValueError("The prompt digest differs from the recorded run")
    if record["model"] not in MODELS:
        raise ValueError("Unsupported model")
    tokens = record["usage"]["input"]
    if type(tokens) is not int or tokens <= 0:
        raise ValueError("Invalid input count")
    cached = record["usage"]["cache"]["read"]
    if type(cached) is not int or cached < 0:
        raise ValueError("Invalid cached input count")
    plans = record["proposal"]
    specs = bench.specs()
    if type(plans) is not dict or plans.keys() != specs.keys():
        raise ValueError("Expected a plan for each release target")
    changed = [] if current is None else history.changed_ids(archive["records"], current)
    catalog = {row["id"]: row for row in archive["records"]}
    cases = []
    for key, spec in specs.items():
        plan = plans[key]
        if type(plan) is not dict or plan.keys() != {"ids", "probe", "patch", "why"}:
            raise ValueError("Invalid plan fields")
        if type(plan["why"]) is not str or not 1 <= len(plan["why"].strip()) <= 800:
            raise ValueError("Invalid explanation")
        if type(plan["patch"]) is not str or plan["patch"] not in spec["options"]:
            raise ValueError("Invalid patch")
        ids = plan["ids"]
        if type(ids) is not list or len(ids) > 3 or any(type(i) is not str for i in ids):
            raise ValueError("Invalid evidence list")
        verified = history.verify(archive, key, ids)
        options = {p: dict(label=label, **evaluate(key, p, plan["probe"]))
                   for p, label in spec["options"].items()}
        for p, option in options.items():
            switched = record.get("switched", False)
            verification.validate_controls(key, switched, option["checks"])
            sweep = properties.sweep(key, p, switched)
            if sweep["passed"] and not verification.sweep_ok(key, sweep):
                raise ValueError("Incomplete test sweep")
            option["sweep"] = sweep
        stale = [i for i in ids if i in changed]
        cases.append(dict(case=key, changed=len(changed), stale=stale, title=spec["title"], patch=plan["patch"],
                          probe=plan["probe"], why=plan["why"], verified=verified and not changed,
                          evidence=[catalog[i] for i in ids if i in catalog], options=options,
                          linked=sorted(evaluation.follow(archive["records"], archive["targets"][key]))))
    return dict(origin="Savant 1.4 · captured run", records=len(catalog), tokens=tokens, cached=cached,
                digest=expected_hash, cases=cases, switched=record.get("switched", False),
                archive=archive["records"])


def paired(first, second):
    """Accept only a matched pair with three distinct transfer changes."""
    import history
    if first.get("switched") or second.get("switched") is not True:
        raise ValueError("Compare the original archive to the switched archive in that order")
    if any(first[field] != second[field] for field in ("model", "seed", "size")):
        raise ValueError("Use the same provider, seed and size for both archives")
    left = replay(first)
    right = replay(second)
    original = history.build(first["seed"], first["size"])
    changed = history.build(first["seed"], first["size"], switched=True)
    edits = history.changed_ids(original["records"], changed["records"])
    ordered = [original["answers"][c["case"]][1] for c in left["cases"]]
    differences = [(a,b) for a,b in zip(original["records"], changed["records"], strict=True) if a != b]
    if (original["targets"] != changed["targets"] or len(differences) != 3 or set(edits) != set(ordered) or
            any(a["id"] != b["id"] or a["role"] != "migration" or b["role"] != "migration"
                for a,b in differences)):
        raise ValueError("The archives differ outside the three designated handoffs")
    for case in left["cases"]:
        key = case["case"]
        mid = original["answers"][key][1]
        old, new = next((a,b) for a,b in differences if a["id"] == mid)
        for run, row, replacement in ((left,old,new),(right,new,old)):
            target = next(c for c in run["cases"] if c["case"] == key)
            target["cohort"] = row["text"].split(" carries the ")[1].split(" contract of ")[0]
            if target["verified"]:
                snapshot = target["evidence"]
                simulated = [replacement if r["id"] == mid else r for r in snapshot]
                stale = history.changed_ids(snapshot, simulated)
                target["simulation"] = dict(evidence=simulated, stale=stale,
                                            verified=not stale, cohort=replacement["text"].split(
                                                " carries the ")[1].split(" contract of ")[0])
    # Keep a single copy of the shared synthetic records in the offline page.
    right["replacements"] = {new["id"]: new for old, new in differences}
    del right["archive"]
    left["other"] = right
    left["edits"] = ordered
    return left


def render(data):
    payload = json.dumps(data, ensure_ascii=True, allow_nan=False).replace("<", "\\u003c")
    return (BASE / "template.html").read_text(encoding="utf8").replace("__PAYLOAD__", payload)


def compare(record, budget=32):
    """Count complete evidence chains visible to two fixed, one-shot context windows."""
    import history
    import re
    import math
    from collections import Counter
    archive = history.build(record["seed"], record["size"], switched=record.get("switched", False))
    rows = archive["records"]
    # One-pass lexical TF-IDF over targets, without generated follow-up queries.
    def terms(text):
        return Counter(re.findall(r"[a-z0-9]+", text.lower()))
    docs = [terms(r["text"]) for r in rows]
    freq = Counter(t for d in docs for t in d)
    budget = min(budget, len(rows))
    tail = {r["id"] for r in rows[-budget:]}
    result = {"recent": 0, "lexical": 0, "full": 0}
    for key, target in archive["targets"].items():
        weights = {t: math.log((len(rows)+1)/(freq[t]+1)) for t in terms(target)}
        scores = [sum(d[t]*w for t, w in weights.items()) for d in docs]
        top = sorted(range(len(rows)), key=lambda i: (-scores[i], i))[:budget]
        need = set(archive["answers"][key])
        result["recent"] += need <= tail
        result["lexical"] += need <= {rows[i]["id"] for i in top}
        result["full"] += need <= {r["id"] for r in rows}
    return budget, result


def sources():
    return [BASE / n for n in FILES] + sorted((BASE / "tests").glob("*.py"))


def manifest():
    files = {p.relative_to(BASE).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sources()}
    return json.dumps(files, sort_keys=True, indent=2) + "\n"


def check_lock():
    release = manifest().encode()
    if release != LOCK.read_bytes():
        raise ValueError("Release files differ from the local manifest")
    return hashlib.sha256(release).hexdigest()


def check_paths(outputs, inputs):
    protected = sources() + [LOCK, BASE/"README.md", BASE/".gitignore", BASE/".gitattributes"]
    protected += [BASE/"LICENSE", BASE/"EVALUATION.md", BASE/"examples"/"browser-test.py"]
    protected += list(BASE.glob("*.mp4"))
    protected += list(BASE.glob("*.png")) + [p for p in inputs if p]
    for output in filter(None, outputs):
        if (output.is_symlink() or not output.parent.is_dir()
                or (output.exists() and not output.is_file())):
            raise ValueError("Use a regular report file in an existing directory")
        for other in protected:
            if (output.resolve() == other.resolve() or
                    (output.exists() and other.exists() and output.samefile(other))):
                raise ValueError("Keep report, source and receipt paths separate")
        protected.append(output)


def write_report(path, text):
    """Replace one destination atomically, including when invalidating old success."""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(text.encode())
            f.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


HOLD_HTML = """<!doctype html><html lang="en"><meta charset="utf-8">
<title>Green Herring · Hold release</title><main><h1>Hold release</h1>
<p>Verification is incomplete. Discard earlier results. Check the command output
and verify the local release files and captured prompt before retrying.</p></main></html>"""


HOLD_XML = ('<testsuites name="Nightshift" tests="1" failures="1">'
            '<testsuite name="verification" tests="1" failures="1">'
            '<testcase name="Verification completed"><failure message="Hold release"/>'
            '</testcase></testsuite></testsuites>\n')


def _hold(args):
    # Attempt both destinations even if one becomes unwritable.
    try:
        write_report(args.html, HOLD_HTML)
    finally:
        if args.junit:
            write_report(args.junit, HOLD_XML)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, help="Replay one recorded plan")
    parser.add_argument("--against", type=Path, help="Compare a single capture to a current records file")
    parser.add_argument("--with-switch", type=Path, help="Also replay this matching switched capture")
    parser.add_argument("--switched", action="store_true", help="Retarget three handoffs on a live call")
    parser.add_argument("--html", type=Path, help="HTML output, defaults to replay.html for the bundled pair")
    parser.add_argument("--junit", type=Path, help="Write JUnit XML for selected patches")
    parser.add_argument("--live", choices=MODELS, help="Disabled in the offline edition")
    parser.add_argument("--save", type=Path, help="New path for a live receipt")
    parser.add_argument("--seed", type=int, default=41)
    parser.add_argument("--size", type=int, default=512)
    args = parser.parse_args()
    if args.live:
        parser.error("Offline edition")
    external = bool(args.live or args.capture or args.with_switch or args.against)
    if args.html is None:
        args.html = Path("result.html" if external else "replay.html")
    if args.against and (not args.capture or args.with_switch or args.live):
        parser.error("Use --against with a single --capture")
    if args.live:
        if args.capture or args.with_switch:
            parser.error("Choose either live capture or recorded replay")
        if not args.save or args.save.exists():
            parser.error("Provide --save with an unused filename")
    else:
        if args.save or args.seed != 41 or args.size != 512 or args.switched:
            parser.error("Use --live for --save, --seed or --size")
        if not args.capture:
            args.capture = BASE / "capture.json"
            args.with_switch = args.with_switch or BASE / "switch.json"
    protected = [args.capture, args.with_switch, args.against]
    if external:
        protected.extend([BASE / "replay.html", BASE / "checks.xml"])
    check_paths([args.html, args.junit, args.save], protected)
    _hold(args)
    lock = check_lock()
    try:
        return _run(args, lock)
    except (SystemExit, KeyboardInterrupt) as exc:
        # An interrupted helper, even one calling sys.exit(0), cannot approve.
        raise ValueError("Verification interrupted") from exc


def _run(args, lock):
    import junit_report
    snapshots = {}
    if args.live:
        record = request(args.seed, args.size, args.live, switched=args.switched)
        data = replay(record)
        with args.save.open("x", encoding="utf8") as f:
            json.dump(record, f, indent=2)
    else:
        record = read_receipt(args.capture, snapshots)
        if args.with_switch:
            switched = read_receipt(args.with_switch, snapshots)
            data = paired(record, switched)
        else:
            current = None
            if args.against:
                raw = _input_text(args.against, 8_000_000, snapshots)
                current = json.loads(raw, object_pairs_hook=_unique)
                if current is None:
                    raise ValueError("Current archive must contain records")
            data = replay(record, current)
    for sample, source in [(data, args.capture), (data.get("other"), args.with_switch)]:
        if sample is None:
            continue
        sample["lock"] = lock
        if source:
            sample["receipt_sha256"] = snapshots[source].digest
        if args.against:
            sample["against_sha256"] = snapshots[args.against].digest
        if not source or source.resolve() not in (BASE/"capture.json", BASE/"switch.json"):
            sample["origin"] = "External receipt · local replay"
        sample["against"] = bool(args.against)
    html = render(data)
    xml = junit_report.report(data)
    for limit in (16, 32, 64, 128, 192):
        budget, result = compare(record, limit)
        print(f"Complete chains · {budget} records per short window · {result}")
    ok = True
    for sample in ([data, data["other"]] if "other" in data else [data]):
        print("Switched" if sample["switched"] else "Original")
        ok = print_checks(sample) and ok
    if check_lock() != lock:
        raise ValueError("Release files changed during verification")
    _check_inputs(snapshots)
    try:
        write_report(args.html, html)
        if args.junit:
            write_report(args.junit, xml)
        # Catch replacements during publication, including between the two renames.
        _check_inputs(snapshots)
    except BaseException:
        # Each rename is atomic, but the two reports are not a transaction.
        _hold(args)
        raise
    return 0 if ok else 1


def print_checks(sample):
    ok = True
    for case in sample["cases"]:
        selected = case["patch"]
        passed = approved(case, selected)
        ok &= passed
        row = case["options"][selected]
        if case["changed"]:
            print(f"Current history differs in {case['changed']} records · cited IDs {case['stale']}")
        n = sum(c["passed"] for c in row["checks"])
        print(f"{case['title']} · {selected} · {row['before']} → {row['after']} · "
              f"{n}/5 controls · {row['sweep']['count']:,} sweep inputs · {'PASS' if passed else 'HOLD'}")
    return ok


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        # Do not include free-form model fields or archive text in CI diagnostics.
        reason = str(exc) if type(exc) is ValueError else type(exc).__name__
        raise SystemExit(f"HOLD · {reason}") from None
