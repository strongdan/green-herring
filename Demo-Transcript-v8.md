# Green Herring demonstration

Captioned offline walkthrough. No new model requests.

- Green Herring: Can your code pass every test and still break the rules? Try four fictional examples and see a recorded Savant review.
- The tests pass, but there's a bug: All six existing tests pass. A suspended user can still access records through three other paths.
- Fixing just the web session is not enough: The session check now works, but issued API tokens and queued exports still allow access.
- Check every way to access the records: Rechecking permission at each step passes all 56 cases in this example.
- Six approvals, one test: All six fictional reviewers relied on the same incomplete test run.
- What happens if that test is withdrawn?: None of those six approvals has its supporting test. Lee's separate failed API test still stands.
- How Savant helped: Savant read 1,536 fictional transit handoffs in one request, found the rules behind three decisions and suggested tests.
- The patch passes under the original rule: The recorded two-file patch passes all 12 supplied checks and all 58 additional checks.
- Same code, new requirement: The previous test result no longer applies. The same commit fails one check under the changed rule.
- Run it on your own machine: The Python and Git replay builds a temporary repository and repeats the checks without calling a model.
- A suggested fix still needs testing: The alternative passes Savant's example but fails another test. A real count of zero disappears.
- Full history vs. linked records: In a separate checkout experiment, both approaches got three of four cases completely right. Neither won this small trial.
