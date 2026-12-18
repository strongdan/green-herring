"""Build the offline demo from one capture, three vote changes and one archive change."""
from copy import deepcopy
from html import escape
from pathlib import Path
from string import Template
import sys

import bench
import history
import properties
import workflow as w

LABELS = ("Recorded run", "Snap disagrees", "Snap offline", "Both wrong", "Handoffs change")
NOTES = (
    "Both models chose B. The verifier checked the source records and tested what B actually exports.",
    "Only Snap changes its vote. Savant’s repair still preserves a measured zero, so the verifier accepts it.",
    "Snap returns no answer. Savant supplies a complete repair and the local checks still pass.",
    "Both models choose A. It fixes the suppressed count but wipes out a measured zero. One failed task holds the entire batch.",
)


def scenarios():
    record = w.replay.read_receipt(w.EXAMPLE)
    context = w.prepare(record["seed"], record["switched"])
    if record["seed"] != 43 or record["switched"]:
        raise ValueError("Expected the seed 43 recording")
    for index in range(4):
        sample = deepcopy(record)
        if index == 2:
            sample["snap"] = None
        if index in (1, 3):
            sample["snap"]["answer"]["missing"] = dict(
                type="choice", choice="A", confidence=1,
                probabilities=dict(A=1, B=0, C=0, abstain=0))
        if index == 3:
            sample["savant"]["answer"]["missing"]["patch"] = "A"
        result = w.decide(context, sample)
        yield sample, result


def panel(index, sample, result):
    rows = result["cases"]
    m = rows["missing"]
    plan = sample["savant"]["answer"]["missing"]
    probe = bench.evaluate("missing", m["savant"], plan["probe"])
    zero = bench.evaluate("missing", m["savant"], dict(cached=True, riders=0))
    sweep = properties.sweep("missing", m["savant"], False)
    if (result["status"] != ("HOLD" if index == 3 else "PASS")
            or m["savant"] != ("A" if index == 3 else "B")
            or m["advice"] != ("agreed", "disagreed", "unavailable", "agreed")[index]):
        raise ValueError("Unexpected demo result")
    stats = (f'{sweep["count"]:,} generated inputs passed' if sweep["passed"]
             else f'Failed on generated input {sweep["count"]:,}')
    details = []
    for key, spec in bench.specs().items():
        row = rows[key]
        details.append(f'<tr><th>{escape(spec["title"])}</th><td>{row["savant"]}</td>'
                       f'<td>{row["snap"] or "—"}</td><td class="{row["status"]}">{row["status"]}</td></tr>')
    status = result["status"]
    category = "Recorded · Seed 43" if not index else "Simulation · Seed 43"
    ids = " · ".join(escape(x) for x in plan["ids"])
    return f"""<section class="state s{index}">
    <div class="banner {status}"><div><small>{category}</small><p>{NOTES[index]}</p></div>
    <div class="verdict"><small>Local decision</small><b>{status}</b></div></div>
    <div class="split">
    <article><h2>Three repair tasks</h2><table><thead><tr><th>Task</th><th>Savant</th>
    <th>Snap</th><th>Local</th></tr></thead><tbody>{"".join(details)}</tbody></table>
    <p class="note">The planner must cite the right policy, expose the bug and fix it. The worker also runs five controls per task and a regression sweep.</p>
    </article><article><h2>What happens to zero?</h2>
    <p>Patch <b>{m["savant"]}</b> · {escape(bench.specs()["missing"]["options"][m["savant"]])}</p>
    <table><thead><tr><th>Cached input</th><th>Expected</th><th>Exported</th></tr></thead>
    <tbody><tr><th>Suppressed</th><td>{escape(probe["expected"])}</td><td class="PASS">{escape(probe["after"])} ✓</td></tr>
    <tr><th>Zero riders</th><td>{escape(zero["expected"])}</td><td class="{status}">{escape(zero["after"])} {"✓" if zero["after"] == zero["expected"] else "×"}</td></tr></tbody></table>
    <p class="note">{stats} for ridership.<br>Policy, transfer and QA records · {ids}</p></article>
    </div></section>"""


def changed_panel(sample):
    """Verify the same capture twice, changing only the supplied handoffs."""
    seed = sample["seed"]
    original = history.build(seed)["records"]
    changed = history.build(seed, switched=True)["records"]
    ids = history.changed_ids(original, changed)
    matched = w.decide(w.prepare(seed, current=original), sample)
    if matched["status"] != "PASS" or len(ids) != 3:
        raise ValueError("Expected a valid baseline and three changed transfers")
    try:
        w.prepare(seed, current=changed)
    except w.Hold as exc:
        if str(exc) != "Current handoffs differ from the planning archive":
            raise
    else:
        raise ValueError("Changed inputs did not stop verification")
    return f"""<section class="state s4">
    <div class="banner HOLD"><div><small>Changed archive · Seed {seed}</small>
    <p>Three transfers changed. Both model answers stayed the same. The worker stopped
    before testing repairs against the wrong rules.</p></div>
    <div class="verdict"><small>Local decision</small><b>HOLD</b></div></div>
    <div class="split"><article><h2>Same plan, different evidence</h2>
    <table><thead><tr><th>Handoffs checked</th><th>Result</th></tr></thead>
    <tbody><tr><th>Original archive</th><td class="PASS">{matched["status"]}</td></tr>
    <tr><th>Changed archive</th><td class="HOLD">HOLD</td></tr></tbody></table>
    <p class="note">Changed transfers · {" · ".join(map(escape, ids))}</p></article>
    <article><h2>Why does the hold stand?</h2>
    <p>The earlier tests still pass on the original archive. They say nothing about
    the new service contracts. Replaying the old capture alone cannot clear this hold.</p>
    <p class="note">Check the repair against the handoffs you intend to use. The
    <code>--against</code> option compares them locally.</p></article></div></section>"""


def render():
    lock = w.check_worker()
    samples = list(scenarios())
    first = samples[0][0]
    template = Path(__file__).with_name("workflow_template.html").read_text(encoding="utf-8")
    html = Template(template).substitute(
        SAVANT=f'{first["savant"]["seconds"]:.1f}', SNAP=f'{first["snap"]["seconds"]:.2f}',
        SWITCHES="".join(f'<input type="radio" name="view" id="v{i}" {"checked" if not i else ""}>'
                         f'<label for="v{i}">{label}</label>' for i, label in enumerate(LABELS)),
        PANELS="".join(panel(i, rec, result) for i, (rec, result) in enumerate(samples))
               + changed_panel(first))
    if lock != w.check_worker():
        raise ValueError("Worker changed")
    return html


if __name__ == "__main__":
    sys.stdout.buffer.write(render().encode("utf-8"))
