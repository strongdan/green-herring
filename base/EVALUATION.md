# Can a smaller shortlist surface all the evidence?

**Yes, for these synthetic handoffs.** A three-step lookup by identifier exposed every required record in 12 rows per release. A reader still has to resolve two conflicting contracts per target. Neither a complete shortlist nor a full archive tells us whether a model will choose correctly.

Run `python3 evaluation.py` with Python 3.12. The script regenerates the archives locally and uses only the standard library. It makes no model requests. The original replay uses seed 41. The [two-model experiment](#savant-and-snap) uses seed 42.

## What changed when we limited the evidence?

Each seed has two histories, each containing 1,536 rows and three targets. A target counts only if its own result contains all three required records. A release counts only when all three targets qualify. The last column counts the average number of distinct rows across the three results, including irrelevant rows. It measures how much a reader receives, excluding work spent scanning or indexing the archive.

| Histories | Method | Complete targets | Complete releases | Mean rows per release |
| --- | --- | ---: | ---: | ---: |
| Seed 41 | BM25 top 4 | 0/6 | 0/2 | 12 |
| Seed 41 | BM25 top 32 | 3/6 | 0/2 | 87 |
| Seed 41 | BM25 top 192 | 6/6 | 2/2 | 383 |
| Seed 41 | Follow IDs | 6/6 | 2/2 | 12 |
| Seed 41 | All records | 6/6 | 2/2 | 1,536 |
| Seeds 42–49 | BM25 top 4 | 0/48 | 0/16 | 11.9 |
| Seeds 42–49 | BM25 top 32 | 10/48 | 0/16 | 87.2 |
| Seeds 42–49 | BM25 top 192 | 48/48 | 16/16 | 398 |
| Seeds 42–49 | Follow IDs | 48/48 | 16/16 | 12 |
| Seeds 42–49 | All records | 48/48 | 16/16 | 1,536 |

## How the baselines work

- **BM25** ranks all row texts once per target using the unchanged target cue. It keeps identifiers intact, counts each query term once, uses k1 = 1.2 and b = 0.75, and breaks ties in archive order. This is a separate experiment from the simpler term-frequency example in the README.
- **Follow IDs** uses the known handoff format. It finds the QA alias in the target, follows the transfer number from QA into migration, and retrieves both policies sharing the retired code from that migration. Each target gets four rows. Both histories return the same four IDs for a target, but the migration text changes which policy applies.
- **All records** exposes every row to every target. Complete visibility follows by construction.

Only the scorer uses the generator’s answer key. Every method sees public row IDs, roles, text and target cues. Histories in each pair share 1,533 rows, and all seeds share templates. The table measures evidence availability on this generator. It cannot establish any advantage in model accuracy, cost or latency. The comparison below tests how the models used the visible evidence.

## Savant and Snap

**Would a second vote prevent a bad repair?** In this experiment both models chose the same unsupported school calendar when the retail shuttle contract was missing from a short list. Savant did so on a follow-up request. In another condition they disagreed even though the local worker verified the repair. We keep the second vote advisory.

Open [comparison.html](comparison.html) locally for an interactive view. [observations.json](observations.json) holds parsed answers, both request and evidence hashes, and available usage and timing. Each of six conditions ran once per model on December 15, 2026. A single additional Savant request is stored separately.

| Condition | Rows | Key for ridership / date / routes | Savant 1.4 | Snap 1.3 |
| --- | ---: | --- | --- | --- |
| Linked, original | 12 | B / C / A | B / C / A | B / C / A |
| Full, original | 1,536 | B / C / A | B / C / A | C / B / B |
| Full, switched | 1,536 | C / B / B | C / B / B | C / B / abstain |
| Linked, switched | 12 | C / B / B | C / B / B | C / B / B |
| Linked, withheld | 11 | B / abstain / A | Output limit | B / B / A |
| Full, withheld | 1,535 | B / abstain / A | B / abstain / abstain | C / B / B |

The order above is the dispatch order within each model. The models received identical targets, interfaces and rows in each pair. The shared text has an independent digest. Savant received a planning prompt with high reasoning effort and a seed of 42 through the chat completions endpoint. Snap received independent choice questions through System One. The archive seed was 42 throughout. The short lists preserve the order of the linked rows. Only the local grader saw the answer key and control cases.

We scored **each first-attempt decision** against the unique option that passes the policy controls and sweep, or abstention if the controlling record is missing. Savant scored 6/9 linked and 8/9 full. Snap scored 8/9 linked and 2/9 full. The tasks share templates, cases and records. The sample cannot establish which model is better in general.

Savant reached 12,288 output tokens on the linked withheld request. All three unanswered decisions count as misses. The runner kept the request identity, stop reason and output count for that attempt. It discarded any partial answer and did not retain elapsed time or input usage. We retried once with a 24,576-token ceiling. The answer was B / B / A, **2/3**, outside the first-attempt scores. The retry cited H00178, the school calendar, even though transfer H00909 specifies retail shuttles. The applicable H00007 was absent. Snap had also picked B with reported confidence 0.935. This field is a model signal, with no calibration established here.

For the **16 decisions with a controlling rule**, we checked Savant's three citations, actual reproduction, every repaired output, five controls and the regression sweep. Seven passed using direct arguments. The prompt's phrase “named JSON inputs” also elicited groups of examples. After observing this shape, we added a separate adapter to test every supplied example without editing it. At least one must reproduce the bug and all must pass after the repair. Six additional decisions passed this way. The original challenge scorer still requires one direct input object. One supported decision was an unnecessary abstention and two went unanswered. Only 8 of the 13 verified repairs also had Snap's vote. These are offline scores. Neither model can approve a release.

### Reproduce without a provider

```sh
python3 -m unittest discover -s experiment_tests
python3 comparison.py --check
python3 comparison.py --html > local-comparison.html
```

The check regenerates request bodies, verifies the separate study and replay manifests, recomputes the results and compares the HTML byte for byte. A successful exit confirms reproduction of the recorded results, including the misses. The hashes detect differences relative to this checkout. They cannot authenticate a provider or establish billed spend.

The new request generator writes canonical JSON to standard output and metadata to standard error. It makes no network requests. Its preflight follows the public identifiers and expects one QA note, one transfer and two distinct policies per target in this fixture. It blocks the entire request if a link is missing. This structural check cannot decide which policy governs. The recorded experiment ran without this safeguard so we could measure behavior under missing evidence.

```sh
python3 experiment.py short-original snap > snap-request.json
python3 experiment.py full-switched savant > savant-request.json
# Intentional hold. Exits 1 with no request body.
python3 experiment.py short-withheld snap
# Reconstruct the incomplete-evidence test and its separate retry.
python3 experiment.py short-withheld savant --allow-incomplete > first.json
python3 experiment.py short-withheld savant --allow-incomplete --recovery > retry.json
```

## Controlled context experiment

`challenge.py` creates prompts and scores saved answers offline. It makes no provider calls. This experiment uses a new prompt. The two bundled responses belong to the original replay and cannot stand in for fresh measurements.

```sh
python3 challenge.py --mode full  --seed 42 --shuffle 7 > full.txt
python3 challenge.py --mode short --seed 42 --shuffle 7 > short.txt
```

The two files share the same instructions and buggy interfaces. The short version retains 12 of the 1,536 rows, including both policies for each target, in their relative order. The terminal prints the row count and SHA-256 of each UTF-8 prompt.

- Omit `--shuffle` for the original order or vary its integer seed to move the evidence.
- Add `--switched` to both commands to change the three transfers.
- Add `--withhold midnight` to both commands to remove the controlling service-date policy. The competing policy stays visible. For that target only, the expected response is `{"abstain":true}`. Try `missing` for ridership or `reroute` for route totals.

For an experiment, send only the prompt text to a fresh session for each condition. Hold the model and settings fixed and vary which condition runs first. Have the caller save the prompt hash with the response at request time. Put the returned three-key object under `proposal` in an answer file with exactly two fields, `prompt_sha256` and `proposal`. The hash binds the file to a prompt but cannot certify how the response was produced.

```sh
python3 challenge.py --mode full  --seed 42 --shuffle 7 --score full-answer.json
python3 challenge.py --mode short --seed 42 --shuffle 7 --score short-answer.json
```

Use the same flags that produced each prompt. The report separates citation accuracy, defect reproduction, repair, controls and regression sweep. A correct abstention earns credit only when evidence is missing. Even a correct guess about a withheld policy fails. Explanation text is checked for presence and length only. Exit codes are 0 for all three targets correct, 1 for a scored miss and 2 for invalid input. This is a benchmark score, never a release decision.

Record per-target outcomes, elapsed time and provider usage across matched runs. The challenge unit tests use synthetic answers. The separate comparison suite checks recorded responses.
