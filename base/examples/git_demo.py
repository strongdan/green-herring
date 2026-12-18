"""Apply an offline transit plan to a disposable Git repository and review both commits."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import git_change
from plan_adapter import PlanError, verified_plan


def git_command(repo, *args, deadline=None):
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT") if k in os.environ}
    # Identical plans should yield identical commits even across machines.
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_AUTHOR_DATE="2026-01-01T00:00:00Z", GIT_COMMITTER_DATE="2026-01-01T00:00:00Z")

    timeout = 10 if deadline is None else min(10, deadline - time.monotonic())
    if timeout <= 0:
        raise TimeoutError
    return subprocess.run(["git", "-c", "user.name=Transit fixture", "-c",
                           "user.email=fixture@example.invalid", *args],
                          cwd=repo, env=env, check=True, capture_output=True,
                          timeout=timeout).stdout.strip().decode("ascii")


def fixture(folder, patches, *, source=False):
    repo = folder / "repo"
    repo.mkdir()

    def commit(message, name, content):
        (repo / name).write_bytes((content + "\n").encode())
        git_command(repo, "add", name)
        git_command(repo, "commit", "-qm", message)

    git_command(repo, "init", "-q", "-b", "main", "--template=", "--object-format=sha1")
    if source:
        # Extract the pure value transformation from the ridership case. The
        # approved choices are fixed here. No planner text becomes Python.
        header = "def cache_count(riders, cached):\n    return "
        choices = {"A": "(riders or None) if cached else riders",
                   "B": "riders",
                   "C": "-1 if cached and riders is None else riders"}
        filespec = "counts.py"
        commit("Cache missing counts as zero", filespec, header + "(riders or 0) if cached else riders")
        commit("Preserve suppressed and observed counts", filespec, header + choices[patches["missing"]])
        cases = [("suppressed", None, True), ("zero", 0, True), ("observed", 8, True),
                 ("uncached", None, False)]
        checks = [dict(id=name, file=filespec, function="cache_count", args=[value, cached],
                       equals=value) for name, value, cached in cases]
    else:
        # The acceptance criteria are independent of the planner's output.
        expected = {"missing": "B", "midnight": "C", "reroute": "A"}
        checks = [dict(id=key, file="transit.json", path=["repairs", key], equals=value)
                  for key, value in expected.items()]
        checks.append(dict(id="zero", file="transit.json", path=["observed_zero"], equals=0))
        legacy = {"repairs": {key: "legacy" for key in expected}, "observed_zero": 0}
        config = {"repairs": patches, "observed_zero": 0}
        commit("Use the legacy transit rules", "transit.json", git_change.encode(legacy))
        commit("Apply the three reviewed transit repairs", "transit.json", git_change.encode(config))
    rules = folder / "requirements.json"
    spec = dict(version=2 if source else 1, checks=checks)
    rules.write_bytes((json.dumps(spec, indent=2) + "\n").encode())
    return repo, rules


def demo(folder, args):
    plan = verified_plan(args.plan)
    repo, rules = fixture(folder, plan["patches"], source=args.source)
    receipt = folder / "receipt.json"
    review_args = ["--repo", str(repo), "--base", "HEAD~1", "--requirements", str(rules)]
    if not args.json:
        print(f'Offline {plan["source"]} · {plan["planner"]["model"]} · 0 provider calls')
    output = ["--json"] if args.json else []
    if args.preflight:
        return git_change.main([*review_args, "--preflight", *output])
    if args.keep:
        (folder / "plan.json").write_bytes((git_change.encode(plan) + "\n").encode())
    return git_change.main([*review_args, "--save", str(receipt), *output])


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", action="store_true", help="Review a committed Python function")
    parser.add_argument("--keep", type=Path, help="Create a new folder for inspection")
    parser.add_argument("--plan", type=Path, help="Use a separately supplied offline plan")
    parser.add_argument("--json", action="store_true", help="Print just the Git review JSON")
    parser.add_argument("--preflight", action="store_true", help="Prepare the demo and preview Git checks")
    args = parser.parse_args()
    try:
        if args.keep:
            args.keep.mkdir(mode=0o700)
            return demo(args.keep, args)
        with TemporaryDirectory() as tmp:
            return demo(Path(tmp), args)
    except PlanError as exc:
        reason = str(exc)
    except FileExistsError:
        reason = "Choose a new folder for the demo"
    except (ValueError, OSError, subprocess.SubprocessError):
        reason = "Could not verify the offline plan or prepare the Git fixture"
    print(git_change.encode(git_change.hold(reason)) if args.json else "HOLD · " + reason)
    return 1


if __name__ == "__main__":
    sys.exit(main())
