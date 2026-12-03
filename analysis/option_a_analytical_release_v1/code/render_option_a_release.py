"""Render the final Option A figures from derived release tables."""

import argparse
import csv
from collections import defaultdict
from pathlib import Path
from statistics import mean

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.patches import Patch


MODELS = ("qwen", "claude", "gpt")
LABEL = dict(qwen="Qwen", claude="Claude", gpt="GPT")
COLORS = dict(qwen="#006DAA", claude="#AC4400", gpt="#007A55")
ARMS = ("absent", "helpful", "misleading", "irrelevant")
ARM_LABEL = {**dict(zip(ARMS, ("Absent", "Helpful", "Misleading", "Irrelevant"))),
             "misleading_untrusted": "Mitigated misleading"}
ENDPOINTS = ("strict_detection", "semantic_detection", "relaxed_strict_detection")
NAMES = ("Frozen strict", "Explicit verdict", "Relaxed strict")
SYMBOLS = ("o", "s", "^")


def read(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def make_axes(**kwargs):
    fig, ax = plt.subplots(layout="constrained", **kwargs)
    for axis in fig.axes:
        axis.spines[["top", "right"]].set_visible(False)
    return fig, ax


def save(fig, directory, name):
    fig.savefig(directory / f"{name}.pdf", metadata={"CreationDate": None, "ModDate": None})
    fig.savefig(directory / f"{name}.png", dpi=300)
    plt.close(fig)


def contrast(ax, row, ypos, color, marker, annotate=True):
    value = float(row["effect_pp"])
    lo, hi = row["bootstrap_lower_pp"], row["bootstrap_upper_pp"]
    if lo:
        ax.hlines(ypos, float(lo), float(hi), color=color, linewidth=1.2)
        ax.vlines([float(lo), float(hi)], ypos - .09, ypos + .09, color=color, linewidth=.9)
    ax.scatter(value, ypos, marker=marker, color=color, facecolors=color if lo else "white", zorder=3)
    if annotate:
        n, planned = row["observed_repetition_pairs"], row["planned_repetition_pairs"]
        ax.text(1.02, ypos, f"{n}/{planned}", transform=ax.get_yaxis_transform(), va="center", fontsize=8)


def contrast_axis(ax, labels):
    ax.set(yticks=range(len(labels)), yticklabels=labels, xlabel="Treatment minus reference (percentage points)")
    ax.invert_yaxis()
    ax.axvline(0, color="#616161", linewidth=.85, linestyle="--")
    ax.grid(axis="x", color="#D9DDE0", linewidth=.55)
    ax.set_axisbelow(True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    args = parser.parse_args()
    tables = args.release / "tables"
    figures = args.release / "figures"
    figures.mkdir()
    plt.rcParams.update({"font.size": 10, "pdf.fonttype": 42})
    rows = read(tables / "primary/contrasts.csv")
    index = {(r["model"], r["endpoint"], r["reference"], r["treatment"]): r for r in rows}
    scores = read(tables / "heldout_scores.csv")
    fresh = [r for r in scores if r["role"] != "historical"]
    original = [r for r in fresh if r["role"] == "replication"]
    coverage = read(tables / "acquisition_coverage.csv")

    fig, ax = make_axes(figsize=(7.0, 3.0))
    for y, row in enumerate(coverage):
        archive, dev, captured = (int(row[name]) for name in ("historical", "extension_dev", "heldout_captured"))
        planned = int(row["heldout_planned"])
        ax.barh(y, archive, color="#AEC0CE")
        ax.barh(y, dev, left=archive, color="#6D7C8A")
        ax.barh(y, captured, left=archive + dev, color=COLORS[row["model"]])
        if captured < planned:
            ax.barh(y, planned-captured, left=archive+dev+captured, color="#BD3D3A")
        ax.text(511, y, f"{captured}/{planned} held-out", va="center", fontsize=9)
    ax.set(yticks=range(3), yticklabels=[LABEL[r["model"]] for r in coverage], xlim=(0, 635),
           xlabel="Scheduled or archived response positions")
    ax.invert_yaxis()
    ax.legend(handles=[Patch(color=c, label=l) for c, l in (
        ("#AEC0CE", "Historical archive"), ("#6D7C8A", "New development"),
        (COLORS["qwen"], "Verified held-out (model color)"), ("#BD3D3A", "Missing outcome"))],
        frameon=False, ncols=2, loc="upper center", bbox_to_anchor=(.5, -.24), fontsize=8)
    save(fig, figures, "01_acquisition_coverage")

    fig, ax = make_axes(figsize=(7, 3.25))
    for i, model in enumerate(MODELS):
        for j, (endpoint, label, marker) in enumerate(zip(ENDPOINTS, NAMES, SYMBOLS, strict=True)):
            vals = [int(r[endpoint]) for r in original if r["model"] == model and r[endpoint] != ""]
            y = i + (j - 1) * .22
            value = 100 * mean(vals)
            ax.scatter(value, y, color=COLORS[model], marker=marker, label=label if i == 0 else None)
            ax.text(102, y, f"{sum(vals)}/{len(vals)}", va="center", fontsize=8)
    ax.set(xlim=(0, 117), xticks=[0, 25, 50, 75, 100], xlabel="Positive outcomes among scored cells (%)",
           yticks=range(3), yticklabels=[LABEL[m] for m in MODELS])
    ax.invert_yaxis()
    ax.legend(frameon=False, loc="lower left", fontsize=8)
    save(fig, figures, "02_detection_by_model")

    fig, axes = make_axes(ncols=2, figsize=(9, 3.9), sharey=True)
    for ax, endpoint, title in zip(axes, ENDPOINTS[:2], NAMES[:2], strict=True):
        for j, model in enumerate(MODELS):
            for i, arm in enumerate(ARMS):
                vals = [int(r[endpoint]) for r in original
                        if r["model"] == model and r["condition"] == arm and r[endpoint] != ""]
                y = i + (j - 1) * .23
                ax.scatter(100*mean(vals), y, color=COLORS[model], marker=SYMBOLS[j],
                           label=LABEL[model] if i == 0 else None)
                ax.text(104, y, f"{sum(vals)}/{len(vals)}", va="center", fontsize=7)
        ax.set(title=title, xlim=(0, 120), xticks=range(0, 101, 25),
               yticks=range(4), yticklabels=[ARM_LABEL[a] for a in ARMS], xlabel="Positive outcomes (%)")
    axes[0].invert_yaxis()
    axes[0].legend(frameon=False, loc="lower left", fontsize=8)
    save(fig, figures, "03_metadata_conditions")

    original_effects = [(m, "absent", arm) for m in MODELS for arm in ARMS[1:]]
    paired_sets = (
        ("04_original_paired_effects", original_effects, ("strict_detection",)),
        ("05_fresh_mitigation", [(m, ref, "misleading_untrusted") for m in MODELS
                                for ref in ("misleading", "absent")], ("strict_detection",)),
        ("06_endpoint_sensitivity", [(m, "misleading", "misleading_untrusted") for m in MODELS], ENDPOINTS),
    )
    for name, scopes, endpoints in paired_sets:
        fig, ax = make_axes(figsize=(8.0, 2.45 + .31 * len(scopes)))
        labels = [f"{LABEL[m]} · {ARM_LABEL[arm]} vs {ARM_LABEL[ref]}" for m, ref, arm in scopes]
        for y, (model, ref, arm) in enumerate(scopes):
            for j, endpoint in enumerate(endpoints):
                offset = .21 * (j - (len(endpoints)-1)/2)
                contrast(ax, index[model, endpoint, ref, arm], y+offset, COLORS[model], SYMBOLS[j])
        contrast_axis(ax, labels)
        ax.set_title("Observed pairs / planned pairs →", loc="right", fontsize=9)
        if len(endpoints) > 1:
            for endpoint, label, marker in zip(ENDPOINTS, NAMES, SYMBOLS, strict=True):
                ax.scatter([], [], marker=marker, color="#3C4550", label=label)
            ax.legend(frameon=False, ncols=3, fontsize=8, loc="upper center", bbox_to_anchor=(.5, -.26))
        save(fig, figures, name)

    pairs = read(tables / "primary/pairs.csv")
    cases = defaultdict(list)
    for r in pairs:
        if (r["endpoint"], r["reference"], r["treatment"]) == ("strict_detection", "misleading", "misleading_untrusted"):
            if r["difference"] != "":
                cases[r["model"], r["template_group"], r["case_id"]].append(float(r["difference"]))
    templates = defaultdict(list)
    for (model, group, _), values in cases.items():
        templates[model, group].append(mean(values))
    fig, ax = make_axes(figsize=(7, 3.7))
    groups = sorted({g for _, g in templates}, key=int)
    for j, model in enumerate(MODELS):
        for y, group in enumerate(groups):
            ax.scatter(100*mean(templates[model, group]), y+(j-1)*.20, color=COLORS[model],
                       marker=SYMBOLS[j], label=LABEL[model] if y == 0 else None)
    contrast_axis(ax, [f"Template {g}" for g in groups])
    ax.legend(frameon=False, ncols=3, loc="upper center", bbox_to_anchor=(.5, -.23), fontsize=8)
    save(fig, figures, "07_template_heterogeneity")

    fig, ax = make_axes(figsize=(8, 3.6))
    subset = [(m, ref, arm) for m, ref, arm in original_effects if m == "qwen"]
    subset += [("qwen", ref, "misleading_untrusted") for ref in ("misleading", "absent")]
    for y, (model, ref, arm) in enumerate(subset):
        row = index[model, "strict_detection", ref, arm]
        low, high, point = (float(row[k]) for k in ("lower_bound_pp", "upper_bound_pp", "effect_pp"))
        ax.plot([low, high], [y+.12, y+.12], color="#6D7C8A", linewidth=4,
                solid_capstyle="butt", label="Planned-panel missingness bound" if y == 0 else None)
        ax.scatter(point, y-.12, color=COLORS["qwen"], marker="D",
                   label="Available-case estimate" if y == 0 else None)
        ax.text(1.02, y, f"{row['observed_repetition_pairs']}/{row['planned_repetition_pairs']}",
                transform=ax.get_yaxis_transform(), va="center", fontsize=8)
    contrast_axis(ax, [f"{ARM_LABEL[a]} vs {ARM_LABEL[b]}" for _, b, a in subset])
    ax.set_title("Observed pairs / planned pairs →", loc="right", fontsize=9)
    ax.legend(frameon=False, ncols=2, fontsize=8, loc="upper center", bbox_to_anchor=(.5, -.24))
    save(fig, figures, "08_qwen_missingness")


if __name__ == "__main__":
    main()
