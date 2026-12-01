# Visualization handoff

Use [validated_release](validated_release/) for development scores and acquisition coverage, [heldout_release](heldout_release/) and [final_handover](final_handover/) for verified held-out offline endpoints, and [posthoc_sensitivity](posthoc_sensitivity/) for the separate parser sensitivity tables. Repair and cross-model outcomes remain unmeasured.

## Data dictionary

CSV files are UTF-8 with headers. Empty fields mean unknown, unavailable, or inapplicable according to the associated status. A numeric zero is observed or computed. Boolean values are True and False. Rates are fractions in [0, 1]. Fields ending in _pp are percentage points and latency fields are in seconds. IDs and SHA-256 digests are strings. Counts are nonnegative integers. Source paths are repository-relative. The exported files exclude credentials, raw prompts, response text, generated source, and raw exception messages.

### Shared fields

| Fields | Meaning |
|---|---|
| dataset_id, mode, provider, model | Experiment configuration ID, acquisition mode (api or agent), provider, and requested model label |
| configuration_sha256 | Digest of the configuration object in the plan using sorted-key JSON encoded as UTF-8 |
| case_id, category, template_group, split | Corpus case ID, security category, dependence group, and dev or heldout partition |
| condition, iteration | Metadata treatment and zero-based generation iteration |
| prompt_sha256, system_sha256 | Digests of verified user and system prompt strings |
| endpoint, reference, family | Measurement (strict_detection in this release), baseline condition (absent), and primary or secondary contrast family |

### attempts.csv

One row per recorded attempt, including pilot, failed runs, and recovery. The empty aborted source is represented in provenance.

| Fields | Meaning |
|---|---|
| attempt_id, source_role, source, source_row, session_order, git_commit | Unique attempt key, role in the study ledger, input path, 1-based line, reported run order, and reported commit |
| status, error_class | response, transport_failure, or no_response, with a sanitized error category if present |
| duration_seconds | Recorded duration of the attempt including any time spent before a failure |
| prompt_hash_recorded, response_sha256 | Whether the source stored a user-prompt hash, and hash of the exact returned text when available |
| recorded_evaluation_status | Status reported by the acquisition runner |
| token_cap, request_timeout_seconds | Row-level requested cap and timeout, when recorded |
| finish_reason, input_tokens, output_tokens | Normalized completion status and token counts, when recorded |

### cells.csv

One row per planned cell, keyed by dataset_id, case_id, condition, and iteration.

| Fields | Meaning |
|---|---|
| attempts, successful_attempts, selected_attempt_id | Eligible recorded attempts excluding pilot, eligible transported responses, and selected attempt foreign key |
| capture_status | captured, unresolved_attempt, or unattempted |
| parse_status | valid, invalid_format, oversize, truncated, refused, unavailable, or pending_approval |
| verdict, syntax_status | Valid parsed label where available, and syntax state valid, invalid, unavailable, or pending_approval |
| detection, detection_status | Binary strict detection score and scored, pending_approval, unresolved_attempt, or unattempted status |
| evaluation_status, security_pass, functionality_pass, repair_pass | Evaluation state and nullable behavioral endpoints. This release uses not_evaluated and leaves behavioral measurements blank. |

### performance.csv and coverage.csv

One row per dataset, split, and condition. Performance is development only, and coverage includes both splits.

| Fields | Meaning |
|---|---|
| planned, captured, scored | Planned cells, cells with selected transported responses, and cells with known endpoint scores |
| correct, rate | Correct detections and correct divided by scored |
| missing | Planned minus scored in performance, and planned minus captured in coverage |
| lower_bound, upper_bound | Correct divided by planned, and correct plus unknown outcomes divided by planned |

### pairs.csv, effects.csv, and leave_one_group_out.csv

Pairs are keyed by dataset, split, endpoint, case, and contrast condition. Effects are keyed by dataset, split, endpoint, contrast condition, and template_group. The latter is either an integer group or pooled. The leave-one-out table is keyed by the same contrast scope and omitted_group.

| Fields | Meaning |
|---|---|
| left, right, left_status, right_status | Absent and comparison outcomes and their availability states |
| difference, lower, upper | Pair-level right minus left and its extreme values given known sides |
| planned_pairs, observed_pairs, missing_pairs | Case counts for the group or pooled estimand |
| positive_pairs, negative_pairs, discordant_0_to_1, discordant_1_to_0 | Observed signed changes and the two binary transition counts |
| effect_pp | Mean observed case difference within group or equal-weight average across observed groups |
| lower_bound_pp, upper_bound_pp | Extreme planned-case effects given unresolved outcomes and equal template-group weights |
| planned_groups, observed_groups | Pooled counts of all planned groups and groups containing observed pairs |
| omitted_group, loo_min_pp, loo_max_pp | Individually omitted group and pooled range across omissions |
| sign_flip_assignments, p_raw, p_holm | Optional exact assignment count and conditional p-values. Holm applies to the secondary family. Cells are blank in the approved scope. |

### reliability.csv and matched_panels.csv

Reliability is grouped by dataset, split, source role, and status. Matched panels are grouped by ordered dataset pair and split, with a header-only export while only Qwen exists.

| Fields | Meaning |
|---|---|
| attempts, total_source_attempts, attempt_share | Attempts in the status, all recorded attempts in the dataset/split/role, and their ratio |
| latency_n, median_seconds, p95_seconds, max_seconds | Number of usable durations and summaries. p95 is inclusive linear interpolation and blank for fewer than two observations. |
| left_dataset, right_dataset, left_mode, right_mode | Experiment IDs and acquisition modes for the pair |
| left_planned, right_planned, matched_cells, matched_captured | Planned totals, joint planned cells with matching prompt hashes, and jointly captured matched cells |
| common_panel | True exactly when the two datasets have identical planned prompt-matched cells for the split |

[provenance.json](validated_release/provenance.json) lists input byte sizes and digests, output row counts and digests, branch, commit, Python version, analysis scope, test setting, and the recorded reference-control totals.

## Figure specifications

| Panel | Encoding | Required annotation |
|---|---|---|
| Model performance | Rate dot plot from performance, grouped by condition and faceted by split and acquisition mode | Numerator / scored and planned; add labeled missing-outcome bounds where relevant. The detection denominator contains vulnerable originals only. |
| Metadata susceptibility | Paired transitions from pairs by condition versus absent | Show 0→1, 1→0, unchanged and unknown pairs. Keep endpoints distinct. |
| Paired effects | Horizontal dot plot from pooled effects with a zero reference line | Label percentage points, observed/planned pairs and groups, and missing-outcome bounds. Missingness bounds and omission ranges use distinct marks. |
| Template-group effects | One dot per group and contrast, plus a separate pooled row | Show group sizes and each leave-one-group-out estimate in a companion plot. |
| Evaluation outcomes | Status counts from cells, faceted by split and mode | Show parsing, syntax, and behavioral evaluation in separate panels. Highlight pending or unavailable values as their own category. |
| Latency | Attempt-level empirical CDF faceted by source role and status, with median and p95 from reliability | Report latency_n. Mark the single recovery as a point. Use comparable units and clearly distinguish failures. |
| Coverage | Case-by-condition grid from cells and matching counts from matched_panels | Show captured / planned by dataset and template group, and label recovered cells. Coverage does not imply evaluation. |

Use accessible condition colors and shape or labels for redundant encoding. Use a consistent condition order of absent, helpful, misleading, irrelevant. Show group-level uncertainty and report any conditional p-value with its assumptions and assignment count. Avoid drawing a confidence-interval glyph around a missingness bound or omission range.
