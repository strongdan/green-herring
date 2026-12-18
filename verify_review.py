"""Reproduce the review in a temporary copy. No inference or downloads."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from qa_checks import verify_inventory

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", action="store_true", help="Also run local Playwright tests")
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Run without optimization")
    checked=verify_inventory(ROOT)
    if checked is not None:
        print(f"PASS: {checked} source inventory hashes",flush=True)
    with tempfile.TemporaryDirectory() as dest:
        tree = Path(dest) / "review copy"
        shutil.copytree(ROOT, tree, ignore=shutil.ignore_patterns("__pycache__", ".git", ".venv"))
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")

        def run(*args, expected=0, cwd=tree, capture=False):
            print("Checking", *args, flush=True)
            proc = subprocess.run([sys.executable, "-B", *args], cwd=cwd, env=env,
                                  stdout=subprocess.PIPE if capture else None)
            if proc.returncode != expected:
                raise SystemExit(f"Expected exit {expected}, got {proc.returncode}")
            return proc.stdout

        for command in (("witness.py","test"), ("study.py","verify"), ("checks.py",),
                        ("judge_checks.py",), ("recorded_checks.py",), ("comparison_checks.py",), ("scenario_checks.py",), ("git_replay_checks.py",), ("qa_checks.py",)):
            run(*command)
        if run("comparison.py",capture=True).splitlines() != (tree/"comparison.json").read_bytes().splitlines():
            raise SystemExit("Different comparison report")
        run("judge.py",expected=1)
        run("judge.py","--rule","over","--operator",">","--cents","5000")
        run("judge.py","--recording")
        run("verify.py",cwd=tree/"base")
        for name in ("index.html","Unanimous.html","git-replay.json"):
            (tree/name).unlink()
        run("build.py")
        for name in ("index.html","Unanimous.html","git-replay.json"):
            if (tree/name).read_bytes() != (ROOT/name).read_bytes():
                raise SystemExit("Different page: "+name)
        if args.browser:
            run("browser_checks.py")
        print("PASS · review reproduced" + (" with browser checks" if args.browser else " without browser checks"))


if __name__ == "__main__":
    main()
