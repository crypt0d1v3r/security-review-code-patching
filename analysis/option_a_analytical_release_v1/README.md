# CIS 545 · Option A analytical release

Three-model comparison of security-review outputs under contributor metadata and a frozen explicit-distrust instruction. The extension yielded **932 verified captures across 936 planned held-out positions**. Qwen's four missing outcomes remain in the analysis. Historical repetition eligibility is provisional, so the main original-arm results use the two newly acquired repetitions.

## Start here

| If you need | Open |
|---|---|
| Main finding and scope | [Executive summary](EXECUTIVE_SUMMARY.md) |
| Analysis, estimands and limitations | [Technical report](ANALYTICAL_REPORT.md) · [Statistical methods](STATISTICAL_METHODS.md) · [Limitations](LIMITATIONS.md) |
| Material for the team paper | [ACM-ready results](RESULTS_FOR_ACM.md) · [Report-ready tables](REPORT_READY_TABLES.md) · [Figure captions](FIGURE_CAPTIONS.md) |
| Primary and sensitivity results | [Primary contrasts](tables/primary/contrasts.csv) · [Historical-inclusive contrasts](tables/historical_sensitivity/contrasts.csv) |
| Figures and underlying derived data | [Figures](figures/) · [Tables](tables/) |
| Integration guidance and disclosure | [Team handover](TEAM_HANDOVER.md) · [Research-question matrix](RESEARCH_QUESTION_MATRIX.md) · [Contributions and AI use](INDIVIDUAL_CONTRIBUTIONS.md) |

## Verify and reproduce

From this directory, use Python 3.12 or later to verify the paired inputs, effect sizes, missingness bounds, bootstrap intervals, and leave-one-template-out results. The verifier uses the standard library.

```powershell
python -B code/verify_option_a_derived.py tables
```

For a clean figure build, install the [recorded Matplotlib version](requirements-figures.txt) in your analysis environment. Copy `tables/` into a fresh scratch directory, then render there.

```powershell
python -m pip install -r requirements-figures.txt
$scratch = Join-Path ([IO.Path]::GetTempPath()) ("cis545-figures-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $scratch | Out-Null
Copy-Item -LiteralPath tables -Destination $scratch -Recurse
python -B code/render_option_a_release.py $scratch
```

The [reproduction guide](REPRODUCE.md) also documents the private archive-to-score workflow for authorized maintainers with the associated repository inputs. The [verification record](VERIFICATION.json) records an AI-assisted computational cross-check. The [analysis manifest](ANALYSIS_MANIFEST.json) covers the 45 payloads from the original 46-entry analytical archive. This README and the figure dependency file are publication additions.

Use measured verdicts and response conformance to discuss this vulnerable-only benchmark. Corrected-code specificity and behavioral repair remain separate proposal commitments.
