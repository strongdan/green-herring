"""An offline report. Keep recorded text out of executable HTML, CSS and JS."""
from html import escape
from pathlib import Path
from string import Template

import bench
import experiment as exp
import verification

MODES = {"short": "Linked rows", "full": "Full archive"}
TITLES = {"original": "01 · Original contracts", "switched": "02 · Three transfers changed",
          "withheld": "03 · Service date policy removed"}


def scores(rows):
    out = []
    for model, title in (("savant", "Savant 1.4"), ("snap", "Snap 1.3")):
        out.append(f'<div class="line"><b>{title}</b>')
        for mode in MODES:
            group = [r for r in rows if r["trial"].startswith(mode + "-")]
            hits = sum(r[model] == r["expected"] for r in group)
            blocks = '<i class="hit"></i>' * hits + '<i></i>' * (len(group) - hits)
            out.append(f'<div class="meter">{hits}<em> / {len(group)}</em>'
                       f'<div class="blocks" aria-hidden="true">{blocks}</div></div>')
        out.append('</div>')
    return "".join(out)


def picks(row):
    cells = []
    for model in exp.MODELS:
        if row[model] == "unanswered":
            cells.append('<span class="pick na" title="Savant reached the output limit">N/A</span>')
            continue
        hit = row[model] == row["expected"]
        label = "abstain" if row[model] == "abstain" else row[model]
        mark = "✓" if hit else "×"
        title = f'{model.title()} · {label} · {"correct" if hit else "incorrect"}'
        cells.append(f'<span class="pick{"" if hit else " miss"}" title="{escape(title)}" '
                     f'aria-label="{escape(title)}">{escape(label if label != "abstain" else "–")} '
                     f'<i>{mark}</i></span>')
    return '<span class="pair">' + "".join(cells) + '</span>'


def proof(row, retry=False):
    review = row["review"]
    mode = row["trial"].split("-")[0]
    snap = row["signal"]
    title = "Savant · separate retry" if retry else MODES[mode]
    html = [f'<article class="panel"><h4>{title}</h4>']
    if not retry:
        verb = "abstained" if snap["choice"] == "abstain" else f'chose <b>{escape(snap["choice"])}</b>'
        html.append(f'<p>Snap {verb} with {snap["confidence"]:.1%} reported confidence.</p>')
    if review["format"] == "incomplete":
        html.append("<p><b>Savant hit the output limit.</b> No complete decision. This scores zero.</p>")
        if row["expected"] == "abstain" and not retry:
            html.append("<p><b>Separate retry</b> · Savant chose B and cited school policy H00178. "
                        "The retail shuttle rule, H00007, was absent. Both models were wrong.</p>")
    elif review["format"] == "abstain":
        html.append("<p><b>Savant abstained.</b> No repair or test was proposed.</p>")
    else:
        plan = row["plan"]
        ids = " · ".join(map(escape, plan["ids"]))
        html.append(f'<p><b>Savant chose {escape(review["choice"])}</b> · {escape(review["format"])} inputs</p>'
                    f'<code>{ids}</code><p>{escape(plan["why"])}</p>')
        for p in review["probes"]:
            html.append(f'<div class="example"><strong>{escape(p["name"])}</strong>'
                        f'<code>{escape(exp.encode(p["input"]))}</code>Original {escape(p["before"])}'
                        f' → repaired {escape(p["after"])} · expected {escape(p["expected"])}</div>')
        if row["verified"]:
            html.append(f'<p class="tag">Citations checked · 5 controls · '
                        f'{verification.COUNTS[row["case"]]:,} sweep inputs passed</p>')
        else:
            html.append(f'<p>Unverified. {escape(review["error"])}</p>')
    return "".join(html) + '</article>'


def decision(variant, case, pair, spec):
    short, full = pair
    if short["expected"] != full["expected"] or short["evidence"] != full["evidence"]:
        raise ValueError("Context lengths do not share the same linked records and answer")
    expected = short["expected"]
    classes = ["case"]
    if any(r["savant"] not in ("unanswered", r["snap"]) for r in pair):
        classes.append("different")
    if expected == "abstain":
        classes.append("gap")
    key = "Abstain" if expected == "abstain" else expected
    status = ("The retail shuttle policy is absent. The school policy cannot authorize a repair."
              if expected == "abstain" else f'The local checks select {expected}.')
    choices = " · ".join(f'<b>{name}</b> {escape(desc)}' for name, desc in spec["options"].items())
    order = {"qa": 0, "migration": 1, "spec": 2}
    links = sorted(short["evidence"]["links"], key=lambda r: order[r["role"]])
    evidence = "".join(f'<div class="link"><b>{escape(r["id"])} · {escape(r["role"].upper())}</b>'
                       f'{escape(r["text"])}</div>' for r in links)
    return (f'<details class="{" ".join(classes)}" id="{variant}-{case}">'
            f'<summary class="decision"><b>{escape(spec["title"])}</b><span class="answer">{key}</span>'
            f'{picks(short)}{picks(full)}</summary><div class="inside">'
            f'<p class="choice">{status}</p><p>{choices}</p><div class="chains">{evidence}</div>'
            f'<div class="proof">{proof(short)}{proof(full)}</div></div></details>')


def usage(data, recovery):
    table = ['<table><thead><tr><th>Condition</th><th>Rows</th><th>Input</th>'
             '<th>Output</th><th>Secs</th></tr></thead><tbody>']
    for model in exp.MODELS:
        table.append(f'<tr><th colspan="5">{escape(exp.MODELS[model])}</th></tr>')
        for trial in exp.TRIALS:
            entry = data[trial][model]
            title = trial.replace("short", "linked").replace("-", " · ").capitalize()
            table.append(usage_row(entry, title))
    table.append('<tr><th colspan="5">Savant · separate retry</th></tr>')
    for trial, entry in recovery.items():
        table.append(usage_row(entry, trial.replace("short", "linked").replace("-", " · ").capitalize()))
    return "".join(table) + '</tbody></table>'


def usage_row(entry, title):
    elapsed = f'{entry["seconds"]:.3f}' if "seconds" in entry else "—"
    tokens = f'{entry["input_tokens"]:,}' if "input_tokens" in entry else "—"
    return (f'<tr><td>{escape(title)}</td><td>{entry["records"]:,}</td><td>{tokens}</td>'
            f'<td>{entry["output_tokens"]:,}</td><td>{elapsed}</td></tr>')


def retry_panel(extra):
    if not extra:
        raise ValueError("Expected the recorded retry")
    correct = sum(r["savant"] == r["expected"] for r in extra)
    decisions = []
    for row in extra:
        title = bench.specs()[row["case"]]["title"]
        decisions.append(f'<div><p><b>{title}</b> · key {row["expected"]} · '
                         f'answer {escape(row["savant"])}</p>{proof(row, retry=True)}</div>')
    return (f'<details><summary>What happened on the retry? &nbsp; {correct}/{len(extra)} correct</summary>'
            '<p>We repeated the incomplete Savant request once with the same 11 rows, seed and high '
            'reasoning effort. We raised the output limit from 12,288 to 24,576 tokens. '
            'This follow-up is excluded from every first-attempt score. Snap did not run again.</p>'
            '<div class="figures">' + "".join(decisions) + '</div></details>')


def figures(rows):
    eligible = sum(r["expected"] != "abstain" for r in rows)
    direct, verified, agreement = (sum(r[k] for r in rows) for k in ("strict", "verified", "consensus"))
    return f"""<div class="figures">
    <article class="panel"><small>Direct test inputs</small><b>{direct}/{eligible}</b>
    <p>Savant supplied arguments in the requested shape and passed all local checks.</p></article>
    <article class="panel"><small>Including labeled tests</small><b>{verified}/{eligible}</b>
    <p>A separate check replayed every example in each named group. It verified {verified-direct} more repairs.</p></article>
    <article class="panel"><small>Also requiring agreement</small><b>{agreement}/{eligible}</b>
    <p>Giving Snap a veto would block {verified-agreement} locally verified repairs. Keep its vote advisory.</p></article>
    </div>"""


def render(rows, data, digest, extra, recovery):
    index = {(r["trial"], r["case"]): r for r in rows}
    ledger = []
    specs = bench.specs()
    for variant, title in TITLES.items():
        ledger.append(f'<section class="group"><h3>{title}</h3>')
        for case in exp.CASES:
            pair = [index[(m + "-" + variant, case)] for m in MODES]
            ledger.append(decision(variant, case, pair, specs[case]))
        ledger.append("</section>")
    withheld = [index[(m + "-withheld", "midnight")] for m in MODES]
    retry_date = [r for r in extra if r["case"] == "midnight"]
    if ([(r["savant"], r["snap"]) for r in withheld] != [("unanswered", "B"), ("abstain", "B")]
            or len(retry_date) != 1 or retry_date[0]["savant"] != "B"
            or "H00178" not in retry_date[0]["plan"]["ids"]):
        raise ValueError("This report describes the recorded trial only")
    source = Path(__file__).with_name("comparison_template.html").read_text(encoding="utf-8")
    return Template(source).substitute(SCORES=scores(rows), LEDGER="".join(ledger),
                                       CONFIDENCE=f'{withheld[0]["signal"]["confidence"]:.1%}',
                                       RETRY=retry_panel(extra), PROOFS=figures(rows),
                                       USAGE=usage(data, recovery), DIGEST=escape(digest))
