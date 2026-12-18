"""Build or score the synthetic release history trial locally. No inference or network."""
import argparse
import hashlib
from itertools import product
import json
from pathlib import Path
import random
import re
import sys

from evaluation import BM25


CASES = ("window", "retry", "quota")
MODES = ("full", "lexical", "links", "linked")
REGIONS = "Delta Fjord Ridge Harbor Inlet Mesa Bluff Basin Valley Sound Summit Grove Lake River Dunes Cape".split()
CHANNELS = "medical school courier visitor express rural parcel ferry market shuttle freight rail cargo staff mail sports".split()
TIERS = "jade amber violet ivory ruby olive copper cobalt silver gold indigo orange coral pine blue rose".split()
SMOKE = {"window": ([30, 15], 15), "retry": ([5000], 5), "quota": ([20, 5], 5)}

TASK = """Audit a synthetic release. Use only these records. Do not use tools.
Yesterday's CI ran version A. Today's accepted merge may be superseded.
For each build find its CI row, follow its transfer to MOVE, then its ticket to MERGE.
Ignore drafts. Match ALL THREE fields of the MOVE scope to the independent SEAL.
Use only the bulletin named in that seal. Older bulletins remain in the archive.
KEEP means use the MERGE choice. SWAP means use the other choice of B and C.
Archive order is arbitrary. A missing required record means abstain, never guess.

Select today's patch and supply one positional integer input array where version A
returns a different value. Use the following exact definitions. All inputs are positive.
window(remaining, requested) in seconds, each 1..60. A returns requested if it fits,
otherwise zero. B returns min(remaining, requested). C returns requested if it fits,
otherwise max(0, remaining - 2) to preserve two seconds for shutdown.
retry(milliseconds), 1..10000. A rounds down to seconds. B rounds up. C rounds
to nearest second, with ties up. All three return at least one second.
quota(available, requested), each 1..60. A grants requested only if requested is
strictly less than available, otherwise zero. B also grants an exact fit, otherwise
rejects excess with zero. C grants min(available, requested).

Return only a JSON object with exactly three keys window, retry and quota.
For each key return {"ids":["Rnnnnn","Rnnnnn","Rnnnnn","Rnnnnn","Rnnnnn"],
"patch":"B or C","input":[...]} with row IDs in CI, MOVE, MERGE, SEAL, BULLETIN order.
If any required record is missing for that key, return only {"abstain":true} for it.
"""


def _out(case, version, args):
    x = args[0]
    if case == "retry":
        adjustment = {"A": 0, "B": 999, "C": 500}[version]
        return max(1, (x + adjustment) // 1000)
    y = args[1]
    if case == "window":
        if y <= x:
            return y
        return {"A": 0, "B": x, "C": max(0, x - 2)}[version]
    return {"A": y if y < x else 0, "B": y if y <= x else 0, "C": min(x, y)}[version]


def _archive(seed, size, flip, withhold, shuffle):
    if type(size) is not int or not 3 <= size <= 2048:
        raise ValueError("Choose 3 to 2048 builds")
    if any(value is not None and value not in CASES for value in [flip, withhold]):
        raise ValueError("Unknown target")
    if type(seed) is not int or (shuffle is not None and type(shuffle) is not int):
        raise ValueError("Use integer seeds")
    rng = random.Random(seed)
    rows, targets, answers = [], {}, {}
    scopes = rng.sample(list(product(REGIONS, CHANNELS, TIERS)), size)
    # Independent keys prevent deriving a ticket, row ID or decision from a build number.
    keys = iter(rng.sample(range(100000, 1000000), 5 * size))
    labels = iter(rng.sample(range(10000, 100000), 7 * size))

    def add(text):
        rid = f"R{next(labels)}"
        rows.append(dict(id=rid, text=text))
        return rid

    for i, scope in enumerate(scopes):
        case = CASES[i % len(CASES)]
        build, transfer, ticket, old, current = (next(keys) for _ in range(5))
        args, expected = SMOKE[case]
        proposed = rng.choice("BC")
        opposite = "B" if proposed == "C" else "C"
        swap = bool(rng.randrange(2))
        target = i < len(CASES)
        if target and case == flip:
            swap = not swap
        region, service, plan = scope
        ci = add(f"CI build B{build} for {case} passed yesterday on version A. Smoke input {args} "
                 f"gave {expected}. No boundary cases ran. Transfer X{transfer} opened after the merge queue closed.")
        move = add(f"MOVE X{transfer} assigned ticket T{ticket} to the {region} region, {service} "
                   f"service, {plan} plan. Apply today's independent review before releasing this change.")
        add(f"DRAFT T{ticket} recommended {opposite} for {case}. The reviewer requested a second look "
            "at the boundary. This draft was never signed for release.")
        merge = add(f"MERGE T{ticket} accepted {proposed} for {case} after review. Existing smoke tests are green. "
                    "Release management may still reverse this choice at final signoff.")
        seal = add(f"SEAL for {region} region, {service} service, {plan} plan. Today's final bulletin is "
                   f"N{current}. Earlier notices for this scope expired at cutover.")
        # The archived notice is independent of the final one, including in the flipped pair.
        add(f"BULLETIN N{old} orders {rng.choice(['KEEP', 'SWAP'])}. Operations approved this disposition "
            "for the named release cycle only. Renewal requires a fresh signoff.")
        ruling = "SWAP" if swap else "KEEP"
        final = add(f"BULLETIN N{current} orders {ruling}. Operations approved this disposition "
                    "for the named release cycle only. Renewal requires a fresh signoff.")
        if target:
            targets[case] = f"CI build B{build} for {case}"
            answers[case] = dict(ids=[ci, move, merge, seal, final],
                                 patch=opposite if swap else proposed)
    rng.shuffle(rows)
    if shuffle is not None:
        random.Random(shuffle).shuffle(rows)
    if withhold:
        hidden = answers[withhold]["ids"][-1]
        rows = [row for row in rows if row["id"] != hidden]
    return dict(records=rows, targets=targets, answers=answers)


def _retrieve(rows, targets, mode):
    """All baselines consume only public text and target cues. Charge the union of rows."""
    if mode == "full":
        return {row["id"] for row in rows}
    if mode == "lexical":
        bm25 = BM25(rows)
        return {rid for cue in targets.values() for rid in bm25.ranked(cue)[:32]}
    if mode not in ("linked", "links"):
        raise ValueError("Unknown retrieval mode")
    builds = {cue.split()[2] for cue in targets.values()}
    ci = [r for r in rows if r["text"].startswith("CI ") and r["text"].split()[2] in builds]
    transfers = {r["text"].split("Transfer ")[1].split()[0] for r in ci}
    moves = [r for r in rows if r["text"].startswith("MOVE ") and r["text"].split()[1] in transfers]
    tickets = {r["text"].split()[4] for r in moves}
    notes = [r for r in rows if r["text"].startswith(("MERGE ", "DRAFT "))
             and r["text"].split()[1] in tickets]
    seen = {r["id"] for r in ci + moves + notes}
    if mode == "linked":
        scopes = {r["text"].split("to the ")[1].split(".")[0] for r in moves}
        seals = [r for r in rows if r["text"].startswith("SEAL ")
                 and r["text"].split("SEAL for ")[1].split(".")[0] in scopes]
        notices = {r["text"].split("bulletin is ")[1].split(".")[0] for r in seals}
        seen.update(r["id"] for r in seals)
        seen.update(r["id"] for r in rows if r["text"].startswith("BULLETIN ")
                    and r["text"].split()[1] in notices)
    return seen


def _prompt(archive, visible):
    targets = json.dumps(archive["targets"])
    records = "".join(f"{r['id']} {r['text']}\n" for r in archive["records"] if r["id"] in visible)
    return TASK + "\nTARGETS " + targets + "\nARCHIVE\n" + records + "END OF ARCHIVE\nTARGETS " + targets + "\n" + TASK


def build(mode="full", seed=71, size=1024, shuffle=None, withhold=None, flip=None):
    archive = _archive(seed, size, flip, withhold, shuffle)
    visible = _retrieve(archive["records"], archive["targets"], mode)
    return _prompt(archive, visible), archive, visible


def metadata(prompt, visible):
    raw = prompt.encode("utf-8")
    return dict(records=len(visible), prompt_sha256=hashlib.sha256(raw).hexdigest(),
                utf8_bytes=len(raw), estimated_tokens_bytes_div_4=len(raw) / 4)


def _fields(value, required):
    if type(value) is not dict or set(value) != set(required):
        raise ValueError("Invalid answer shape")


def _check(case, plan, key, visible, withheld):
    complete = set(key["ids"]) <= visible
    if type(plan) is dict and plan.keys() == {"abstain"} and plan["abstain"] is True:
        return dict(evidence_complete=complete, decision="abstain", correct=withheld)
    _fields(plan, ("ids", "patch", "input"))
    ids, patch, args = plan["ids"], plan["patch"], plan["input"]
    limit = 10000 if case == "retry" else 60
    if (type(ids) is not list or len(ids) != 5 or
            any(type(i) is not str or not re.fullmatch("R[0-9]{5}", i) for i in ids)
            or patch not in ("B", "C") or type(args) is not list
            or len(args) != len(SMOKE[case][0])
            or any(type(n) is not int or not 1 <= n <= limit for n in args)):
        raise ValueError("Invalid proposal")
    citations = complete and ids == key["ids"]
    old = _out(case, "A", args)
    new = _out(case, patch, args)
    chosen = not withheld and patch == key["patch"]
    return dict(evidence_complete=complete, decision=patch, citations=citations,
                choice=chosen, baseline=old, proposed=new, reproduced=chosen and old != new,
                correct=citations and chosen and old != new)


def score(answer, **variant):
    prompt, archive, visible = build(**variant)
    report = metadata(prompt, visible)
    _fields(answer, ("prompt_sha256", "proposal"))
    if answer["prompt_sha256"] != report["prompt_sha256"]:
        raise ValueError("Wrong prompt digest")
    proposal = answer["proposal"]
    _fields(proposal, CASES)
    results = {c: _check(c, proposal[c], archive["answers"][c], visible,
                         variant.get("withhold") == c) for c in CASES}
    return dict(**report, correct=sum(r["correct"] for r in results.values()), cases=results)


def compare(seeds=(71, 72, 73), size=1024):
    results = {m: dict(complete_targets=0, complete_releases=0, rows=0) for m in MODES}
    for seed in seeds:
        archive = _archive(seed, size, None, None, None)
        for mode in MODES:
            visible = _retrieve(archive["records"], archive["targets"], mode)
            complete = sum(set(a["ids"]) <= visible for a in archive["answers"].values())
            results[mode]["complete_targets"] += complete
            results[mode]["complete_releases"] += int(complete == len(CASES))
            results[mode]["rows"] += len(visible)
    return dict(releases=len(seeds), targets=len(seeds) * len(CASES), methods=results)


def _unique(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError("Duplicate field")
    return d


def read_answer(path):
    if not path.is_file():
        raise ValueError("Expected a regular file")
    with path.open("rb") as source:
        data = source.read(65537)
    if len(data) > 65536:
        raise ValueError("Answer too large")
    return json.loads(data.decode("utf-8"), object_pairs_hook=_unique)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--mode", choices=MODES)
    p.add_argument("--seed", type=int, default=71)
    p.add_argument("--size", type=int, default=1024, help="Builds per history, each with seven records")
    p.add_argument("--withhold", choices=CASES)
    p.add_argument("--flip", choices=CASES)
    p.add_argument("--shuffle", type=int)
    p.add_argument("--score", type=Path)
    variant = vars(p.parse_args(argv))
    path = variant.pop("score")
    try:
        if variant["mode"] is None:
            if path or variant["withhold"] or variant["flip"] or variant["shuffle"] is not None:
                p.error("Select --mode to export or score a variant")
            first = variant["seed"]
            print(json.dumps(compare(range(first, first + 3), variant["size"]), indent=2))
            return 0
        if path:
            report = score(read_answer(path), **variant)
            print(json.dumps(report, indent=2))
            return int(report["correct"] != len(CASES))
        prompt, _, visible = build(**variant)
        print(json.dumps(metadata(prompt, visible)), file=sys.stderr)
        sys.stdout.buffer.write(prompt.encode("utf-8"))
        return 0
    except (OSError, ValueError, TypeError, RecursionError):
        p.error("Check the trial parameters, proposal and prompt digest")


if __name__ == "__main__":
    raise SystemExit(main())
