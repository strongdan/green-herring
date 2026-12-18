# Four local requirements-aware code checks

December 18, 2026. These four scenarios are hand-authored fictional examples. The following are **actual local code execution results**, not Savant accuracy scores. No new model calls were made for this extension.

The existing test suites are deliberately incomplete but include legitimate inputs. The stronger evaluator checks an independently encoded written rule. The current and reworded rules require the same behavior. The earlier rule changes the expected behavior. The approved policies, examples, and implementation choices are fictional and do not constitute deployment, security, privacy, billing or accounting advice.

| Scenario | Existing suite (current code) | Current code, requirement checks | Partial fix | Correct fix | Unsafe control |
|---|---:|---:|---:|---:|---:|
| Access & permissions | 6/6 | 53/56 | 54/56 | 56/56 | 52/56 |
| Subscription billing | 4/4 | 14/16 | 15/16 | 16/16 | 14/16 |
| Data deletion | 3/3 | 33/40 | 37/40 | 40/40 | 39/40 |
| Refund reporting | 4/4 | 28/78 | 38/78 | 78/78 | 18/78 |

Each implementation is a bounded Python function. The interactive JavaScript implementation is tested against Python for all code and policy choices. The four check domains have 190 inputs combined (56 + 16 + 40 + 78). This count is distinct from the original base test suite. Permissions, billing and deletion exhaust their small discrete Boolean domains. The reporting cases include selected and generated event histories and are not exhaustive.

Conflicting amounts or statuses at the same refund ID and revision are rejected rather than silently resolved. These out-of-domain inputs are tested separately and do not alter the 190-case counts.

## Representative failures

- **Access & permissions:** Existing web session after suspension. Code returns Allow. The rule requires Deny.
- **Subscription billing:** Premium add-on after downgrade. Code returns $8.00. The rule requires $0.00.
- **Data deletion:** Deleted account in cached copy. Code returns Retain. The rule requires Remove.
- **Refund reporting:** Same refund in two feeds. Code returns $60.00. The rule requires $80.00.

## Earlier live model results (separate evidence)

The unchanged transit workflow read 1,536 synthetic handoffs with Savant, and the separate checkout comparison tied at 3/4 exact cases per method. See original `RESULTS.md`, `FIRST-TRIAL-RESULTS.md`, and recorded base workflow. The new local check counts are not evidence of Savant performance on these new scenarios.
