"""Render the verified, offline Git replay. No provider requests or live repositories."""
from pathlib import Path
import html
import json
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent

def validate(result):
    """Fail closed if the locked local replay does not reproduce the recorded evidence."""
    policy=result.get("policy_recheck",{})
    fix=result.get("followup",{})
    if not (
        result.get("operation")=="replay" and result.get("outcome")=="complete"
        and result.get("status")=="PASS" and result.get("review_verdict")=="HOLD"
        and result.get("planner")=="subq-savant-1.4" and result.get("records")==1536
        and result.get("provider_calls")==0 and result.get("visible_checks")==12
        and result.get("independent_checks")==58 and result.get("changed_requirements")=="HOLD"
        and policy.get("status")=="HOLD" and policy.get("passed")==11 and policy.get("total")==12
        and "before" in policy and policy["before"] is None and policy.get("after")==-1
        and policy.get("failed_checks")==["riders-None-True"]
        and fix.get("source")=="offline fixture" and fix.get("status")=="PASS"
        and fix.get("original_policy")=="HOLD" and fix.get("visible_checks")==12
        and fix.get("independent_checks")==58 and fix.get("repaired")!=result.get("repaired")
        and all(re.fullmatch(r"[0-9a-f]{40}",str(result.get(k))) for k in ("base","candidate","repaired"))
        and all(re.fullmatch(r"[0-9a-f]{64}",str(result.get(k))) for k in ("receipt_id","independent_receipt","patch_sha256","capture_sha256"))
        and re.fullmatch(r"[0-9a-f]{64}",str(policy.get("requirements_sha256")))
        and re.fullmatch(r"[0-9a-f]{40}",str(fix.get("repaired")))
    ):
        raise ValueError("Git replay did not reproduce the expected evidence")
    return result

def reproduce():
    # The frozen script reconstructs its own disposable Git repository and
    # checks both receipt identities and the independent expected outputs.
    proc=subprocess.run(
        [sys.executable,"-B",str(ROOT/"base/examples/replay_patch.py"),"--json"],
        cwd=ROOT/"base",capture_output=True,text=True,timeout=60,check=True
    )
    return validate(json.loads(proc.stdout))

def encode(result):
    return json.dumps(validate(result),indent=2,sort_keys=True)+"\n"

def render(result):
    r=validate(result);p=r["policy_recheck"];fix=r["followup"]
    esc=html.escape
    commit=esc(r["repaired"])
    receipt=esc(r["receipt_id"])
    changed=esc(p["requirements_sha256"])
    follow=esc(fix["repaired"])
    return f'''<section id="git-review" class="git-review" aria-labelledby="git-title">
      <h3 id="git-title">Git review: what happens when a requirement changes?</h3>
      <p>The local replay rebuilds and tests the two-file patch in a temporary Git repository. Choose a requirement to see how the same commit performs. The browser shows the saved test results.</p>
      <div class="git-choice" role="group" aria-label="Choose the requirement for the recorded commit">
        <button id="git-original" type="button" aria-controls="git-original-panel" aria-pressed="true">Original requirement</button>
        <button id="git-changed" type="button" aria-controls="git-changed-panel" aria-pressed="false">Changed requirement</button>
      </div>
      <p class="git-id">Same commit in both reviews: <code>{commit}</code></p>
      <div id="git-state" role="status" aria-live="polite" aria-atomic="true">
        <div id="git-original-panel" class="git-result good">
          <h4>PASS: original test result accepted</h4>
          <div class="git-counts"><div><b>{r["visible_checks"]}/{r["visible_checks"]}</b><span>Original tests</span></div><div><b>{r["independent_checks"]}/{r["independent_checks"]}</b><span>Additional tests</span></div></div>
          <p>The rule says to leave the passenger count blank when the count is intentionally withheld. The patch does that.</p>
          <p class="git-id">Record of passing tests: <code>{receipt}</code></p>
        </div>
        <div id="git-changed-panel" class="git-result bad" hidden>
          <h4>HOLD: old test result rejected</h4>
          <p>The new rule says to return −1 for a withheld passenger count when it comes from previously saved data (a cache). The old test result belongs to an earlier version of the requirement, so it cannot be reused.</p>
          <div class="git-counts"><div><b>{p["passed"]}/{p["total"]}</b><span>Original tests, rerun</span></div><div><b>1</b><span>Failing check</span></div></div>
          <p><b>Failing input:</b> <code>cache_count(None, True)</code> returns blank. The changed rule requires −1.</p>
          <p class="git-id">New requirement hash: <code>{changed}</code></p>
          <p>The same code has no passing test result under the new rule.</p>
        </div>
      </div>
      <p class="git-followup"><b>Separate local follow-up:</b> commit <code>{follow[:12]}</code> passed {fix["visible_checks"]}/{fix["visible_checks"]} updated checks and {fix["independent_checks"]}/{fix["independent_checks"]} additional tests. It fails the original rule. This follow-up was hand-written, not a new Savant result.</p>
      <details><summary>Recreate the code changes and run the tests</summary>
      <p>Use Python 3.12 and Git from the extracted source folder. The command rebuilds the patch, verifies the original test result and runs the checks again against the changed rule. It makes no model requests.</p>
      <pre>python3 -B base/examples/replay_patch.py --json</pre>
      <p>Exit 0 means the offline replay reproduced the expected PASS and HOLD states. The changed-rule verdict is HOLD.</p>
      <p>The test record identifies the exact code version, the requirement and the program that checked it. It does not prove who reviewed the code or give permission to merge it.</p></details>
    </section>'''

if __name__=="__main__":
    print(encode(reproduce()),end="")
