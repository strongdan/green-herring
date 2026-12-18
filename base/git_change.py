"""Verify a committed JSON or Python repair, or recheck a previous receipt against today's revision."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree as ET

import change_checks as checks
import change_git as git
import green_herring as replay


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(obj):
    return hashlib.sha256(encode(obj).encode()).hexdigest()


def worker_id():
    files = ("git_change.py", "change_git.py", "change_checks.py", "source_worker.py", "green_herring.py")
    return digest({f: hashlib.sha256(Path(__file__).with_name(f).read_bytes()).hexdigest()
                   for f in files})


WORKER = worker_id()


def hold(reason):
    return {"status": "HOLD", "reason": reason}


def _read(path, limit, label):
    try:
        if not path.is_symlink():
            # The replay loader allows four bytes per character. Our limits are bytes.
            return replay._snapshot(path, limit // 4)[0]
    except (OSError, ValueError):
        pass
    raise checks.CheckError(f"Supply a readable, regular {label} file within the size limit")


def _save(path, report):
    # A reader either sees the whole receipt or no file. Linking never replaces
    # an earlier receipt, even if another process won a race to this path.
    with NamedTemporaryFile(dir=path.parent, prefix=".gh-", delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write((encode(report) + "\n").encode())
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.link(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def _match(saved, identity):
    """Reject stale inputs before preflight. Only a fresh execution can confirm the checks."""
    data = checks.decode(saved)
    if type(data) is not dict:
        raise checks.CheckError("Invalid receipt. Rerun the review")
    for field in identity:
        if data.get(field) != identity[field]:
            raise checks.CheckError(f"Receipt mismatch for {field}. Review the current inputs again")
    if data.get("status") != "PASS" or data.pop("receipt_id", None) != digest(data):
        raise checks.CheckError("Receipt integrity check failed. Rerun the review")


def _coverage(spec, rows, preview):
    """Require one result per approved test, with no extra report fields."""
    if not spec or len(rows) != len(spec):
        return False
    for rule, row in zip(spec, rows):
        expected = dict(id=rule["id"], file=rule["file"])
        if "function" in rule:
            expected.update(function=rule["function"], command="python_returns")
        else:
            expected.update(path=rule["path"], command="json_equals")
        if not preview:
            for key in ("baseline_passed", "candidate_passed"):
                if type(row.get(key)) is not bool:
                    return False
                expected[key] = row[key]
        if encode(row) != encode(expected):
            return False
    return True


class Review:
    """One pinned scope for a single CLI command or the lifetime of an MCP session."""

    def __init__(self, repo, base, requirements, candidate="HEAD", receipt=None):
        self.repo, self.base, self.candidate = repo, base, candidate
        self.requirements, self.receipt = requirements, receipt
        self.problem = None
        try:
            self.rules = _read(requirements, 65536, "requirements")
            self.spec = checks.requirements(self.rules)
            self.paths = sorted({row["file"] for row in self.spec})
            self.saved = _read(receipt, 524288, "receipt") if receipt is not None else None
            self.commits = self._snapshot()
            self.identity = dict(format="green-herring/git/1", verifier_sha256=WORKER,
                                 requirements_sha256=hashlib.sha256(self.rules).hexdigest(),
                                 **{key: self.commits[key] for key in ("base", "candidate", "changed_files")})
            if self.saved is not None:
                _match(self.saved, self.identity)
        except (checks.CheckError, git.GitError) as exc:
            self.problem = str(exc)
        except (OSError, ValueError, TypeError, RecursionError):
            self.problem = "Invalid or unavailable review inputs"

    def _snapshot(self):
        return git.snapshot(self.repo, self.base, self.candidate, self.paths)

    def _unchanged(self):
        if (WORKER != worker_id() or self.commits != self._snapshot()
                or self.rules != _read(self.requirements, 65536, "requirements")
                or (self.receipt is not None and self.saved != _read(self.receipt, 524288, "receipt"))):
            raise checks.CheckError("Review inputs changed. Start a new review of the current revision")

    def _run(self, *, preview=False):
        if self.problem:
            return hold(self.problem)
        try:
            rows = checks.evaluate(self.spec, self.commits, preview=preview)
            self._unchanged()
            if not _coverage(self.spec, rows, preview):
                return hold("Incomplete check coverage. Rerun with the reviewed verifier")
            if preview:
                return dict(self.identity, status="READY", checks=rows, provider_calls=0)
            failed = [row["id"] for row in rows if row["candidate_passed"] is not True]
            if failed:
                return dict(hold("Repair the failing checks " + ", ".join(failed)), checks=rows)
            if not any(row["baseline_passed"] is False for row in rows):
                return hold("No failing baseline check. Select the commit that exhibits the defect")
            report = dict(self.identity, status="PASS", checks=rows, provider_calls=0)
            report["receipt_id"] = digest(report)
            if self.saved is not None and self.saved != (encode(report) + "\n").encode():
                return hold("Receipt differs from fresh verification. Review the evidence again")
            return report
        except (checks.CheckError, git.GitError) as exc:
            return hold(str(exc))
        except (OSError, ValueError, TypeError, RecursionError, KeyError, AttributeError):
            return hold("Verification did not complete. Check the inputs and rerun")

    def preflight(self):
        return self._run(preview=True)

    def check_requirements(self):
        report = self.preflight()
        if report["status"] == "READY":
            return dict(status="READY", requirements_sha256=report["requirements_sha256"],
                        checks=report["checks"])
        return report

    def verify_change(self):
        return self._run()

    def inspect_evidence(self):
        if self.receipt is None:
            return hold("Start the review with --receipt to recheck saved evidence")
        return self.verify_change()

    def resume_run(self):
        return self.inspect_evidence()

    def explain_hold(self):
        result = self.verify_change()
        if result["status"] == "HOLD":
            return result
        return dict(status="CLEAR", receipt_id=result["receipt_id"])


def junit(report):
    passed = report["status"] == "PASS"
    rows = report["checks"] if passed else [{"id": "review"}]
    suite = ET.Element("testsuite", name="Green Herring Git review", tests=str(len(rows)),
                       failures="0" if passed else "1")
    if passed:
        props = ET.SubElement(suite, "properties")
        for key in ("receipt_id", "base", "candidate", "requirements_sha256", "verifier_sha256"):
            ET.SubElement(props, "property", name=key, value=report[key])
    for row in rows:
        case = ET.SubElement(suite, "testcase", classname="git_change", name=row["id"])
        if not passed:
            ET.SubElement(case, "failure", message=report["reason"])
    return ET.tostring(suite, encoding="unicode")


def summary(report):
    if report["status"] == "HOLD":
        return "HOLD · " + report["reason"]
    lines = [f'{report["base"][:12]} → {report["candidate"][:12]} · ' + ", ".join(report["changed_files"])]
    if report["status"] == "READY":
        return "\n".join(lines + [f'READY · {len(report["checks"])} checks · no verdict'])
    for row in report["checks"]:
        before = "PASS" if row["baseline_passed"] else "FAIL"
        lines.append(f'{row["id"]} · {before} → PASS')
    return "\n".join(lines + ["PASS · receipt " + report["receipt_id"]])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--repo", type=Path, required=True, help="Root of a local Git checkout")
    parser.add_argument("--base", required=True, help="Commit with the defect")
    parser.add_argument("--candidate", default="HEAD", help="Commit to inspect (default HEAD)")
    parser.add_argument("--requirements", type=Path, required=True, help="Reviewed JSON checks")
    parser.add_argument("--preflight", action="store_true", help="Validate scope without a verdict")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--receipt", type=Path, help="Recheck an existing receipt")
    action.add_argument("--save", type=Path, help="Save a new passing receipt, never overwrite")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true")
    output.add_argument("--junit", action="store_true")
    args = parser.parse_args(argv)
    if args.preflight and (args.save or args.junit):
        parser.error("Preflight cannot save a receipt or issue a JUnit verdict")
    try:
        review = Review(args.repo, args.base, args.requirements, args.candidate, args.receipt)
        report = review.preflight() if args.preflight else review.verify_change()
        if args.save and report["status"] == "PASS":
            try:
                _save(args.save, report)
            except FileExistsError:
                report = hold("Receipt already exists. Use --receipt or choose an unused path")
            except OSError:
                report = hold("Could not save the receipt. Check the destination")
    except (Exception, KeyboardInterrupt):
        report = hold("Verification interrupted or incomplete")
    print(encode(report) if args.json else junit(report) if args.junit else summary(report))
    return 0 if report["status"] in ("PASS", "READY") else 1


if __name__ == "__main__":
    sys.exit(main())
