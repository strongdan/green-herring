"""JUnit for the paired workflow. Only fixed labels and validated metadata reach CI."""
import re
from xml.etree import ElementTree as ET

from verification import COUNTS


_CHECKS = {
    "citations": "evidence chain matches",
    "reproduced": "probe reproduces defect",
    "repaired": "selected patch repairs defect",
    "controls": "five controls pass",
    "sweep": "regression sweep passes",
}
_HASHES = ("workflow_sha256", "receipt_sha256", "against_sha256", "archive_sha256")
_ADVICE = ("agreed", "disagreed", "abstained", "unavailable")
_INCOMPLETE = ("workflow", "verification completed", False)


def _results(report):
    props = {}
    for name in _HASHES:
        if name in report and not (name == "against_sha256" and report[name] is None):
            digest = report[name]
            if type(digest) is not str or not re.fullmatch("[0-9a-f]{64}", digest):
                raise ValueError
            props[name] = digest
    if "seed" in report:
        if type(report["seed"]) is not int or not 0 <= report["seed"] < 2**31:
            raise ValueError
        props["seed"] = str(report["seed"])
    if "switched" in report:
        if type(report["switched"]) is not bool:
            raise ValueError
        props["switched"] = str(report["switched"]).lower()
    if report["status"] == "HOLD" and "cases" not in report:
        return props, [_INCOMPLETE]

    cases = report["cases"]
    if (report["authority"] != "local verification" or type(cases) is not dict
            or cases.keys() != COUNTS.keys()):
        raise ValueError
    tests = []
    for case, expected in COUNTS.items():
        row = cases[case]
        checks = row["checks"]
        if (type(checks) is not dict or checks.keys() != _CHECKS.keys()
                or any(type(v) is not bool for v in checks.values())):
            raise ValueError
        for name, count in (("controls", 5), ("sweep", expected)):
            actual = row[name + "_passed"]
            if checks[name]:
                if type(actual) is not int or actual != count:
                    raise ValueError
            elif actual is not None:
                raise ValueError

        # A grouped probe may pass every individual check but still be ineligible.
        passed = row["status"] == "PASS"
        if row["status"] not in ("PASS", "HOLD") or (passed and (
                not all(checks.values()) or row["savant"] not in ("A", "B", "C") or row["reason"])):
            raise ValueError
        for name, label in _CHECKS.items():
            tests.append((case, label, checks[name]))
        tests.append((case, "single direct probe and eligible repair", passed))
        advice = row.get("advice")
        props[f"snap.{case}"] = advice if advice in _ADVICE else "unavailable"

    if report["status"] != ("PASS" if all(ok for _, _, ok in tests) else "HOLD"):
        raise ValueError
    return props, tests


def export(report):
    """Export 18 checks, or one failing check if verification did not finish."""
    try:
        props, tests = _results(report)
    except (KeyError, TypeError, ValueError, AttributeError):
        props, tests = {}, [_INCOMPLETE]
    counts = dict(tests=str(len(tests)), failures=str(sum(not ok for _, _, ok in tests)))
    root = ET.Element("testsuites", name="Green Herring", **counts)
    suite = ET.SubElement(root, "testsuite", name="paired workflow", **counts)
    metadata = ET.SubElement(suite, "properties")
    for name, value in props.items():
        ET.SubElement(metadata, "property", name=name, value=value)
    for case, label, ok in tests:
        item = ET.SubElement(suite, "testcase", classname="workflow." + case, name=label)
        if not ok:
            ET.SubElement(item, "failure", message=f"HOLD · {label}")
    ET.indent(root)
    return ET.tostring(root, encoding="unicode") + "\n", counts["failures"] == "0"


def render(report):
    return export(report)[0]
