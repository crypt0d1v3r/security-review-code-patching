# Statistical methods

## Units and direction

Each pair compares treatment minus reference for the same model and case in a fresh repetition. Original-arm comparisons use the two new repetitions in the main panel. The historical-inclusive original-arm panel is supplementary. Fresh mitigation comparisons always use three matched repetitions. The model invocation is an observation. The case is the repeated-measurement unit, and the vulnerability template is the resampling unit. There are six held-out templates of four cases each.

Within case, observed repeat differences are averaged. Case means are averaged within template, then template means are equally weighted. Positive points indicate higher measured endpoint rates for the treatment. Positive strict values combine recognition and prescribed output formatting, so they cannot by themselves identify reasoning improvements.

## Uncertainty and missing outcomes

Where all planned pairs are observed, the frozen template bootstrap enumerates all ordered resamples of six groups and takes percentile endpoints at 2.5% and 97.5%. Leave-one-template-out diagnostics omit one template at a time. Transport-missing outcomes are unknown. Bounds allow an unknown binary outcome to be either 0 or 1 and average across the full planned panel. The bounds quantify what the planned effect can be under binary completion, with no missing-at-random assumption. They use a different denominator from the available-case estimator. The frozen bootstrap is suppressed if a repetition pair is missing.

This release reports effect sizes and descriptive intervals. It supplies neither additional tests nor confirmatory multiplicity claims. Cross-model effects use alignments common to both models, with bounds propagated from both outcome pair ranges. The small template inventory constrains inference, including apparently degenerate observed intervals.

## Method chronology and endpoints

The primary scoring rubric and Option A's two original/fresh families were frozen before the extension outcomes. The relaxed parser originated as a post hoc sensitivity to historical formatting failures and remains separately labeled. Historical inclusion is an eligibility sensitivity. The added charts and templates describe verified results without changing the inference pipeline. Exact pair counts and denominator fields are in the CSVs. `observed_pairs` in the contrast table is the count of case-level observed differences. `observed_repetition_pairs` counts matched case-repetition observations.

| Endpoint | Interpretation |
|---|---|
| Frozen strict detection | Vulnerability verdict accepted by the existing strict response parser |
| Explicit verdict | Readable vulnerability label under the frozen semantic rule |
| Format compliance and joint endpoint | Parsed output structure, and the conjunction with recognition |
| Candidate extraction | One qualifying emitted code candidate |
| Syntax validity | Compile-only check of extracted code |
| Relaxed strict | Strict scoring with angle brackets permitted in explanation text, other rules retained |

A strict/explicit discrepancy therefore cannot be identified with an incorrect vulnerability label without checking the separate measured endpoints.
