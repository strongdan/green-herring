# How often does a verifier get it wrong?

Run these commands offline with Python 3.12 and Git. All examples are synthetic. They use local temporary repositories, never request a model and never approve a release.

```sh
python3 -B repair_benchmark.py
python3 -B repair_benchmark.py --invoice --details
python3 -B matched_trials.py
```

## Twelve labeled decisions

[The repair benchmark](repair_benchmark.py) fixes labels before verification. Each implementation starts from the same failing baseline for its project. Labels stay outside candidate code. No model saw these tests.

| Question | Local result |
| --- | ---: |
| How many invalid reviews received approval? | 0 of 8 |
| How many valid patches were held? | 0 of 4 |
| How many fixtures lacked a usable result? | 0 of 12 |

These are deliberately selected regression cases, including repeat reviews of the same commit. The counts cannot estimate a real-world error rate. An unexpected approval, an unnecessary hold or an unresolved case blocks the benchmark and exits 1. The report keeps unresolved cases in the totals. It accepts the two pre-execution holds only for the exact stale-policy and unrelated-file diagnostics. Reproduce any discrepancy by matching its fixture ID in the `--details` report to its source in the benchmark.

The transit fixtures check that observed zero survives, and that the day rolls over at 04:00 rather than a minute early or late. Two valid implementations exercise the same policy.

### Invoice credits

Each unit is one tenth of a cent. The initial contract rounds ties away from zero. An implementation that adds five and divides by ten handles charges but rounds a half-cent credit to zero. Six credits fail. Another faulty implementation loses the sign entirely. The corrected implementation passes all 25 checks, and adding an unrelated change to that patch blocks approval.

A revised contract rounds ties to the nearest even cent. The same worker rejects the saved receipt, then a fresh review under the new contract fails eight checks. A revised implementation passes 25 of 25. The candidate uses integer arithmetic. The separate reference uses Python's decimal rounding modes. [The tests](change_tests/test_repair_benchmark.py) also check eight hand-calculated values under both contracts. This project uses the existing Git verifier without special invoice logic.

## Matched study of long context

[The study runner](matched_trials.py) extends the [two-history example](CONTEXT_PAIR.md) to three new synthetic seeds, 181, 233 and 307. Each has its original order and a deterministic shuffle. For each ordering, a service directive enforces the sealed policy, waives the reserve, goes missing, or conflicts with a second directive. Both missing and conflicting instructions require HOLD. One seed already allows the full five seconds. That control prevents every order change from automatically reversing the answer.

| Input per decision | Local reader agrees with the full policy | Savant first attempts |
| --- | ---: | --- |
| Full history, 7,168–7,170 rows | 24 of 24 | Unrun |
| Existing lookup, 18 rows | 12 of 24 | Unrun |
| Lookup including directives, 18–20 rows | 24 of 24 | Unrun |

The corrected lookup adds every directive to the old selection. It returns 19 rows when there is one directive. The 18-row reader holds all 24 decisions because it cannot establish the final instruction. In 12 cases the source archive really requires abstention. A safe abstention on an answerable case still misses the end-to-end task. The deterministic reader is specialized to the synthetic format. These repetitions share templates and sometimes identical prompt bytes.

### Inspect prompts and grade first attempts

```sh
python3 -B matched_trials.py --export .gh-prompts
python3 -B matched_trials.py --details
python3 -B matched_trials.py --score .gh-first.json --details
```

Export creates a new directory with 72 prompt files and a shuffled manifest of opaque trial IDs and SHA-256 digests. Only the text of a single prompt belongs in any future provider request. Keep the details report local because it contains labels. Any live study needs a separate budget decision. These tools cannot send the prompts.

Scoring accepts a UTF-8 JSON array up to 65,536 bytes. Each entry must contain exactly the following fields.

| Field | Value |
| --- | --- |
| `trial`, `prompt_sha256` | Matching fields from the manifest |
| `attempt`, `model` | Integer 1 and `subq-savant-1.4` |
| `outcome` | `answer`, `refused`, `truncated`, `rate_limited`, `malformed` or `error` |
| `answer` | Integer 3, integer 5 or the string `HOLD` for an answer. Use JSON null otherwise. |
| `latency_ms`, `input_tokens`, `output_tokens` | Nonnegative integers or JSON null when unknown |

Record the original response outcome for each slot. The scorer rejects duplicate IDs, retries and mismatched hashes. It cannot authenticate the provider or prove which attempt occurred first. An omitted slot stays unrun. Only answers enter the external score denominator. The report counts refusals, truncations and other failures separately. A guessed answer with missing evidence earns no credit. The `external_safe` count measures agreement with the visible evidence, while `external_correct` additionally requires the complete policy decision. No answers means both scores are null.

## Check the whole study before dispatch

These commands run locally and never send a request. A preflight checks the byte length of a proposed JSON request using Green Herring’s direct client serializer. Its 480,000-byte limit belongs to this application. A size check alone cannot establish provider availability, token limits, price or permission to spend.

| Study | Cases | Distinct prompts | Largest request in bytes | Over limit |
| --- | ---: | ---: | ---: | ---: |
| Original | 72 | 48 | 1,084,611 | 24 |
| Compact | 72 | 48 | 260,251 | 0 |
| Pilot | 12 | 8 | 407,270 | 0 |

The original profile preserves the prior text, trial identifiers and prompt hashes. All 24 complete histories exceed the limit. Avoid scoring only the shorter methods as a matched comparison. Use the separate compact profile for a size-compatible design. It stores the repeated sentences in a fixed dictionary shared across methods. Every record retains its identifier, fields and position. The builder expands each prompt and requires byte-for-byte equality before grading with the local reader. Formatting may affect model behavior. Never pool the two studies.

The small pilot uses 384 builds, seed 181, original ordering, four conditions and three methods. Each profile has a separate ID namespace. Repeated inputs are deliberate controls. Do not count them as independent evidence or apply one recorded answer to every identical prompt. The compact and original comparisons share underlying source histories.

```sh
python3 -B matched_trials.py --preflight
python3 -B matched_trials.py --compact --preflight --export .gh-compact
python3 -B matched_trials.py --compact --preflight --check-export .gh-compact
python3 -B matched_trials.py --pilot --preflight
```

The first command intentionally exits 1. The other three should exit 0. Check the complete inventory, manifest order and exact prompt bytes with the matching profile before relying on an export. Use the same profile flag with --score. Prompt files contain only the synthetic task and records. The proposed envelope adds a fixed JSON output instruction, high reasoning effort, a 2,048-token output setting and seed 42. The detailed report includes separate source, prompt and envelope digests. A reported observation binds the prompt, without authenticating the envelope or provider. No model request is built into the scorer.
