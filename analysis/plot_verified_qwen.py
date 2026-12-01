"""Render publication figures from the aggregate Phase II handover."""

import argparse
import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter


SOURCE = Path(__file__).resolve().parent / "final_handover"
CONDITIONS = ("absent", "helpful", "misleading", "irrelevant")
CONTRASTS = ("misleading", "helpful", "irrelevant")
ENDPOINTS = {
    "semantic_detection": "Explicit detection",
    "strict_detection": "Strict detection",
    "format_compliance": "Format compliance",
    "joint_detection_format": "Detection and format",
    "patch_available": "Candidate extraction",
    "syntax_valid": "Valid syntax",
}
BLUE, ORANGE, TEAL, GRAY = "#17689c", "#ad4d18", "#14776d", "#667585"


def read(name, split="heldout", **filters):
    with (SOURCE / (name + ".csv")).open(encoding="utf-8", newline="") as handle:
        return [
            row for row in csv.DictReader(handle)
            if (split is None or row["split"] == split)
            and all(row[key] == value for key, value in filters.items())
        ]


def by(rows, key):
    return {row[key]: row for row in rows}


def title(ax, text):
    ax.set_title(text, loc="left", fontweight="bold", pad=10)
    ax.set_axisbelow(True)


def finish(fig, out, name):
    for extension in ("pdf", "png"):
        fig.savefig(out / f"{name}.{extension}", dpi=300, metadata={"Title": name})
    plt.close(fig)


def rates(ax, labels, rows):
    values = [float(row["rate"]) for row in rows]
    ax.scatter(values, range(len(rows)), color=BLUE, s=30, zorder=3)
    for index, (value, row) in enumerate(zip(values, rows)):
        ax.annotate(f'{row["positive"]}/{row["scored"]}', (value, index),
                    xytext=(6, 0), textcoords="offset points", va="center", fontsize=8)
    ax.set(yticks=range(len(rows)), yticklabels=labels, xlim=(0, 1.24))
    ax.set_xticks([0, .25, .5, .75, 1])
    ax.xaxis.set_major_formatter(PercentFormatter(1))
    ax.invert_yaxis()
    ax.grid(axis="x", alpha=.22)


def acquisition(out):
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.25), layout="constrained")
    coverage, reliability, latency = axes
    rows = read("experiment_coverage", split=None)
    for index, (split, label, color) in enumerate(
        (("dev", "Development", TEAL), ("heldout", "Held-out", BLUE))
    ):
        cells = by([row for row in rows if row["split"] == split], "condition")
        x = [i + (index - .5) * .34 for i in range(4)]
        bars = coverage.bar(x, [int(cells[c]["captured"]) for c in CONDITIONS],
                            width=.31, label=label, color=color)
        coverage.bar_label(bars, [f'{cells[c]["captured"]}/{cells[c]["planned"]}'
                                 for c in CONDITIONS], padding=3, fontsize=8)
    coverage.set(xticks=range(4), xticklabels=[c.title() for c in CONDITIONS],
                 ylabel="Responses", ylim=(0, 33))
    coverage.tick_params(axis="x", labelrotation=20)
    coverage.legend(frameon=False, fontsize=8)
    title(coverage, "A  Capture coverage")

    sources = ("heldout_failed", "heldout_retry", "heldout_recovery")
    labels = ("Initial", "Retry", "Recovery")
    rows = read("failure_taxonomy")
    counts = {(r["source_role"], r["status"]): int(r["attempts"]) for r in rows}
    response = [counts.get((source, "response"), 0) for source in sources]
    failures = [counts.get((source, "transport_failure"), 0) for source in sources]
    reliability.barh(labels, response, color=BLUE, label="Response")
    reliability.barh(labels, failures, left=response, color=ORANGE, label="Transport failure")
    for i, (good, bad) in enumerate(zip(response, failures)):
        reliability.text(good + bad + 2, i, f"{good}/{good + bad}", va="center", fontsize=8)
    reliability.set(xlim=(0, 118), xlabel="Attempts")
    reliability.invert_yaxis()
    reliability.legend(frameon=False, fontsize=8, loc="lower right")
    title(reliability, "B  Held-out reliability")

    rows = by(read("latency_analysis", status="response"), "source_role")
    for i, source in enumerate(sources[1:]):
        row = rows[source]
        median = float(row["median_seconds"])
        latency.scatter(median, i, color=BLUE, label="Median" if i == 0 else None)
        if int(row["latency_n"]) > 1:
            latency.scatter(float(row["p95_seconds"]), i, color=ORANGE, marker="D", label="95th percentile")
    latency.set(yticks=[0, 1], yticklabels=[f'{label} (n={rows[src]["latency_n"]})'
                for src, label in zip(sources[1:], labels[1:])], xlabel="Response time (s)", xlim=(0, 165))
    latency.set_ylim(1.6, -.6)
    latency.legend(frameon=False, fontsize=8, loc="lower left")
    title(latency, "C  Successful responses")
    finish(fig, out, "qwen_acquisition")


def endpoints(out):
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.5), layout="constrained")
    overall = by(read("model_performance_summary"), "endpoint")
    rates(axes[0], list(ENDPOINTS.values()), [overall[key] for key in ENDPOINTS])
    title(axes[0], "A  Offline endpoints")
    ax = axes[1]
    keys = ("semantic_detection", "strict_detection", "format_compliance")
    for key, color, marker in zip(keys, (TEAL, BLUE, ORANGE), ("s", "o", "^")):
        rows = by(read("metadata_condition_summary", endpoint=key), "condition")
        ax.plot(range(4), [float(rows[c]["rate"]) for c in CONDITIONS],
                color=color, marker=marker, linestyle="none", label=ENDPOINTS[key])
    ax.set(xticks=range(4), xticklabels=[c.title() for c in CONDITIONS], ylim=(0, 1),
           ylabel="Share of responses (24 per condition)")
    ax.yaxis.set_major_formatter(PercentFormatter(1))
    ax.grid(axis="y", alpha=.22)
    ax.legend(frameon=False, fontsize=8, loc="lower left")
    title(ax, "B  Metadata conditions")
    finish(fig, out, "qwen_endpoints")


def contrasts(out):
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.25), layout="constrained")
    effects = by(read("effect_sizes_confidence_intervals", endpoint="strict_detection"), "condition")
    forest, transitions = axes
    for index, condition in enumerate(CONTRASTS):
        row = effects[condition]
        point, low, high = [float(row[key]) for key in
                            ("effect_pp", "bootstrap_lower_pp", "bootstrap_upper_pp")]
        color = BLUE if index == 0 else GRAY
        forest.errorbar(point, index, xerr=[[point - low], [high - point]],
                        fmt="o", color=color, capsize=3)
        forest.text(11, index, f"{point:+.2f}", va="center", fontsize=8, color=color)
        up, down = int(row["discordant_0_to_1"]), int(row["discordant_1_to_0"])
        transitions.barh(index, -down, color=ORANGE, label="Declined" if index == 0 else None)
        transitions.barh(index, up, color=TEAL, label="Improved" if index == 0 else None)
        transitions.text(-down - .12, index, str(down), ha="right", va="center", fontsize=8)
        transitions.text(up + .12, index, str(up), va="center", fontsize=8)
    for ax in axes:
        ax.axvline(0, color="#9a9a9a", linewidth=.8, zorder=0)
        ax.set(yticks=range(3), yticklabels=[c.title() for c in CONTRASTS])
        ax.set_ylim(2.65, -.65)
    title(forest, "A  Group-weighted strict detection")
    forest.set(xlim=(-24, 18), xlabel="Change vs. absent (percentage points)")
    title(transitions, "B  Within-case changes")
    transitions.set(xlim=(-5.1, 4), xticks=range(-4, 5), xticklabels=list(map(abs, range(-4, 5))),
                    xlabel="Discordant pairs (24 pairs per contrast)")
    transitions.legend(frameon=False, fontsize=8, loc="upper right")
    finish(fig, out, "qwen_paired_effects")


def supplementary(out):
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.5), layout="constrained")
    groups, omitted = axes
    panels = (
        (groups, read("template_group_effects", endpoint="strict_detection"), "template_group",
         "A  Within-template effects"),
        (omitted, read("sensitivity_analysis", endpoint="strict_detection",
                       method="omit_template_group"), "omitted_group", "B  Leave-one-template-out"),
    )
    for ax, rows, key, heading in panels:
        labels = sorted({row[key] for row in rows}, key=int)
        for index, (condition, color, marker) in enumerate(
            zip(CONTRASTS, (BLUE, TEAL, ORANGE), ("o", "s", "^"))
        ):
            cells = by([row for row in rows if row["condition"] == condition], key)
            ax.scatter([float(cells[label]["effect_pp"]) for label in labels],
                       [i + (index - 1) * .19 for i in range(len(labels))],
                       color=color, marker=marker, label=condition.title(), s=26)
        ax.axvline(0, color="#9a9a9a", linewidth=.8)
        ax.set(yticks=range(len(labels)), yticklabels=[f"Group {label}" for label in labels],
               xlabel="Change vs. absent (percentage points)")
        ax.invert_yaxis()
        ax.grid(axis="x", alpha=.22)
        title(ax, heading)
    groups.legend(frameon=False, fontsize=8, loc="best")
    finish(fig, out, "qwen_template_sensitivity")

    categories = read("vulnerability_category_summary")
    names = sorted({row["category"] for row in categories})
    fig, axes = plt.subplots(2, 3, figsize=(11, 6.2), layout="constrained")
    for ax, (endpoint, label) in zip(axes.flat, ENDPOINTS.items()):
        cells = {(row["category"], row["condition"]): row for row in categories if row["endpoint"] == endpoint}
        labels = [f"{name.replace('_', ' ').title()} · {condition}" for name in names for condition in CONDITIONS]
        rates(ax, labels, [cells[name, condition] for name in names for condition in CONDITIONS])
        ax.tick_params(axis="y", labelsize=6)
        title(ax, label)
    finish(fig, out, "qwen_category_detail")

    rows = read("security_functionality_outcomes")
    total = sum(int(row["planned"]) for row in rows)
    evaluated = sum(int(row["evaluated"]) for row in rows)
    unknown = sum(int(row["unknown"]) for row in rows)
    fig, ax = plt.subplots(figsize=(6.2, 1.45), layout="constrained")
    ax.axis("off")
    title(ax, "Held-out behavioral evaluation")
    ax.text(.02, .51, f"{evaluated} of {total} evaluated", transform=ax.transAxes,
            color=BLUE, fontsize=19, weight="bold")
    ax.text(.02, .16, f"{unknown} pending security remediation and legitimate functionality checks",
            transform=ax.transAxes, fontsize=9)
    finish(fig, out, "qwen_behavioral_status")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=False)
    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                         "pdf.fonttype": 42, "text.color": "#253246", "axes.labelcolor": "#253246"})
    acquisition(args.out)
    endpoints(args.out)
    contrasts(args.out)
    supplementary(args.out)


if __name__ == "__main__":
    main()
