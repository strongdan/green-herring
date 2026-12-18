"""Reject bad citations and wrong fixes, including fixes that pass the example."""
import subprocess
import sys
import judge
import recorded

judge.validate()
ctx = recorded.load()
plans = ctx[0]["savant"]["answer"]
for i, (key, correct, near, control) in enumerate([
    ("missing", "B", "A", "Observed zero"),
    ("midnight", "C", "B", "East of UTC"),
    ("reroute", "A", "B", "Late correction"),
]):
    plan = plans[key]
    ids = plan["ids"]
    other = plans[recorded.CASES[(i+1)%3]]["ids"]
    for wrong in (ids[::-1], [ids[0]]*3, [ids[0],other[1],ids[2]], other):
        try:
            recorded.replay(ctx, key, plan_override=dict(plan, ids=wrong))
        except ValueError as error:
            assert "Invalid citations" in str(error)
        else:
            raise AssertionError("Accepted incorrect evidence")
    for choice in "ABC":
        result = recorded.replay(ctx,key,choice)
        assert result["passed"] == result["recorded"] == (choice == correct)
        assert result["matched"] == (choice in (near, correct))
        assert (not result["failures"]) == (choice == correct)
        if choice == near:
            assert result["failures"][0]["name"] == control
        cmd = [sys.executable, "-B", "judge.py", "--case", key]
        if choice != correct:
            cmd += ["--choice", choice]
        proc = subprocess.run(cmd, cwd=judge.ROOT, capture_output=True, text=True)
        assert proc.returncode == int(choice != correct) and all(id in proc.stdout for id in ids)
        assert proc.stdout.rstrip().endswith("PASS" if choice == correct else "HOLD")
        if choice == near:
            assert "Failed " + control in proc.stdout
for flags in ("--case missing --recording","--choice A","--case reroute --cents 0",
              "--recording --operator >","--case midnight --choice D"):
    proc = subprocess.run([sys.executable, "-B", "judge.py", *flags.split()],
                          cwd=judge.ROOT, capture_output=True)
    assert proc.returncode == 2
print("PASS · 12 corrupted citation sets, 9 candidate replays, 5 incompatible or invalid commands")
