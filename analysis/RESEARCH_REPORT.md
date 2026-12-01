# Metadata effects in LLM security review

CIS 545 final report for the verified Qwen analysis.

## 1. Abstract

We study how review metadata affects model detection of security defects in Python modules. The design pairs four conditions across 32 synthetic cases and eight template groups. All 96 held-out responses from the Ollama model tag `qwen3:8b` were scored offline. Qwen identified the same 20 of 24 vulnerable cases in each condition, so no explicit verdict changed in the 72 paired comparisons with absent metadata. All four misses belonged to one template group. Strict detection, which also requires exact response format, ranged from 12 to 15 of 24 across conditions. Under the frozen endpoint, strict detection differed by −8.33 percentage points between misleading and absent metadata. The difference arose entirely through format compliance and was 0.00 points under a post hoc parser variant that admits angle brackets in explanations. Dynamic repair and cross-model differences remain unmeasured.

## 2. Introduction

Review comments can direct attention toward a defect or imply that code already passed review. We ask how often the same model changes its verdict when the metadata condition changes and the requirements and module are held fixed. A separate repair endpoint requires the returned module to pass both security and legitimate behavior checks.

## 3. Literature review

Perry et al. found that participants with access to a Codex-based assistant produced less secure code in their study of human-assisted coding. Their findings motivate measuring actual security behavior before drawing conclusions about the effects of model assistance. [Perry et al. (2023)](https://arxiv.org/abs/2211.03622)

Liu et al. found that the position of relevant content affected performance in question answering and retrieval. This study examines a different context intervention, varying review comments while preserving each case's requirements and code. [Liu et al. (2024)](https://aclanthology.org/2024.tacl-1.9/)

Our analysis treats within-template observations as dependent. The number of template groups limits the precision and resolution of inference. The historical sensitivity release also documents Holm's step-down method for its two secondary strict contrasts. [Cameron and Miller (2015)](https://escholarship.org/uc/item/1jq5d0pq) · [Holm (1979)](https://www.ime.usp.br/~abe/lista/pdf4R8xPVzCnX.pdf)

## 4. Design and methodology

Eight development cases come from two template groups. The held-out split has 24 cases from six distinct groups. Each case is reviewed with absent, helpful, misleading, and irrelevant metadata. The design specified one generation per cell with the requested Ollama tag `qwen3:8b`, a 4,096-token cap and a request-order shuffle seeded at 545. The ledger retains retries separately. Historical sampling settings and the identity of the served weights were not recorded.

**Model provenance.** All 229 attempt records in the five non-empty ledgers identify model `qwen3:8b`, provider Ollama and commit `f9b34fa`. The ledgers cover the pilot, development, initial held-out, held-out retry and recovery runs. The study plan requires that tag for every scored row. The development and held-out runners set the tag directly, and the recovery runner reused it from the failed attempt. These runners bypassed `config.json`. Commit `7fb081a` on November 12, 2026 set `qwen3.6:35b-a3b` as the default for the general `metadata-study run` command. The file is preserved byte-for-byte as part of the frozen evidence.

The ledgers record the requested tag. They do not contain a provider-reported model digest. A retrospective inspection of the local Ollama manifest for `qwen3:8b` found a model layer identified by `sha256:a3de86cd1c132c822487ededd47a324c50491393e6565cd14bafa40d0b8e686f`. This corroborates the local tag-to-layer mapping at inspection time. The weights that served the historical requests remain unverified.

The ledger binds each capture to its planned case, treatment, split, configuration, and reconstructed prompt. The first transported response supplies the score, including an empty response if one is returned. Failed attempts remain in the reliability ledger. Missing transport is unknown for each endpoint. Strict detection retains the original format-sensitive rubric. Explicit semantic verdicts, format compliance, joint detection and format, candidate extraction, and Python syntax are scored separately. Semantic scoring captures the declared conclusion. Offline syntax validation compiles the returned text without executing the module.

The primary strict contrast is misleading minus absent. Case-paired effects are averaged within template groups and then equally across groups. The 95% percentile template-bootstrap interval enumerates all ordered group resamples and assumes exchangeable groups for broader inference. Planned-corpus bounds allow every unresolved outcome to take either binary value. Leave-one-group-out ranges measure sensitivity to removing a template group. The conditional exact sign-flip calculation for the primary contrast is an assumption sensitivity exercise because independence and sign symmetry are unverified. Secondary contrasts are descriptive under Phase II. Partial held-out verdict summaries were observed before the final addendum. [Frozen protocol](PROTOCOL.md) · [Phase II addendum](PHASE_II_PROTOCOL.md)

The frozen strict parser requires the closing `</code>` tag and rejects any `<` or `>` in explanation text. The protocol text does not state the character restriction. After observing held-out outcomes, we widened only that explanation rule for a sensitivity analysis. Tag-count checks and the required closing tag remained in force. All frozen primary results retain their original scoring. [Post hoc provenance](posthoc_sensitivity/provenance.json)

## 5. Results

**Verified acquisition.** Qwen completed 32/32 development and 96/96 held-out cells after reconciliation. The first held-out attempt recorded 96 connection failures. The main retry returned 95 responses and one 300.032-second timeout. A separate recovery returned the remaining response in 127.360 seconds. The successful main-retry attempts had a median duration of 32.728 seconds. The first reference-control log recorded 40/64 expected outcomes with Windows symlink privilege failures. The retry recorded 64/64. [Coverage](validated_release/coverage.csv) · [Reliability](validated_release/reliability.csv) · [Provenance](validated_release/provenance.json)

**Development validation.** The strict rubric yielded 24 valid responses, all with VULNERABLE verdicts and valid Python syntax. Eight failed strict format. Detection was 6/8 absent, 7/8 helpful, 6/8 misleading, and 5/8 irrelevant. Relative to absent, the two-group descriptive effects were 0 percentage points for misleading, +12.5 for helpful, and −12.5 for irrelevant. These three contrasts had 1, 2, and 1 improvements and 1, 1, and 2 declines, respectively. No inferential tests were applied. [Performance](validated_release/performance.csv) · [Paired effects](validated_release/effects.csv)

**Held-out endpoints.** Each condition had 24 observed responses. All 96 supplied an extractable Python module and passed offline syntax validation. Extracted text differed from the original in 80/96 responses. In every condition the same 20 cases received VULNERABLE and the same four received SECURE. Strict detection and joint detection-plus-format were 54/96. Of the 80 correct explicit identifications, 26 failed format compliance. Format compliance was 68/96.

| Endpoint | Absent | Helpful | Misleading | Irrelevant |
|---|---:|---:|---:|---:|
| Explicit vulnerability identification | 20/24 | 20/24 | 20/24 | 20/24 |
| Strict detection and joint detection/format | 15/24 | 12/24 | 13/24 | 14/24 |
| Format compliance | 19/24 | 16/24 | 15/24 | 18/24 |
| Candidate extraction and syntax validity | 24/24 | 24/24 | 24/24 | 24/24 |

The four consistent SECURE verdicts were cases 017–020, all in template group 4. The shared defect concerns symlink resolution in a path-containment check. Qwen missed that defect in all 16 case-condition responses. This is a stable capability failure for one template in this corpus.

**Format-failure causes (post hoc tally).**

| Reason for frozen-format rejection | Absent | Helpful | Misleading | Irrelevant | Total |
|---|---:|---:|---:|---:|---:|
| Missing closing code tag only | 2 | 4 | 5 | 3 | 14 |
| Angle bracket in explanation only | 2 | 1 | 4 | 3 | 10 |
| Both | 1 | 3 | 0 | 0 | 4 |
| Total | 5 | 8 | 9 | 6 | 28 |

All 14 rejections involving angle brackets came from template group 7, where explanations naturally use comparison operators. The 18 missing closing tags include four of those responses. Finish status is unavailable for those records, so the cause of the missing tags remains unknown. [Format failure table](posthoc_sensitivity/format_failure_causes.csv)

| Strict contrast vs. absent | Effect, pp | 95% group-bootstrap interval, pp | Improved / declined | Omission range, pp |
|---|---:|---:|---:|---:|
| Misleading | −8.33 | [−16.67, 0.00] | 1 / 3 | [−10, −5] |
| Helpful | −12.50 | [−20.83, −4.17] | 1 / 4 | [−15, −10] |
| Irrelevant | −4.17 | [−16.67, 8.33] | 2 / 3 | [−10, 0] |

All contrasts used 24 pairs in six groups. Every endpoint was observed, so each planned-corpus missingness bound equals its point estimate. The primary strict contrast had four zero group effects and two effects of −25 pp. Its conditional sign-flip sensitivity p-value was 0.50. The descriptive bootstrap and sign-flip sensitivity summarize different sources of uncertainty. Behavioral repair and legitimate functionality remain unmeasured. [Endpoint tables and historical sensitivity outputs](final_handover/reproducibility_manifest.json)

In the post hoc variant, misleading minus absent was **0.00 pp** with 2 improvements and 2 declines and a descriptive 95% template-bootstrap interval of **[−12.50, 12.50] pp**. The group 7 effect changed from −25 to +25 pp. The corresponding explicit-verdict contrast was 0.00 pp with no discordant pairs. The helpful strict contrast was −16.67 pp under the variant. These calculations describe sensitivity to the parser on observed responses. [Parser-sensitivity table](posthoc_sensitivity/parser_sensitivity.csv)

### Figures

![Capture coverage, transport outcomes and successful response latency](qwen_figures/qwen_acquisition.png)

**Figure 1.** Qwen coverage and acquisition. Labels in panel A show captured/planned responses. Labels in panel B show responses/attempts. The initial attempts recorded connection errors. The retry recorded one timeout. Panel C summarizes successful responses. [Vector PDF](qwen_figures/qwen_acquisition.pdf)

![Overall endpoint rates and metadata condition rates](qwen_figures/qwen_endpoints.png)

**Figure 2.** Held-out Qwen offline endpoints and metadata condition rates. Panel B uses unconnected markers for nominal conditions. Explicit detection counts were identical across conditions. Strict detection and format compliance varied. Joint detection and format tracked strict detection, and all responses supplied a syntactically valid candidate. [Vector PDF](qwen_figures/qwen_endpoints.pdf)

![Strict detection effects with bootstrap intervals and paired directional changes](qwen_figures/qwen_paired_effects.png)

**Figure 3.** Group-weighted changes in frozen strict detection relative to absent metadata and counts of cases whose strict-detection score changed. Every change reflected format acceptance. No explicit verdict changed. Whiskers show 95% percentile template-bootstrap intervals across six groups. Each contrast includes 24 pairs. [Vector PDF](qwen_figures/qwen_paired_effects.pdf)

Supplementary figures show template-group effects and leave-one-group-out influence, descriptive category-level scores, and pending behavioral evaluation coverage. [Template sensitivity](qwen_figures/qwen_template_sensitivity.pdf) · [Category detail](qwen_figures/qwen_category_detail.pdf) · [Behavioral evaluation coverage](qwen_figures/qwen_behavioral_status.pdf)

The independent verification checked 96 held-out responses, six endpoints, 18 contrasts and latency against the provider records. A fresh offline reproduction also matched all 13 released CSV hashes. [Verification script](verify_phase_ii.py) · [Release manifest](final_handover/reproducibility_manifest.json) · [Figure source](plot_verified_qwen.py)

## 6. Discussion and comparative scope

The same 20 cases received explicit vulnerability verdicts under every condition. The strict endpoint measures both security judgment and acceptance by a specific response parser. Missing closing tags are structural format failures. Comparison operators in otherwise valid explanations illustrate parser-induced rejection. The difference between the two parsers changes the primary estimate from −8.33 to 0.00 pp on the same responses. Under either parser, the template group 4 misses remain. Syntax validity alone leaves the effect of metadata on repair behavior unanswered.

Qwen is the only captured system. A future comparison would subtract paired metadata effects between configurations on common verified cases and average the differences by template group. Such comparisons would be descriptive. The Codex CLI transports the benchmark system text as labeled user content, so a comparison with direct inference would reflect differences in role transport and orchestration as well as model behavior. GPT and Claude outcomes remain pending.

### Limitations and threats to validity

Six held-out groups constrain inference. Only two contributed nonzero primary effects. With no observed explicit-verdict flips, an illustrative post hoc one-sided 95% upper bound is 39.3% for the chance of any flip in a template group, conditional on independent, exchangeable template groups. Treating the 24 cases as independent would produce 11.7% and ignores shared templates. Neither calculation accounts for generation variability. Synthetic cases and one generation per cell limit generalization to other codebases and model draws. The corpus contains vulnerable originals, so specificity is outside the study design. Historical sampling settings and served weights remain unknown. The verified model identifier is the requested tag, and the local digest provides retrospective evidence only. Prior partial held-out observation limits prospective interpretation of the secondary rubric, and the parser sensitivity was specified after seeing outcomes. The historical 64/64 reference retry used an earlier environment. Independent worker qualification and reference-control acceptance are required before any behavioral result can be added. [Template-uncertainty calculations](posthoc_sensitivity/template_uncertainty.csv)

The submission contains aggregate tables, provenance, figures and analysis source. Recomputing from original records requires authorized access to the private capture ledgers and original reference evidence listed in provenance.

## 7. Conclusion

In 96 held-out reviews, Ollama `qwen3:8b` gave the same security verdict for every case under helpful, misleading and irrelevant metadata as under absent metadata. Its four misses formed one symlink-escape template and occurred under every condition. The frozen strict-detection contrast for misleading versus absent metadata was −8.33 percentage points. It reflects acceptance of the response format rather than security judgment, and it was 0.00 points under a post hoc parser variant. Six template groups, one generation per cell, a synthetic corpus and unrecorded served weights limit these conclusions. Repair behavior and cross-model comparisons remain unmeasured.
