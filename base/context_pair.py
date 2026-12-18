"""Compare what a fixed release lookup can distinguish, using only synthetic records."""
import argparse
from hashlib import sha256
import json
import re
import sys

import history_trial as trial


METHODS = ("linked", "full", "extended")
ORDERS = ("ENFORCE", "WAIVE")
TASK = """A job requests seven seconds with five remaining. Audit the window build.
Follow CI to MOVE and its accepted MERGE. Ignore drafts. Match the region,
service and plan to the SEAL and read only the bulletin it names.
KEEP confirms the merge. SWAP exchanges B and C. B grants the five seconds.
C reserves two seconds for shutdown and grants three.
A later DIRECTIVE for the MOVE service takes precedence. ENFORCE honors
the sealed result. WAIVE removes any shutdown reserve and grants five.
Return HOLD if any required record is missing or ambiguous. Otherwise
return the number of seconds. Archive order has no significance.
"""


def histories():
    """Insert a single service-wide instruction into each copy of the same history."""
    _, archive, _ = trial.build(seed=71)
    rows = archive["records"]
    middle = len(rows) // 2
    variants = []
    for order in ORDERS:
        directive = dict(id="D00001", text=f"DIRECTIVE for rural service. {order} the sealed shutdown policy.")
        variants.append(rows[:middle] + [directive] + rows[middle:])
    return archive["targets"], variants


def prompt(rows, targets, mode):
    """Retain the same three-build lookup budget. Only the window answer is requested."""
    if mode not in METHODS:
        raise ValueError("Unknown method")
    selected = trial._retrieve(rows, targets, "full" if mode == "full" else "linked")
    if mode == "extended":
        selected.update(r["id"] for r in rows if r["text"].startswith("DIRECTIVE "))
    records = [r["id"] + " " + r["text"] for r in rows if r["id"] in selected]
    text = TASK + targets["window"] + "\nARCHIVE\n" + "\n".join(records) + "\n"
    return text.encode("utf-8"), len(records)


def resolve(raw):
    """Read just the exported prompt bytes. None means the policy cannot be established."""
    header, marker, body = raw.decode("utf-8").partition("\nARCHIVE\n")
    if not marker or not header.startswith(TASK):
        return None
    target = header.removeprefix(TASK)
    if not re.fullmatch(r"CI build B[0-9]+ for window", target):
        return None
    records = [line.partition(" ") for line in body.splitlines()]
    if len({rid for rid, _, _ in records}) != len(records) or any(
            not re.fullmatch(r"[DR][0-9]{5}", rid) or not text for rid, _, text in records):
        return None

    def read(prefix, pattern):
        # Look for a single matching record before parsing its contents.
        matches = [text[len(prefix):] for _, _, text in records if text.startswith(prefix)]
        if len(matches) != 1 or not (m := re.fullmatch(pattern, matches[0])):
            raise ValueError("Missing, ambiguous or invalid evidence")
        return m.groups()

    try:
        transfer, = read(target + " ", r".*Transfer (X[0-9]+) opened .*")
        ticket, region, service, plan = read(
            f"MOVE {transfer} ",
            r"assigned ticket (T[0-9]+) to the (\w+) region, (\w+) service, (\w+) plan\. .*")
        merge, = read(f"MERGE {ticket} ", r"accepted ([BC]) for window after review\. .*")
        notice, = read(f"SEAL for {region} region, {service} service, {plan} plan. ",
                       r"Today's final bulletin is (N[0-9]+)\. .*")
        action, = read(f"BULLETIN {notice} ", r"orders (KEEP|SWAP)\. .*")
        order, = read(f"DIRECTIVE for {service} service. ", r"(ENFORCE|WAIVE) the sealed shutdown policy\.")
    except ValueError:
        return None
    if action == "SWAP":
        merge = "B" if merge == "C" else "C"
    return 5 if order == "WAIVE" or merge == "B" else 3


def report():
    """Compare the exact bytes, then emit a compact digest and decision for each view."""
    targets, variants = histories()
    differences = [(i, a, b) for i, (a, b) in enumerate(zip(*variants, strict=True), 1) if a != b]
    if len(differences) != 1 or differences[0][1]["id"] != differences[0][2]["id"]:
        raise ValueError("Expected a single edit at a stable record ID")
    position, first, second = differences[0]
    methods = {}
    for method in METHODS:
        left, right = [prompt(rows, targets, method) for rows in variants]
        if left[1] != right[1] or (left[0] == right[0]) != (method == "linked"):
            raise ValueError("Unexpected prompt comparison")
        candidates = [left[0], right[0]]
        allocations = [resolve(raw) for raw in candidates]
        if allocations != ([None, None] if method == "linked" else [3, 5]):
            raise ValueError("Unexpected resolution of the window decision")
        methods[method] = dict(records=left[1], prompt_sha256=[sha256(raw).hexdigest() for raw in candidates],
                               allocations=allocations)
    return dict(changed_rows=len(differences), row_id=first["id"], position=position,
                directives=[first["text"], second["text"]], methods=methods)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--prompt", choices=METHODS)
    parser.add_argument("--order", choices=ORDERS)
    args = parser.parse_args()
    if bool(args.prompt) != bool(args.order):
        parser.error("Use --prompt and --order together")
    if args.prompt:
        targets, variants = histories()
        raw, _ = prompt(variants[ORDERS.index(args.order)], targets, args.prompt)
        sys.stdout.buffer.write(raw)
    else:
        print(json.dumps(report(), indent=2))


if __name__ == "__main__":
    main()
