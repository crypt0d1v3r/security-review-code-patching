# Reproduce the offline release

The validated release used Python 3.12.10. Run from the repository root. The commands use archived records and never execute generated modules. Use fresh output directories. Source-level reconstruction requires authorized copies of the raw ledgers and frozen reference and acquisition evidence named in provenance. The Qwen package includes the corpus, offline analysis code, tests and figure inputs.

The following independent check runs on `prince-experimental-results` with the private ledgers in place.

```powershell
python -B -m analysis.verify_phase_ii
```

Run the reconstruction commands in a private checkout whose branch is named `analysis`. The frozen writers enforce that branch name. Keep the original published releases as read-only comparison targets.

```powershell
python -B -m unittest analysis.test_study -v
python -B -m analysis.study --out analysis/reproduced_release
```

Expect 229 recorded attempts, 128 planned cells, and 32 scored development cells. All 96 held-out cells should be captured with blank verdict and detection scores. Compare the output SHA-256 digests against [the manifest](validated_release/provenance.json). A different Python version can affect syntax validation.

For another provider, prepare a separate plan according to [the frozen protocol](PROTOCOL.md) and supply already captured JSONL. The command performs local reads and fresh output writes. It has no provider client calls or option to score held-out responses. Keep original records and future recovery artifacts as separate inputs.

The pipeline checks CSV serialization, attempt-to-cell relationships, and complete pooled effects recomputed as differences of within-group endpoint totals. The tests independently check missingness bounds by enumerating outcomes and sign-flip results by subset sums. [Data dictionary and figure specifications](VISUALIZATION.md)

## Phase II offline results

```powershell
python -B -m unittest analysis.test_study analysis.test_phase_ii analysis.test_posthoc_parser_sensitivity -v
python -B -m analysis.heldout --out analysis/reproduced_heldout
python -B -m analysis.handover --source analysis/reproduced_heldout --out analysis/reproduced_handover
python -B -m analysis.verify_phase_ii
```

The last command checks the published handover directly against the original provider records. Compare the reproduced outputs with the hashes in [the handover manifest](final_handover/reproducibility_manifest.json). The verifier independently derives endpoint counts and directional changes for all 18 held-out contrasts. No generated module is executed. The optional sign-flip sensitivity appears separately from the descriptive bootstrap estimates.

Reproduce the post hoc sensitivity separately from the frozen releases. Matplotlib 3.11.2 was used for figure generation.

```powershell
python -B -m analysis.posthoc_parser_sensitivity --out analysis/reproduced_sensitivity
python -B -m analysis.plot_verified_qwen --out analysis/reproduced_figures
```
