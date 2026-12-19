# Green Herring

I built Green Herring to explore a problem with software testing: what happens when all the tests pass, but the code doesn't follow the requirements?

Take a suspended user. The original tests check that the user can't log in again. They pass, even though an existing session, API token or queued export still gives that user access to records. Green Herring checks those other paths against the written rule.

I also wanted to see whether AI could make sense of a large project's history. Savant 1.4 reviewed 1,536 simulated software project records (77,128 input tokens) in one request. The fictional transit software project included requirements, design decisions, change records and testing notes. The relevant requirements were scattered through that history. Savant found the applicable rules, suggested three fixes and proposed tests. A second AI model, Snap, reviewed 12 related records. Codex implemented two of the fixes. Green Herring recreates those code changes and tests them locally, without calling the models again.

## How it works

1. Find the requirements in the project history.
2. Ask the model to suggest fixes and test inputs.
3. Run executable checks to see whether the fixes follow the requirements.
4. Check the code again if the requirements change.

The recorded experiment demonstrates this workflow. Four separate, hand-written examples cover access, billing, deletion and refunds. You can run their checks in your browser or with Python. Unanimous, another part of Green Herring, shows why six people signing off on the same incomplete test isn't the same as six independent checks. These examples are not new model results. The current prototype is not a tool that scans arbitrary repositories.

## Try it

Watch the [83-second captioned demo](Green-Herring-Submission-Demo-v8.mp4) or read the [transcript](Demo-Transcript-v8.md). [Download the source ZIP](https://github.com/strongdan/green-herring/archive/refs/heads/main.zip), unzip it and open `index.html` or the standalone `Unanimous.html` in your browser. No model account is needed to try either page.

Select **Replay Savant review** to see what Savant suggested and how the code changes performed in testing. Select **Changed requirement** to see the same code go from passing to needing another review (HOLD). The browser shows saved results. To run the Git check yourself, use:

```sh
python3 -B base/examples/replay_patch.py --json
```

The command builds a temporary Git repository and tests the recorded patch. Under the original rule, all 12 supplied tests and 58 additional tests held back from the original patch pass. When the rule changes, the previous test result no longer counts and the same commit passes only 11 of the 12 supplied checks. A separate hand-written fix passes the new rule and fails the old one.

An exit code of 0 means the replay produced those expected results. It does not mean the original code passed the changed rule. A human reviewer still decides whether to merge.

## Run the demo

Open `index.html` in a browser, or open the standalone `Unanimous.html`. The first example shows the original tests passing even though the code breaks the written requirement. Choose a scenario, code implementation and policy. The browser runs the checks locally on the example inputs.

| Scenario | What the original tests miss | Examples in the check |
|---|---|---|
| Access & permissions | An already signed-in user, issued API credential or scheduled data export still works after suspension. | Suspended users, expired credentials, access to other organizations' records, and legitimate access. |
| Subscription billing | The invoice uses the plan at the start of the billing period instead of the plan on the day the service was used. | Downgrades, upgrades, no usage and an already-posted charge. |
| Data deletion | Removing the main profile leaves other copies. | Cached copies, search indexes, downloaded reports, and a fictional archive exception. |
| Refund reporting | The same refund arrives from two feeds. | Duplicate IDs, equal amounts for distinct refunds, a later void and changed revision. |

For each scenario, the **Current** code passes the deliberately incomplete conventional tests. Testing more combinations of inputs reveals failures that the original tests missed. Try the partial fix and then the correct fix. Try the deliberately bad fix too. It shows why blocking legitimate behavior is not a proper repair. Select a reworded rule or an earlier policy. The first keeps the same behavior. The second changes what the code must do. The earlier rules are examples of changing requirements, not recommendations.

Under **Review evidence** (the Unanimous feature), select a reviewer and trace the six fictional approvals to AC-T01. Remove that test as supporting evidence and the approvals still exist, but none can rely on that test. AC-T02 is a separate API test that failed. Add Lee's decision to hold the release to see which evidence remains. Moving or withdrawing evidence never changes the implemented code or its test outcomes.

The browser runs JavaScript versions of the Python implementations and rule checks on a fixed set of inputs. It does not execute arbitrary code or call a model. The table shows a few of the cases included in the total. Inspect the code and the first failing input, or copy the Python command to repeat the check. All data, policy text and approval records in these four scenarios are synthetic and hand-authored, so they do not establish performance on real security, privacy, billing or financial systems.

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

The four main demos are hand-written examples, not model responses. In the separate recorded experiment, Savant 1.4 read **1,536 simulated software project records** for fictional transit software in one request. It identified three relevant rules, cited nine records, selected fixes and suggested test inputs. Snap reviewed 12 related records as a second opinion. Local tests checked the proposed fixes. Codex made a patch for two of them. The third, concerning route changes, remained a proposal.

Open the **Replay Savant review** section of the demo. Expand a decision and try its alternative: both may pass the model's example, but only the recorded choice passes the additional tests. These transcript and test records are unchanged. The separate patch is replayable with Git and Python 3.12, offline.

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

In a separate online shopping checkout experiment, I gave Savant the same four problems twice, once with the full project history and once with only selected related records. Savant got three of four completely right each time. Both methods found the right rule and executable checks in all four cases. The selected records used 60.5% fewer input tokens. In the first trial, the model ran out of its 2,048-token allowance without returning answers. A second trial with a 32,768-token allowance returned all eight answers. Four related problems are too few to tell which approach is generally better. No new inference was performed for the four main examples. See `RESULTS.md`, `FIRST-TRIAL-RESULTS.md`, `trial-status.json`, `comparison.json`, `PROTOCOL.md` and `RERUN-PROTOCOL.md`. Do not combine the new offline counts with actual model results.

## Verify the source and evidence

```sh
sha256sum -c SHA256SUMS
python3 -B verify_review.py
```

The verifier needs Python 3.12 and Git. It runs the new scenario tests, frozen-study and recorded workflow checks, verifies the comparison and reproduces both HTML files byte-for-byte in a temporary directory. Add `--browser` to run Playwright with an existing Chromium browser. Set `CHROME_BIN` to its path if needed. Verification does not install anything, use the network or call a model. Browser checks include responsive layouts, focus and keyboard navigation, and Python/JavaScript parity. Set `GH_SCREENSHOT_DIR` only if you want to save screenshots. You can still run the original online shopping checkout check with `judge.py`.

The refund example rejects inconsistent amounts or statuses for the same refund ID and revision. It does not resolve contradictory records without a rule.

See [LICENSE](LICENSE) for the evaluation terms. It is a byte-identical copy of the preserved [base license](base/LICENSE). The offline runtime uses Python standard-library modules, Git and native browser features. Optional browser verification uses Playwright and an existing Chromium installation. Savant, Snap and Codex are credited above. None of those products is included in the distribution.

The prototype does not scan arbitrary repositories, handle personal data, determine legal compliance or apply patches automatically.
