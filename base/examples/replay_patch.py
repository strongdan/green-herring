"""Reconstruct a recorded Git patch and verify both sets of transit checks offline."""
import argparse
from datetime import date, datetime, timedelta
import hashlib
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bench
from examples.git_demo import git_command
import git_change
import plan_adapter
import verdict


PATCH = Path(__file__).with_name("transit.patch")
PATCH_SHA256 = "28571ea70bbbd449f95254cd099c92db3da56969d3d31e4e2fb2d5af5cd71968"
CAPTURE_SHA256 = "4d3933bd31aa16d67838cfcc3091c940e839ccdf23ac1a5a4fd8ab0fcfd3ef0d"
BASE = "a62ce37a5fec18e0bc1c9a6e915a1a7a9e109252"
PARTIAL = "aa4d4b075fc6b42d055234c42a9fb0b5c521a127"
REPAIRED = "f97df240b813fc4b3012311f15e73dc5f0e7a16c"
PRIMARY = "567d649e2a3dd664995b6735a4bb79ac99457b33e9546294009bc51eea252b7a"
INDEPENDENT = "b8958abd7ee953ba8d66b9992229c6f18d6f7dfedebaeeffd15e63627d125d0c"


class TrialError(ValueError):
    pass


def sources(plan, stage):
    """Translate approved choices to trusted templates. Never splice planner prose into code."""
    choice = plan["patches"]
    if choice["missing"] != "B" or choice["midnight"] != "C":
        raise TrialError("This fixture requires the original cache and local-calendar contracts")
    specs = bench.specs()
    count = specs["missing"]["options"][choice["missing"]]
    day = specs["midnight"]["options"][choice["midnight"]]
    return {
        "counts.py": (
            f"# {count}. Keep None distinct from measured zero on a cache hit.\n"
            "def cache_count(riders, cached):\n    return "
            + {"base": "(riders or 0) if cached else riders",
               "partial": "(riders or None) if cached else riders", "fixed": "riders"}[stage] + "\n"),
        "service.py": (
            f"# {day}. The service day starts at 04:00 local time.\n"
            "# Return the day relative to the UTC date. Offset hours are east of UTC.\n"
            "def day_shift(utc_minute, offset_hours):\n    return "
            + {"base": "(utc_minute - 240) // 1440",
               "partial": "(utc_minute + offset_hours * 60) // 1440",
               "fixed": "(utc_minute + offset_hours * 60 - 240) // 1440"}[stage] + "\n"),
    }


def policy(*, unseen=False):
    """Project the independent transit oracles onto scalar Python fixtures."""
    rows = []
    for cached in (True, False):
        for value in ((1, 53, 9999) if unseen else (None, 0, 52)):
            cell = bench._oracle("missing", dict(riders=value, cached=cached))
            rows.append(dict(file="counts.py", function="cache_count", args=[value, cached],
                             id=f"riders-{value}-{cached}", equals=None if cell == "blank" else int(cell)))
    visible = [(600, -8), (719, -8), (720, -8), (1020, 9), (1300, 14), (0, -12)]
    # Exercise 03:59 and 04:00 local time across every supported UTC offset.
    hidden = [((minute - offset * 60) % 1440, offset)
              for offset in range(-12, 15) for minute in (239, 240)]
    midnight = datetime(2024, 1, 2)
    for minute, offset in ([p for p in hidden if p not in visible] if unseen else visible):
        instant = (midnight + timedelta(minutes=minute)).strftime("%Y-%m-%dT%H:%MZ")
        day = bench._oracle("midnight", dict(utc=instant, offset=offset))
        rows.append(dict(file="service.py", function="day_shift", args=[minute, offset],
                         id=f"date-{minute}-{offset}", equals=(date.fromisoformat(day) - midnight.date()).days))
    return dict(version=2, checks=rows)


def create_project(folder, plan):
    repo = folder / "project"
    repo.mkdir()
    git_command(repo, "init", "-q", "-b", "main", "--template=", "--object-format=sha1")
    for stage in ("base", "partial"):
        for name, text in sources(plan, stage).items():
            (repo / name).write_bytes(text.encode())
        git_command(repo, "add", "counts.py", "service.py")
        git_command(repo, "commit", "-qm", "Transit projection " + stage)
    return repo


def _expect_failures(report, cases, expected, message):
    """A HOLD only proves the example if all checks ran and exactly the intended ones failed."""
    rows = report.get("checks", [])
    if (report.get("status") != "HOLD" or "receipt_id" in report
            or len(cases) != 12 or not git_change._coverage(cases, rows, preview=False)):
        raise TrialError(message)
    failed = [row["id"] for row in rows if not row["candidate_passed"]]
    if failed != expected:
        raise TrialError(message)
    return failed


def switched_policy():
    changed = policy()
    rule = changed["checks"][0]
    if rule["id"] != "riders-None-True" or rule["equals"] is not None:
        raise TrialError("Expected the original suppressed-count rule")
    rule["equals"] = -1
    return changed


def extra_checks(repo, rules, result, *, changed_review=None):
    """Test unseen examples, then change one requirement in a separate snapshot."""
    with TemporaryDirectory() as tmp:
        checks, evidence = Path(tmp) / "checks.json", Path(tmp) / "receipt.json"
        checks.write_bytes(git_change.encode(policy(unseen=True)).encode())
        record = git_change.Review(repo, result["base"], checks, result["repaired"]).verify_change()
        if record["status"] != "PASS":
            raise TrialError("The implementation failed the independent checks")
        primary = git_change.Review(repo, result["base"], rules, result["repaired"]).verify_change()
        if primary["status"] != "PASS" or primary.get("receipt_id") != result["receipt_id"]:
            raise TrialError("The supplied checks no longer match the implementation receipt")
        git_change._save(evidence, primary)
        # Simulate switching to the second operator's policy for a suppressed cached count.
        changed = switched_policy()
        rule = changed["checks"][0]
        before = policy()["checks"][0]["equals"]
        checks.write_bytes(git_change.encode(changed).encode())
        stale = git_change.Review(repo, result["base"], checks, result["repaired"], evidence).inspect_evidence()
        if stale != git_change.hold("Receipt mismatch for requirements_sha256. Review the current inputs again"):
            raise TrialError("Could not demonstrate rejection of a stale receipt")

        # The receipt check stopped before execution. Test the same commit again without it.
        fresh = git_change.Review(repo, result["base"], checks, result["repaired"])
        report = fresh.verify_change()
        failed = _expect_failures(report, changed["checks"], [rule["id"]],
                                  "Expected only the suppressed-count failure under the changed policy")
        digest = git_change.digest(changed)
        if fresh.identity["requirements_sha256"] != digest:
            raise TrialError("The recheck used a different policy")
        if changed_review is not None:
            changed_review.update(report)
        total = len(report["checks"])
        recheck = dict(status=report["status"], passed=total - len(failed), total=total,
                       failed_checks=failed, before=before, after=rule["equals"], requirements_sha256=digest)
        return dict(independent_checks=len(record["checks"]), independent_receipt=record["receipt_id"],
                    changed_requirements=stale["status"], policy_recheck=recheck)


def reconstruct(folder, repo, raw):
    """Use the exact patch bytes and author metadata from the recorded synthetic trial."""
    patch = folder / "checked.patch"
    patch.write_bytes(raw)
    git_command(repo, "apply", "--index", str(patch))
    tree = git_command(repo, "write-tree")
    identity = "Green Herring <repair@example.invalid> 1797467705 +0000"
    body = (f"tree {tree}\nparent {PARTIAL}\nauthor {identity}\ncommitter {identity}\n\n"
            "Proposed file repair\n")
    commit = folder / "commit"
    commit.write_bytes(body.encode("ascii"))
    return git_command(repo, "hash-object", "-t", "commit", "-w", str(commit))


def adapt(folder, repo, recheck):
    """A hand-written follow-up, separate from the recorded model proposal."""
    counts = repo / "counts.py"
    counts.write_bytes(
        b"# New operator. Only suppressed cache hits use the -1 placeholder.\n"
        b"def cache_count(riders, cached):\n"
        b"    return -1 if cached and riders is None else riders\n")
    git_command(repo, "add", "counts.py")
    tree = git_command(repo, "write-tree")
    updated = git_command(repo, "commit-tree", tree, "-p", REPAIRED, "-m", "Adapt the cache to the new operator")
    checks = folder / "switched.json"
    checks.write_bytes(git_change.encode(switched_policy()).encode())
    fresh = git_change.Review(repo, REPAIRED, checks, updated).verify_change()
    if (fresh["status"] != "PASS" or fresh["requirements_sha256"] != recheck["requirements_sha256"]
            or fresh["changed_files"] != ["counts.py"] or len(fresh["checks"]) != 12
            or [r["id"] for r in fresh["checks"] if not r["baseline_passed"]] != recheck["failed_checks"]):
        raise TrialError("The new implementation did not resolve the exact failure")
    # The 58 extra inputs are unchanged. Their failing baseline remains the original project.
    checks.write_bytes(git_change.encode(policy(unseen=True)).encode())
    independent = git_change.Review(repo, BASE, checks, updated).verify_change()
    if independent["status"] != "PASS" or len(independent["checks"]) != 58:
        raise TrialError("The updated implementation failed independent checks")
    old = git_change.Review(repo, REPAIRED, folder / "checks.json", updated).verify_change()
    _expect_failures(old, policy()["checks"], ["riders-None-True"],
                     "The adapted patch must remain incompatible with the old rule")
    return dict(source="offline fixture", status=fresh["status"], repaired=updated,
                visible_checks=len(fresh["checks"]), independent_checks=len(independent["checks"]),
                receipt_id=fresh["receipt_id"], independent_receipt=independent["receipt_id"],
                original_policy=old["status"])


def replay(folder, *, changed_review=None):
    plan = plan_adapter.verified_plan()
    if plan["source_sha256"] != CAPTURE_SHA256 or not plan["advisor"]:
        raise TrialError("The original paired capture is required")
    raw = git_change._read(PATCH, 65536, "recorded transit patch")
    if hashlib.sha256(raw).hexdigest() != PATCH_SHA256:
        raise TrialError("The recorded patch changed")
    repo = create_project(folder, plan)
    if git_command(repo, "rev-parse", "HEAD~1") != BASE or git_command(repo, "rev-parse", "HEAD") != PARTIAL:
        raise TrialError("The original transit commits did not reproduce")
    rules = folder / "checks.json"
    original = policy()
    rules.write_bytes(git_change.encode(original).encode())
    partial = git_change.Review(repo, BASE, rules, PARTIAL).verify_change()
    failed = _expect_failures(partial, original["checks"],
                              ["riders-0-True", "date-600--8", "date-719--8", "date-1020-9"],
                              "The partial correction did not reproduce the four failures")
    repaired = reconstruct(folder, repo, raw)
    if repaired != REPAIRED:
        raise TrialError("The patch did not reproduce the original Git commit")
    result = dict(base=BASE, candidate=PARTIAL, repaired=repaired, receipt_id=PRIMARY)
    extra = extra_checks(repo, rules, result, changed_review=changed_review)
    if extra["independent_receipt"] != INDEPENDENT or extra["independent_checks"] != 58:
        raise TrialError("The independent receipt did not reproduce")
    followup = adapt(folder, repo, extra["policy_recheck"])
    return dict(result, **extra, status="PASS", failed_checks=failed, visible_checks=len(original["checks"]),
                followup=followup,
                patch_sha256=PATCH_SHA256, capture_sha256=CAPTURE_SHA256, provider_calls=0,
                planner=plan["planner"]["model"], records=plan["planner"]["records"],
                choices=plan["patches"], advice=plan["advisor"]["choices"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true")
    output.add_argument("--junit", action="store_true", help="Report the original patch under the new rule (exit 1)")
    args = parser.parse_args(argv)
    changed = {}
    try:
        with TemporaryDirectory() as tmp:
            report = replay(Path(tmp).resolve(), changed_review=changed)
    except (TrialError, plan_adapter.PlanError) as exc:
        report = git_change.hold(str(exc))
    except (Exception, KeyboardInterrupt):
        report = git_change.hold("Incomplete replay. Check Git, the bundled files and the Python environment")
    if args.json:
        fields = verdict.fields("replay", "complete" if report["status"] == "PASS" else "incomplete",
                                "HOLD", "recorded-patch-under-simulated-policy")
        print(git_change.encode(dict(report, **fields)))
    elif args.junit:
        print(verdict.junit(changed if report["status"] == "PASS" else report))
        return 1  # This mode grades the unadapted patch, not the replay exercise.
    elif report["status"] == "HOLD":
        print("HOLD · " + report["reason"])
    else:
        print(f'Recorded Savant · {report["records"]:,} handoffs · Snap advice · 0 new model calls')
        print("Partial repair · HOLD · four checks failed, including measured zero")
        print(f'Recorded two-file patch · {report["repaired"][:12]}')
        print(f'{report["visible_checks"]} supplied checks · PASS · {report["receipt_id"]}')
        print(f'{report["independent_checks"]} withheld checks · PASS · {report["independent_receipt"]}')
        print("Simulated policy change · HOLD · the original receipt no longer applies")
        check = report["policy_recheck"]
        print(f'Fresh check · {check["status"]} · {check["passed"]}/{check["total"]} passed · '
              f'{check["failed_checks"][0]} returned blank, expected {check["after"]}')
        fix = report["followup"]
        print(f'Offline follow-up · {fix["repaired"][:12]} · PASS · 12 updated and 58 withheld cases')
        print("Replay PASS · original patch on HOLD under new rule · follow-up on HOLD under old rule")
    return int(report["status"] != "PASS")


if __name__ == "__main__":
    sys.exit(main())
