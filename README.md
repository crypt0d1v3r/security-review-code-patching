# Security Review and Code Patching Bias Study
## Setup
Requires Python 3.11+

```
python -m pip install -e .
```

## Reproducing the reported CIS 545 results

The reported Qwen results came from the archived Ollama acquisition ledgers. The development and held-out acquisition runners requested `qwen3:8b` explicitly. The recovery runner reused the tag recorded in the failed attempt. These runners bypassed `config.json` and stored responses without running them. The archived records verify the requested tag. The weights served during acquisition remain unknown. [Research report and provenance](analysis/RESEARCH_REPORT.md)

With authorized access to the private capture ledgers under `results/`, check the published release from the repository root:

```
python -B -m analysis.verify_phase_ii
```

The offline regeneration commands `analysis.study` and `analysis.heldout` require a checkout whose branch is named `analysis`. The verification command above runs on the submission branch. Both verification and source-level regeneration require authorized access to the private inputs referenced in the release provenance.

> **Warning: do not use `metadata-study run` to reproduce these results.** It reads `config.json`, which names `qwen3.6:35b-a3b`, a different model from the one studied. It also runs each returned module against the case's evaluator tests in a local subprocess, so it executes model-generated code. `config.json` is left unchanged because its hash belongs to the frozen study evidence.

## Use of generative AI

1. **Research design and oversight.** The project owner set the authorization boundaries and approved the scope of work. AI assisted with architecture, design, and troubleshooting.
2. **Study materials.** The synthetic code snippets under `corpus/` were AI-generated.
3. **Software implementation.** Codex and Claude generated analysis implementation, verification code, and regression tests for this project.
4. **Research documentation.** Codex and Claude drafted and revised research documentation, including sections of the report and supporting materials.
5. **Statistical verification.** Codex and Claude used AI-based analysis to recompute and cross-check statistical results against archived records. These checks do not establish independent human review.
