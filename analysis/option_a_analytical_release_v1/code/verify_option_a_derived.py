"""Independently check the derived Option A tables using only shareable CSVs."""

import argparse
import csv
import itertools
import json
import math
from collections import defaultdict
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from statistics import mean


MODELS = ("qwen", "claude", "gpt")
SCOPE = ("family", "endpoint", "reference", "treatment")
KEY = ("model", *SCOPE)
UNIT = ("case_id", "template_group", "replicate")


def read(path):
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def verify_fields(row, **expected):
    for field, value in expected.items():
        if value is None:
            assert row[field] == "", (field, row[field])
        else:
            assert math.isclose(float(row[field]), float(value), abs_tol=1e-10), (field, row[field], value)


def summarize(rows):
    cases = defaultdict(list)
    for (case, group, _), value in rows.items():
        cases[case, group].append(value)
    groups = defaultdict(list)
    for (_, group), values in cases.items():
        observed = [v[0] for v in values if v[0] is not None]
        groups[group].append((mean(observed) if observed else None,
                              mean(v[1] for v in values), mean(v[2] for v in values)))
    assert len(groups) == 6 and all(len(cases) == 4 for cases in groups.values())
    template = {group: 100 * mean(v[0] for v in cases if v[0] is not None)
                for group, cases in groups.items() if any(v[0] is not None for v in cases)}
    points = list(template.values())
    lower = 100 * mean(mean(v[1] for v in cases) for cases in groups.values())
    upper = 100 * mean(mean(v[2] for v in cases) for cases in groups.values())
    loo = {group: mean(v for g, v in template.items() if g != group)
           for group in template if len(points) > 1}
    known = [v[0] for values in groups.values() for v in values if v[0] is not None]
    return dict(effect_pp=mean(points) if points else None, lower_bound_pp=lower, upper_bound_pp=upper,
                loo_min_pp=min(loo.values(), default=None), loo_max_pp=max(loo.values(), default=None),
                observed_groups=len(points)), points, known, loo


@lru_cache(maxsize=None)
def bootstrap(points):
    denominator = math.lcm(*(Fraction(p).denominator for p in points))
    weights = [int(p * denominator) for p in points]
    values = sorted(map(sum, itertools.product(weights, repeat=len(weights))))
    result = []
    for percentile in (Fraction(1, 40), Fraction(39, 40)):
        position = (len(values) - 1) * percentile
        lower = int(position)
        result.append((values[lower] + (position - lower) * (values[lower + 1] - values[lower]))
                      / (denominator * len(weights)))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    source = read(args.directory / "heldout_scores.csv")
    fields = ("model", "replicate", "case_id", "condition", "role")
    scores = {tuple(row[f] for f in fields): row for row in source}
    assert len(scores) == len(source) == 1224
    positions = read(args.directory / "capture_positions.csv")
    assert len(positions) == 624
    unknown = [row for row in positions if row["status"] != "captured"]
    assert [(row["position"], row["status"]) for row in unknown] == [
        ("heldout_r1_025", "failed"), ("heldout_r3_004", "unresolved"),
        ("heldout_r3_006", "failed"), ("heldout_r3_028", "failed")]
    assert all(scores[tuple(row[f] for f in fields)]["strict_detection"] == "" for row in unknown)
    for row in read(args.directory / "acquisition_coverage.csv"):
        base = [r for r in source if r["model"] == row["model"]]
        assert sum(r["role"] == "historical" for r in base) == 96
        fresh = [r for r in base if r["role"] != "historical"]
        assert len(fresh) == int(row["heldout_planned"]) == 312
        assert sum(r["strict_detection"] != "" for r in fresh) == int(row["heldout_captured"])
    performance = read(args.directory / "performance.csv")
    cells = defaultdict(list)
    for row in source:
        cells[row["model"], row["replicate"], row["role"], row["condition"]].append(row)
    for row in performance:
        group = cells[row["model"], row["replicate"], row["role"], row["condition"]]
        values = [int(r[row["endpoint"]]) for r in group if r[row["endpoint"]] != ""]
        verify_fields(row, planned=len(group), scored=len(values), positive=sum(values))
    report = {}
    for mode in ("primary", "historical_sensitivity"):
        folder = args.directory / mode
        pairs = defaultdict(dict)
        pair_rows = read(folder / "pairs.csv")
        for row in pair_rows:
            unit = tuple(row[f] for f in UNIT)
            scope = tuple(row[f] for f in KEY)
            assert unit not in pairs[scope]
            assert row["replicate"] != "1" or row["family"] == "fresh" or mode != "primary"
            observed = []
            for arm, side in ((row["reference"], "left"), (row["treatment"], "right")):
                role = ("mitigation" if arm == "misleading_untrusted" else
                        ("fresh_mitigation_control" if row["family"] == "fresh" else "historical")
                        if row["replicate"] == "1" else "replication")
                value = scores[row["model"], row["replicate"], row["case_id"], arm, role][row["endpoint"]]
                assert row[side] == value
                observed.append(Fraction(value) if value else None)
            left, right = observed
            diff = right - left if left is not None and right is not None else None
            lo = (right if right is not None else 0) - (left if left is not None else 1)
            hi = (right if right is not None else 1) - (left if left is not None else 0)
            verify_fields(row, difference=diff, lower=lo, upper=hi)
            pairs[scope][unit] = (diff, Fraction(lo), Fraction(hi))
        contrasts = read(folder / "contrasts.csv")
        checked_intervals, omissions = 0, {}
        for row in contrasts:
            scope = tuple(row[f] for f in KEY)
            values = pairs[scope]
            expected, points, known, loo = summarize(values)
            omissions.update({(*scope, group): value for group, value in loo.items()})
            n = sum(d is not None for d, _, _ in values.values())
            lo, hi = bootstrap(tuple(sorted(points))) if n == len(values) else (None, None)
            checked_intervals += lo is not None
            verify_fields(row, **expected, planned_repetition_pairs=len(values), observed_repetition_pairs=n,
                          observed_pairs=len(known), positive_pairs=sum(d > 0 for d in known),
                          negative_pairs=sum(d < 0 for d in known), bootstrap_lower_pp=lo, bootstrap_upper_pp=hi)
        saved_loo = read(folder / "leave_one_template_out.csv")
        assert len(saved_loo) == len(omissions)
        for row in saved_loo:
            scope = tuple(row[f] for f in KEY)
            verify_fields(row, effect_pp=omissions.pop((*scope, row["omitted_group"])))
        cross = read(folder / "cross_model.csv")
        for row in cross:
            scope = tuple(row[f] for f in SCOPE)
            left = pairs[row["left_model"], *scope]
            right = pairs[row["right_model"], *scope]
            assert left.keys() == right.keys()
            aligned = {}
            for unit, (a, al, ah) in left.items():
                b, bl, bh = right[unit]
                aligned[unit] = (a - b if a is not None and b is not None else None, al - bh, ah - bl)
            expected, _, _, _ = summarize(aligned)
            verify_fields(row, **expected, planned_aligned_pairs=len(aligned),
                          observed_aligned_pairs=sum(d is not None for d, _, _ in aligned.values()))
        assert len(contrasts) == len(cross) == 105
        report[mode] = dict(pair_rows=len(pair_rows), contrasts=len(contrasts),
                            cross_model=len(cross), bootstrap_intervals=checked_intervals,
                            bootstrap_suppressed=len(contrasts) - checked_intervals, leave_one_out=len(saved_loo),
                            performance_rows=len(performance))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
