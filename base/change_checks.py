"""Validate a versioned review and run only its built-in checks."""
from decimal import Decimal
import json
import re

import source_worker


class CheckError(ValueError):
    """Fixed diagnostics only. A repository value must never reach the report."""


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise CheckError("Remove duplicate JSON keys before review")
    return obj


def _reject(_):
    raise CheckError("Use finite JSON numbers")


def decode(raw):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                          parse_float=Decimal, parse_constant=_reject)
    except CheckError:
        raise
    except (ValueError, ArithmeticError, RecursionError):
        raise CheckError("Expected valid UTF-8 JSON with bounded numbers and nesting") from None


def _path_component(value):
    return ((type(value) is str and 1 <= len(value) <= 128 and value.isprintable())
            or (type(value) is int and 0 <= value < 1_048_576))


def _target(row, version):
    if version == 1:
        path = row["path"]
        if (type(path) is not list or len(path) > 32
                or not all(_path_component(v) for v in path)
                or isinstance(row["equals"], (dict, list))):
            raise CheckError("Use a JSON key list and scalar target")
        return row["file"], tuple(path)

    args = row["args"]
    if (not row["file"].endswith(".py") or type(row["function"]) is not str
            or type(args) is not list or len(args) > source_worker.MAX_ARGS
            or not all(map(source_worker.scalar, args)) or not source_worker.scalar(row["equals"])):
        raise CheckError("Use a Python function with bounded integer, boolean or null values")
    # Boolean false and integer zero exercise different behavior.
    return row["file"], row["function"], json.dumps(args)


def requirements(raw):
    spec = decode(raw)
    if (type(spec) is not dict or spec.keys() != {"version", "checks"}
            or type(spec["version"]) is not int or spec["version"] not in (1, 2)
            or type(spec["checks"]) is not list or not 1 <= len(spec["checks"]) <= 64):
        raise CheckError("Supply a version 1 or 2 requirements file with 1 to 64 checks")
    fields = {"id", "file", "equals"} | ({"path"} if spec["version"] == 1 else {"function", "args"})
    ids, targets = set(), set()
    for row in spec["checks"]:
        if type(row) is not dict or row.keys() != fields:
            raise CheckError("Use exactly the fields required by the selected check version")
        name, file = row["id"], row["file"]
        if (type(name) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", name)
                or type(file) is not str or len(file) > 256
                or not all(re.fullmatch(r"[A-Za-z0-9_.-]+", part) and part not in (".", "..")
                           for part in file.split("/"))):
            raise CheckError("Use a short check ID and a relative Git path")
        target = _target(row, spec["version"])
        if name in ids or target in targets:
            raise CheckError("Give each check a unique ID and target")
        ids.add(name)
        targets.add(target)
    if spec["version"] == 2 and len({row["file"] for row in spec["checks"]}) > 4:
        raise CheckError("Limit one review to four Python files")
    return spec["checks"]


def _leaf(data, path):
    for key in path:
        if type(data) is dict and type(key) is str and key in data:
            data = data[key]
        elif type(data) is list and type(key) is int and key < len(data):
            data = data[key]
        else:
            raise CheckError("A required path is missing or changed type. Review both commits")
    if isinstance(data, (dict, list)):
        raise CheckError("Each check must reference a scalar in both commits")
    return data


def _same(left, right):
    # Plain Python equality treats 0, False and 0.0 as interchangeable.
    if type(left) is not type(right):
        return False
    if type(left) is dict:
        return left.keys() == right.keys() and all(_same(v, right[k]) for k, v in left.items())
    if type(left) is list:
        return len(left) == len(right) and all(map(_same, left, right))
    return left == right


def _python(checks, snapshot, preview):
    groups = {}
    for row in checks:
        groups.setdefault(row["file"], []).append(row)
    results = {}
    for file, cases in groups.items():
        try:
            pairs = source_worker.check_sources(snapshot["before"][file], snapshot["after"][file],
                                                cases, preview=preview)
        except source_worker.SourceError as exc:
            raise CheckError(str(exc)) from None
        if len(pairs) != (0 if preview else len(cases)):
            raise CheckError("Incomplete Python test results")
        for index, case in enumerate(cases):
            row = dict(id=case["id"], file=file, function=case["function"], command="python_returns")
            if not preview:
                row["baseline_passed"], row["candidate_passed"] = pairs[index]
            results[case["id"]] = row
    return [results[case["id"]] for case in checks]


def evaluate(checks, snapshot, *, preview=False):
    if checks and "function" in checks[0]:
        return _python(checks, snapshot, preview)
    before, after = ({k: decode(v) for k, v in snapshot[side].items()}
                     for side in ("before", "after"))
    results = []
    for check in checks:
        file, path = check["file"], check["path"]
        original, candidate = _leaf(before[file], path), _leaf(after[file], path)
        row = dict(id=check["id"], file=file, path=path, command="json_equals")
        if not preview:
            row.update(baseline_passed=_same(original, check["equals"]),
                       candidate_passed=_same(candidate, check["equals"]))
        # Mask exactly the approved leaves. Everything else is a control.
        if path:
            parent = before[file]
            for key in path[:-1]:
                parent = parent[key]
            parent[path[-1]] = candidate
        else:
            before[file] = candidate
        results.append(row)
    if not _same(before, after):
        raise CheckError("Unreviewed JSON changes detected. Isolate the repair or review the scope")
    return results
