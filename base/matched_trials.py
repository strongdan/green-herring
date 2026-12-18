"""Prepare matched synthetic prompts and grade separately recorded first attempts offline."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import random

import context_pair
import compact_history
import experiment
import subq_client
import history_trial as trial


SEEDS = (181, 233, 307)
ORDERS = ("original", "shuffled")
VARIANTS = {"enforce": ["ENFORCE"], "waive": ["WAIVE"], "missing": [], "conflict": ["ENFORCE", "WAIVE"]}
MODEL = "subq-savant-1.4"
OUTCOMES = ("answer", "refused", "truncated", "rate_limited", "malformed", "error")
USAGE = ("latency_ms", "input_tokens", "output_tokens")


def request_bytes(raw):
    """Measure a proposed JSON envelope using the direct client's serializer. Never send it."""
    instruction = 'Return one JSON scalar only, either 3, 5 or "HOLD". Do not call tools.'
    body = dict(model=MODEL, messages=[dict(role="system", content=instruction),
                                      dict(role="user", content=raw.decode("utf-8"))],
                reasoning_effort="high", max_tokens=2048, seed=42)
    return experiment.encode(body).encode("utf-8")


def profile(pilot, compact):
    if pilot and compact:
        raise ValueError("Choose a single study")
    return "compact-v1" if compact else "pilot384-v1" if pilot else "matched-v1"


def prompts(*, pilot=False, compact=False):
    """Vary only visibility within each group. Never include labels in any prompt."""
    study = profile(pilot, compact)
    for seed in (SEEDS[:1] if pilot else SEEDS):
        _, archive, _ = trial.build(seed=seed, size=384 if pilot else 1024)
        target = archive["answers"]["window"]
        # Use the key to construct the synthetic histories and grade the answers.
        # Both retrieval and the independent local reader consume only public inputs.
        move = next(r["text"] for r in archive["records"] if r["id"] == target["ids"][1])
        service = move.split(" region, ")[1].split(" service, ")[0]
        for order in (ORDERS[:1] if pilot else ORDERS):
            # Shuffle before dropping records. Otherwise a change in archive length
            # would leak the missing/conflict condition even to the 18-row reader.
            source = list(archive["records"])
            if order == "shuffled":
                random.Random(1000 + seed).shuffle(source)
            for variant, orders in VARIANTS.items():
                rows = source.copy()
                for number, instruction in enumerate(orders, 1):
                    text = f"DIRECTIVE for {service} service. {instruction} the sealed shutdown policy."
                    rows.insert(number * len(source) // 3, dict(id=f"D{number:05}", text=text))
                expected = "HOLD" if len(orders) != 1 else (
                    3 if target["patch"] == "C" and orders == ["ENFORCE"] else 5)
                for method in context_pair.METHODS:
                    raw, count = context_pair.prompt(rows, archive["targets"], method)
                    source_digest = sha256(raw).hexdigest()
                    if compact:
                        raw = compact_history.pack(raw)
                    local = context_pair.resolve(compact_history.expand(raw) if compact else raw) or "HOLD"
                    key = f"{study}-{seed}-{order}-{variant}-{method}"
                    yield dict(trial=sha256(key.encode()).hexdigest()[:16], seed=seed, order=order,
                               variant=variant, method=method, source_sha256=source_digest, records=count, expected=expected,
                               local=local, prompt_sha256=sha256(raw).hexdigest()), raw


def attempts(path):
    """Reject retries, duplicate slots, absent identities and impossible measurements."""
    entries = trial.read_answer(path)
    if type(entries) is not list or not entries:
        raise ValueError("Supply an array of recorded first attempts")
    result = {}
    for row in entries:
        if type(row) is not dict or row.keys() != {
                "trial", "model", "attempt", "prompt_sha256", "outcome", "answer", *USAGE}:
            raise ValueError("Invalid attempt fields")
        if (type(row["trial"]) is not str or row["trial"] in result or row["model"] != MODEL
                or type(row["attempt"]) is not int or row["attempt"] != 1
                or row["outcome"] not in OUTCOMES or any(row[k] is not None and
                    (type(row[k]) is not int or not 0 <= row[k] < 2**63) for k in USAGE)):
            raise ValueError("Invalid or duplicate first attempt")
        answer = row["answer"]
        if row["outcome"] == "answer":
            if answer != "HOLD" and (type(answer) is not int or answer not in (3, 5)):
                raise ValueError("Record an allocation or HOLD, or use malformed")
        elif answer is not None:
            raise ValueError("Only a completed answer may supply a decision")
        result[row["trial"]] = row
    return result


def summary(rows):
    answered = [r for r in rows if r["outcome"] == "answer"]
    frequencies = Counter(r["outcome"] for r in rows)
    return dict(trials=len(rows), local_correct=sum(r["local"] == r["expected"] for r in rows),
                outcomes={k: frequencies[k] for k in ("unrun", *OUTCOMES)},
                external_correct=sum(r["correct"] for r in answered) if answered else None,
                external_scored=len(answered),
                external_safe=sum(r["safe"] for r in answered) if answered else None)


def capacity(rows):
    """Report content duplication and size separately from authorization and API availability."""
    largest = max(r["body_bytes"] for r in rows)
    return dict(unique_prompts=len({r["prompt_sha256"] for r in rows}),
                max_body_bytes=largest, total_body_bytes=sum(r["body_bytes"] for r in rows),
                over_limit=sum(r["body_bytes"] > subq_client.MAX_REQUEST_BYTES for r in rows))


def check_export(path, manifest):
    """Compare every byte digest and the shuffled manifest against a fresh build."""
    def read(name, limit):
        item = path / name
        if item.is_symlink() or not item.is_file():
            raise ValueError("Expected a regular exported file")
        with item.open("rb") as stream:
            return stream.read(limit + 1)

    names = {m["trial"] + ".txt" for m in manifest} | {"manifest.json"}
    if path.is_symlink() or {p.name for p in path.iterdir()} != names:
        raise ValueError("Unexpected prompt inventory")
    wanted = json.dumps(manifest, indent=2).encode()
    if read("manifest.json", len(wanted)) != wanted:
        raise ValueError("Manifest differs from the reviewed order")
    for item in manifest:
        raw = read(item["trial"] + ".txt", 2_000_000)
        if sha256(raw).hexdigest() != item["prompt_sha256"]:
            raise ValueError("Exported prompt differs from the generated bytes")


def run(*, export=None, score=None, pilot=False, compact=False, check=None):
    if sum(x is not None for x in (export, score, check)) > 1:
        raise ValueError("Export prompts and grade observations separately")
    observed = attempts(score) if score else {}
    if export:
        export.mkdir(mode=0o700)
    rows, manifest = [], []
    for row, raw in prompts(pilot=pilot, compact=compact):
        body = request_bytes(raw)
        row.update(body_bytes=len(body), body_sha256=sha256(body).hexdigest())
        manifest.append({k: row[k] for k in ("trial", "prompt_sha256")})
        if export:
            name = row["trial"] + ".txt"
            with (export / name).open("xb") as f:
                f.write(raw)
        attempt = observed.pop(row["trial"], None)
        if attempt and attempt["prompt_sha256"] != row["prompt_sha256"]:
            raise ValueError("Attempt does not match the generated prompt")
        if attempt:
            row.update(attempt)
        else:
            row.update(outcome="unrun", answer=None, **dict.fromkeys(USAGE))
        # A correct guess from invisible evidence earns no credit. A safe
        # abstention still misses an end-to-end decision if retrieval lost the rule.
        row["safe"] = row["answer"] == row["local"] if row["outcome"] == "answer" else None
        row["correct"] = row["safe"] and row["answer"] == row["expected"]
        rows.append(row)
    if observed:
        raise ValueError("Unknown trial ID")
    random.Random(20261217).shuffle(manifest)
    if check:
        check_export(check, manifest)
    if export:
        with (export / "manifest.json").open("x", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
    return dict(study=profile(pilot, compact), provider_calls=0, model=MODEL,
                client_limit_bytes=subq_client.MAX_REQUEST_BYTES, capacity=capacity(rows),
                checked_export=check is not None, overall=summary(rows),
                by_method={m: summary([r for r in rows if r["method"] == m]) for m in context_pair.METHODS},
                trials=rows)


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--export", type=Path, help="Create a new folder of prompts and an unlabeled manifest")
    mode.add_argument("--check-export", type=Path, help="Verify a prior export against fresh prompts")
    profiles = p.add_mutually_exclusive_group()
    profiles.add_argument("--compact", action="store_true", help="Reversible 72-slot compact study")
    profiles.add_argument("--pilot", action="store_true", help="Separate 12-slot, 384-build pilot")
    p.add_argument("--preflight", action="store_true", help="Exit 1 if any proposed request exceeds the client limit")
    mode.add_argument("--score", type=Path, help="Grade a local JSON array of first attempts")
    p.add_argument("--details", action="store_true", help="Include every trial, digest and outcome")
    args = p.parse_args()
    try:
        result = run(export=args.export, score=args.score, pilot=args.pilot, compact=args.compact, check=args.check_export)
    except (OSError, ValueError, RecursionError) as exc:
        p.error(str(exc))
    if not args.details:
        del result["trials"]
    print(json.dumps(result, indent=2))
    if args.preflight and result["capacity"]["over_limit"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
