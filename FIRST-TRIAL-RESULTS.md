# Checkout comparison · 18 December 2026

8 of 8 requests attempted; 4 of 4 pairs scored. Exact results: full history 0/4 and linked retrieval 0/4. A token-limit cutoff fails exact success; transport failures remain unscored.

Every scored response exhausted the output cap. The matched comparison establishes a budget limitation but provides no substantive answer-quality result for either arm.

Both arms used the frozen Savant 1.4 request with seed 42, high reasoning and a 2,048-token cap including reasoning. No client retries, tools, extra context or prompt changes. The exact cutoff is deliberately preserved. The provider recommends a larger output allowance for this model. We report this pilot at its declared limit, and make no claim about unconstrained model performance.

| Case | Full history | Linked retrieval | Pair outcome |
| --- | --- | --- | --- |
| A | Truncated | Truncated | Neither |
| B | Truncated | Truncated | Neither |
| C | Truncated | Truncated | Neither |
| D | Truncated | Truncated | Neither |

### Exact field checks

| Required field | Full history | Linked retrieval |
| --- | --- | --- |
| Exact JSON keys | 0/4 | 0/4 |
| Ordered citation paths | 0/4 | 0/4 |
| Distinct test sources | 0/4 | 0/4 |
| Surviving tests | 0/4 | 0/4 |
| Surviving approvals | 0/4 | 0/4 |
| Governing rule citation | 0/4 | 0/4 |
| Behavior change | 0/4 | 0/4 |
| Exact counterexample | 0/4 | 0/4 |
| Executable counterexample / equivalence | 0/4 | 0/4 |
| Verdict | 0/4 | 0/4 |

### Request accounting

Total input tokens: 172,326. Full history used 123,496 and linked retrieval used 48,830 (60.5% fewer input tokens). Total generated tokens: 16,384, including 16,384 reasoning tokens. Input savings alone do not establish better answers or faster execution.

| Request | Records | Provider status | Input tokens | Output tokens | Reasoning tokens | Seconds |
| --- | --- | --- | --- | --- | --- | --- |
| a-full | 1042 | truncated | 30886 | 2048 | 2048 | 24.85 |
| b-retrieved | 404 | truncated | 12036 | 2048 | 2048 | 24.027 |
| c-retrieved | 412 | truncated | 12281 | 2048 | 2048 | 36.654 |
| d-full | 1043 | truncated | 30898 | 2048 | 2048 | 26.564 |
| a-retrieved | 394 | truncated | 11758 | 2048 | 2048 | 25.319 |
| b-full | 1043 | truncated | 30870 | 2048 | 2048 | 22.735 |
| c-full | 1042 | truncated | 30842 | 2048 | 2048 | 22.678 |
| d-retrieved | 428 | truncated | 12755 | 2048 | 2048 | 21.372 |

Source: [SubQ Chat Completions documentation](https://docs.subq.ai/endpoints/chat-completions-api/). The [published model prices](https://docs.subq.ai/using-the-api/models/) listed free input and output on December 18. The system saved original answer text for scoring where returned, plus usage and timing. No hidden reasoning text is retained. The frozen study uses synthetic records only. Four paired cases are too few to establish a general long-context advantage.

