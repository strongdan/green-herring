"""Local release checks. Content hashes detect differences, not authorship."""
from green_herring import check_lock, manifest


COUNTS = {"missing": 20002, "midnight": 1926, "reroute": 890}
RIDERSHIP = ("Cached suppression", "Observed zero", "Uncached suppression", "Positive count", "Uncached zero")
EXPECTED = {
    "missing": (RIDERSHIP, RIDERSHIP),
    "midnight": (("03:59 local", "04:00 local", "East of UTC", "Leap day", "West of UTC"),
                 ("03:59 at UTC−8", "04:00 at UTC−8", "East of UTC", "Leap day", "Summer cutoff")),
    "reroute": (("Duplicate arrival", "Late correction", "Shared route", "Same route revision", "Distinct routes"),
                ("Duplicate arrival", "Late lower revision", "Shared route", "Newer arrival", "Interleaved trips")),
}


def validate_controls(case, switched, checks):
    if (len(checks) != 5 or {c["name"] for c in checks} != set(EXPECTED[case][switched])
            or any(type(c["passed"]) is not bool for c in checks)):
        raise ValueError("Missing, repeated or invalid control")


def sweep_ok(case, result):
    return result["passed"] is True and result["count"] == COUNTS[case]


if __name__ == "__main__":
    import sys
    sys.stdout.buffer.write(manifest().encode("utf-8"))
