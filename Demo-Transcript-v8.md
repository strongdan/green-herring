# Green Herring demonstration

Captioned offline walkthrough. No new model requests.

- Green Herring: A requirements-aware code quality checker. The browser examples use fictional data. The separate Savant replay uses saved model responses.
- Passing tests can miss a requirement: All six existing tests pass. Three other paths still allow a suspended user to access records.
- An incomplete fix: Checking web sessions fixes one path. API tokens and queued exports still fail.
- Check the code against the rule: Rechecking the current grant on every path passes all 56 bounded requirement checks.
- Unanimous: follow the evidence: Six reviewers approved the code, but their approvals all cite the same incomplete test run.
- Withdraw the shared test: All six approvals lose support. Lee's separate failed API probe remains valid evidence.
- Replay Savant review: Savant read 1,536 fictional transit handoffs and cited rules behind three decisions. Snap reviewed 12 linked records.
- A real Git patch under the original rule: The local replay reproduces a passing receipt for the recorded two-file patch: 12 supplied and 58 withheld checks.
- Same commit, different requirement: The old receipt is rejected. A fresh check finds the failing suppressed count, leaving 11 of 12 supplied checks passing.
- Reproduce it locally: Run the displayed Git replay command from the extracted source. The replay creates its own temporary repository and calls no model.
- A model proposal is not a verdict: An alternative also passes Savant's proposed example but fails a separate control. Deterministic checks decide.
- Report the real result: The separate matched checkout comparison tied at three of four exact cases per arm. No general full-context advantage was established.
