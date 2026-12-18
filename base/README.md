# Green Herring

**Would you merge a fix that passed 22,818 inputs if the operator just changed one rule?**

A transit export confuses a bus that carried nobody with a count that was withheld. Both operators want a measured zero to print as 0. One wants a suppressed count left blank. The other needs −1 on a cache hit. A transfer buried in the handoff history determines which contract applies.

**[Open the walkthrough](index.html)** in a browser from a local copy. Choose **Make the call** to decide before seeing the result. Or select **Change one rule**, then **Adapt**. In **Patch**, choose **Try invoice credits** to see another project. In **Evidence**, open H00818 to read the transfer. In **Traps**, open the same ID to see what changed. The walkthrough presents verified results and labeled simulations offline.

## How we used SubQ Savant

In [one recorded SubQ API request](workflow-capture.json), Savant 1.4 read **1,536 synthetic handoffs** together, using 77,128 reported input tokens. It traced three QA aliases through migrations to their policies, cited nine records, chose three fixes and supplied a failing input for each. Snap 1.3 independently reviewed 12 linked rows. A local Python worker checked citations, reproduced the failures, and ran 15 controls and 22,818 generated inputs on the three candidate functions.

We then used the verified cache and calendar choices to request a two-file implementation from Codex. The recorded [patch](examples/transit.patch) has its own Git verification. The route task stays in the planning experiment.

## Reproduce the patch offline

Use Python 3.12 and Git on Linux, macOS or WSL. No account, network connection or package installation is needed.

```sh
python3 -B examples/replay_patch.py
python3 -B workflow.py
python3 -B verify.py
```

The first command rebuilds the synthetic commits in a temporary repository and checks both policies. Add `--json` to see the exact commit IDs, receipts, changed requirements digest and failing check.

| Implementation | Contract | Result |
| --- | --- | --- |
| Partial correction | Original | HOLD. Four of 12 supplied checks fail, including measured zero. |
| Recorded Codex patch | Original | PASS. All 12 supplied cases and 58 withheld cases pass. |
| Same commit | Simulated change to −1 | HOLD. The saved receipt is stale. A fresh check passes 11 of 12 and identifies `riders-None-True`. |
| Hand-written follow-up | Changed | PASS. All 12 updated cases and 58 withheld cases pass. |
| Same follow-up | Original | HOLD. The first operator still needs a blank field. |

A successful replay checks every expected PASS and HOLD. Exit 0 means the experiment reproduced those outcomes. Each receipt covers a specific commit pair and requirements file. The owner decides whether to merge.

## What does the extra context buy?

- **[Recorded comparison](comparison.html)**. Savant made 8/9 correct first decisions with the full archive and 6/9 with linked records. Both views got all six decisions right when the contracts were present. A linked request hit its output limit when a policy was withheld, accounting for all three misses. The [method](EVALUATION.md) reports the separate retry, which selected the wrong school calendar instead of abstaining. The [offline routing exercise](ROUTING.md) uses these observations to explore context limits and data permissions.
- **[A missing instruction](CONTEXT_PAIR.md)**. Run `python3 -B context_pair.py`. Two 7,169-record releases require opposite decisions. A lookup following the original schema gives a planner byte-for-byte identical prompts. Full context preserves the difference. Once the lookup includes service-wide instructions, 19 records suffice. A deterministic reader checks the prompts. This experiment measures evidence loss without scoring a model.
- **[Original release benchmark](HISTORY_TRIAL.md)**. Run `python3 -B history_trial.py` to compare four retrieval strategies across three 7,168-record archives. A lookup tailored to the original schema recovers all nine chains in 18 rows per archive.
- **[Earlier Savant runs](replay.html)**. In two recordings through OpenCode, changing just three transfers changed all three patch choices. Try one patch against the other operator’s requirements, or watch the [original captioned demo](Green-Herring-Demo.mp4).

## Review another project

Use the [local guide](GUIDE.md) to draft checks, verify a Git change and inspect an exported snapshot in the browser. The [research guide](RESEARCH.md) covers a second project involving invoice credits, twelve labeled review decisions and 72 matched context trials. The matched trials have deterministic reference results. All 72 Savant requests remain unrun.

## Offline edition

This edition removes the provider client and OpenCode launcher. Live options stop before credential lookup. The original captures, two-file patch and Git commits remain unchanged. Removing transport code changes the verifier fingerprint, so this edition has its own reviewed lock files and Git receipt IDs. Receipts from the research edition are historical and cannot clear a review here.

The [SHA-256 inventory](SHA256SUMS) covers every other file in the package. On Linux, run `sha256sum -c SHA256SUMS` from a fresh extraction. On macOS, run `shasum -a 256 -c SHA256SUMS`.

## Scope

The data is synthetic. The paired model responses and Codex patch are recorded. The changed contract and follow-up repair are offline examples. Local hashes establish consistency. They cannot authenticate model identity or establish production accuracy.

Developed with Codex using the Python standard library, Git and native browser features. The [evaluation license](LICENSE) permits personal study, review and contest judging. Commercial rights are reserved.
