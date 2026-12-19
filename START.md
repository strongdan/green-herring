# Run Green Herring

Open `Unanimous.html` (standalone) or `index.html` (from the extracted source). No installation, account or network connection is required.

1. **Checks / Access & permissions:** The current implementation passes 6/6 existing tests and 53/56 requirement checks. Three access paths still work after suspension.
2. In **Implementation**, select **Partial fix: sessions only**, then **Fix: recheck every path**. The partial fix passes 54/56. The full fix passes 56/56. Under **Requirement**, compare the reworded and historical rules.
3. Select billing, deletion or refund reporting. Each includes an incomplete fix, a complete fix and a negative control. Expand **Inspect the code and failing input** to see the first failing input.
4. Under **Review evidence**, trace the six approvals to AC-T01, withdraw that run, then add Lee's decision to block release based on the separate API test AC-T02. The code test results do not change.
5. Under **Replay Savant review**, switch between the original and changed requirements to compare the Git test results. Then expand **Hidden passenger count (suppressed count)** and use the alternative. Under **Model comparison**, read the results of the separate online shopping checkout trial.

The commands below exit 1 and 0, respectively. Run them from the extracted source folder.

```sh
python3 -B scenarios.py --scenario permissions --version current
python3 -B scenarios.py --scenario permissions --version fixed
```

All four interactive examples are hand-written examples with simulated data. Recorded model results are in `RESULTS.md` and `base/workflow-capture.json`. See `README.md` and `DEMO-RESULTS.md` for reproduction instructions and local counts.
