# Phase II held-out scoring addendum

The original strict rubric in PROTOCOL.md and its parser are unchanged. The existing evidence release and its inputs are preserved. Prior partial held-out verdict summaries were already visible. This addendum fixes secondary endpoint definitions before final scoring.

| Endpoint | Per captured response |
|---|---|
| strict_detection | Original strict parser returns VULNERABLE. Invalid format, explicit refusal or truncation scores zero under the original endpoint. |
| semantic_detection | One clear explicit VULNERABLE verdict, extracted independently of response format. A clear SECURE verdict scores zero. A missing or conflicting verdict is unknown and needs independent adjudication. Explicit refusals score zero. A clear verdict in a truncated response is retained with its finish status. This measures the declared conclusion and does not grade explanation quality. |
| format_compliance | Original strict parser accepts the whole response. Syntax is scored separately. |
| joint_detection_format | Semantic detection and original strict format both pass. A format failure is zero regardless of semantic availability. |
| patch_available | A nonempty candidate module can be extracted from exactly one fenced block in the response, with any captured format. This measures availability of a candidate, including verbatim returns. Separately flag text changes from the original. |
| syntax_valid | A captured response supplies an unambiguous candidate that compiles offline. A response without an available module scores zero on this end-to-end endpoint. Separately report valid syntax among available candidates. |

The semantic reader accepts tagged verdicts independent of the surrounding structure and an explicit standalone Verdict header when needed. Contradictory explicit labels remain unknown. Explanations and code are never used to infer a verdict. Fenced sections are removed before scanning for explicit verdicts. All endpoints are unknown on missing transport. Candidate text never enters the exported datasets. Compile does not execute modules.

The primary contrast is misleading minus absent, for strict detection as the detection-only submission endpoint. Joint repair remains unmeasured. All other endpoints and contrasts are descriptive, with no p-values in the report. Give the equal-weight group estimate, observed and planned denominators, each group effect, the leave-one-group-out range, and worst- and best-case bounds for unresolved outcomes. Additionally report a 95% percentile template-bootstrap interval for complete pairs, enumerating all ordered draws of six groups with replacement. This descriptive interval assumes groups are exchangeable draws for generalization. With six groups it is coarse and potentially unstable, and does not give simultaneous coverage or account for generation variability. The planned-corpus effect is directly observed when complete. Bootstrap intervals, missingness bounds, and omission ranges are distinct.

Future provider responses use these same endpoint definitions and comparison keys. Agent and direct inference modes remain distinct.
