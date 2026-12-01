"""POST HOC parser-sensitivity and template-uncertainty analysis for the Qwen held-out split.

Status: POST HOC. Specified on 2026-12-01, after the held-out results had been observed.
The frozen strict endpoint (study.RESPONSE, unchanged on disk) remains the primary analysis.

Method. The frozen functions are used unmodified: study.reconcile, heldout.score,
heldout.analyze and study_stats.sign_flip. The single post hoc variant widens the
explanation character class of the frozen strict pattern from [^<>]+? to .+? at
runtime only. Every other check, including the exact tag counts, is unchanged.
Semantic detection is the prespecified Phase II secondary endpoint, not a variant.

The run refuses to write anything unless the frozen rubric reproduces the published
heldout_release effects for strict detection. It makes no provider calls. Returned
modules are only compiled by heldout.score and are never executed.
"""
import argparse
import csv
import json
import re
import sys
from contextlib import contextmanager
from pathlib import Path

from . import heldout, study
from .study_stats import sign_flip

FROZEN_CLASS = "([^<>]+?)"
VARIANT_CLASS = "(.+?)"
CONDITIONS = ("absent", "helpful", "misleading", "irrelevant")
CONTRASTS = (study.PRIMARY, *study.SECONDARY)


@contextmanager
def angle_brackets_allowed():
    frozen = study.RESPONSE
    if frozen.pattern.count(FROZEN_CLASS) != 1:
        raise ValueError("Frozen strict pattern differs from the reviewed version; refusing to run")
    study.RESPONSE = re.compile(frozen.pattern.replace(FROZEN_CLASS, VARIANT_CLASS), frozen.flags)
    try:
        yield
    finally:
        study.RESPONSE = frozen


def scored_cells(manifest):
    plan = study.read_json(study.record_bytes(study.ROOT / "analysis/study_plan.json", manifest))
    cases = study.load_cases(manifest)
    _, cells, selected = study.reconcile(plan, cases, manifest)
    texts = {}
    for cell in cells:
        row = selected.get((cell["dataset_id"], cell["case_id"], cell["condition"]), {})
        cell.update(heldout.score(row.get("raw_response"), row.get("finish_reason"),
                                  cases[cell["case_id"]][0].vulnerable_code))
        texts[cell["split"], cell["case_id"], cell["condition"]] = row.get("raw_response")
    return [c for c in cells if c["split"] == "heldout"], texts


def contrast_rows(cells, variant, label, endpoints):
    analysis = heldout.analyze(cells)
    counts = {(r["endpoint"], r["condition"]): r["positive"] for r in analysis["performance"]}
    rows = []
    for endpoint in endpoints:
        for condition in CONTRASTS:
            scope = [r for r in analysis["effects"] if r["endpoint"] == endpoint and r["condition"] == condition]
            pooled = next(r for r in scope if r["template_group"] == "pooled")
            groups = {r["template_group"]: r["effect_pp"] for r in scope if r["template_group"] != "pooled"}
            rows.append(dict(
                variant=variant, analysis_label=label, endpoint=endpoint, reference="absent", condition=condition,
                effect_pp=pooled["effect_pp"], bootstrap_lower_pp=pooled["bootstrap_lower_pp"],
                bootstrap_upper_pp=pooled["bootstrap_upper_pp"], improved=pooled["discordant_0_to_1"],
                declined=pooled["discordant_1_to_0"], observed_pairs=pooled["observed_pairs"],
                loo_min_pp=pooled["loo_min_pp"], loo_max_pp=pooled["loo_max_pp"],
                conditional_sign_flip_p=sign_flip(tuple(groups.values())),
                group_effects_pp=json.dumps(groups, sort_keys=True),
                **{f"positive_{c}": counts[endpoint, c] for c in CONDITIONS},
            ))
    return rows


def check_frozen_reproduces_release(rows):
    with (study.ROOT / "analysis/heldout_release/effects.csv").open(encoding="utf-8") as handle:
        published = {r["condition"]: r for r in csv.DictReader(handle) if r["split"] == "heldout"
                     and r["endpoint"] == "strict_detection" and r["template_group"] == "pooled"}
    for row in rows:
        if row["endpoint"] != "strict_detection":
            continue
        ref = published[row["condition"]]
        for ours, theirs in (("effect_pp", "effect_pp"), ("bootstrap_lower_pp", "bootstrap_lower_pp"),
                             ("bootstrap_upper_pp", "bootstrap_upper_pp")):
            if abs(float(row[ours]) - float(ref[theirs])) > 1e-9:
                raise ValueError(f"Frozen rubric does not reproduce the release for {row['condition']} {ours}")
        if (row["improved"], row["declined"]) != (int(ref["discordant_0_to_1"]), int(ref["discordant_1_to_0"])):
            raise ValueError(f"Frozen rubric discordance differs from the release for {row['condition']}")


def failure_causes(cells, texts):
    def causes(text):
        explanation = re.search(r"<explanation>(.*?)</explanation>", text, re.S)
        return ("</code>" not in text, bool(explanation and re.search(r"[<>]", explanation[1])))
    rows, by_group = [], {}
    for condition in (*CONDITIONS, "all"):
        scope = [c for c in cells if condition in ("all", c["condition"])]
        tally = dict(missing_close_code_only=0, angle_bracket_in_explanation_only=0, both=0, other=0)
        for cell in scope:
            missing, angle = causes(texts["heldout", cell["case_id"], cell["condition"]])
            if cell["strict_status"] != "invalid_format":
                if missing or angle:
                    raise ValueError(f"Valid response shows a failure cause: {cell['case_id']} {cell['condition']}")
                continue
            key = "both" if missing and angle else "missing_close_code_only" if missing else \
                "angle_bracket_in_explanation_only" if angle else "other"
            tally[key] += 1
            if angle and condition == "all":
                by_group[cell["template_group"]] = by_group.get(cell["template_group"], 0) + 1
        rows.append(dict(condition=condition, responses=len(scope), **tally,
                         invalid_format=sum(c["strict_status"] == "invalid_format" for c in scope)))
    return rows, by_group


def uncertainty_rows(cells, frozen_rows):
    semantic = {(c["case_id"], c["condition"]): c["semantic_detection"] for c in cells}
    cases = sorted({c["case_id"] for c in cells})
    groups = sorted({c["template_group"] for c in cells})
    flips = sum(semantic[case, cond] != semantic[case, "absent"] for case in cases for cond in CONTRASTS)
    pairs = len(cases) * len(CONTRASTS)
    primary_groups = json.loads(next(r["group_effects_pp"] for r in frozen_rows
                                     if r["endpoint"] == "strict_detection" and r["condition"] == study.PRIMARY))
    nonzero = sum(v != 0 for v in primary_groups.values())
    rows = [
        ("explicit_verdict_changes_vs_absent", flips, f"of {pairs} case-level pairs", "VERIFIED"),
        ("cases_per_template_group", len(cases) // len(groups), "cases", "VERIFIED"),
        ("template_groups", len(groups), "groups", "VERIFIED"),
        ("group_effect_resolution_pp", 100 / (len(cases) // len(groups)), "pp per group", "CALCULATED"),
        ("equal_weight_effect_resolution_pp", 100 / (len(cases) // len(groups)) / len(groups), "pp", "CALCULATED"),
        ("sign_flip_assignments", 2 ** len(groups), "assignments", "CALCULATED"),
        ("min_two_sided_sign_flip_p_all_groups_nonzero", sign_flip(tuple([25.0] * len(groups))), "p", "CALCULATED"),
        ("sign_flip_p_five_same_one_opposite_equal_magnitude",
         sign_flip(tuple([25.0] * (len(groups) - 1) + [-25.0])), "p", "CALCULATED"),
        ("primary_nonzero_group_effects", nonzero, "groups", "VERIFIED"),
        ("primary_min_attainable_sign_flip_p", 2 / 2 ** nonzero, "p", "CALCULATED"),
        ("zero_flip_upper95_one_sided_case_unit", 1 - 0.05 ** (1 / len(cases)), "probability", "CALCULATED"),
        ("zero_flip_upper95_one_sided_group_unit", 1 - 0.05 ** (1 / len(groups)), "probability", "CALCULATED"),
    ]
    return [dict(quantity=q, value=v, unit=u, evidence=e, analysis_label="post hoc descriptive") for q, v, u, e in rows]


def write(path, rows):
    with path.open("x", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run(output):
    manifest = {}
    cells, texts = scored_cells(manifest)
    frozen = contrast_rows(cells, "frozen_strict_rubric", "frozen primary rubric",
                           ("strict_detection", "format_compliance"))
    check_frozen_reproduces_release(frozen)
    semantic = contrast_rows(cells, "explicit_verdict", "prespecified Phase II secondary endpoint",
                             ("semantic_detection",))
    causes, angle_groups = failure_causes(cells, texts)
    uncertainty = uncertainty_rows(cells, frozen)
    with angle_brackets_allowed():
        variant_cells, _ = scored_cells({})
    variant = contrast_rows(variant_cells, "angle_brackets_allowed_in_explanation", "POST HOC sensitivity",
                            ("strict_detection", "format_compliance"))
    output.mkdir(exist_ok=False)
    tables = {"parser_sensitivity.csv": frozen + variant + semantic, "format_failure_causes.csv": causes,
              "template_uncertainty.csv": uncertainty}
    for name, rows in tables.items():
        write(output / name, rows)
    study.record_bytes(Path(__file__), manifest)
    provenance = dict(
        status="POST HOC", specified="2026-12-01, after held-out results were observed",
        primary_endpoint="unchanged: frozen strict_detection, misleading minus absent",
        variant=f"explanation class {FROZEN_CLASS} widened to {VARIANT_CLASS}; all other checks unchanged",
        angle_bracket_failures_by_template_group=angle_groups, python_version=sys.version.split()[0],
        inputs=manifest, outputs={name: study.digest((output / name).read_bytes()) for name in tables},
    )
    (output / "provenance.json").write_text(json.dumps(provenance, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return tables


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)
