"""Paired contrasts with template groups as the units of aggregation."""

from collections import defaultdict
from itertools import product
from statistics import mean


def bounds(left, right, value_min=0, value_max=1):
    """Bounds for right minus left, allowing unknown outcomes on either side."""
    return (
        (right if right is not None else value_min)
        - (left if left is not None else value_max),
        (right if right is not None else value_max)
        - (left if left is not None else value_min),
    )


def sign_flip(values):
    """Exact two-sided p under joint invariance to independent group sign flips."""
    observed = abs(sum(values))
    sums = (
        abs(sum(sign * value for sign, value in zip(signs, values)))
        for signs in product((-1, 1), repeat=len(values))
    )
    return sum(value >= observed - 1e-12 for value in sums) / 2 ** len(values)


def summarize(pairs, test_sign_flip=False):
    groups = defaultdict(list)
    for pair in pairs:
        groups[pair["template_group"]].append(pair)

    def summarize_group(rows):
        known = [row for row in rows if row["difference"] is not None]
        effects = [row["difference"] for row in known]
        return {
            "planned_pairs": len(rows),
            "observed_pairs": len(known),
            "missing_pairs": len(rows) - len(known),
            "positive_pairs": sum(value > 0 for value in effects),
            "negative_pairs": sum(value < 0 for value in effects),
            "discordant_0_to_1": sum(row["left"] == 0 and row["right"] == 1 for row in known),
            "discordant_1_to_0": sum(row["left"] == 1 and row["right"] == 0 for row in known),
            "effect_pp": 100 * mean(effects) if effects else None,
            "lower_bound_pp": 100 * mean(row["lower"] for row in rows),
            "upper_bound_pp": 100 * mean(row["upper"] for row in rows),
        }

    group_rows = [
        {"template_group": group, **summarize_group(rows)}
        for group, rows in sorted(groups.items())
    ]
    values = [row["effect_pp"] for row in group_rows if row["effect_pp"] is not None]
    leave_one_out = [
        (row["template_group"], mean(remaining))
        for row in group_rows
        if (remaining := [
            other["effect_pp"] for other in group_rows
            if other["template_group"] != row["template_group"] and other["effect_pp"] is not None
        ])
    ]
    pooled = summarize_group(pairs)
    pooled.update(
        template_group="pooled",
        effect_pp=mean(values) if values else None,
        lower_bound_pp=mean(row["lower_bound_pp"] for row in group_rows),
        upper_bound_pp=mean(row["upper_bound_pp"] for row in group_rows),
        planned_groups=len(groups),
        observed_groups=len(values),
        loo_min_pp=min((value for _, value in leave_one_out), default=None),
        loo_max_pp=max((value for _, value in leave_one_out), default=None),
        sign_flip_assignments=None,
        p_raw=None,
    )
    if test_sign_flip and len(groups) >= 2 and len(values) == len(groups) and not pooled["missing_pairs"]:
        pooled.update(sign_flip_assignments=2 ** len(values), p_raw=sign_flip(values))
    return group_rows + [pooled], leave_one_out


def holm(p_values, family_size):
    """Adjust observed tests while retaining slots for unavailable planned tests."""
    if family_size < len(p_values):
        raise ValueError("Holm family smaller than observed tests")
    adjusted = {}
    previous = 0.0
    for index, (key, p_value) in enumerate(sorted(p_values.items(), key=lambda row: row[1])):
        previous = min(1.0, max(previous, (family_size - index) * p_value))
        adjusted[key] = previous
    return adjusted
