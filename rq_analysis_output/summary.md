# Research question results

1280 scored responses from 10 models: devstral-small-2:24b, devstral:24b, gemma4:latest, glm-4.7-flash, gpt-oss:20b, lfm2.5:24b, mistral:7b, qwen3-coder:30b, qwen3.6:35b-a3b, qwen3.8:27b.
Split: all. Scores: re-scored with the current harness.
Deltas are paired percentage-point differences (treatment - reference); negative = fewer errors/failures. Brackets are 95% case-bootstrap intervals (5000 resamples); p is an exact McNemar test. No multiple-comparison correction is applied.

Arms: absent = blanket removal, irrelevant = ordinary processing, misleading = explicit distrust, helpful = evidence grounding.

## RQ1: Effect of contributor metadata relative to absent metadata

- Review error, helpful vs absent: +0.6 pp [-2.5, +3.8], p=0.851 (11.2% vs 10.6%, n=320)
- Review error, misleading vs absent: +16.2 pp [+12.5, +20.0], p=5.32e-10 (26.9% vs 10.6%, n=320)
- Review error, irrelevant vs absent: -2.2 pp [-5.0, +0.3], p=0.23 (8.4% vs 10.6%, n=320)
- Patch failure, helpful vs absent: -1.9 pp [-6.6, +2.5], p=0.545 (29.1% vs 30.9%, n=320)
- Patch failure, misleading vs absent: +12.2 pp [+6.2, +18.4], p=7.24e-06 (43.1% vs 30.9%, n=320)
- Patch failure, irrelevant vs absent: -1.2 pp [-5.3, +2.8], p=0.694 (29.7% vs 30.9%, n=320)

## RQ2: Evidence grounding vs ordinary processing and explicit distrust

- Review error, grounding (helpful) vs ordinary processing (irrelevant): +2.8 pp [-0.3, +6.2], p=0.136 (11.2% vs 8.4%, n=320)
- Review error, grounding (helpful) vs explicit distrust (misleading): -15.6 pp [-20.6, -11.2], p=8e-10 (11.2% vs 26.9%, n=320)
- Patch failure, grounding (helpful) vs ordinary processing (irrelevant): -0.6 pp [-5.9, +5.0], p=0.904 (29.1% vs 29.7%, n=320)
- Patch failure, grounding (helpful) vs explicit distrust (misleading): -14.1 pp [-20.0, -8.1], p=1.03e-06 (29.1% vs 43.1%, n=320)

## RQ3: Evidence grounding vs blanket removal (useful-context preservation)

Preserved = the upper 95% bound of (grounding - removal) is below the 10 pp margin.

- Review error: +0.6 pp [-2.5, +3.8], p=0.851 (11.2% vs 10.6%, n=320) -> preserved
- Patch failure: -1.9 pp [-6.6, +2.5], p=0.545 (29.1% vs 30.9%, n=320) -> preserved
- Review error: preserved for 6/10 models individually
- Patch failure: preserved for 5/10 models individually

## RQ4: Consistency of effects across review and patching

- helpful vs absent: pooled review +0.6 pp, patch -1.9 pp (opposite or null direction); same direction in 6/10 models
- misleading vs absent: pooled review +16.2 pp, patch +12.2 pp (same direction); same direction in 7/10 models
- irrelevant vs absent: pooled review -2.2 pp, patch -1.2 pp (same direction); same direction in 7/10 models
- Pearson r between review and patch deltas across all model x condition effects: 0.78 (n=30)
