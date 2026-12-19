"""Build both static pages from frozen records and the earlier recording."""
import html
import json
from pathlib import Path
import study as s
import witness as w
import judge
import comparison
import trial_report
import git_replay

root = Path(__file__).resolve().parent
judge.validate()
import recorded
context = recorded.load()
capture, archive, visible, bench, _ = context
model = capture["savant"]
notes = {r["id"]: r["text"] for r in archive["records"]}
e = html.escape
sections = []
for key, title, alternative, reason in [
    ("missing", "Hidden passenger count (suppressed count)", "A", "The code mistakes a real count of zero for missing data. It must distinguish zero passengers from a withheld count."),
    ("midnight", "Local service day", "B", "A fixed time zone happens to work here. The service day must use the local offset for each trip."),
    ("reroute", "Route correction", "B", "A late message can undo a correction. The highest revision wins even if it arrives first."),
]:
    plan = model["answer"][key]
    good = recorded.replay(context, key)
    bad = recorded.replay(context, key, alternative)
    if not good["passed"] or bad["passed"] or not bad["matched"] or not bad["failures"]:
        raise ValueError("Unexpected recorded or alternative outcome")
    outputs = "".join(f'<div><dt>{label}</dt><dd>{e(str(good[field]))}</dd></div>'
                      for field, label in (("before","Original code"),("expected","Required"),
                                           ("sample","Savant’s choice")))
    selection = capture["snap"]["answer"][key]["choice"]
    items = "".join(f'<li><b>{e(i)}</b> {e(notes[i])}</li>' for i in plan["ids"])
    command = f"python3 -B judge.py --case {key}"
    fail = bad["failures"][0]
    desc = lambda c: e(bench._CASES[key][3][c][0])
    sections.append(f"""<details class="decision"><summary>{title}</summary>
    <p>Savant chose {good['choice']}. Snap chose {e(selection)}. Recorded explanation:</p>
    <blockquote>{e(plan['why'])}</blockquote>
    <p>Test input from Savant</p><pre>{e(json.dumps(plan['probe'], ensure_ascii=False))}</pre>
    <h3>Results for this input</h3><dl class="probe">{outputs}</dl>
    <div class="compare"><h3>Alternative fix</h3>
    <p>Try another fix and see which tests it passes.</p>
    <button type="button" aria-pressed="false" aria-controls="{key}-out" class="swap">Use alternative {alternative}</button>
    <div id="{key}-out" aria-live="polite" aria-atomic="true">
    <div><p><b>Pass: Savant’s choice {good['choice']}</b>. {desc(good['choice'])}</p>
    <p>Passes the example, all {good['controls']} additional checks and the regression tests.</p>
    <pre>{e(good['diff'])}</pre><p>Repeat in the source folder with Python 3.12</p><pre class="repeat">{command}</pre></div>
    <div hidden><p><strong>Hold: Alternative {alternative}</strong>. {desc(alternative)}</p>
    <p>Returns <b>{e(str(bad['sample']))}</b> on Savant’s example too. It fails the “{e(fail['name'])}” test. {reason}</p>
    <p>Input that exposes the problem</p><pre>{e(json.dumps(fail['args']))}</pre>
    <p>Expected <b>{e(str(fail['required']))}</b> but got <strong>{e(str(fail['actual']))}</strong>.</p>
    <pre>{e(bad['diff'])}</pre><p>Run this locally (expect exit code 1)</p><pre class="repeat">{command} --choice {alternative}</pre></div>
    </div></div>
    <h3>Records Savant cited</h3><ol>{items}</ol></details>""")

import scenarios
data = scenarios.payload()
page = (root/"view.html.in").read_text().replace("/*DATA*/",json.dumps(data,ensure_ascii=False).replace("<","\\u003c"))
page = page.replace("/*SCENARIOS_JS*/", (root/"scenarios.js").read_text())
page = page.replace("<!--CAPTURE-->", "".join(sections)).replace("<!--USAGE-->",
    f"{model['input_tokens']:,} input tokens, {model['output_tokens']:,} output tokens, {model['seconds']:.1f} seconds")
git_result = git_replay.reproduce()
(root/"git-replay.json").write_text(git_replay.encode(git_result))
page = page.replace("<!--GIT-REPLAY-->",git_replay.render(git_result))
live = comparison.report()["live_checkout"]
page = page.replace("<!--TRIAL-->", trial_report.html_section(live).replace("Checkout comparison · December 18","Recorded checkout trial, December 18").replace("Did Savant need the whole history?","Full project history vs. selected records").replace("right; linked retrieval alone","right. Linked retrieval alone").replace("seconds altogether; the linked-record","seconds altogether. The linked-record").replace('id="trial" aria-labelledby','id="trial" tabindex="-1" aria-labelledby')).replace("<!--TRIAL-FOOTER-->","Recorded checkout comparison" if trial_report.ledger()["attempts"] else "No live checkout results")
links = '<nav aria-label="Recorded files"><a href="base/workflow.html">Full workflow</a><a href="base/workflow-capture.json">Model responses</a><a href="base/replay.html">Repair walkthrough</a></nav>'
for filename,extra in [("index.html",links),("Unanimous.html","")]:
    (root/filename).write_text(page.replace("<!--LINKS-->",extra))
