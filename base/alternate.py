"""Local QA for the other service cohorts, using the same executable patches."""
from datetime import datetime, timedelta

import bench


def _expected(case, probe):
    """Compute the other contract's answer on an already validated probe."""
    if case == "missing":
        if probe["riders"] is None:
            return "-1" if probe["cached"] else "blank"
        return str(probe["riders"])
    if case == "midnight":
        # The clearinghouse's 04:00 at UTC-8 falls at exactly 12:00 UTC.
        instant = datetime.fromisoformat(probe["utc"][:-1])
        day = instant.date()
        return (day - timedelta(days=1) if instant.hour < 12 else day).isoformat()

    # Read back from the end of the log. The first match for each trip
    # determines its route, regardless of the revision number.
    events = probe["events"]
    trips = {row["trip"] for row in events}
    routes = [
        next(row["route"] for row in reversed(events) if row["trip"] == trip)
        for trip in trips
    ]
    return " · ".join(f"{route} × {routes.count(route)}" for route in sorted(set(routes)))


def _log(*entries):
    return {"events": [{"trip": t, "rev": v, "route": r} for t, v, r in entries]}


# The literal expectations also serve as cross-checks on the oracle in tests.
_CONTROLS = {
    "missing": [
        ("Cached suppression", {"riders": None, "cached": True}, "-1"),
        ("Observed zero", {"riders": 0, "cached": True}, "0"),
        ("Uncached suppression", {"riders": None, "cached": False}, "blank"),
        ("Positive count", {"riders": 52, "cached": True}, "52"),
        ("Uncached zero", {"riders": 0, "cached": False}, "0"),
    ],
    "midnight": [
        ("03:59 at UTC−8", {"utc": "2026-01-01T11:59Z", "offset": 2}, "2025-12-31"),
        ("04:00 at UTC−8", {"utc": "2026-01-01T12:00Z", "offset": -12}, "2026-01-01"),
        ("East of UTC", {"utc": "2026-03-20T19:00Z", "offset": 9}, "2026-03-20"),
        ("Leap day", {"utc": "2024-03-01T08:00Z", "offset": 0}, "2024-02-29"),
        ("Summer cutoff", {"utc": "2026-07-01T11:30Z", "offset": -7}, "2026-06-30"),
    ],
    "reroute": [
        ("Duplicate arrival", _log(("1", 1, "N"), ("1", 1, "N")), "N × 1"),
        ("Late lower revision", _log(("1", 2, "S"), ("1", 1, "N")), "N × 1"),
        ("Shared route", _log(("1", 1, "N"), ("2", 1, "N")), "N × 2"),
        ("Newer arrival", _log(("1", 1, "N"), ("1", 2, "S")), "S × 1"),
        ("Interleaved trips", _log(("1", 9, "E"), ("2", 1, "S"), ("1", 3, "N")),
         "N × 1 · S × 1"),
    ],
}


def evaluate(case, patch, probe):
    """Change the policy and controls while preserving the code under test."""
    result = bench.evaluate(case, patch, probe)
    expected = _expected(case, probe)
    reproduced = result["before"] != expected
    result.update(
        expected=expected,
        reproduced=reproduced,
        repaired=reproduced and result["after"] == expected,
        checks=[
            {"name": name, "passed": bench.evaluate(case, patch, sample)["after"] == wanted}
            for name, sample, wanted in _CONTROLS[case]
        ],
    )
    return result
