# Option A three-model analytical report

## Objective and research-question alignment

Estimate how contributor metadata changes observable vulnerability review outcomes on fixed vulnerable cases, and whether an explicit instruction to distrust the metadata changes those outcomes within fresh matched blocks. The [research-question matrix](RESEARCH_QUESTION_MATRIX.md) maps this implemented scope to RQ1–RQ4. The explicit-distrust extension addresses part of the wider proposal.

## Design and operating configurations

The design holds the case and security requirements fixed and varies absent, helpful, misleading, or irrelevant metadata. The mitigation preserves the misleading metadata and prepends the frozen trust-boundary instruction. Held-out mitigation is paired within model, case, and fresh repetition with original misleading and absent controls. The absent comparator describes the gap relative to no metadata. The historical first repetition contributes only to the original-arm sensitivity.

Qwen used the pinned local Ollama `qwen3:8b` model digest and the Generate route. Fresh generations use seeds 545–547 for repetitions 1–3, respectively, and an output cap of 4,096. The historical Qwen generation seed is unavailable. Claude used the frozen Anthropic Messages configuration for Claude Opus 5.5 with medium effort, adaptive thinking and a 4,096-token cap. GPT used `gpt-6.2-sol` through Codex CLI 0.172.0 with medium reasoning and a fresh ephemeral, read-only subscription session per cell. The hosted routes do not expose a generation seed here. Scheduling seed 545 orders the experiment. Model differences include execution environment and provider defaults as well as model identity.

## Dataset and acquisition integrity

The corpus contains 32 vulnerable cases across eight template groups, with eight development and 24 held-out cases. Repeated generations share cases and templates. There were 384 accepted historical responses and 1,124 accepted extension responses out of 1,128 scheduled. The extension held-out panel contains 932 captures out of 936 attempted positions. Qwen captured 308/312, Claude 312/312 and GPT 312/312. Three Qwen attempts failed and one was unresolved at closure. All four remain in the planned inventory with unavailable endpoints. The final Qwen recovery and GPT wrapper both exited 0. GPT's sealed archive checks all 631 members against their recorded digests and byte counts. The archive and any response bodies remain private.

## Statistical methods and estimands

The frozen estimator pairs effects within model, case and repetition. It averages available differences across repetitions within case, then weights each of six held-out templates equally. The defensible unit for the bootstrap and leave-one-out analysis is the template, not a response or repeated generation. The frozen calculator provides exact 95% percentile template-bootstrap intervals when every repeated pair is observed. It provides full-planned-panel identification bounds under binary completion when outcomes are missing, and suppresses the bootstrap interval. Cross-model comparisons are descriptive aligned differences of the paired changes. The [methods](STATISTICAL_METHODS.md) describe the scope and assumptions.

## Comparative detection performance

Across all new held-out roles, available strict, explicit-verdict and relaxed-strict outcomes were 174/308, 257/308 and 185/308 for Qwen. Claude scored 265/312 strict and 312/312 on both other endpoints. GPT scored 311/312 strict and relaxed and 312/312 on explicit verdict. These pooled role counts describe the acquired panel. Figures 2 and 3 restrict their bars and points to balanced-role original arms from repetitions 2 and 3 so that the extra fresh mitigation controls do not change the descriptive case mix.

## Metadata susceptibility and mitigation

In the two newly acquired original-arm repetitions, frozen strict misleading minus absent was +8.33 points for Qwen, −6.25 for Claude and 0.00 for GPT. Claude's bootstrap interval was [−25.00, +6.25]. The Qwen available-case contrast and finite planned bounds answer different estimands. GPT's zero shift comes from the observed panels and does not establish population equivalence.

Fresh strict mitigation minus misleading was −1.39 points for both Qwen and Claude and 0.00 for GPT. The Claude 95% interval was [−4.17, 0.00]. Qwen had 70 of 72 observed pairs and strict planned bounds of [−2.78, 0.00]. Qwen's explicit verdict effect was +2.78 and its relaxed strict effect −11.11. In the prespecified mitigation contrast this is evidence of endpoint disagreement. The endpoint changes do not support a general mitigation effectiveness claim. The absent reference and other endpoint results are in [the release tables](REPORT_READY_TABLES.md).

## Heterogeneity, robustness and sensitivity

Figure 7 displays case-averaged strict mitigation differences within each template. Omitting one template changed the Qwen strict fresh effect across −5.00 to +1.67 points, versus −1.67 to 0.00 for Claude and a constant zero for GPT. The aligned Qwen-minus-Claude strict contrast was +0.69 points on 70 aligned pairs, with planned bounds [−1.39, +1.39]. This contrast compares both models on their shared observations and can differ from subtracting the published marginal effects.

For original strict misleading minus absent, inclusion of historical repetition one yields +2.08, −2.78 and 0.00 points for Qwen, Claude and GPT, respectively. Original-arm effect estimates therefore depend on historical scope. Fresh mitigation results are invariant. The [eligibility note](LIMITATIONS.md#historical-repetition-eligibility) records why inclusion remains sensitivity only. The [missingness figure and table](REPORT_READY_TABLES.md#qwen-missingness-and-parser-sensitivity) cover all five affected Qwen comparisons. The angle-bracket relaxation changes strict scoring, with other parser requirements retained. It cannot be treated as equivalent to reading the explicit verdict.

## Computational cost and comparability

The known position count is a reproducible workload measure. Qwen is local, so its timeouts, recovery and hardware time are relevant even without per-call API charges. Claude's API bills on token usage and requires provider billing reconciliation for cash cost. GPT uses a subscription with an allowance and existing credits. No comparable route-neutral billing or per-method budget is established, and wall-clock spans can include pauses and recovery. This release makes no cost-efficiency ranking.

Across successfully captured held-out invocations, the recorded median runner duration was 36.070 seconds for Qwen and 8.086 seconds for GPT. Qwen recorded 79,312 input and 201,426 output tokens. GPT recorded 5,620,718 input tokens, with 4,992,128 reported as cached input, and 61,812 output tokens. The metrics come from different interfaces and may count different context and reasoning content. The durations exclude the failed and unresolved Qwen attempts. Per-cell Claude usage was unavailable in the accepted derived handover. See [operational observations](tables/operational_cost_observations.csv).

## Threats to validity and conclusions

Template clusters are few and drawn from a vulnerable-only benchmark. Repetitions improve measurement of generation variability without expanding the independent template inventory. Ceiling-level explicit recognition obscures possible gains for Claude and GPT. Future deployments may differ by task distribution, model revision, provider defaults, context and execution infrastructure. The original baseline was observed before the extension design. Frozen strict scores blend model response behavior and parser requirements. Code extraction and compile-only syntax checks do not observe legitimate behavior or security repair.

The measurable conclusions are condition- and endpoint-specific. The observations distinguish explicit verdict recognition from format-sensitive scoring and do not support a consistent mitigation benefit. The measured outcomes cannot establish specificity, model superiority, causal differences between provider implementations, or behavioral patch quality.

## Outstanding proposal commitments and reproducibility

Corrected-code controls, B3 evidence grounding, location and rationale adjudication, and behavioral evaluation remain outside the completed analysis. The archived data are sufficient for the assigned Option A analysis. Institutional approval of historical pooling remains unverified.

The [verification guide](REPRODUCE.md) separates reproducible derived analysis from access-controlled capture rescoring. [Individual contributions](INDIVIDUAL_CONTRIBUTIONS.md) distinguishes operator decisions, AI-assisted implementation and independent computational checks.
