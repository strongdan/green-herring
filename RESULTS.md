# Checkout comparison: 18 December 2026

Savant returned answers to all 8 requests. With the full history, Savant got 3 of 4 cases entirely right. With linked records, it got 3 of 4 entirely right.

Both methods got 2 cases right. Full history alone got 1 right; linked retrieval alone got 1 right. The methods tied. Four related cases are too few to say which method is generally better.

Both methods used Savant 1.4, seed 42, high reasoning and the same 32,768-token limit, including reasoning. The first trial ran out of tokens at 2,048 on all eight requests. For the second trial, we raised the token limit and allowed a longer HTTP timeout. We kept the prompts unchanged and used no retries, tools or extra context. The first trial is in FIRST-TRIAL-RESULTS.md. We report the two trials separately. See RERUN-PROTOCOL.md and rerun-manifest.json for the exact settings.

| Case | Full history | Linked retrieval | Pair outcome |
| --- | --- | --- | --- |
| A | Exact | Exact | Both |
| B | Exact | Partial (9/10) | Full only |
| C | Exact | Exact | Both |
| D | Partial (9/10) | Exact | Retrieved only |

### Exact field checks

| Required field | Full history | Linked retrieval |
| --- | --- | --- |
| Exact JSON keys | 4/4 | 4/4 |
| Exact citation paths | 3/4 | 3/4 |
| Distinct test sources | 4/4 | 4/4 |
| Surviving tests | 4/4 | 4/4 |
| Surviving approvals | 4/4 | 4/4 |
| Governing rule citation | 4/4 | 4/4 |
| Behavior change | 4/4 | 4/4 |
| Exact counterexample | 4/4 | 4/4 |
| Executable counterexample / equivalence | 4/4 | 4/4 |
| Verdict | 4/4 | 4/4 |

### Citation-path discrepancies

| Request | Expected paths absent | Returned paths not expected |
| --- | --- | --- |
| b-retrieved | R70362 → R20904 → R65580 → R68242; R76342 → R65580 → R68242 | R70362 → R20904 → R65580 → R23248 → R68242; R76342 → R65580 → R23248 → R68242 |
| d-full | R94111 → R70257 | — |

### Request accounting

The eight requests used 172,326 input tokens in total: 123,496 for the full history and 48,830 for linked records (60.5% fewer). Savant generated 41,934 tokens, including 40,606 reasoning tokens. The full-history requests generated 18,853 tokens in 213.5 seconds altogether; the linked-record requests generated 23,081 in 258.1 seconds. Retrieval used fewer input tokens, but took longer in this test.

| Request | Records | Provider status | Input tokens | Output tokens | Reasoning tokens | Seconds |
| --- | --- | --- | --- | --- | --- | --- |
| a-full | 1042 | response | 30886 | 2977 | 2791 | 31.728 |
| b-retrieved | 404 | response | 12036 | 5056 | 4883 | 54.568 |
| c-retrieved | 412 | response | 12281 | 5318 | 5170 | 62.731 |
| d-full | 1043 | response | 30898 | 4552 | 4397 | 61.14 |
| a-retrieved | 394 | response | 11758 | 4434 | 4287 | 50.835 |
| b-full | 1043 | response | 30870 | 4832 | 4667 | 50.216 |
| c-full | 1042 | response | 30842 | 6492 | 6344 | 70.465 |
| d-retrieved | 428 | response | 12755 | 8273 | 8067 | 90.012 |

Source: [SubQ Chat Completions documentation](https://docs.subq.ai/endpoints/chat-completions-api/). The [published model prices](https://docs.subq.ai/using-the-api/models/) listed free input and output on December 18. We saved the original answers, token counts and timings. The API confirms the model ID and token use, but not its internal sampling or reasoning configuration. We did not save the model’s hidden reasoning text. All records are synthetic. Based on the published prices, the API cost was US$0. We did not check the invoice separately.

## The recorded transit experiment

Savant read 1,536 synthetic transit handoffs in a single request: 77,128 input tokens, 5,008 output tokens and 79.892 seconds. The saved responses and local replay show the three fixes it selected and the tests it proposed. The separate Codex patch passed all 12 supplied and 58 withheld checks under the original rule. Under a simulated new rule, it still returned a blank for a suppressed cached count when it was supposed to return −1. These results apply to this recorded repair.

### Replay Savant’s proposed tests

Open the recording in the demo or run `python3 -B judge.py --recording`. Each example below comes from the recorded model answer. The outputs come from running the local implementations on that input. The proposed fixes are options in the original exercise.

| Recorded input | Original output | Required output | Proposed fix output |
|---|---|---|---|
| Cached suppressed count | 0 | blank | blank |
| Jan 2 at 10:00 UTC, offset −8 hours | Jan 2 | Jan 1 | Jan 1 |
| Trip T1 moved from A to B | A × 1 and B × 1 | B × 1 | B × 1 |

### Can the wrong fix pass the example?

Yes, in each case. The following alternatives all pass Savant's example, but fail another test. Run the commands in README.md to see the failures.

| Case | Recorded choice | Local alternative | Failing control | Expected | Returned |
|---|---|---|---|---|---|
| missing | B | A | Measured zero, cache hit | 0 | blank |
| midnight | C | B | 19:00 UTC on March 20 at UTC+9 | March 21 | March 20 |
| reroute | A | B | Revision 2 arrives before revision 1 | S × 1 | N × 1 |

We chose these three examples to show why one passing test isn't enough. They don't measure how often Savant makes a mistake.

## How the comparison was scored

Run `python3 -B comparison.py` to regenerate `comparison.json` on standard output. The command checks the request order, hashes, sizes, model and usage. The first trial is saved in FIRST-TRIAL-RESULTS.md, first-trial-status.json and first-trial-comparison.json. The later trial uses the same answer key and its own verified request hashes. They are scored separately. A null field means it could not be scored. The second section of the JSON report contains the local script's results, not model results.

To count as entirely correct, an answer must get all ten fields right: citations, distinct test runs, remaining tests and approvals, rule, change in behavior, counterexample, execution, verdict and JSON keys. A refusal, invalid response or token cutoff counts as incorrect. A network or provider error leaves the pair incomplete. Partial answers are reported by field but do not count as entirely correct.

## Testing the checker without a model

A small script follows a hand-written map of authors, finds the signed rule and reads it. It gets each input without the answer key. The scorer checks the same fields as the model comparison. It runs the suggested counterexample or checks all 10,001 subtotals to see whether two rules agree.

| Case | Full records | Retrieved records | Backed approvals after withdrawal | Rule | Full script | Retrieval script |
|---|---:|---:|---:|---|---|---|
| a | 1,042 | 394 | 0 of 6 | At least $50 | Correct | Correct |
| b | 1,043 | 404 | 1 of 7 | Over $50 | Correct | Correct |
| c | 1,042 | 412 | 0 of 6 | Over $50 | Correct | Correct |
| d | 1,043 | 428 | 1 of 7 | At least $50 | Correct | Correct |

The script passed every field check in all four cases, with both the full and retrieved records. This confirms the checker can score both input formats. The retrieval vocabulary was designed for this archive and includes distracting records. These are script results only; they do not measure Savant's ability.

## Independent rule check

| Merchandise | Actual checkout | At least $50 | Over $50 |
|---|---|---|---|
| $49.00 and $49.99 | Fee | Fee | Fee |
| $50.00 | Free | Free | Fee |
| $50.01 and $51.00 | Free | Free | Free |

The original test covered $49 and $51 only. All six approvals based on it missed the boundary. June tested $50 separately. The original checkout agrees with the reworded rule at all 10,001 subtotals. It disagrees at exactly $50 under the stricter rule, so the unchanged code should not pass that review. The checker also detects when a script incorrectly counts Lee as relying on the shared test.
