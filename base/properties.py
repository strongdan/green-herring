"""Deterministic local regression sweeps for the two transit policies."""

import json
from datetime import datetime, timedelta
from itertools import chain, permutations

import alternate
import bench


def _ridership():
    for riders in chain((None,), range(10_000)):
        for cached in (False, True):
            yield {"riders": riders, "cached": cached}


def _dates():
    # Leap day, two kinds of February rollover, year and month rollover,
    # and an ordinary day. Test the minute before, at and after each boundary.
    days = ("2000-02-29", "2024-03-01", "2025-03-01",
            "2026-01-01", "2026-05-01", "2026-07-15")
    for offset in range(-12, 15):
        instants = {datetime(2000, 1, 1), datetime(2099, 12, 31, 23, 59)}
        for day in days:
            midnight = datetime.fromisoformat(day)
            # UTC midnight, fixed cutoff, local midnight and local cutoff.
            for hour in (0, 12, -offset, 4 - offset):
                for minute in (-1, 0, 1):
                    instants.add(midnight + timedelta(hours=hour, minutes=minute))
        for instant in sorted(instants):
            yield {"utc": instant.strftime("%Y-%m-%dT%H:%MZ"), "offset": offset}


def _logs():
    # One trip returns to its first route. Both trips can share a route.
    events = (("T7", 1, "A"), ("T7", 10, "B"), ("T7", 99, "A"),
              ("T8", 2, "A"), ("T8", 9, "C"))
    for length in range(1, len(events) + 1):
        for order in permutations(events, length):
            # Replay the earliest delivery after every partial log, then
            # extend complete logs through the eight-event input limit.
            for replay in range(4 if length == len(events) else 2):
                yield {"events": [bench._event(*row) for row in order + order[:replay]]}


_PROBES = {"missing": _ridership, "midnight": _dates, "reroute": _logs}


def sweep(case, patch, switched: bool):
    """Check the chosen function directly, stopping at the first failing input."""
    if type(case) is not str or case not in _PROBES:
        raise ValueError("Unknown case")
    choices = bench._CASES[case][3]
    if type(patch) is not str or patch not in choices:
        raise ValueError("Unknown patch")
    if type(switched) is not bool:
        raise ValueError("Expected a boolean policy flag")

    candidate = choices[patch][1]
    oracle = alternate._expected if switched else bench._oracle
    count = 0
    for count, probe in enumerate(_PROBES[case](), 1):
        expected = oracle(case, probe)
        # Keep the original log intact for diagnostics even if a candidate
        # changes its input. The other two cases only take scalar arguments.
        args = {"events": [dict(row) for row in probe["events"]]} if case == "reroute" else probe
        try:
            actual = candidate(**args)
        except Exception as exc:
            observed = f"raised {type(exc).__name__}"
        else:
            if actual == expected:
                continue
            observed = f"got {actual!r}"
        example = f"{json.dumps(probe, sort_keys=True)} expected {expected!r}, {observed}"
        return {"passed": False, "count": count, "example": example}
    if not count:
        raise ValueError("Empty sweep")
    return {"passed": True, "count": count, "example": ""}
