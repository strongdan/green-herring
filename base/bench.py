"""A synthetic transit release and deterministic QA worker.

Only named, local functions run. A planner can supply JSON fixtures and choose
one of three candidate repairs. Expected values come from independent oracles.
"""

import csv
import difflib
import inspect
import io
import json
import re
from collections import Counter
from datetime import datetime, timedelta, timezone


def _cache(value):
    return json.loads(json.dumps({"riders": value}))["riders"]


def _csv_cell(value):
    stream = io.StringIO()
    csv.writer(stream).writerow(["T7", value])
    return next(csv.reader([stream.getvalue()]))[1] or "blank"


def ridership(riders, cached):
    if cached:
        riders = _cache(riders or 0)
    return _csv_cell(riders)


def ridership_A(riders, cached):
    if cached:
        riders = _cache(riders or None)
    return _csv_cell(riders)


def ridership_B(riders, cached):
    if cached:
        riders = _cache(riders)
    return _csv_cell(riders)


def ridership_C(riders, cached):
    if cached:
        riders = _cache(-1 if riders is None else riders)
    return _csv_cell(riders)


def _instant(utc):
    return datetime.strptime(utc, "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)


def service_date(utc, offset):
    instant = _instant(utc)
    return (instant - timedelta(hours=4)).date().isoformat()


def service_date_A(utc, offset):
    instant = _instant(utc).astimezone(timezone(timedelta(hours=offset)))
    return instant.date().isoformat()


def service_date_B(utc, offset):
    instant = _instant(utc).astimezone(timezone(timedelta(hours=-8)))
    return (instant - timedelta(hours=4)).date().isoformat()


def service_date_C(utc, offset):
    instant = _instant(utc).astimezone(timezone(timedelta(hours=offset)))
    return (instant - timedelta(hours=4)).date().isoformat()


def _counts(rows):
    counts = Counter(row["route"] for row in rows)
    return " · ".join(f"{route} × {n}" for route, n in sorted(counts.items()))


def trips(events):
    latest = {}
    for row in events:
        key = (row["trip"], row["route"])
        if key not in latest or row["rev"] > latest[key]["rev"]:
            latest[key] = row
    return _counts(latest.values())


def trips_A(events):
    latest = {}
    for row in events:
        key = row["trip"]
        if key not in latest or row["rev"] > latest[key]["rev"]:
            latest[key] = row
    return _counts(latest.values())


def trips_B(events):
    latest = {}
    for row in events:
        key = row["trip"]
        latest[key] = row
    return _counts(latest.values())


def trips_C(events):
    latest = {}
    for row in events:
        key = (row["trip"], row["rev"])
        latest[key] = row
    return _counts(latest.values())


_CASES = {
    "missing": (
        "Ridership export",
        '{"riders": null or integer 0–9999, "cached": boolean}. '
        '_cache is a JSON round trip. _csv_cell renders the exported riders field.',
        ridership, {
            "A": ("Cache all falsy inputs as null", ridership_A),
            "B": ("Serialize the input as received", ridership_B),
            "C": ("Encode absent counts as -1 in cache", ridership_C),
        }
    ),
    "midnight": (
        "Service date",
        '{"utc": "YYYY-MM-DDTHH:MMZ", "offset": integer -12..14}. '
        'Year 2000–2099. Offset in hours east of UTC. _instant parses UTC.',
        service_date, {
            "A": ("Use the local calendar date", service_date_A),
            "B": ("Apply the cutoff in a fixed UTC−8 zone", service_date_B),
            "C": ("Apply the cutoff in the supplied local zone", service_date_C),
        }
    ),
    "reroute": (
        "Route totals",
        '{"events": [{"trip": string, "rev": integer 1–99, "route": string}, ...]}. '
        '1–8 events. Codes are 1–6 uppercase ASCII letters or digits. A trip and '
        'revision must name one route. _counts counts rows by route.',
        trips, {
            "A": ("Keep the greatest revision per trip", trips_A),
            "B": ("Keep the last arrival per trip", trips_B),
            "C": ("Keep one event per trip and revision", trips_C),
        }
    ),
}


def _event(trip, rev, route):
    return {"trip": trip, "rev": rev, "route": route}


def examples():
    return {
        "missing": {"patch": "B", "probe": {"riders": None, "cached": True}},
        "midnight": {"patch": "C", "probe": {"utc": "2026-07-11T09:15Z", "offset": -8}},
        "reroute": {"patch": "A", "probe": {"events": [
            _event("T7", 1, "A"), _event("T7", 2, "B")
        ]}},
    }


def specs():
    return {
        case: {
            "title": title, "interface": interface, "source": inspect.getsource(base),
            "options": {key: text for key, (text, _) in choices.items()},
        }
        for case, (title, interface, base, choices) in _CASES.items()
    }


def _fields(obj, *names):
    if type(obj) is not dict or obj.keys() != set(names):
        raise ValueError(f"Expected exactly {', '.join(names)}")


def _integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"Expected integer between {low} and {high}")


def _oracle(case, probe):
    if case == "missing":
        _fields(probe, "riders", "cached")
        if type(probe["cached"]) is not bool:
            raise ValueError("Expected a boolean cache flag")
        value = probe["riders"]
        if value is None:
            return "blank"
        _integer(value, 0, 9999)
        return str(value)
    if case == "midnight":
        _fields(probe, "utc", "offset")
        utc, offset = probe["utc"], probe["offset"]
        _integer(offset, -12, 14)
        if type(utc) is not str or not re.fullmatch(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}Z", utc):
            raise ValueError("Expected UTC minute in the form YYYY-MM-DDTHH:MMZ")
        local = datetime.fromisoformat(utc[:-1]) + timedelta(hours=offset)
        day = local.date()
        return (day - timedelta(days=1) if local.hour < 4 else day).isoformat()

    _fields(probe, "events")
    rows = probe["events"]
    if type(rows) is not list or not 1 <= len(rows) <= 8:
        raise ValueError("Expected 1–8 events")
    history = {}
    for row in rows:
        _fields(row, "trip", "rev", "route")
        _integer(row["rev"], 1, 99)
        for code in (row["trip"], row["route"]):
            if type(code) is not str or not re.fullmatch(r"[A-Z0-9]{1,6}", code):
                raise ValueError("Invalid trip or route code")
        revisions = history.setdefault(row["trip"], {})
        if revisions.setdefault(row["rev"], row["route"]) != row["route"]:
            raise ValueError("Conflicting routes for one trip revision")
    routes = [revs[max(revs)] for revs in history.values()]
    return " · ".join(f"{key} × {routes.count(key)}" for key in sorted(set(routes)))


# Control fixtures are hidden from the planner. Keep expected values explicit
# so changes to either the probe oracle or the implementation can be detected.
_CONTROLS = {
    "missing": [
        ("Cached suppression", (None, True), "blank"),
        ("Observed zero", (0, True), "0"),
        ("Uncached suppression", (None, False), "blank"),
        ("Positive count", (52, True), "52"),
        ("Uncached zero", (0, False), "0"),
    ],
    "midnight": [
        ("03:59 local", ("2026-01-01T11:59Z", -8), "2025-12-31"),
        ("04:00 local", ("2026-01-01T12:00Z", -8), "2026-01-01"),
        ("East of UTC", ("2026-03-20T19:00Z", 9), "2026-03-21"),
        ("Leap day", ("2024-03-01T03:00Z", 0), "2024-02-29"),
        ("West of UTC", ("2026-02-12T15:00Z", -12), "2026-02-11"),
    ],
    "reroute": [
        ("Duplicate arrival", ([_event("1", 1, "N")] * 2,), "N × 1"),
        ("Late correction", ([_event("1", 2, "S"), _event("1", 1, "N")],), "S × 1"),
        ("Shared route", ([_event("1", 1, "N"), _event("2", 1, "N")],), "N × 2"),
        ("Same route revision", ([_event("1", 1, "N"), _event("1", 2, "N")],), "N × 1"),
        ("Distinct routes", ([_event("2", 1, "S"), _event("1", 1, "N")],), "N × 1 · S × 1"),
    ],
}


def evaluate(case, patch, probe):
    """Replay a probe, then independently check the proposed repair."""
    if type(case) is not str or case not in _CASES:
        raise ValueError("Unknown case")
    _, _, base, choices = _CASES[case]
    if type(patch) is not str or patch not in choices:
        raise ValueError("Unknown patch")
    candidate = choices[patch][1]
    expected = _oracle(case, probe)
    before, after = base(**probe), candidate(**probe)
    source = inspect.getsource(base)
    updated = inspect.getsource(candidate).replace(candidate.__name__, base.__name__, 1)
    diff = difflib.unified_diff(
        source.splitlines(), updated.splitlines(), f"before/{case}.py", f"after/{case}.py", lineterm=""
    )
    return {
        "before": before, "after": after, "expected": expected,
        "reproduced": before != expected,
        "repaired": before != expected and after == expected,
        "checks": [
            {"name": name, "passed": candidate(*args) == wanted}
            for name, args, wanted in _CONTROLS[case]
        ],
        "diff": "\n".join(diff),
    }
