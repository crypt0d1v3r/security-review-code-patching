# Reproduction and verification

The team package contains derived CSVs only. It contains no prompts, raw model responses, candidate patches, authentication information or transport receipts. Use Python 3.12 or later. The independent table verifier uses the standard library. Figure rendering uses Matplotlib.

```powershell
python -B code/verify_option_a_derived.py tables
```

For a clean figure rerun, use a fresh scratch release containing a copy of `tables`. The renderer exclusively creates the destination's `figures` directory.

```powershell
python -B code/render_option_a_release.py <scratch-release>
```

Compare the artifact SHA-256 values in `ANALYSIS_MANIFEST.json`. PDF and PNG reproducibility in the recorded environment depends on the Matplotlib version and installed fonts. See `VERIFICATION.json` for the actual check results.

For qualified repository users, the frozen score-to-result entry points are `analysis.option_a_heldout_reporting` and `analysis.option_a_cross_model_v2`. The reporting command takes `--scores`, a JSON `--acceptance` binding the score SHA-256 and historical Boolean, the frozen `--schedule`, and a new `--out`. The cross-model command consumes the resulting pairs CSV. The archived-input reconstruction command is `python -B -m analysis.reconcile_completed_option_a --out <new-private-dir>`. It requires access to the private evidence and accepted source references listed by the repository's morning manifest. The team package supports independent verification from derived observations without disclosing those archives.
