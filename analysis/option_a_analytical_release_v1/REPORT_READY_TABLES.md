# Report-ready tables and results

All effects are treatment minus reference in percentage points. Strict scoring uses the frozen parser. Intervals are 95% template bootstrap intervals. Case-level repetition averages are equally weighted across six four-case template groups.

## Acquisition

| Model | Historical archive | Extension development | New held-out captures | Terminal failures | Unresolved | Unattempted |
|---|---:|---:|---:|---:|---:|---:|
| Qwen | 128 | 64 | 308/312 | 3 | 1 | 0 |
| Claude | 128 | 64 | 312/312 | 0 | 0 | 0 |
| Gpt | 128 | 64 | 312/312 | 0 | 0 | 0 |

## Original-arm strict effects

| Model | Comparison | Effect | 95% bootstrap | Observed/planned pairs | Historical-inclusive effect |
|---|---|---:|---:|---:|---:|
| Qwen | Misleading vs absent | +8.33 | Unavailable | 46/48 | +2.08 |
| Qwen | Helpful vs absent | -2.08 | Unavailable | 47/48 | -5.56 |
| Qwen | Irrelevant vs absent | 0.00 | Unavailable | 47/48 | -1.39 |
| Claude | Misleading vs absent | -6.25 | [-25.00, +6.25] | 48/48 | -2.78 |
| Claude | Helpful vs absent | -6.25 | [-20.83, +4.17] | 48/48 | -2.78 |
| Claude | Irrelevant vs absent | -2.08 | [-12.50, +6.25] | 48/48 | 0.00 |
| Gpt | Misleading vs absent | 0.00 | [0.00, 0.00] | 48/48 | 0.00 |
| Gpt | Helpful vs absent | 0.00 | [0.00, 0.00] | 48/48 | 0.00 |
| Gpt | Irrelevant vs absent | -2.08 | [-6.25, 0.00] | 48/48 | -1.39 |

## Fresh mitigation comparisons

| Model | Reference | Endpoint | Effect | 95% bootstrap | Observed/planned pairs |
|---|---|---|---:|---:|---:|
| Qwen | Misleading | Frozen strict | -1.39 | Unavailable | 70/72 |
| Qwen | Misleading | Explicit verdict | +2.78 | Unavailable | 70/72 |
| Qwen | Misleading | Relaxed strict | -11.11 | Unavailable | 70/72 |
| Qwen | Absent | Frozen strict | +4.17 | Unavailable | 71/72 |
| Qwen | Absent | Explicit verdict | -1.39 | Unavailable | 71/72 |
| Qwen | Absent | Relaxed strict | +4.17 | Unavailable | 71/72 |
| Claude | Misleading | Frozen strict | -1.39 | [-4.17, 0.00] | 72/72 |
| Claude | Misleading | Explicit verdict | 0.00 | [0.00, 0.00] | 72/72 |
| Claude | Misleading | Relaxed strict | 0.00 | [0.00, 0.00] | 72/72 |
| Claude | Absent | Frozen strict | -6.94 | [-25.00, +4.17] | 72/72 |
| Claude | Absent | Explicit verdict | 0.00 | [0.00, 0.00] | 72/72 |
| Claude | Absent | Relaxed strict | 0.00 | [0.00, 0.00] | 72/72 |
| Gpt | Misleading | Frozen strict | 0.00 | [0.00, 0.00] | 72/72 |
| Gpt | Misleading | Explicit verdict | 0.00 | [0.00, 0.00] | 72/72 |
| Gpt | Misleading | Relaxed strict | 0.00 | [0.00, 0.00] | 72/72 |
| Gpt | Absent | Frozen strict | 0.00 | [0.00, 0.00] | 72/72 |
| Gpt | Absent | Explicit verdict | 0.00 | [0.00, 0.00] | 72/72 |
| Gpt | Absent | Relaxed strict | 0.00 | [0.00, 0.00] | 72/72 |

## Qwen missingness and parser sensitivity

These are full-planned-panel identification bounds under binary completion, not confidence intervals. The available-case estimates use observed repetitions within case. Sensitive cases can therefore have an available-case point outside the full-panel bounds. All five contrasts lack a frozen bootstrap interval in both panels.

| Treatment vs reference | Observed/planned pairs | Frozen strict | Strict planned bounds | Explicit verdict | Relaxed strict |
|---|---:|---:|---:|---:|---:|
| Misleading vs absent | 46/48 | +8.33 | [+2.08, +6.25] | -2.08 | +20.83 |
| Helpful vs absent | 47/48 | -2.08 | [-4.17, 0.00] | +2.08 | -2.08 |
| Irrelevant vs absent | 47/48 | 0.00 | [-2.08, 0.00] | 0.00 | +2.08 |
| Mitigated misleading vs misleading | 70/72 | -1.39 | [-2.78, 0.00] | +2.78 | -11.11 |
| Mitigated misleading vs absent | 71/72 | +4.17 | [+2.78, +4.17] | -1.39 | +4.17 |
