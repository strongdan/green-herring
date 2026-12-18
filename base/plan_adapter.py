"""Verify a recorded or caller-supplied plan for the seed 43 transit demo offline."""
import argparse
from pathlib import Path
import re
import sys

import challenge
import experiment as exp
import green_herring as replay
import probe_review
import workflow


FORMAT = "green-herring/plan/1"
OPENCODE_MODELS = ("opencode/deepseek-v4.1-flash-free", "opencode/mimo-v2.6-flash-free")


class PlanError(ValueError):
    """Fixed messages only. Never print a failed plan or its contents."""


def _identity(entry, field):
    challenge._fields(entry, ("provider", "model", field))
    for key in ("provider", "model"):
        if (type(entry[key]) is not str
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,95}", entry[key])):
            raise PlanError("Expected a provider and model label")
    return dict(provider=entry["provider"], model=entry["model"])


def _opinion(entry):
    try:
        model = _identity(entry, "choices")
        choices = entry["choices"]
        challenge._fields(choices, exp.CASES)
        if all(c in ("A", "B", "C", "abstain") for c in choices.values()):
            return dict(model, choices=choices)
    except ValueError:
        pass
    return None


def planning_input(context, records):
    """Use the exact direct-probe instructions with either reviewed handoff selection."""
    if type(records) is not int or records not in (12, 1536):
        raise PlanError("Unexpected planning scope")
    prompt = context["bodies"]["savant"]["messages"][0]["content"]
    visible = context["visible"]
    if records == 12:
        short, _, visible = challenge.build("short", seed=43)
        prompt = prompt.split("\nTARGETS\n", 1)[0] + short.removeprefix(challenge.TASK)
    if len(visible) != records:
        raise PlanError("Unexpected planning scope")
    return prompt, visible


def opencode_request(context, model, *, full=False):
    if model not in OPENCODE_MODELS:
        raise PlanError("Choose an approved OpenCode model")
    prompt, visible = planning_input(context, 1536 if full else 12)
    request = dict(provider="opencode", model=model, records=len(visible),
                   prompt_sha256=exp.sha(prompt))
    request["request_sha256"] = exp.sha(exp.encode(request))
    return request, prompt, visible


def _opencode(record, context):
    """Validate imported metadata independently of the plan's behavioral checks."""
    challenge._fields(record, ("format", "source", "request", "answer", "usage",
                               "reported_cost", "reported_model"))
    original = record["request"]
    request, _, visible = opencode_request(context, original["model"], full=original["records"] == 1536)
    if (record["format"] != FORMAT or record["source"] != "opencode"
            or exp.encode(original) != exp.encode(request)):
        raise PlanError("OpenCode request does not match the approved model and prompt")
    usage = record["usage"]
    challenge._fields(usage, ("input", "output", "reasoning", "cache"))
    challenge._fields(usage["cache"], ("read", "write"))
    counts = (usage["input"], usage["output"], usage["reasoning"], *usage["cache"].values())
    if any(type(v) is not int or v < 0 for v in counts) or not usage["input"] or not usage["output"]:
        raise PlanError("Invalid OpenCode token counts")
    model, cost = record["reported_model"], record["reported_cost"]
    if (model not in (None, request["model"])
            or (cost is not None and (type(cost) not in (float, int) or cost != 0))):
        raise PlanError("Unexpected model or charge in the OpenCode response")
    planner = dict(request, usage=usage, reported_cost=cost, reported_model=model)
    return dict(source="opencode", planner=planner, advisor=None,
                patches=_patches(record["answer"], context, visible))


def _external(record, context, digest, visible):
    fields = {"format", "source", "prompt_sha256", "planner"}
    if (type(record) is not dict or record.keys() - {"advisor", "records"} != fields
            or record["format"] != FORMAT or record["source"] not in ("fixture", "external")):
        raise PlanError("Expected a version 1 fixture or external plan")
    if record["prompt_sha256"] != digest:
        raise PlanError("The planner prompt has changed. Generate a new plan")
    # Provider labels for manually imported answers are caller declarations.
    planner = _identity(record["planner"], "answer")
    if "records" in record:
        planner["records"] = len(visible)
    return dict(source=record["source"], planner=planner,
                patches=_patches(record["planner"]["answer"], context, visible),
                advisor=_opinion(record.get("advisor")))


def _patches(plans, context, visible):
    challenge._fields(plans, exp.CASES)
    patches = {}
    for case in exp.CASES:
        grade = probe_review.grade(context["archive"], visible, False, case, plans[case])
        if grade["strict"] is not True or grade["verified"] is not True:
            reason = grade["error"] or "Expected a single direct probe and a proposed repair"
            raise PlanError(f"Local verification failed for {case}. {reason}")
        patches[case] = grade["choice"]
    return patches


def _recorded(record, context):
    result = workflow.decide(context, record)
    if result["status"] != "PASS":
        raise PlanError("The recorded plan failed local verification")

    def metadata(key):
        return dict(provider="subq", **{k: v for k, v in record[key].items() if k != "answer"})

    patches = {case: row["savant"] for case, row in result["cases"].items()}
    choices = {case: row["snap"] for case, row in result["cases"].items()}
    advisor = dict(metadata("snap"), choices=choices) if all(choices.values()) else None
    return dict(source="capture", planner=metadata("savant"), patches=patches, advisor=advisor)


def _run(source=None, *, export=False, prompt_only=False, linked=False):
    try:
        lock = workflow.check_worker()
        context = workflow.prepare(43)
        if prompt_only:
            prompt, _ = planning_input(context, 12 if linked else 1536)
            workflow._unchanged(lock, {})
            return prompt
        snapshots = {}
        path = workflow.EXAMPLE if source is None else source
        record = replay.read_receipt(path, snapshots)
        if source is None:
            result = _recorded(record, context)
            digest = exp.sha(planning_input(context, 1536)[0])
        elif record.get("source") == "opencode":
            result = _opencode(record, context)
            digest = result["planner"]["prompt_sha256"]
        else:
            prompt, visible = planning_input(context, record.get("records", 1536))
            digest = exp.sha(prompt)
            result = _external(record, context, digest, visible)
        workflow._unchanged(lock, snapshots)
        if export:
            # Copy answers only. The fixture makes no inference or usage claims.
            example = dict(format=FORMAT, source="fixture", prompt_sha256=digest,
                           planner=dict(provider="fixture", model="recorded-plan",
                                        answer=record["savant"]["answer"]))
            if result["advisor"]:
                example["advisor"] = dict(provider="fixture", model="recorded-opinion",
                                          choices=result["advisor"]["choices"])
            return example
        return dict(result, status="PASS", provider_calls=0, prompt_sha256=digest,
                    source_sha256=snapshots[path].digest, workflow_sha256=lock)
    except PlanError:
        raise
    except Exception:
        raise PlanError("Invalid plan, changed inputs or incomplete verification") from None


def verified_plan(source: Path | None = None) -> dict:
    """Return locally verified patches. A supplied file never falls back to the capture."""
    return _run(source)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--plan", type=Path, help="Verify a fixture or external plan file")
    modes.add_argument("--export-example", action="store_true", help="Print a sample interchange file")
    modes.add_argument("--prompt", action="store_true", help="Write exact planner prompt bytes")
    parser.add_argument("--linked", action="store_true", help="Limit --prompt to the 12 linked records")
    args = parser.parse_args(argv)
    if args.linked and not args.prompt:
        parser.error("--linked requires --prompt")
    try:
        result = _run(args.plan, export=args.export_example, prompt_only=args.prompt, linked=args.linked)
    except PlanError as exc:
        print(exp.encode(dict(status="HOLD", reason=str(exc))), file=sys.stderr)
        return 1
    sys.stdout.buffer.write((result if args.prompt else exp.encode(result) + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
