"""Create an offline review snapshot or draft local checks against a known baseline."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

import change_checks as checks
import change_git as git
import git_change as worker


FORMAT = "green-herring/snapshot/1"
DRAFT = "green-herring/draft/1"
IDENTITY = ("base", "candidate", "requirements_sha256", "verifier_sha256")


class Invalid(ValueError):
    """Only fixed messages may be displayed."""


def _require(condition, message):
    if not condition:
        raise Invalid(message)


def _identity(record):
    result = {key: record[key] for key in IDENTITY}
    valid = (re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", result["base"])
             and len(result["candidate"]) == len(result["base"])
             and re.fullmatch(r"[0-9a-f]+", result["candidate"])
             and result["base"] != result["candidate"]
             and all(re.fullmatch(r"[0-9a-f]{64}", result[key]) for key in IDENTITY[2:]))
    _require(valid, "Invalid review identifiers")
    return result


def _complete(spec, record):
    rows = record.get("checks")
    _require(type(rows) is list and all(type(row) is dict for row in rows)
             and worker._coverage(spec, rows, preview=False),
             "The worker did not finish every check. Inspect the local Git review")
    failed = any(not row["candidate_passed"] for row in rows)
    _require(record["status"] == ("HOLD" if failed else "PASS")
             and (failed or any(not row["baseline_passed"] for row in rows)),
             "The check outcomes do not explain the verdict")
    return rows


def _previous(policy, receipt):
    """Validate an old PASS against its original policy. Never treat it as current."""
    raw = worker._read(policy, 65536, "previous requirements")
    spec = checks.requirements(raw)
    saved = worker._read(receipt, 524288, "previous receipt")
    record = checks.decode(saved)
    worker._match(saved, dict(format="green-herring/git/1", requirements_sha256=sha256(raw).hexdigest()))
    _require(set(record) == set(IDENTITY) | {"format", "changed_files", "checks", "provider_calls",
                                             "receipt_id", "status"}
             and type(record["provider_calls"]) is int and record["provider_calls"] == 0
             and type(record["changed_files"]) is list and record["changed_files"]
             and record["changed_files"] == sorted(set(record["changed_files"]))
             and set(record["changed_files"]) <= {r["file"] for r in spec},
             "Unexpected previous receipt format")
    _complete(spec, record)
    return _identity(record), spec


def snapshot(review, *, previous_policy=None, previous_receipt=None, show_map=False):
    """Publish only aliases and the evidence needed to interpret a completed review."""
    _require((previous_policy is None) == (previous_receipt is None),
             "Supply both the previous policy and its passing Git receipt")
    previous, old = _previous(previous_policy, previous_receipt) if previous_policy else (None, [])
    result = review.verify_change()
    _require(not review.problem, "Check the repository, commits, and reviewed requirements")
    rows = _complete(review.spec, result)
    ids, files = {}, {}

    def aliases(rule):
        # A local ordinal groups checks without exposing names or guessable per-value hashes.
        label = ids.setdefault(rule["id"], f"check-{len(ids)+1:03d}")
        path = files.setdefault(rule["file"], f"file-{len(files)+1:03d}")
        return dict(id=label, file=path)

    current = [dict(aliases(r), baseline_passed=r["baseline_passed"],
                    candidate_passed=r["candidate_passed"]) for r in rows]
    if previous is not None:
        before = {r["id"]: r for r in old}
        changes = []
        for rule in review.spec:
            prior = before.pop(rule["id"], None)
            if prior is None:
                changes.append(dict(aliases(rule), kind="added"))
            elif not checks._same(rule, prior):
                changes.append(dict(aliases(rule), kind="changed"))
        changes.extend(dict(aliases(r), kind="removed") for r in before.values())
        previous["changes"] = changes
    report = dict(_identity(review.identity), format=FORMAT, status=result["status"],
                  checks=current, previous=previous)
    _require(len(worker.encode(report).encode()) + 1 <= 32768, "Snapshot exceeds the reader limit")
    if show_map:
        print("Private local aliases. Keep this output off shared logs.", file=sys.stderr)
        for name, spec in (("Selected", review.spec), ("Prior", old)):
            for rule in spec:
                alias = aliases(rule)
                print(name, alias["id"], rule["id"], alias["file"], rule["file"], file=sys.stderr)
    return report


def sample(show_map=False):
    """Rerun the public two-file recording and change only the suppressed-count rule."""
    from examples import replay_patch as demo

    with TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        replay = demo.replay(folder)
        repo = folder / "project"
        old = folder / "checks.json"
        saved = folder / "record.json"
        updated = folder / "switched.json"
        original = worker.Review(repo, replay["base"], old, replay["repaired"]).verify_change()
        _require(original.get("receipt_id") == replay["receipt_id"], "Original receipt did not reproduce")
        worker._save(saved, original)
        updated.write_bytes(worker.encode(demo.switched_policy()).encode())
        review = worker.Review(repo, replay["base"], updated, replay["repaired"])
        report = snapshot(review, previous_policy=old, previous_receipt=saved, show_map=show_map)
        _require(report["status"] == "HOLD" and report["previous"]["changes"] ==
                 [dict(id="check-001", file="file-001", kind="changed")]
                 and [r["id"] for r in report["checks"] if not r["candidate_passed"]] == ["check-001"],
                 "Unexpected sample outcome")
        return report


def _ask(prompt):
    print(prompt, end=" ", flush=True, file=sys.stderr)
    line = sys.stdin.readline(8193)
    _require(0 < len(line) <= 8192, "Missing or oversized answer. Use a blank line to finish")
    return line.strip()


def _encoded_policy(policy):
    raw = (worker.encode(policy) + "\n").encode()
    _require(len(raw) <= 65536, "Draft exceeds the worker's policy limit")
    return checks.requirements(raw)


def draft(repo, base, file, function):
    """Collect independent expectations, then evaluate only the designated baseline."""
    version = 2 if function is not None else 1
    policy = dict(version=version, checks=[])
    _require(not git._git(repo, "rev-parse", "--show-prefix").strip(), "Choose a repository root")
    commit = git._commit(repo, base)
    print("Enter expectations from the specification, without consulting the proposed repair.",
          file=sys.stderr)
    question = "Arguments (e.g. [0,true])" if version == 2 else 'JSON path (e.g. ["options","limit"])'
    for index in range(1, 65):
        target = _ask(f"check-{index:03d} · {question}, blank to finish")
        if not target:
            break
        values = checks.decode(target.encode())
        expected = checks.decode(_ask("Expected JSON scalar (no default)").encode())
        _require(type(expected) in (type(None), str, bool, int),
                 "Use a string, integer, boolean or null. Python checks do not support strings")
        rule = dict(id=f"check-{index:03d}", file=file, equals=expected)
        rule.update(dict(function=function, args=values) if version == 2 else dict(path=values))
        policy["checks"].append(rule)
        _encoded_policy(policy)
    spec = _encoded_policy(policy)
    _, source = git._files(repo, commit, [file])
    rows = checks.evaluate(spec, dict(before=source, after=source))
    failures = [row["id"] for row in rows if not row["baseline_passed"]]
    _require(failures, "The chosen baseline already satisfies every expectation. Review the inputs")
    return dict(format=DRAFT, base=commit, policy=policy, baseline_failed=failures)


def approve(path, confirm):
    raw = worker._read(path, 131072, "draft")
    _require(sha256(raw).hexdigest() == confirm, "The confirmation must match the reviewed draft bytes")
    data = checks.decode(raw)
    _require(type(data) is dict and set(data) == {"format", "base", "policy", "baseline_failed"}
             and data["format"] == DRAFT and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", data["base"]),
             "Expected an offline policy draft")
    spec = _encoded_policy(data["policy"])
    failed = data["baseline_failed"]
    _require(type(failed) is list and failed and len(set(failed)) == len(failed)
             and set(failed) <= {r["id"] for r in spec}, "Invalid baseline summary")
    return data["policy"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="operation", required=True)
    for name, description in (
            ("sample", "Build a synthetic HOLD snapshot"),
            ("export", "Check committed revisions and export a redacted snapshot"),
            ("draft", "Create a draft from independent expectations for one baseline file"),
            ("approve", "Confirm a reviewed draft and save a local policy for Git checks")):
        cmd = commands.add_parser(name, help=description, allow_abbrev=False)
        cmd.add_argument("--out", type=Path, required=True, help="New file only")
        if name in ("sample", "export"):
            cmd.add_argument("--show-map", action="store_true", help="Print private aliases to stderr")
        if name in ("export", "draft"):
            cmd.add_argument("--repo", type=Path, required=True)
            cmd.add_argument("--base", required=True)
        if name == "export":
            cmd.add_argument("--candidate", default="HEAD")
            cmd.add_argument("--requirements", type=Path, required=True)
            cmd.add_argument("--previous-policy", type=Path)
            cmd.add_argument("--previous-receipt", type=Path)
        if name == "draft":
            cmd.add_argument("--file", required=True, help="Repository-relative file")
            cmd.add_argument("--function", help="Python function. Omit for JSON")
        if name == "approve":
            cmd.add_argument("--draft", type=Path, required=True)
            cmd.add_argument("--confirm", required=True, help="Digest of the reviewed draft")
    args = parser.parse_args(argv)
    try:
        if args.operation == "draft":
            result = draft(args.repo, args.base, args.file, args.function)
            worker._save(args.out, result)
            digest = sha256((worker.encode(result) + "\n").encode()).hexdigest()
            print("DRAFT · baseline failures ·", ", ".join(result["baseline_failed"]))
            print("Review the private draft before confirming SHA-256", digest)
            return 0
        if args.operation == "approve":
            worker._save(args.out, approve(args.draft, args.confirm))
            print("Local policy written. Run a separate verification for a verdict.")
            return 0
        if args.operation == "sample":
            result = sample(args.show_map)
        else:
            review = worker.Review(args.repo, args.base, args.requirements, args.candidate)
            result = snapshot(review, previous_policy=args.previous_policy,
                              previous_receipt=args.previous_receipt, show_map=args.show_map)
        worker._save(args.out, result)
        print("Historical snapshot ·", result["status"], "· recheck the selected inputs before use")
        return int(args.operation == "export" and result["status"] != "PASS")
    except FileExistsError:
        print("No output written. Choose an unused destination.", file=sys.stderr)
    except Invalid as exc:
        print(str(exc), file=sys.stderr)
    except (Exception, KeyboardInterrupt):
        print("Unable to complete this operation. Check inputs, Git and output permissions.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
