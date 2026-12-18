"""Export only deterministic results. No free-form model text enters CI logs."""
import xml.etree.ElementTree as ET


def report(data):
    # Keep historical test IDs stable across the repository rename.
    root = ET.Element("testsuites", name="Nightshift")
    for run in ([data, data["other"]] if "other" in data else [data]):
        name = "switched" if run["switched"] else "original"
        suite = ET.SubElement(root, "testsuite", name=name)
        props = ET.SubElement(suite, "properties")
        ET.SubElement(props, "property", name="prompt_sha256", value=run["digest"])
        if "lock" in run:
            ET.SubElement(props, "property", name="release_sha256", value=run["lock"])
        for key in ("receipt_sha256", "against_sha256"):
            if key in run:
                ET.SubElement(props, "property", name=key, value=run[key])
        for case in run["cases"]:
            result = case["options"][case["patch"]]
            checks = [
                ("evidence chain matches", case["verified"]),
                ("probe reproduces defect", result["reproduced"]),
                ("selected patch repairs defect", result["repaired"]),
            ] + [(check["name"], check["passed"]) for check in result["checks"]]
            checks.append(("regression sweep", result["sweep"]["passed"]))
            for label, passed in checks:
                item = ET.SubElement(suite, "testcase", classname=name+"."+case["case"], name=label)
                if not passed:
                    ET.SubElement(item, "failure", message=f"Patch {case['patch']} failed {label}")
        suite.set("tests", str(len(suite.findall("testcase"))))
        suite.set("failures", str(len(suite.findall("testcase/failure"))))
    for field in ("tests", "failures"):
        root.set(field, str(sum(int(child.attrib[field]) for child in root)))
    ET.indent(root)
    return ET.tostring(root, encoding="unicode")+"\n"
