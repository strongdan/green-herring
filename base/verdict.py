"""Describe what was checked without changing the bytes of version 1 Git receipts."""
import hashlib
import re
import time
from pathlib import Path
from xml.etree import ElementTree as ET

import change_checks
import git_change


FORMAT = "green-herring/verdict/1"


def fields(operation, outcome, review_verdict, scope):
    """An operation can succeed while the repair it demonstrates remains on hold."""
    return dict(format=FORMAT, operation=operation, outcome=outcome,
                review_verdict=review_verdict, evidence_scope=scope)


def suite_options(parser):
    parser.add_argument("--suite-plan", help="Approved test plan SHA-256. Requires separate CI evidence")
    parser.add_argument("--suite-result", type=Path, help="Read a trusted CI attestation without running commands")
    parser.add_argument("--suite-digest", help="Expected attestation SHA-256 from trusted CI")


def project_suite(base, candidate, *, plan=None, result=None, digest=None):
    """The operator must obtain both pins independently of any PR or imported report."""
    if plan is None and result is None and digest is None:
        return dict(status="NOT_REQUIRED")
    try:
        if result is None or any(type(h) is not str or not re.fullmatch("[a-f0-9]{64}", h)
                                 for h in (plan, digest)):
            return git_change.hold("Supply the approved plan and a pinned CI result")
        raw = git_change._read(result, 16384, "CI result")
        if hashlib.sha256(raw).hexdigest() != digest:
            return git_change.hold("CI result differs from the trusted digest")
        data = change_checks.decode(raw)
        if (type(data) is not dict or set(data) != {"format", "base", "candidate", "plan_sha256",
                "status", "tests", "failed", "completed_at", "valid_until"}
                or data["format"] != "green-herring/suite/1"
                or data["status"] not in ("PASS", "HOLD")
                or any(type(data[k]) is not int for k in ("tests", "failed", "completed_at", "valid_until"))
                or not 0 <= data["failed"] <= data["tests"] or data["tests"] <= 0):
            raise ValueError
        if (data["base"], data["candidate"], data["plan_sha256"]) != (base, candidate, plan):
            return git_change.hold("CI result belongs to different revisions or a different test plan")
        evidence = dict(plan_sha256=plan, result_sha256=digest, tests=data["tests"], failed=data["failed"],
                        completed_at=data["completed_at"], valid_until=data["valid_until"])
        if not 0 < data["completed_at"] <= time.time() < data["valid_until"]:
            return dict(git_change.hold("CI evidence is stale or dated in the future"), **evidence)
        if data["status"] != "PASS" or data["failed"]:
            return dict(git_change.hold("Required project tests did not pass"), **evidence)
        return dict(status="PASS", **evidence)
    except (OSError, TypeError, ValueError, RecursionError):
        return git_change.hold("Invalid or unavailable CI result")


def junit(report, suite=None):
    """Use only completed verifier rows. No source, values or arbitrary diagnostics enter XML."""
    rows = report.get("checks", [])
    valid = (type(rows) is list and 1 <= len(rows) <= 64
             and all(type(row) is dict and type(row.get("id")) is str
                     and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", row["id"])
                     and type(row.get("candidate_passed")) is bool
                     and type(row.get("baseline_passed")) is bool for row in rows)
             and len({row["id"] for row in rows}) == len(rows))
    failed = sum(not row["candidate_passed"] for row in rows) if valid else 0
    if (valid and report.get("status") == "PASS" and not failed
            and all(re.fullmatch(r"[0-9a-f]{64}", report.get(key, "")) for key in
                    ("receipt_id", "requirements_sha256", "verifier_sha256"))
            and all(re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", report.get(key, ""))
                    for key in ("base", "candidate"))):
        root = ET.fromstring(git_change.junit(report))
    elif valid and report.get("status") == "HOLD" and failed:
        root = ET.Element("testsuite", name="Green Herring Git review",
                          tests=str(len(rows)), failures=str(failed))
        for row in rows:
            case = ET.SubElement(root, "testcase", classname="git_change", name=row["id"])
            if not row["candidate_passed"]:
                ET.SubElement(case, "failure", message="Failed check " + row["id"])
    else:
        # No invented passes for a stale receipt or an early input error.
        root = ET.fromstring(git_change.junit(git_change.hold("Review incomplete. Recheck the selected inputs")))
    if suite is not None and suite["status"] != "NOT_REQUIRED":
        item = ET.SubElement(root, "testcase", classname="trusted_ci", name="project_suite")
        root.set("tests", str(int(root.get("tests")) + 1))
        if suite["status"] != "PASS":
            root.set("failures", str(int(root.get("failures")) + 1))
            ET.SubElement(item, "failure", message="Required project suite unverified")
    return ET.tostring(root, encoding="unicode")
