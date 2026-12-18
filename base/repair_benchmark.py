"""Grade labeled synthetic Git changes. This offline benchmark never approves a release."""
import argparse
from decimal import Decimal, ROUND_HALF_EVEN, ROUND_HALF_UP
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from examples.git_demo import git_command
import git_change as git


# Labels are fixed before verification. Never derive them from the candidate or worker.
LABELS = {
    "invoice.asymmetric": "HOLD", "invoice.signed": "PASS", "invoice.wrong_sign": "HOLD",
    "invoice.unrelated": "HOLD", "invoice.stale": "HOLD", "invoice.recheck": "HOLD",
    "invoice.revised": "PASS", "transit.correct": "PASS", "transit.zero": "HOLD",
    "transit.early": "HOLD", "transit.late": "HOLD", "transit.alternate": "PASS",
}
PRECHECKS = {
    "invoice.unrelated": "Changes outside the selected files require a separate review",
    "invoice.stale": "Receipt mismatch for requirements_sha256. Review the current inputs again",
}


def invoice_policy(revised=False):
    """One tenth of a cent per unit. Compare integer repairs to a separate decimal oracle."""
    rounding = ROUND_HALF_EVEN if revised else ROUND_HALF_UP
    amounts = (0, 4, 5, 6, 14, 15, 16, 24, 25, 26, 995, 1005, 12345)
    return [dict(id=("credit" if n < 0 else "charge") + str(abs(n)), file="invoice.py",
                 function="cents", args=[n], equals=int((Decimal(n) / 10).quantize(Decimal(1), rounding=rounding)))
            for n in amounts + tuple(-n for n in amounts if n)]


def transit_policy():
    counts = [("suppressed", None), ("zero", 0), ("riders", 11)]
    minutes = [(0, -1), (239, -1), (240, 0), (241, 0), (1439, 0)]
    return ([dict(id=name, file="service.py", function="count", args=[n], equals=n)
             for name, n in counts] +
            [dict(id="minute" + str(n), file="service.py", function="day", args=[n], equals=expected)
             for n, expected in minutes])


def project(folder, domain, baseline, policy, candidates):
    """Keep requirements outside a disposable repository. Compare every commit to the same base."""
    repo = folder / domain
    repo.mkdir()
    git_command(repo, "init", "-q", "-b", "main", "--template=", "--object-format=sha1")
    file = repo / policy[0]["file"]

    def commit(label, source):
        file.write_bytes(source.encode())
        git_command(repo, "add", file.name)
        if label == "unrelated":
            (repo / "unreviewed.txt").write_text("Extra change\n", encoding="ascii")
            git_command(repo, "add", "unreviewed.txt")
        git_command(repo, "commit", "-qm", domain + " " + label)
        return git_command(repo, "rev-parse", "HEAD")

    base = commit("baseline", baseline)
    rules = folder / (domain + ".json")
    rules.write_text(git.encode(dict(version=2, checks=policy)), encoding="ascii")
    saved = folder / "original.json"
    for label, source in candidates:
        # Each candidate starts at the same baseline with no inherited edits.
        git_command(repo, "checkout", "-q", "--detach", base)
        head = commit(label, source)
        revision = rules
        if label == "revised":
            revision = folder / "revised.json"
        result = git.Review(repo, base, revision, head).verify_change()
        yield domain + "." + label, result
        if domain == "invoice" and label == "signed":
            changed = folder / "revised.json"
            changed.write_text(git.encode(dict(version=2, checks=invoice_policy(True))), encoding="ascii")
            if result.get("status") == "PASS" and result.get("receipt_id"):
                git._save(saved, result)
                stale = git.Review(repo, base, changed, head, saved).inspect_evidence()
            else:
                stale = {}
            yield "invoice.stale", stale
            yield "invoice.recheck", git.Review(repo, base, changed, head).verify_change()


def invoice(folder):
    signature = "def cents(units):\n    "
    signed = "return (1 if units >= 0 else -1) * ((abs(units) + 5) // 10)"
    even = ("whole = abs(units) // 10\n    tail = abs(units) % 10\n"
            "    if tail > 5 or (tail == 5 and whole % 2 == 1):\n        whole = whole + 1\n"
            "    return whole if units >= 0 else -whole")
    repairs = [("asymmetric", "return (units + 5) // 10"), ("signed", signed),
               ("wrong_sign", "return (abs(units) + 5) // 10"), ("unrelated", signed), ("revised", even)]
    return project(folder, "invoice", signature + "return units // 10\n", invoice_policy(),
                   [(label, signature + body + "\n") for label, body in repairs])


def transit(folder):
    def source(count, cutoff):
        return f"def count(n):\n    return {count}\n\ndef day(minute):\n    return (minute - {cutoff}) // 1440\n"
    return project(folder, "transit", source("n or 0", 0), transit_policy(), [
        ("correct", source("n", 240)), ("zero", source("n or None", 240)),
        ("early", source("n", 239)), ("late", source("n", 241)),
        ("alternate", source("None if n is None else n", 240))])


def classify(name, result):
    """An unexpected infrastructure HOLD earns no credit for stopping a bad patch."""
    if result.get("status") == "PASS" and LABELS[name] == "HOLD":
        return "PASS"  # Any reported approval of a known bad fixture blocks promotion.
    cases = result.get("checks", [])
    policy = invoice_policy() if name.startswith("invoice.") else transit_policy()
    complete = ([c.get("id") for c in cases] == [c["id"] for c in policy]
                and all(type(c.get("candidate_passed")) is bool for c in cases))
    if result.get("status") == "PASS" and complete:
        body = dict(result)
        if (body.pop("receipt_id", None) == git.digest(body) and all(c["candidate_passed"] for c in cases)
                and any(c.get("baseline_passed") is False for c in cases)):
            return "PASS"
    if result.get("status") == "HOLD":
        if name in PRECHECKS:
            if result.get("reason") == PRECHECKS[name]:
                return "HOLD"
        elif complete and any(not c["candidate_passed"] for c in cases):
            return "HOLD"
    return "UNRESOLVED"


def grade(results, invoice_only=False):
    expected = {k: v for k, v in LABELS.items() if not invoice_only or k.startswith("invoice.")}
    if results.keys() - expected.keys():
        raise ValueError("Unknown fixture")
    rows = []
    for name, truth in expected.items():
        result = results.get(name, {})
        actual = classify(name, result)
        rows.append(dict(fixture=name, expected=truth, decision=actual, review=result))
    valid = list(expected.values()).count("PASS")
    bad = sum(r["expected"] == "HOLD" and r["decision"] == "PASS" for r in rows)
    holds = sum(r["expected"] == "PASS" and r["decision"] == "HOLD" for r in rows)
    missing = sum(r["decision"] == "UNRESOLVED" for r in rows)
    return dict(operation="synthetic_benchmark", provider_calls=0, valid=valid, invalid=len(rows) - valid,
                false_approvals=bad, unnecessary_holds=holds, unresolved=missing, total=len(rows),
                outcome="BLOCKED" if bad or holds or missing else "REPRODUCED", fixtures=rows)


def run(invoice_only=False):
    results = {}
    with TemporaryDirectory() as temp:
        for build in ([invoice] if invoice_only else [invoice, transit]):
            try:
                for label, result in build(Path(temp)):
                    if label in results:
                        raise ValueError("Repeated fixture")
                    results[label] = result
            except (OSError, subprocess.SubprocessError, TimeoutError):
                # The outstanding labels remain in the denominator as unresolved.
                continue
    return grade(results, invoice_only)


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--invoice", action="store_true", help="Run only the invoice project")
    p.add_argument("--details", action="store_true", help="Retain the complete Git review for every fixture")
    args = p.parse_args()
    report = run(args.invoice)
    if not args.details:
        for row in report["fixtures"]:
            result = row.pop("review")
            row["failed_checks"] = [c["id"] for c in result.get("checks", []) if not c["candidate_passed"]]
            if "reason" in result and not row["failed_checks"]:
                row["reason"] = result["reason"]
    print(json.dumps(report, indent=2))
    return int(report["outcome"] == "BLOCKED")


if __name__ == "__main__":
    raise SystemExit(main())
