"""Build reviewer-facing tables from the verified offline release."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from statistics import mean

from . import study
from .heldout import ENDPOINTS
from .study_stats import holm, sign_flip


def read(folder, name):
    with (folder / f"{name}.csv").open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def summaries(cells, dimensions):
    for keys, rows in sorted(study.group_cells(cells, *dimensions).items()):
        for endpoint in ENDPOINTS:
            scores = Counter(row[endpoint] for row in rows)
            known = scores["0"] + scores["1"]
            yield dict(zip(dimensions, keys), endpoint=endpoint, positive=scores["1"],
                       scored=known, planned=len(rows), unknown=len(rows) - known,
                       rate=scores["1"] / known if known else None,
                       lower_bound=scores["1"] / len(rows),
                       upper_bound=(scores["1"] + len(rows) - known) / len(rows))


def conditional_tests(effects):
    eligible = [row for row in effects if row["split"] == "heldout"
                and row["endpoint"] == "strict_detection" and row["template_group"] != "pooled"]
    for (dataset,), rows in study.group_cells(eligible, "dataset_id").items():
        tests = {}
        for (condition,), groups in study.group_cells(rows, "condition").items():
            if any(int(group["missing_pairs"]) for group in groups):
                continue
            values = [float(row["effect_pp"]) for row in groups]
            tests[condition] = dict(dataset_id=dataset, split="heldout", endpoint="strict_detection",
                                    contrast=condition, reference="absent", groups=len(values),
                                    assignments=2 ** len(values), conditional_p=sign_flip(values),
                                    holm_p=None, status="assumption_sensitivity_only")
        adjust = holm({condition: tests[condition]["conditional_p"] for condition in study.SECONDARY
                       if condition in tests}, len(study.SECONDARY))
        for condition, row in tests.items():
            row["holm_p"] = adjust.get(condition)
            yield row


def verify(cells, pairs, effects, perf):
    keys = {(r["dataset_id"], r["split"], r["case_id"], r["condition"]): r for r in cells}
    for row in perf:
        matching = [r[row["endpoint"]] for r in cells
                    if all(r[k] == row[k] for k in ("dataset_id", "split", "condition"))]
        if (matching.count("1"), matching.count(""), len(matching)) != tuple(
            int(row[k]) for k in ("positive", "unknown", "planned")
        ):
            raise ValueError("Endpoint totals disagree")
    for pair in pairs:
        key = tuple(pair[k] for k in ("dataset_id", "split", "case_id"))
        left, right = (keys[*key, condition][pair["endpoint"]] for condition in ("absent", pair["condition"]))
        if (left, right) != (pair["left"], pair["right"]):
            raise ValueError("Pair does not agree with cell outcomes")
    checks = ("dataset_id", "split", "endpoint", "condition")
    for effect in effects:
        rows = [row for row in pairs if all(effect[k] == row[k] for k in checks)]
        if effect["template_group"] != "pooled":
            rows = [row for row in rows if row["template_group"] == effect["template_group"]]
        groups = study.group_cells(rows, "template_group")
        observed = [r for r in rows if r["left"] and r["right"]]
        for left, right, field in (("0", "1", "discordant_0_to_1"), ("1", "0", "discordant_1_to_0")):
            if sum(r["left"] == left and r["right"] == right for r in observed) != int(effect[field]):
                raise ValueError("Discordance disagrees")
        for field, bound in (("lower", "lower_bound_pp"), ("upper", "upper_bound_pp")):
            expected = mean(sum(int(r[field]) for r in group) / len(group) for group in groups.values()) * 100
            if abs(expected - float(effect[bound])) > 1e-9:
                raise ValueError("Missingness bounds disagree")
        observed_groups = study.group_cells(observed, "template_group")
        if observed_groups:
            expected = mean(
                (sum(r["right"] == "1" for r in group) - sum(r["left"] == "1" for r in group)) / len(group)
                for group in observed_groups.values()
            ) * 100
            if abs(expected - float(effect["effect_pp"])) > 1e-9:
                raise ValueError("Paired estimate disagrees")


def export(source, output):
    cells, attempts, coverage, perf, pairs, effects, omissions, latency = [
        read(source, name) for name in ("cells", "attempts", "coverage", "performance", "pairs", "effects",
                                       "leave_one_group_out", "reliability")
    ]
    verify(cells, pairs, effects, perf)
    taxonomy = []
    for key, rows in sorted(study.group_cells(attempts, "dataset_id", "split", "source_role", "status", "error_class").items()):
        total = sum(all(row[k] == value for k, value in zip(("dataset_id", "split", "source_role"), key)) for row in attempts)
        taxonomy.append(dict(zip(("dataset_id", "split", "source_role", "status", "error_class"), key),
                             attempts=len(rows), source_attempts=total, share=len(rows) / total))
    behavior = [
        dict(dataset_id=key[0], split=key[1], condition=key[2], planned=len(rows),
             evaluated=0, unknown=len(rows), security_pass=None, functionality_pass=None,
             joint_repair_pass=None, status="not_evaluated")
        for key, rows in sorted(study.group_cells(cells, "dataset_id", "split", "condition").items())
    ]
    pooled = [row for row in effects if row["template_group"] == "pooled"]
    tables = {
        "validated_experimental_results": cells,
        "experiment_coverage": coverage,
        "model_performance_summary": list(summaries(cells, ("dataset_id", "split"))),
        "metadata_condition_summary": perf,
        "paired_comparisons": pairs,
        "effect_sizes_confidence_intervals": pooled,
        "statistical_test_results": list(conditional_tests(effects)),
        "security_functionality_outcomes": behavior,
        "template_group_effects": [r for r in effects if r["template_group"] != "pooled"],
        "vulnerability_category_summary": list(summaries(cells, ("dataset_id", "split", "category", "condition"))),
        "failure_taxonomy": taxonomy,
        "latency_analysis": latency,
        "sensitivity_analysis": [
            dict(row, method="omit_template_group") for row in omissions
        ] + [
            dict(dataset_id=r["dataset_id"], split=r["split"], endpoint=r["endpoint"],
                 condition=r["condition"], reference=r["reference"], analysis_role=r["analysis_role"],
                 method="unresolved_outcome_bounds", lower_bound_pp=r["lower_bound_pp"],
                 upper_bound_pp=r["upper_bound_pp"], planned_pairs=r["planned_pairs"], missing_pairs=r["missing_pairs"])
            for r in pooled
        ],
    }
    output.mkdir(exist_ok=False)
    for name, rows in tables.items():
        study.write_csv(output / f"{name}.csv", rows)
    docs = ("data_dictionary.md", "visualization_specifications.md")
    for name in docs:
        (output / name).write_bytes((study.ROOT / "analysis" / name).read_bytes())
    manifest = {
        "upstream_manifest_sha256": study.digest((source / "provenance.json").read_bytes()),
        "upstream_manifest": json.loads((source / "provenance.json").read_bytes()),
        "handover_script_sha256": study.digest(Path(__file__).read_bytes()),
        "tables": {f"{name}.csv": {"rows": len(rows), "sha256": study.digest((output / f"{name}.csv").read_bytes())}
                   for name, rows in tables.items()},
        "documents": {name: study.digest((output / name).read_bytes()) for name in docs},
        "independent_table_checks": "endpoint totals, cell-pair joins, discordance, group effects, and missingness bounds",
    }
    (output / "reproducibility_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    export(args.source, args.out)
