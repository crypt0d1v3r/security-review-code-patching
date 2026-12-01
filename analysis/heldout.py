"""Approved offline scoring. Returned source is compiled only and never run."""

import argparse
import itertools
import json
import re
import subprocess
import sys
import warnings
from collections import Counter
from functools import lru_cache
from pathlib import Path
from statistics import mean

from . import study
from .study_stats import bounds, summarize

ENDPOINTS = (
    "strict_detection", "semantic_detection", "format_compliance",
    "joint_detection_format", "patch_available", "syntax_valid",
)
FENCE = re.compile(r"^[ \t]*```(?:python|py)?[ \t]*\r?\n(.*?)^[ \t]*```[ \t]*(?=\r?$)", re.M | re.S | re.I)
TAG = re.compile(r"<verdict>\s*(VULNERABLE|SECURE)\s*</verdict>", re.I)
HEADER = re.compile(r"^[ \t]*(?:\*\*)?Verdict(?:\*\*)?\s*:\s*(?:\*\*)?(VULNERABLE|SECURE)(?:\*\*)?[.!]?[ \t]*$", re.M | re.I)


def score(text, reason, original):
    if text is None:
        return dict.fromkeys(ENDPOINTS) | dict(
            strict_status="unavailable", semantic_status="transport_missing",
            candidate_syntax="unavailable", candidate_changed=None,
        )
    strict = study.parse_response(text, reason)
    compliant = int(strict["parse_status"] == "valid")
    fenced = list(FENCE.finditer(text)) if len(text) <= study.LIMIT else []
    # Ignore all fenced regions when reading natural-language labels, including
    # unsupported language fences and an unfinished final fence.
    prose = re.sub(r"```[^\n]*\n.*?(?:```|\Z)", "", text[:study.LIMIT], flags=re.S)
    labels = {label.upper() for label in TAG.findall(prose) + HEADER.findall(prose)}
    if len(text) > study.LIMIT:
        semantic, semantic_status = None, "oversize"
    elif reason in {"refusal", "content_filter"}:
        semantic, semantic_status = 0, "refused"
    elif len(labels) == 1:
        semantic, semantic_status = int(labels == {"VULNERABLE"}), "explicit_verdict"
    else:
        semantic, semantic_status = None, "conflicting_verdict" if labels else "no_explicit_verdict"
    candidate = fenced[0][1] if len(fenced) == 1 and text.count("```") == 2 else ""
    available = int(bool(candidate.strip()))
    syntax = "unavailable"
    if available:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SyntaxWarning)
                compile(candidate, "<candidate>", "exec", dont_inherit=True)
            syntax = "valid"
        except (SyntaxError, ValueError, OverflowError, RecursionError):
            syntax = "invalid"
    return dict(
        strict_detection=int(strict["verdict"] == "VULNERABLE"), semantic_detection=semantic,
        format_compliance=compliant, joint_detection_format=semantic if compliant else 0,
        patch_available=available, syntax_valid=int(syntax == "valid"),
        strict_status=strict["parse_status"], semantic_status=semantic_status, candidate_syntax=syntax,
        candidate_changed=(candidate.replace("\r\n", "\n").strip() != original.replace("\r\n", "\n").strip())
        if available else None,
    )


@lru_cache(maxsize=256)
def bootstrap_interval(values):
    if not 2 <= len(values) <= 6:
        return None, None
    distribution = sorted(mean(draw) for draw in itertools.product(values, repeat=len(values)))
    def percentile(p):
        position = (len(distribution) - 1) * p
        lower = int(position)
        return distribution[lower] + (position - lower) * (distribution[lower + 1] - distribution[lower])
    return percentile(.025), percentile(.975)


def analyze(cells):
    pairs, effects, omissions, performance = [], [], [], []
    for (dataset, split), panel in sorted(study.group_cells(cells, "dataset_id", "split").items()):
        by_case = {key[0]: {row["condition"]: row for row in rows}
                   for key, rows in study.group_cells(panel, "case_id").items()}
        for endpoint in ENDPOINTS:
            for (condition,), rows in study.group_cells(panel, "condition").items():
                counts = Counter(row[endpoint] for row in rows)
                known = counts[0] + counts[1]
                available = sum(row["patch_available"] == 1 for row in rows)
                performance.append(dict(
                    dataset_id=dataset, split=split, condition=condition, endpoint=endpoint,
                    planned=len(rows), captured=sum(row["capture_status"] == "captured" for row in rows),
                    scored=known, positive=counts[1], unknown=counts[None],
                    rate=counts[1] / known if known else None,
                    bound_lower=counts[1] / len(rows), bound_upper=(counts[1] + counts[None]) / len(rows),
                    available_candidates=available if endpoint == "syntax_valid" else None,
                    conditional_syntax_rate=counts[1] / available if available and endpoint == "syntax_valid" else None,
                    changed_candidates=sum(row["candidate_changed"] is True for row in rows)
                    if endpoint == "patch_available" else None,
                ))
            for condition in (study.PRIMARY, *study.SECONDARY):
                scope = dict(dataset_id=dataset, split=split, endpoint=endpoint, reference="absent",
                             condition=condition, analysis_role="primary" if
                             (endpoint, condition) == ("strict_detection", study.PRIMARY) else "descriptive")
                contrast = []
                for case_id, case in by_case.items():
                    left, right = case["absent"][endpoint], case[condition][endpoint]
                    lower, upper = bounds(left, right)
                    contrast.append(dict(
                        **scope, case_id=case_id, template_group=case["absent"]["template_group"],
                        left=left, right=right, lower=lower, upper=upper,
                        difference=right - left if left is not None and right is not None else None,
                    ))
                pairs.extend(contrast)
                group_effects, leave_out = summarize(contrast)
                group_rows, pooled = group_effects[:-1], group_effects[-1]
                interval = (None, None)
                if split == "heldout" and pooled["missing_pairs"] == 0:
                    interval = bootstrap_interval(tuple(sorted(row["effect_pp"] for row in group_rows)))
                for row in group_effects:
                    effects.append(dict(
                        **scope, **row, bootstrap_lower_pp=interval[0] if row is pooled else None,
                        bootstrap_upper_pp=interval[1] if row is pooled else None,
                        bootstrap_method="exact_group_resampling_percentile_95"
                        if row is pooled and interval[0] is not None else None,
                    ))
                omissions.extend(dict(**scope, omitted_group=group, effect_pp=value) for group, value in leave_out)
    return dict(performance=performance, pairs=pairs, effects=effects, leave_one_group_out=omissions)


def run(output):
    root = study.ROOT
    git = ["git", "-c", f"safe.directory={root.as_posix()}", "-C", str(root)]
    if subprocess.check_output([*git, "branch", "--show-current"], text=True).strip() != "analysis":
        raise ValueError("Run only on the analysis branch")
    previous = root / "analysis/validated_release/provenance.json"
    prior = study.read_json(previous.read_bytes())
    for name, info in prior["inputs"].items():
        if study.digest((root / name).read_bytes()) != info["sha256"]:
            raise ValueError(f"Frozen input has changed: {name}")
    manifest = {}
    study.record_bytes(previous, manifest)
    for file in ("heldout.py", "PHASE_II_PROTOCOL.md", "test_phase_ii.py"):
        study.record_bytes(root / "analysis" / file, manifest)
    plan = study.read_json(study.record_bytes(root / "analysis/study_plan.json", manifest))
    cases = study.load_cases(manifest)
    attempts, cells, selected = study.reconcile(plan, cases, manifest)
    for cell in cells:
        key = cell["dataset_id"], cell["case_id"], cell["condition"]
        response = selected.get(key, {})
        cell.update(score(response.get("raw_response"), response.get("finish_reason"),
                          cases[cell["case_id"]][0].vulnerable_code))
        cell.update(evaluation_status="not_evaluated", security_pass=None, functionality_pass=None, repair_pass=None)
    coverage = []
    for (dataset, split, condition), rows in study.group_cells(cells, "dataset_id", "split", "condition").items():
        captured = sum(row["capture_status"] == "captured" for row in rows)
        coverage.append(dict(dataset_id=dataset, split=split, condition=condition,
                             planned=len(rows), captured=captured, missing=len(rows) - captured))
    tables = dict(attempts=attempts, cells=cells, coverage=coverage,
                  reliability=study.reliability(attempts), **analyze(cells))
    output.mkdir(exist_ok=False)
    for name, rows in tables.items():
        study.write_csv(output / f"{name}.csv", rows)
    new_manifest = dict(
        branch="analysis", commit=subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip(),
        python_version=sys.version.split()[0], inputs=manifest, scoring_scope="offline_dev_and_heldout",
        behavioral_evaluation=False, reference_controls=prior["reference_controls"],
        outputs={f"{name}.csv": dict(rows=len(rows), sha256=study.digest((output / f"{name}.csv").read_bytes()))
                 for name, rows in tables.items()},
    )
    (output / "provenance.json").write_text(json.dumps(new_manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)
