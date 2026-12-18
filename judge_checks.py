"""Boundary, equivalence, grader and invalid-input regression tests."""
import json
import subprocess
import sys
from pathlib import Path

import judge
import study

if not __debug__:
    raise SystemExit("Run without optimization")
judge.validate()
for rule, minimum in (("over", 5001), ("at-least", 5000)):
    for operator in (">", ">="):
        for threshold in (0, 1, 4799, 4999, 5000, 5001, 9999, 10000):
            observed = judge.check(rule, operator, threshold)
            start = threshold + (operator == ">")
            assert [c for c, _, _ in observed] == list(range(*sorted((start, minimum))))
            assert all(actual != required and required == (c >= minimum)
                       for c, actual, required in observed)
for invalid in (True, None, 50.5, -1, 10001, "0"):
    try:
        judge.check("over", ">", invalid)
    except ValueError:
        continue
    raise AssertionError("Accepted invalid threshold")
for option in ("3.5", "-1", "10001", "5000 or True"):
    proc = subprocess.run([sys.executable, "-B", "judge.py", "--cents", option],
                          cwd=judge.ROOT, capture_output=True)
    assert proc.returncode == 2
for name in "abcd":
    truth=json.loads((judge.ROOT / f"frozen/truth/{name}.json").read_bytes())
    key=truth["key"]
    for field, value in [
        ("directive", key["roots"][0]),
        ("paths", [p[:1]+p[-1:] for p in key["paths"]]),
        ("behavior_changed", not key["behavior_changed"]),
        ("remaining_tests", key["roots"][:1]),
        ("remaining_approvals", [key["paths"][0][0]]),
        ("counterexample_cents", None if key["behavior_changed"] else 5000),
        ("verdict", "HOLD" if key["verdict"] == "PASS" else "PASS"),
    ]:
        result=study.grade({**key,field:value},**truth)
        assert not result[field]
        if field=="counterexample_cents":
            assert not result["execute"]
print("PASS · 32 checkout variants, 10 invalid thresholds, 28 altered answers")
