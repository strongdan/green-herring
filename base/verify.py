"""Run every offline suite and reproduce bundled outputs without modifying them."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent
SUITES = ("tests", "experiment_tests", "workflow_tests", "change_tests")


def run(*args):
    return subprocess.run([sys.executable, "-B", *args], cwd=ROOT,
                          check=True, stdout=subprocess.PIPE).stdout


def inspect_xml(raw, count):
    root = ET.fromstring(raw)
    cases = root.findall("./testsuite/testcase")
    names = {(c.get("classname"), c.get("name")) for c in cases}
    if (root.get("tests") != str(count) or root.get("failures") != "0"
            or len(cases) != count or len(names) != count
            or any(root.findall(".//" + tag) for tag in ("failure", "error", "skipped"))):
        raise ValueError("Unexpected JUnit results")


def reports():
    with TemporaryDirectory() as temp:
        html, xml = Path(temp) / "replay.html", Path(temp) / "checks.xml"
        run("green_herring.py", "--html", html, "--junit", xml)
        for path in (html, xml):
            if path.read_bytes() != (ROOT / path.name).read_bytes():
                raise ValueError(f"Bundled {path.name} differs from the current replay")
        inspect_xml(xml.read_bytes(), 54)
    run("comparison.py", "--check")
    run("index_builder.py", "--check")
    if run("workflow_demo.py") != (ROOT / "workflow.html").read_bytes():
        raise ValueError("Paired workflow demo differs from the current replay")
    inspect_xml(run("workflow.py", "--junit"), 18)


def main():
    os.environ.pop("SUBQ_API_KEY", None)
    sys.dont_write_bytecode = True
    count = 0
    for name in SUITES:
        suite = unittest.TestLoader().discover(str(ROOT / name))
        expected = suite.countTestCases()
        print(f"Running {name} · {expected} tests", flush=True)
        result = unittest.TextTestRunner().run(suite)
        if (not expected or result.testsRun != expected or result.skipped
                or not result.wasSuccessful()):
            raise SystemExit(f"HOLD · {name} failed or did not finish")
        count += expected
    try:
        reports()
    except (OSError, ValueError, ET.ParseError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"HOLD · {exc}") from None
    print(f"PASS · {count} tests · 54 original and 18 paired JUnit checks · all three HTML reports")


if __name__ == "__main__":
    main()
