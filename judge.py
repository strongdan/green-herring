"""Offline checkout check and recorded workflow replay. No provider client."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import recorded
import witness
import study

ROOT = Path(__file__).resolve().parent
BASE = ROOT / "base"
LOCKS = {
    "base/SHA256SUMS": "09e2f323079609b7c556137f9a27f1502ae26381488127dcc87c7c7098921d9c",
    "frozen/manifest.json": "4b6139df0a664c391298d4381941cac446bf069355199d3c7fb0d74e2a6d23c5",
}


def validate():
    if not __debug__:
        raise SystemExit("Run without optimization")
    files = dict(LOCKS)
    for line in (BASE / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        files["base/" + name] = digest
    for path, digest in files.items():
        if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != digest:
            raise SystemExit("Changed evidence in " + path)
    study.verify()


def checkout(cents, operator, threshold):
    if operator == ">=":
        return cents >= threshold
    if operator == ">":
        return cents > threshold
    raise ValueError("Unsupported comparison")


def check(policy, operator, threshold):
    if type(threshold) is not int or not 0 <= threshold <= 10000:
        raise ValueError("Threshold must be whole cents from 0 to 10000")
    label = {"over": "lake", "at-least": "pine"}[policy]
    failures = []
    for cents in range(10001):
        actual = checkout(cents, operator, threshold)
        required = witness.reference(label, cents)
        if type(actual) is not bool or actual != required:
            failures.append((cents, actual, required))
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rule", choices=["over", "at-least"], default=None)
    parser.add_argument("--operator", choices=[">", ">="], default=None)
    parser.add_argument("--cents", type=int, default=None)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--case", choices=recorded.CASES, help="Replay one recorded Savant input and its controls")
    parser.add_argument("--choice", choices=list("ABC"), help="Check a local candidate for --case")
    mode.add_argument("--recording", action="store_true", help="Replay the separate transit workflow and patch")
    args = parser.parse_args()
    if args.choice and not args.case:
        parser.error("--choice requires --case")
    if (args.case or args.recording) and any(v is not None for v in (args.rule,args.operator,args.cents)):
        parser.error("Checkout options cannot be used with the transit recording")
    args.rule = args.rule or "over"
    args.operator = args.operator or ">="
    args.cents = 5000 if args.cents is None else args.cents
    if not 0 <= args.cents <= 10000:
        parser.error("Use 0 to 10000 cents")
    validate()
    if args.case:
        return recorded.command(args.case, args.choice)
    if args.recording:
        for script in ("workflow.py", "examples/replay_patch.py"):
            subprocess.run([sys.executable, "-B", script], cwd=BASE, check=True)
        return 0
    failures = check(args.rule, args.operator, args.cents)
    print(study.documents("lake" if args.rule == "over" else "pine", True)["D85"])
    print(f"Free when subtotal {args.operator} {args.cents} cents")
    print(f"{len(failures)} mismatches in 10,001 checks")
    if failures:
        cents, actual, required = failures[0]
        print(f"HOLD at ${cents/100:.2f} · free shipping is {actual}, expected {required}")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
