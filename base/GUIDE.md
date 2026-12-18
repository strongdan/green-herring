# Review your first local change

Use Python 3.12 and Git in a trusted copy of Green Herring. All commands below work offline. Choose fresh output names on a local filesystem that supports hard links.

## Open a held review

```sh
python3 -B review_report.py sample --out sample.json --show-map
```

Open the [walkthrough](index.html) and load `sample.json` in the local report viewer. The command recreates the recorded patch and changes one requirement. Expect **11 of 12 checks passing**. The only changed rule, `check-001`, now requires −1 for a suppressed count after caching. The local alias map identifies it as `riders-None-True` in `counts.py`.

The sample command exits 0 when it reproduces this expected HOLD. A snapshot describes a past run. It cannot issue a release decision or replace a Git receipt.

## Draft independent checks

Try the example below in a fresh folder. The demo creates a disposable repository and two commits. For your own project, use the repository root and a known defective base revision. Keep checks and receipts in a separate trusted location.

```sh
work=$(mktemp -d)
python3 -B examples/git_demo.py --source --keep "$work/example"
repo="$work/example/repo"
base=$(git -C "$repo" rev-parse HEAD~1)
candidate=$(git -C "$repo" rev-parse HEAD)
python3 -B review_report.py draft --repo "$repo" --base "$base" \
  --file counts.py --function cache_count --out "$work/draft.json"
```

The wizard asks for a positional argument array and an expected JSON scalar. Enter each field separately, using the specification as the source of truth.

| Arguments | Expected | What the check protects |
| --- | --- | --- |
| `[null,true]` | `null` | A suppressed count stays blank after caching. |
| `[0,true]` | `0` | A measured zero remains zero. |
| `[52,false]` | `52` | A normal uncached value is preserved. |

Enter a blank line at the next argument prompt to finish. The wizard reads only the selected baseline file, checks the supplied examples and reports which ones fail. In this example, only `check-001` should fail. A baseline that satisfies every case cannot demonstrate a repair.

For JSON settings, omit `--function` and select a JSON file. Enter a field path such as `["limits","daily"]` or `["routes",0,"active"]` at each prompt. The wizard accepts integer, boolean, string and null expectations for JSON. The restricted Python worker accepts signed 32-bit integers, booleans and null. Drafts cover one file, one Python function if applicable, and up to 64 distinct checks.

## Review, verify and reopen

Inspect the private draft, including the base commit, paths, arguments and expected values. The draft wrapper deliberately fails direct Git verification. Paste its displayed SHA-256 only after checking the contents. A change to the draft invalidates that confirmation.

```sh
cat "$work/draft.json"
read -r reviewed_digest
python3 -B review_report.py approve --draft "$work/draft.json" \
  --confirm "$reviewed_digest" --out "$work/requirements.json"
python3 -B git_change.py --repo "$repo" --base "$base" --candidate "$candidate" \
  --requirements "$work/requirements.json" --save "$work/receipt.json"
python3 -B git_change.py --repo "$repo" --base "$base" --candidate "$candidate" \
  --requirements "$work/requirements.json" --receipt "$work/receipt.json"
```

Confirmation creates a local requirements file. It does not authenticate a reviewer or grant merge authority. The last command reruns the checks against the pinned commits and receipt. The receipt covers only those checks.

## Compare a later policy with the last PASS

Save the revised, independently reviewed policy separately. Use the original requirements file and its matching passing receipt as the comparison point. Both previous arguments are optional as a pair.

```sh
python3 -B review_report.py export --repo "$repo" --base "$base" --candidate "$candidate" \
  --requirements "$work/revised.json" --out "$work/snapshot.json" \
  --previous-policy "$work/requirements.json" --previous-receipt "$work/receipt.json"
```

The exporter runs the current checks. It compares original rule IDs locally and identifies additions, removals and changes, including a change from numeric zero to boolean false. A renamed ID appears as a removal and an addition. Whitespace, check order, verifier changes or different revisions can invalidate an old receipt without changing a business rule. The historical receipt is checked for internal consistency and binding to its original requirements. A local digest cannot certify its author.

| Export exit | Meaning |
| --- | --- |
| 0 | Completed PASS snapshot written. Recheck current inputs with the trusted worker before relying on it. |
| 1 | Completed HOLD snapshot written. Inspect failing checks and repair or revise the approved inputs. |
| 2 | Invalid or incomplete review, missing evidence or unavailable destination. No new usable snapshot. |

Only the snapshot is intended for the browser. It contains commit IDs, policy and verifier digests, numbered aliases, check results and optional change metadata. It omits source, paths, rule names, prompts, inputs and expected values. Aliases are local to the comparison. Use `--show-map` only in a private terminal to see names and file paths on standard error. Review even a redacted snapshot before sharing. Digests can identify known commits or policies.
