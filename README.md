# Green Herring

Green Herring checks code against written requirements, including cases where the existing tests pass but the code no longer follows the current rule.

The project has three parts:

- **Runnable prototype:** A local Python and Git verifier checks pinned commits against reviewed requirements. It binds a passing test receipt to the inputs used in that review. If the requirement changes, the verifier rejects the old receipt. A fresh check is required against the current rule. The reviewer still decides whether to merge.
- **Recorded Savant workflow:** In an actual earlier experiment, Savant 1.4 read 1,536 fictional transit handoffs (77,128 input tokens). It cited the rules and proposed three changes and test inputs. Snap reviewed 12 linked records. Codex implemented two changes in a separate Git patch. The replay reconstructs and tests that patch locally without calling a model.
- **Four interactive examples:** The permissions, billing, deletion and refund examples are hand-authored checks with fictional data. They run in the browser and Python. They are not new model results. Unanimous traces approvals back to shared or independent test evidence.

Watch the [83-second captioned demo](Green-Herring-Submission-Demo-v8.mp4) or read its [transcript](Demo-Transcript-v8.md). Open `index.html` from the extracted source or the standalone `Unanimous.html`. Select **Replay Savant review** to see the recorded decisions and the Git receipt. Select **Changed requirement** to see the same commit move from PASS to HOLD. The browser displays the verified replay results. The actual Git check runs through the command below, not inside the browser.

```sh
python3 -B base/examples/replay_patch.py --json
```

The command reconstructs a temporary repository, checks the original patch and its receipt, then rejects the stale receipt under a simulated new requirement. The same commit passes 12 supplied and 58 withheld checks under the original rule, but only 11 of 12 supplied checks under the changed rule. The separate hand-written follow-up passes the new rule and fails the original one. Exit 0 means the expected replay outcomes reproduced, not that the changed-rule commit passed.

## Run the demo

Open `index.html` in a browser, or open the standalone `Unanimous.html`. The initial permissions check shows conventional tests passing while the written requirement fails. Choose a scenario, code implementation and policy. The browser computes the bounded checks locally.

| Scenario | What the original tests miss | Examples in the check |
|---|---|---|
| Access & permissions | An existing session, API token or queued export still works after suspension. | Revocation, token expiry, tenant scope, legitimate access. |
| Subscription billing | The invoice uses the plan at period opening rather than the plan effective on the service day. | Downgrades, upgrades, no usage and an already-posted charge. |
| Data deletion | Removing the main profile leaves other copies. | Cache, search, generated exports, a fictional restricted-archive hold. |
| Refund reporting | The same refund arrives from two feeds. | Duplicate IDs, equal amounts for distinct refunds, a later void and changed revision. |

For each scenario, the **Current** code passes the deliberately incomplete conventional tests. A separate finite-domain check or generated-event suite finds additional failures. Try the partial fix and then the correct fix. A deliberately unsafe or overbroad implementation is included to ensure that simply suppressing legitimate behavior does not pass. Select a reworded rule or an earlier policy. The first keeps the same behavior. The second changes what the code must do. Historical rules illustrate policy evolution and are not recommendations.

Under **Review evidence** (the Unanimous feature), select a reviewer and trace the six fictional approvals to AC-T01. Withdraw that run and the signatures still exist, but none is supported by that evidence. AC-T02 is a separate, failing API probe. Add Lee's independent hold to see exactly what survives. Moving or withdrawing evidence never changes the implemented code or its test outcomes.

The browser runs JavaScript versions of the Python implementations and rule checks on a fixed set of inputs. It does not execute arbitrary code or call a model. The named rows are a selection of the full checked domain. Inspect the code and counterexample, and copy the Python command for the chosen scenario. All data, policy text and approval records in these four scenarios are synthetic and hand-authored, so they do not establish performance on real security, privacy, billing or financial systems.

## Reproduce the four checks

Use Python 3.12. The code checks require no extra dependencies. From the extracted source directory:

```sh
# Original code fails (exit 1), partial fix fails (exit 1), fixed code passes (exit 0).
python3 -B scenarios.py --scenario permissions --version current
python3 -B scenarios.py --scenario permissions --version partial
python3 -B scenarios.py --scenario permissions --version fixed

# Other examples: original code fails, then complete fixes pass.
python3 -B scenarios.py --scenario billing --version current
python3 -B scenarios.py --scenario billing --version fixed
python3 -B scenarios.py --scenario privacy --version current
python3 -B scenarios.py --scenario privacy --version fixed
python3 -B scenarios.py --scenario reporting --version current
python3 -B scenarios.py --scenario reporting --version fixed

# Harmless rewording and actual historical policy change.
python3 -B scenarios.py --scenario permissions --version fixed --policy reworded
python3 -B scenarios.py --scenario permissions --version current --policy historical

# Machine-readable results and adversarial tests.
python3 -B scenarios.py --scenario permissions --version current --json
python3 -B scenario_checks.py
```

The two preceding historical/reworded commands both pass for their selected implementation, but they verify different behavior. See `DEMO-RESULTS.md` for the local counts and scope. Each example tests a limited set of inputs. None is a complete production implementation.

## Recorded Savant experiment

The main demo scenarios are local fixtures, not model responses. In an earlier recorded experiment, Savant 1.4 read **1,536 synthetic transit handoffs** in a single request. It found three governing rules, cited nine records, chose proposed fixes and supplied failing inputs. Snap reviewed 12 linked records. Local tests checked the choices, and Codex produced a separate patch for two changes. The route change remained a proposal.

Open the **Replay Savant review** section of the demo. Expand a decision and try its alternative: both may pass the model's example, but only the recorded choice passes the additional controls. These transcript and test records are unchanged. The separate patch is replayable with Git and Python 3.12, offline.

```sh
python3 -B judge.py --recording
python3 -B judge.py --case missing
python3 -B judge.py --case missing --choice A
python3 -B judge.py --case midnight
python3 -B judge.py --case midnight --choice B
python3 -B judge.py --case reroute
python3 -B judge.py --case reroute --choice B
```

The three alternatives intentionally exit 1. The original responses are in `base/workflow-capture.json`.

The matched live checkout comparison is also preserved separately: Savant got 3/4 exact in each arm, found the correct governing rule and executable checks in all four cases, and retrieval used 60.5% fewer input tokens. The first trial returned no answers at a 2,048-token limit. The separate 32,768-token rerun returned all eight. The small test does not establish general superiority. No new inference was performed for the four main examples. See `RESULTS.md`, `FIRST-TRIAL-RESULTS.md`, `trial-status.json`, `comparison.json`, `PROTOCOL.md` and `RERUN-PROTOCOL.md`. Do not combine the new offline counts with actual model results.

## Verify the source and evidence

```sh
sha256sum -c SHA256SUMS
python3 -B verify_review.py
```

The verifier needs Python 3.12 and Git. It runs the new scenario tests, frozen-study and recorded workflow checks, verifies the comparison and reproduces both HTML files byte-for-byte in a temporary directory. Add `--browser` to run Playwright with an existing Chromium browser. Set `CHROME_BIN` to its path if needed. No installation, network access or new inference is performed by verification. Browser checks include responsive layouts, focus and keyboard navigation, and Python/JavaScript parity. Set `GH_SCREENSHOT_DIR` only if you want to save screenshots. The original checkout check remains reproducible with `judge.py`, but is no longer the main demo.

The refund example rejects inconsistent amounts or statuses for the same refund ID and revision. It does not resolve contradictory records without a rule.

See [LICENSE](LICENSE) for the evaluation terms. It is a byte-identical copy of the preserved [base license](base/LICENSE). The offline runtime uses Python standard-library modules, Git and native browser features. Optional browser verification uses Playwright and an existing Chromium installation. Savant, Snap and Codex are credited above. None of those products is included in the distribution.

The prototype does not scan arbitrary repositories, handle personal data, determine legal compliance or apply patches automatically.
