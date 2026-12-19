# Green Herring demonstration

Captioned offline walkthrough. No new model requests.

- Green Herring: passing tests can miss bugs: The original tests pass, but a suspended user can still access records. Green Herring checks the code against the requirements.
- How Savant helped: Savant reviewed 1,536 simulated software project records (77,128 tokens) in one request to find the requirements and suggest fixes and tests.
- The code changes pass under the original rule: The recorded patch passes all 12 supplied tests and 58 additional tests.
- Same code, new requirement: The previous test result no longer applies. The same code now passes only 11 of 12 supplied tests.
- All six existing tests pass: A suspended user can still access records three ways: an existing login session, an API credential or a queued data export.
- Fixing just the web session is not enough: The session check now works, but an issued API credential and a queued data export still allow access.
- Check every way to access the records: Checking permission at each step passes all 56 cases in this example.
- Six approvals, one test: All six fictional reviewers relied on the same incomplete test run.
- Remove the test as supporting evidence: None of those six approvals can rely on the test anymore. A separate API test still shows a failure.
- A suggested fix still needs testing: The alternative passes Savant's example but fails another test. The code mistakenly treats zero passengers as a missing count.
- Run it on your own machine: The Python and Git commands recreate the code changes and repeat the tests locally without calling an AI model.
- Full project history vs. selected records: In a separate online shopping checkout experiment, both methods got three of four cases completely right. Neither won the small trial.
