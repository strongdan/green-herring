# How much history should each model see?

On the [six synthetic trials](EVALUATION.md#savant-and-snap), the strongest pairing by role was **Savant with the full archive and Snap with linked records**. The trials measured each role separately. The recommendation is a simulation. It makes no requests, changes no settings and cannot approve a repair.

Run from the project directory with Python 3.12.

```sh
python3 -B routing.py
python3 -B routing.py --max-records 12
python3 -B routing.py --case reroute --json
python3 -B routing.py --allow savant-full
python3 -B routing.py --budget-cents 500
```

The second command excludes both full archives. The third shows a tie on route totals that favors the shorter prompt. The fourth keeps only the selected planner. The last exits 1 because the recordings establish no upper bound on the bill.

## What counts

| Role and context | Correct choices | Direct proofs | With named examples | Timed requests |
| --- | ---: | ---: | ---: | ---: |
| Savant, full | 8/9 | 4/8 | 7/8 | 3/3 |
| Savant, linked | 6/9 | 3/8 | 6/8 | 2/3 |
| Snap, full | 2/9 | — | — | 3/3 |
| Snap, linked | 8/9 | — | — | 3/3 |

Each context has three requests per model with three decisions per request. An abstention is correct only for the one missing contract. The other eight decisions have a rule that supports a repair. Direct proofs require citations, a single reproducing input, a repair, controls and a regression sweep. The broader count includes groups of examples checked by a later adapter. Snap gave choices only.

The linked Savant request that ran out of output counts as three misses. Its elapsed time is unknown. Each median uses only recorded timings for entire requests, even with a task filter. The separate retry earns no credit here. The JSON report includes unanswered decisions, unsupported guesses, unnecessary abstentions, policy exclusions and the digest of the observations.

## Selection rules

1. Use `--case missing`, `--case midnight` or `--case reroute` for one task across the same three conditions. Omit the filter for all tasks.
2. By default the simulation compares all four routes. Repeat `--allow` to limit the choices to named routes. A record cap applies to the largest request for each route. Both models are external, so `--local-only` excludes all routes. Any hard spending limit excludes both models because their costs are unknown.
3. Require at least one correct choice for either role and at least one direct proof for a planner. Rank planners by direct proofs, then correct choices. Rank advisors by correct choices. Break ties by fewer records. The matched denominators make counts comparable within each role. Advice is optional and can never replace a planner.

Exit 0 means a planner qualified for this simulation. Exit 1 means none qualified. Exit 2 reports invalid inputs or a failed evidence check. Run `python3 -B -m unittest discover -s change_tests -p test_routing.py` to check the policy boundaries.

All trials share one archive seed and related tasks. These observations cannot estimate production false approvals, missed releases or billed cost per verified change. Collect independent fixtures, actual release decisions and billing records before using this rule to route live work.
