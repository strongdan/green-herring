"""Create a single prompt containing the public archive and the buggy interfaces."""
import hashlib
import json

import bench
import history


def prompt(archive):
    """Never include the answer key, reference probes, or hidden controls."""
    # Preserve the exact original study wording for replay and prompt-hash checks.
    question = """You are the release engineer on Nightshift. This is a closed-book synthetic QA challenge.
Use only the inline history below, no tools or files. Return exactly one JSON object without Markdown.
Three transit components have passed incomplete smoke tests. For EACH target:
1. Look up its exact current alias in a QA handoff. Follow the X-number into the migration.
2. Follow its retired code to the spec for the right service cohort. Two contracts can share
the exact same retired code and place but contradict each other. Match the *meaning* of the
service description. Confirm both the transfer and the original code. Cite the exact three
record IDs in spec, migration, qa order, preserving leading zeros.
3. Read the buggy function, synthesize a minimal valid probe that provably violates that
contract, and select the candidate A, B or C that fixes the full policy including edge cases.
The probe is the dict of named Python inputs encoded in JSON. Your job is to expose a real
defect on each function. Explain the applicable rule and the failure in one brief sentence.
Return an object with exactly keys missing, midnight, reroute. Each value has exactly
{"ids":["Hnnnnn","Hnnnnn","Hnnnnn"],"patch":"A or B or C","probe":{},"why":"..."}.
Use JSON null for suppressed counts. For date tests use a real 2026 UTC minute and nonzero
offset. For route tests two events for one trip in increasing revision order suffice.
If evidence is incomplete, return an empty ids array. Do not fabricate references.
"""
    tasks = json.dumps(archive["targets"], ensure_ascii=False)
    interfaces = json.dumps(bench.specs(), indent=1, ensure_ascii=False)
    rows = "\n".join(f"{row['id']} {row['role']} {row['text']}" for row in archive["records"])
    return (question + "\nRELEASE TARGETS\n" + tasks + "\nINTERFACES\n" + interfaces +
            "\nHANDOFF ARCHIVE\n" + rows + "\nEND OF ARCHIVE\n" + tasks + "\n" + question)


def digest(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--switched", action="store_true")
    parser.add_argument("--records", action="store_true", help="Export only the handoff records")
    parser.add_argument("--seed", type=int, default=41)
    parser.add_argument("--size", type=int, default=512)
    args = parser.parse_args()
    archive = history.build(args.seed, args.size, switched=args.switched)
    print(json.dumps(archive["records"]) if args.records else prompt(archive), end="")
