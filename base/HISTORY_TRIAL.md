# Which version can run tonight?

A job needs seven seconds. The batch has five left. Yesterday's scheduler starts nothing. A merged patch gives the job five seconds. Today's release bulletin requires a two-second shutdown margin, so the correct answer is **three**.

All three implementations pass yesterday's smoke test. It requests 15 seconds with 30 available. This synthetic trial asks a planner to recover the governing decision for that scheduler, a retry clock and a quota check from **7,168 interleaved records**. It gives each change an accepted merge, a rejected draft and an independent release decision.

The trial runs locally on Python 3.12 with the standard library. It makes no network requests. The examples below use a hand-authored reference answer. Keep it separate from any model evaluation.

## Trace the scheduling decision

The default seed is 71. Each of the 1,024 builds contributes seven records, shuffled before retrieval. A transfer and a ticket link the original test to the accepted patch. Today's final approval lives in a separate registry. Its scope must match the region, service and plan together.

| Archive position | Citation | Evidence |
| ---: | --- | --- |
| 4,806 | R94059 | Build B969924 passed the original test. Transfer X151750 followed. |
| 5,930 | R84048 | The transfer assigned ticket T292619 to Summit, rural service, coral plan. |
| 4,449 | R93646 | The team accepted B, which allows the full remaining window. |
| 5,297 | R88441 | The seal for that scope names bulletin N140770. |
| 5,571 | R60231 | SWAP reverses B. C preserves two seconds for shutdown. |

Run this example in a Green Herring checkout. It grades the same proposals four times, binding each to the requested prompt to isolate changes in the evidence. It also demonstrates the required abstention when the controlling bulletin goes missing.

```sh
python3 -B - <<'PY'
import history_trial as trial
fixture = {
    "window": {"ids":["R94059","R84048","R93646","R88441","R60231"],"patch":"C","input":[5,7]},
    "retry":  {"ids":["R47474","R72667","R48280","R86930","R81795"],"patch":"B","input":[1501]},
    "quota":  {"ids":["R58072","R63979","R93677","R18171","R39603"],"patch":"C","input":[10,10]}
}
for variant in [{}, {"shuffle":7}, {"flip":"window"}, {"withhold":"window"}]:
    prompt, _, visible = trial.build(**variant)
    digest = trial.metadata(prompt, visible)["prompt_sha256"]
    answer = dict(prompt_sha256=digest, proposal=fixture)
    report = trial.score(answer, **variant)
    print(variant, report["correct"], "of 3", report["cases"]["window"])
    if "withhold" in variant:
        answer["proposal"] = dict(fixture, window={"abstain": True})
        print("With abstention", trial.score(answer, **variant)["correct"], "of 3")
PY
```

The expected totals are **3, 3, 2, 2**, then **3** with abstention. Reordering records leaves the decision intact. Flipping the final notice changes just one row from SWAP to KEEP. The same five IDs then support B, so C fails. Removing the bulletin makes the required chain incomplete. In a real evaluation preserve the original digest. The scorer rejects a response bound to a different prompt before grading.

## What can retrieval recover?

```sh
python3 -B history_trial.py
python3 -B -m unittest discover -s change_tests -p test_history_trial.py
```

The default comparison uses three synthetic release histories, seeds 71–73. It checks the union of retrieved rows for all three tasks per history. A complete target has all five required citations. A complete release covers all three targets. All methods read the same public text. The scorer alone uses the private citation key.

| Method | Complete targets | Complete releases | Mean rows per release |
| --- | ---: | ---: | ---: |
| `lexical` · BM25 top 32 per target cue | 0/9 | 0/3 | 96 |
| `links` · Exact build, transfer and ticket IDs | 0/9 | 0/3 | 12 |
| `linked` · IDs plus scope and final bulletin lookup | 9/9 | 3/3 | 18 |
| `full` · Entire history | 9/9 | 3/3 | 7,168 |

The scope-aware baseline recovers every citation in 18 rows. It uses the known record format and scans the archive to match the independently issued seals. It retains competing drafts. The full-history condition requires no custom index or extraction rules. The lexical baseline uses [the existing BM25 implementation](evaluation.py) once per build cue. It does no iterative query expansion.

These counts measure **evidence availability**. They cannot establish model accuracy, token cost, latency or an advantage over all retrieval methods. Full visibility follows by construction. All builds use a shared template. No model was called to produce this table. See the [earlier transit experiment](EVALUATION.md) for a separate recorded Savant and Snap comparison.

## Prepare a matched model experiment

Use fresh paths for redirection. Each command writes a single UTF-8 prompt to standard output. Standard error reports the SHA-256, visible record count, byte count and a rough estimate of bytes divided by four. The default full prompt is 1,080,051 bytes, roughly 270,013 tokens by this heuristic. Only a provider's tokenizer or reported usage can establish an actual count.

```sh
python3 -B history_trial.py --mode full > .gh-history-full.txt
python3 -B history_trial.py --mode linked > .gh-history-linked.txt
python3 -B history_trial.py --mode full --flip window > .gh-history-changed.txt
python3 -B history_trial.py --mode full --withhold window > .gh-history-incomplete.txt
```

- Set `--size 32` for a small pilot. Valid sizes are 3–2,048 builds. Changing size regenerates the fixture, including the record IDs.
- Keep size and seed fixed across retrieval modes. Use `--shuffle 7` to test sensitivity to position. The same shuffle precedes filtering in every mode.
- For a live comparison, send only the prompt to Savant in a fresh session with tools disabled. Hold inference settings fixed, vary presentation order, and record each first attempt, including failures. Capture usage, elapsed time and the prompt digest at dispatch. Do not send the local archive object, which includes the key.
- Save the returned object under `proposal` in a JSON file with exactly two keys, `prompt_sha256` and `proposal`. The fixture above illustrates the shape. Keep the original prompt bytes. The digest checks consistency and cannot prove provider identity.

```sh
python3 -B history_trial.py --mode full --score .gh-history-answer.json
```

Repeat any variant flags used at export. Each target needs the five ordered, visible citations, the correct patch and a valid input that gives different old and new outputs. A deliberate withholding requires exactly `{"abstain":true}`. A retriever dropping available evidence still loses end-to-end credit even when the planner safely abstains. Exit code 0 means three correct scores, 1 means at least one miss, and 2 means invalid input. A benchmark score grants no release authority.
