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
Generative AI was used to develop the overall architecture of the project, along with some higher-level design decisions for the sake of efficiency and troubleshooting. In addition, the sample code snippets in ./corpus are 100% AI-generated. Apart from this, all implementation was 100% human-created and tested.