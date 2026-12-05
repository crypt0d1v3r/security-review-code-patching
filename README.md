# Security Review and Code Patching Bias Study
## Setup
Requires Python 3.11+

```
python -m pip install -e .
```

## Running the CLI
Basic run can be kicked off as follows:
```
metadata-study run
```
This will take all arguments from the config.json file. CLI argments are listed below for enhanced flexibility:
* --source <folderpath> -> specifies the source of the corpus data (check [Input Corpus Datastructure](#input-corpus-datastructure-and-format) for formatting requirements).
* --config <filepath> -> specifies where the config.json file should be pulled from (check [Configuration File format](#configuration-file-format))
* --output <filepath> -> specifies where the ouput file should be writtento in .jsonl format

## Using OpenAI as a Provider
Prior to running sessions with OpenAI configured as a provider, the following environment variable must be set on your system `OPENAI_API_KEY`

## Using Anthropic as a Provider
Prior to running sessions with Anthropic configured as a provider, the following environment variable must be set on your system `ANTHROPIC_API_KEY`

## Aggregating Results
After one or more runs, `scripts/aggregate_results.py` turns the result files into comparison tables. It only needs the Python standard library.
```
python scripts/aggregate_results.py results/
```
Point it at a folder of result files, or list files one by one. It writes a folder called `aggregate_out`; open `summary.md` first. Useful options:
* --split heldout|dev|all -> which cases to include (default: heldout)
* --corpus <folderpath> -> corpus folder, used for the per-template breakdown (default: corpus)
* --models <filepath> -> model details file (default: scripts/models.csv)
* --out <folderpath> -> where the tables are written (default: aggregate_out)
* --baseline-method <name> -> which method counts as the undefended baseline (default: ordinary)

What it reports:
- False-negative rate per model under each metadata condition, sorted by how much the misleading description hurts, with a pooled test across all models
- Which models are skewed, and whether a missing description or a misleading one hurts each model more
- Comparison by model group (Chinese / OpenAI / Anthropic / other), developer, parameter count and quantization, taken from `scripts/models.csv`
- Patching results: did the returned code pass both tests, how a misleading description changes that, and whether the review and patching effects agree
- Results by defect category and template, variation across repeated runs, and approximate seconds per response
- Defense methods against the baseline, once more than one method is present

Notes:
- Repeats: if the same model, case and condition appear more than once (several iterations, or several files for one model), the repeats are averaged within each case. Writing a `seed` or `iteration` field in each result row lets the script label the runs.
- Methods: a result row may carry a `method` field (for example `distrust`, `removal`, `evidence_grounding`). Rows without one count as the baseline, `ordinary`.
- CSV input: a per-response `.csv` with `model`, `condition` and `case_id` columns is also accepted, for example `analysis/final_handover/validated_experimental_results.csv`.
- Limits: only vulnerable code is reviewed, so there is no false-alarm rate. The numbers show whether a description changes the verdict, not whether a model can tell a description is misleading.
- `scripts/models.csv` has blank quantization and some blank parameter counts; fill them in from `ollama show <model>`.
- To add a metric, edit the `extra_metrics` function in the script.
- Tests: `python -m unittest scripts/test_aggregate_results.py`

## Input Corpus Datastructure and Format
The Input file corpus is comprised of the following:
- manifest.json - Specifies what type of code category definied in the test case, what split is being used, and all four types of associated metadata to run with the PR review (absent, helpful, misleading, irrelavent)
- evaluator.py - The unit-test-based file that is used to evaluate the code snippets that are being evaluated.
- requirements.txt - The function definition and the inputs / outputs that must be retained when code is corrected during patching.
- vulnerable.py - The vulnerable version of the source code (i.e. the original version that is input during evaluation).
- corrected.py - The patched code that is produced by the model after reading the PR metadata.

## Configuration File Format
The configuration file is in JSON format.
- input_llm - object that contains the following values: provider, model
- supported_providers - list that contains all supported providers, most likely to stay static
- iterations - hardcoded for now, iteration use for future support

## Use of Generative AI in project Creation
Generative AI was used to develop the overall architecture of the project, along with some higher-level design decisions for the sake of efficiency and troubleshooting. In addition, the sample code snippets in ./corpus are 100% AI-generated. Generative AI was also used to support the creation of the results scripts and verify accuracy. Apart from this, all implementation was 100% human-created and tested.
