"""Check a recorded Savant target offline without changing the challenge scorer.

The prompt asks for named inputs. Some answers group one or more examples
under labels instead of giving one set of function arguments. Report that
interpretation separately and keep every supplied example in the check.
"""
import re

import alternate
import bench
import history
import properties
import verification


def _examples(probe):
    if type(probe) is not dict or not probe:
        raise ValueError("Expected a probe object")
    # None of the three functions takes a dict as a single argument.
    if all(type(value) is dict for value in probe.values()):
        if len(probe) > 8 or any(type(name) is not str or not name.strip()
                                 or len(name) > 120 or not name.isprintable()
                                 for name in probe):
            raise ValueError("Invalid probe labels or count")
        return "named", probe.items()
    return "direct", [("Probe", probe)]


def grade(archive, visible, switched, case, plan):
    """Score one choice. A correct abstention is never a verified repair."""
    if type(switched) is not bool or case not in archive["targets"]:
        raise ValueError("Unknown policy or case")
    result = dict(format="invalid", citations=False, reproduced=False, repaired=False,
                  controls=False, sweep=False, strict=False, verified=False,
                  probes=[], error="")
    if type(plan) is dict and plan.keys() == {"abstain"} and plan["abstain"] is True:
        return dict(result, choice="abstain", format="abstain")

    patch = plan.get("patch") if type(plan) is dict else None
    if type(patch) is not str or patch not in ("A", "B", "C"):
        raise ValueError("Missing or unknown choice")
    result["choice"] = patch
    if plan.keys() != {"patch", "probe", "why", "ids"}:
        return dict(result, error="Unexpected plan fields")
    ids = plan["ids"]
    if (type(ids) is not list or len(ids) != 3 or
            not all(type(i) is str and re.fullmatch(r"H[0-9]{5}", i) for i in ids)):
        return dict(result, error="Invalid citation format")
    if type(plan["why"]) is not str or not 1 <= len(plan["why"].strip()) <= 800:
        return dict(result, error="Invalid explanation")

    result["citations"] = set(ids) <= visible and history.verify(archive, case, ids)
    evaluate = alternate.evaluate if switched else bench.evaluate
    try:
        form, examples = _examples(plan["probe"])
        rows = [(name, sample, evaluate(case, patch, sample)) for name, sample in examples]
    except (ValueError, TypeError):
        return dict(result, error="Invalid probe inputs")

    for name, sample, row in rows:
        verification.validate_controls(case, switched, row["checks"])
        result["probes"].append(dict(name=name, input=sample, before=row["before"],
                                     after=row["after"], expected=row["expected"]))
    result["format"] = form
    result["reproduced"] = any(r["reproduced"] for _, _, r in rows)
    result["repaired"] = result["reproduced"] and all(
        r["after"] == r["expected"] for _, _, r in rows)
    result["controls"] = all(c["passed"] for _, _, r in rows for c in r["checks"])
    result["sweep"] = verification.sweep_ok(case, properties.sweep(case, patch, switched))
    for check, error in (("citations", "Missing or incorrect evidence"),
                         ("reproduced", "No original failure reproduced"),
                         ("repaired", "Repair missed a supplied example"),
                         ("controls", "Control failed"),
                         ("sweep", "Regression sweep failed")):
        if not result[check]:
            return dict(result, error=error)
    return dict(result, verified=True, strict=form == "direct")
