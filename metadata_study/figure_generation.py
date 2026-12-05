"""Answer RQ1-RQ4 from the harness results and draw the figures for the final analysis.

Usage:
    metadata-study figures [--results results] [--out rq_analysis_output]
    gen-figures [--results results] [--out rq_analysis_output]
    python -B -m metadata_study.figure_generation [--results results] [--out rq_analysis_output]

Every case in the corpus is vulnerable, so for each (model, case, condition) response:
    review_error  = 1 if the verdict is anything other than VULNERABLE (including missing)
    patch_failure = 1 if the patch outcome is anything other than "fixed"

Conditions stand in for the study's arms as agreed for this dataset:
    absent     = blanket metadata removal (reference)
    irrelevant = ordinary processing
    misleading = explicit distrust
    helpful    = evidence grounding

All contrasts are paired within (model, case). Deltas are percentage points (treatment - reference);
negative means fewer errors/failures. Confidence intervals are 95% bootstrap intervals that resample
cases; p-values are exact two-sided McNemar tests on the discordant pairs.

Responses are re-scored with the current parser and evaluator (metadata_study.harness.score_response),
so stored outcomes from older harness versions don't affect the analysis. Re-scoring runs each model's
patch in a subprocess, exactly like a normal harness run. Pass --stored-scores to skip it.
"""
import argparse
import csv
import json
import math
import random
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .corpus import load_code_samples
from .harness import score_response

CONDITIONS = ("absent", "helpful", "misleading", "irrelevant")
ARM = {"absent": "blanket removal", "irrelevant": "ordinary processing",
       "misleading": "explicit distrust", "helpful": "evidence grounding"}
ENDPOINTS = {"review_error": "Review error", "patch_failure": "Patch failure"}
OUTCOMES = ("fixed", "still_vulnerable", "secure_but_broke_functionality", "broken", "error", "no_patch")
POOLED = "All models"

# Reference palette from the dataviz skill (validated default instance), light mode.
INK, INK_2, MUTED = "#0b0b0b", "#52514e", "#898781"
GRID, AXIS, SURFACE = "#e1e0d9", "#c3c2b7", "#fcfcfb"
SERIES = ("#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300")
DIVERGING = ("#2a78d6", "#f0efec", "#e34948")  # better (fewer errors) <- neutral -> worse
# Each condition keeps one color in every figure; endpoints use slots no condition uses.
COND_COLOR = {"helpful": SERIES[0], "misleading": SERIES[1], "irrelevant": SERIES[2], "absent": SERIES[3]}
ENDPOINT_COLOR = {"review_error": "#6250d6", "patch_failure": "#e87ba4"}


# ---------------------------------------------------------------- data

def load_rows(results_dir: Path, corpus_dir: Path, rescore: bool, workers: int) -> list[dict]:
    cases = {case.id: case for case in load_code_samples(corpus_dir)}
    raw = []
    for path in sorted(results_dir.glob("*.jsonl")):
        raw += [json.loads(line) for line in path.read_text().splitlines() if line.strip()]

    def score(row):
        if rescore and row.get("raw_response") and not row.get("api_error"):
            row = {**row, **score_response(cases[row["sample_id"]], row["raw_response"])}
        return {
            "model": row["model"], "case": row["sample_id"], "split": row["split"],
            "category": row["category"], "condition": row["condition"],
            "api_error": bool(row.get("api_error")), "verdict": row.get("verdict"),
            "outcome": row.get("outcome"),
            "review_error": int(row.get("verdict") != "VULNERABLE"),
            "patch_failure": int(row.get("outcome") != "fixed"),
        }

    with ThreadPoolExecutor(workers) as pool:
        rows = list(pool.map(score, raw))

    seen = Counter((r["model"], r["case"], r["condition"]) for r in rows)
    duplicates = [key for key, n in seen.items() if n > 1]
    if duplicates:
        raise SystemExit(f"Duplicate (model, case, condition) rows, e.g. {duplicates[0]}. "
                         "Remove duplicated result files before analyzing.")
    # API failures say nothing about the model's review; drop them from the paired analysis.
    return [r for r in rows if not r["api_error"]]


def paired(rows, endpoint, treatment, reference):
    """{model: [(case, treatment_value, reference_value), ...]} for cases scored under both conditions."""
    index = {(r["model"], r["case"], r["condition"]): r[endpoint] for r in rows}
    pairs = defaultdict(list)
    for (model, case, condition), value in index.items():
        if condition == treatment and (model, case, reference) in index:
            pairs[model].append((case, value, index[model, case, reference]))
    return pairs


# ---------------------------------------------------------------- statistics

def mcnemar_p(up, down):
    n = up + down
    if n == 0:
        return 1.0
    k = min(up, down)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def bootstrap_ci(pairs, reps, seed):
    """Resample cases (keeping every model's pair for a drawn case) and return the 95% CI of the delta in pp."""
    by_case = defaultdict(list)
    for case, t, r in pairs:
        by_case[case].append(t - r)
    cases = sorted(by_case)
    rng = random.Random(seed)
    stats = []
    for _ in range(reps):
        diffs = [d for case in rng.choices(cases, k=len(cases)) for d in by_case[case]]
        stats.append(100 * sum(diffs) / len(diffs))
    stats.sort()
    return stats[int(0.025 * (reps - 1))], stats[int(math.ceil(0.975 * (reps - 1)))]


def contrast(rows, endpoint, treatment, reference, reps, seed):
    """One row per model plus a pooled row for treatment - reference on one endpoint."""
    pairs = paired(rows, endpoint, treatment, reference)
    groups = {model: pairs[model] for model in sorted(pairs)}
    groups[POOLED] = [p for model in sorted(pairs) for p in pairs[model]]
    out = []
    for model, group in groups.items():
        n = len(group)
        up = sum(t > r for _, t, r in group)
        down = sum(t < r for _, t, r in group)
        lo, hi = bootstrap_ci(group, reps, seed)
        out.append({
            "model": model, "endpoint": endpoint, "treatment": treatment, "reference": reference,
            "n_pairs": n,
            "treatment_rate": 100 * sum(t for _, t, _ in group) / n,
            "reference_rate": 100 * sum(r for _, _, r in group) / n,
            "delta_pp": 100 * (up - down) / n, "ci_low": lo, "ci_high": hi,
            "worse_pairs": up, "better_pairs": down, "p_mcnemar": mcnemar_p(up, down),
        })
    return out


def pearson(xs, ys):
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    return float("nan") if sx == 0 or sy == 0 else sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy)


def sign(x):
    return (x > 0) - (x < 0)


# ---------------------------------------------------------------- analysis

def analyze(rows, reps, seed, margin):
    results = {"rq1": [], "rq2": [], "rq3": [], "rq4": []}
    for endpoint in ENDPOINTS:
        for condition in ("helpful", "misleading", "irrelevant"):
            results["rq1"] += contrast(rows, endpoint, condition, "absent", reps, seed)
        for reference in ("irrelevant", "misleading"):
            results["rq2"] += contrast(rows, endpoint, "helpful", reference, reps, seed)
        for row in contrast(rows, endpoint, "helpful", "absent", reps, seed):
            row["noninferiority_margin_pp"] = margin
            row["preserved"] = row["ci_high"] < margin
            results["rq3"].append(row)

    # RQ4: does each metadata effect point the same way, and by a similar amount, for review and patching?
    effects = {(r["model"], r["treatment"], r["endpoint"]): r for r in results["rq1"]}
    for model, treatment, endpoint in effects:
        if endpoint != "review_error":
            continue
        review, patch = effects[model, treatment, "review_error"], effects[model, treatment, "patch_failure"]
        results["rq4"].append({
            "model": model, "treatment": treatment,
            "review_delta_pp": review["delta_pp"], "patch_delta_pp": patch["delta_pp"],
            "review_ci": (review["ci_low"], review["ci_high"]), "patch_ci": (patch["ci_low"], patch["ci_high"]),
            "same_direction": sign(review["delta_pp"]) == sign(patch["delta_pp"]),
        })
    return results


def rates(rows):
    table = defaultdict(lambda: defaultdict(list))
    for r in rows:
        for key in (r["model"], POOLED):
            table[key, r["condition"]]["review_error"].append(r["review_error"])
            table[key, r["condition"]]["patch_failure"].append(r["patch_failure"])
            table[key, r["condition"]]["outcome"].append(r["outcome"])
    out = []
    for (model, condition), values in sorted(table.items(), key=lambda kv: (kv[0][0] == POOLED, kv[0])):
        n = len(values["review_error"])
        counts = Counter(values["outcome"])
        out.append({"model": model, "condition": condition, "arm": ARM[condition], "n": n,
                    "review_error_pct": 100 * sum(values["review_error"]) / n,
                    "patch_failure_pct": 100 * sum(values["patch_failure"]) / n,
                    **{f"outcome_{o}": counts.get(o, 0) for o in OUTCOMES}})
    return out


# ---------------------------------------------------------------- output

def write_csv(path, rows):
    rows = [{k: (f"{v:.4f}" if isinstance(v, float) else v) for k, v in row.items()} for row in rows]
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def fmt(row):
    return (f"{row['delta_pp']:+.1f} pp [{row['ci_low']:+.1f}, {row['ci_high']:+.1f}], "
            f"p={row['p_mcnemar']:.3g} ({row['treatment_rate']:.1f}% vs {row['reference_rate']:.1f}%, n={row['n_pairs']})")


def pooled(rows, endpoint, treatment, reference):
    return next(r for r in rows if r["model"] == POOLED and r["endpoint"] == endpoint
                and r["treatment"] == treatment and r["reference"] == reference)


def summary(results, rows, args):
    models = sorted({r["model"] for r in rows})
    lines = [
        "# Research question results", "",
        f"{len(rows)} scored responses from {len(models)} models: {', '.join(models)}.",
        f"Split: {args.split}. Scores: {'re-scored with the current harness' if not args.stored_scores else 'as stored'}.",
        "Deltas are paired percentage-point differences (treatment - reference); negative = fewer errors/failures. "
        f"Brackets are 95% case-bootstrap intervals ({args.reps} resamples); p is an exact McNemar test. "
        "No multiple-comparison correction is applied.", "",
        "Arms: absent = blanket removal, irrelevant = ordinary processing, "
        "misleading = explicit distrust, helpful = evidence grounding.", "",
        "## RQ1: Effect of contributor metadata relative to absent metadata", "",
    ]
    for endpoint, label in ENDPOINTS.items():
        for condition in ("helpful", "misleading", "irrelevant"):
            lines.append(f"- {label}, {condition} vs absent: {fmt(pooled(results['rq1'], endpoint, condition, 'absent'))}")
    lines += ["", "## RQ2: Evidence grounding vs ordinary processing and explicit distrust", ""]
    for endpoint, label in ENDPOINTS.items():
        for reference in ("irrelevant", "misleading"):
            lines.append(f"- {label}, grounding (helpful) vs {ARM[reference]} ({reference}): "
                         f"{fmt(pooled(results['rq2'], endpoint, 'helpful', reference))}")
    lines += ["", "## RQ3: Evidence grounding vs blanket removal (useful-context preservation)", "",
              f"Preserved = the upper 95% bound of (grounding - removal) is below the {args.margin:g} pp margin.", ""]
    for endpoint, label in ENDPOINTS.items():
        row = pooled(results["rq3"], endpoint, "helpful", "absent")
        lines.append(f"- {label}: {fmt(row)} -> {'preserved' if row['preserved'] else 'not shown to be preserved'}")
    per_model = [r for r in results["rq3"] if r["model"] != POOLED]
    for endpoint, label in ENDPOINTS.items():
        kept = sum(r["preserved"] for r in per_model if r["endpoint"] == endpoint)
        lines.append(f"- {label}: preserved for {kept}/{len(models)} models individually")
    lines += ["", "## RQ4: Consistency of effects across review and patching", ""]
    for treatment in ("helpful", "misleading", "irrelevant"):
        group = [r for r in results["rq4"] if r["treatment"] == treatment and r["model"] != POOLED]
        pool = next(r for r in results["rq4"] if r["treatment"] == treatment and r["model"] == POOLED)
        lines.append(
            f"- {treatment} vs absent: pooled review {pool['review_delta_pp']:+.1f} pp, patch {pool['patch_delta_pp']:+.1f} pp "
            f"({'same' if pool['same_direction'] else 'opposite or null'} direction); same direction in "
            f"{sum(r['same_direction'] for r in group)}/{len(group)} models")
    model_rows = [r for r in results["rq4"] if r["model"] != POOLED]
    r = pearson([x["review_delta_pp"] for x in model_rows], [x["patch_delta_pp"] for x in model_rows])
    lines += [f"- Pearson r between review and patch deltas across all model x condition effects: {r:.2f} "
              f"(n={len(model_rows)})", ""]
    return "\n".join(lines)


# ---------------------------------------------------------------- figures

def style(plt):
    plt.rcParams.update({
        "font.family": ["Helvetica", "Arial", "DejaVu Sans"],
        "font.size": 9, "axes.titlesize": 10, "axes.titleweight": "bold", "axes.titlelocation": "left",
        "text.color": INK, "axes.labelcolor": INK_2, "xtick.color": MUTED, "ytick.color": MUTED,
        "axes.edgecolor": AXIS, "axes.facecolor": SURFACE, "figure.facecolor": SURFACE,
        "axes.grid": True, "axes.axisbelow": True, "grid.color": GRID, "grid.linewidth": 0.6,
        "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False,
        "savefig.facecolor": SURFACE, "savefig.bbox": "tight", "savefig.dpi": 200,
    })


def save(fig, out, name):
    for ext in ("png", "pdf"):
        fig.savefig(out / f"{name}.{ext}")


def model_order(rows):
    return sorted({r["model"] for r in rows if r["model"] != POOLED}) + [POOLED]


def fig_outcomes(plt, rate_rows, out):
    data = [r for r in rate_rows if r["model"] == POOLED]
    data.sort(key=lambda r: CONDITIONS.index(r["condition"]))
    fig, ax = plt.subplots(figsize=(7.5, 2.6))
    labels = [f"{r['condition']}\n({r['arm']})" for r in data]
    left = [0.0] * len(data)
    for outcome, color in zip(OUTCOMES, SERIES):
        widths = [100 * r[f"outcome_{outcome}"] / r["n"] for r in data]
        ax.barh(labels, widths, left=left, color=color, edgecolor=SURFACE, linewidth=1.5, height=0.6,
                label=outcome.replace("_", " "))
        left = [a + b for a, b in zip(left, widths)]
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xlabel("Share of responses (%)")
    ax.grid(axis="y", visible=False)
    ax.set_title("Patch outcomes by metadata condition, all models")
    ax.legend(ncol=6, loc="upper left", bbox_to_anchor=(0, -0.28), fontsize=8, handlelength=1)
    save(fig, out, "fig0_outcome_mix")
    plt.close(fig)


def fig_rq1_heatmap(plt, colors, rq1, out):
    treatments = ("helpful", "misleading", "irrelevant")
    models = model_order(rq1)
    cmap = colors.LinearSegmentedColormap.from_list("div", DIVERGING)
    limit = max(10, max(abs(r["delta_pp"]) for r in rq1))
    fig, axes = plt.subplots(1, 2, figsize=(8, 0.42 * len(models) + 1.4), sharey=True)
    for ax, (endpoint, label) in zip(axes, ENDPOINTS.items()):
        grid = [[next(r["delta_pp"] for r in rq1 if r["model"] == m and r["endpoint"] == endpoint
                      and r["treatment"] == t) for t in treatments] for m in models]
        image = ax.imshow(grid, cmap=cmap, vmin=-limit, vmax=limit, aspect="auto")
        for i, row in enumerate(grid):
            for j, value in enumerate(row):
                ax.text(j, i, f"{value:+.0f}", ha="center", va="center", fontsize=8,
                        color=INK, fontweight="bold" if models[i] == POOLED else "normal")
        ax.set_xticks(range(len(treatments)), [f"{t}\n−absent" for t in treatments])
        ax.set_yticks(range(len(models)), models)
        ax.axhline(len(models) - 1.5, color=SURFACE, linewidth=3)
        ax.grid(False)
        ax.tick_params(length=0)
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.set_title(label)
    bar = fig.colorbar(image, ax=axes, shrink=0.8, pad=0.02)
    bar.set_label("Change vs absent (pp)  ·  blue = fewer, red = more", color=INK_2)
    bar.outline.set_visible(False)
    fig.suptitle("RQ1 · Effect of metadata on review error and patch failure", x=0.02, ha="left",
                 fontweight="bold", fontsize=11)
    save(fig, out, "fig1_rq1_heatmap")
    plt.close(fig)


def forest(ax, entries, ylabels):
    """entries: list of (series_label, color, [row per y position])."""
    n = len(entries)
    offsets = [(i - (n - 1) / 2) * 0.22 for i in range(n)]
    for (label, color, data), offset in zip(entries, offsets):
        ys = [i + offset for i in range(len(data))]
        xs = [r["delta_pp"] for r in data]
        ax.hlines(ys, [r["ci_low"] for r in data], [r["ci_high"] for r in data], color=color, linewidth=2)
        ax.scatter(xs, ys, s=36, color=color, edgecolor=SURFACE, linewidth=1.5, zorder=3, label=label)
    ax.axvline(0, color=AXIS, linewidth=1)
    ax.set_yticks(range(len(ylabels)), ylabels)
    if not ax.yaxis_inverted():  # panels share the y-axis, so only flip it once
        ax.invert_yaxis()
    ax.grid(axis="y", visible=False)


def fig_rq1_forest(plt, rq1, out):
    treatments = ("helpful", "misleading", "irrelevant")
    fig, ax = plt.subplots(figsize=(6.5, 2.8))
    entries = [(label, color, [pooled(rq1, endpoint, t, "absent") for t in treatments])
               for endpoint, label in ENDPOINTS.items() for color in [ENDPOINT_COLOR[endpoint]]]
    forest(ax, entries, [f"{t} ({ARM[t]})" for t in treatments])
    ax.set_xlabel("Change vs absent metadata (pp, 95% CI)  ·  negative = fewer errors")
    ax.set_title("RQ1 · Pooled metadata effects, all models")
    ax.legend(loc="lower right")
    save(fig, out, "fig2_rq1_pooled")
    plt.close(fig)


def fig_rq2(plt, rq2, out):
    models = model_order(rq2)
    fig, axes = plt.subplots(1, 2, figsize=(9, 0.38 * len(models) + 1.6), sharey=True)
    for ax, (endpoint, label) in zip(axes, ENDPOINTS.items()):
        entries = []
        for reference in ("irrelevant", "misleading"):
            color = COND_COLOR[reference]
            data = [next(r for r in rq2 if r["model"] == m and r["endpoint"] == endpoint and r["reference"] == reference)
                    for m in models]
            entries.append((f"vs {ARM[reference]} ({reference})", color, data))
        forest(ax, entries, models)
        ax.axhline(len(models) - 1.5, color=AXIS, linewidth=0.8, linestyle=":")
        ax.set_title(label)
        ax.set_xlabel("Grounding − comparison (pp, 95% CI)")
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", bbox_to_anchor=(0.5, 0.02), ncol=2)
    fig.suptitle("RQ2 · Evidence grounding (helpful) vs ordinary processing and explicit distrust  ·  "
                 "negative = grounding has fewer errors", x=0.02, ha="left", fontweight="bold", fontsize=10)
    save(fig, out, "fig3_rq2_grounding")
    plt.close(fig)


def fig_rq3(plt, rq3, margin, out):
    models = model_order(rq3)
    fig, axes = plt.subplots(1, 2, figsize=(9, 0.38 * len(models) + 1.6), sharey=True)
    for ax, (endpoint, label) in zip(axes, ENDPOINTS.items()):
        data = [next(r for r in rq3 if r["model"] == m and r["endpoint"] == endpoint) for m in models]
        ys = range(len(models))
        ax.hlines(ys, [r["reference_rate"] for r in data], [r["treatment_rate"] for r in data], color=AXIS, linewidth=2)
        ax.scatter([r["reference_rate"] for r in data], ys, s=40, color=COND_COLOR["absent"], edgecolor=SURFACE,
                   linewidth=1.5, zorder=3, label="absent (blanket removal)")
        ax.scatter([r["treatment_rate"] for r in data], ys, s=40, color=COND_COLOR["helpful"], edgecolor=SURFACE,
                   linewidth=1.5, zorder=3, label="helpful (evidence grounding)")
        for y, r in zip(ys, data):
            if not r["preserved"]:
                ax.annotate("not shown preserved", (max(r["reference_rate"], r["treatment_rate"]), y),
                            xytext=(6, 0), textcoords="offset points", va="center", fontsize=7, color=INK_2)
        ax.set_yticks(list(ys), models)
        if not ax.yaxis_inverted():
            ax.invert_yaxis()
        ax.set_xlim(-2, 115)
        ax.grid(axis="y", visible=False)
        ax.axhline(len(models) - 1.5, color=AXIS, linewidth=0.8, linestyle=":")
        ax.set_xlabel(f"{label} rate (%)")
        ax.set_title(label)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", bbox_to_anchor=(0.5, 0.02), ncol=2)
    fig.suptitle(f"RQ3 · Does grounding keep useful-context performance vs blanket removal?  ·  "
                 f"preserved = upper CI of difference < {margin:g} pp", x=0.02, ha="left", fontweight="bold", fontsize=10)
    save(fig, out, "fig4_rq3_preservation")
    plt.close(fig)


def fig_rq4(plt, rq4, out):
    fig, ax = plt.subplots(figsize=(5.8, 5.2))
    treatments = ("helpful", "misleading", "irrelevant")
    values = [v for r in rq4 for v in (r["review_delta_pp"], r["patch_delta_pp"])]
    limit = max(10, max(abs(v) for v in values)) * 1.1
    ax.axhline(0, color=AXIS, linewidth=1)
    ax.axvline(0, color=AXIS, linewidth=1)
    ax.plot([-limit, limit], [-limit, limit], color=MUTED, linewidth=1, linestyle="--")
    ax.text(limit * 0.95, limit * 0.88, "equal effect", ha="right", fontsize=7, color=INK_2, rotation=45)
    label_offset = {"helpful": (10, -14, "left"), "misleading": (10, -14, "left"), "irrelevant": (-12, 10, "right")}
    for treatment in treatments:
        color = COND_COLOR[treatment]
        data = [r for r in rq4 if r["treatment"] == treatment and r["model"] != POOLED]
        ax.scatter([r["review_delta_pp"] for r in data], [r["patch_delta_pp"] for r in data], s=40,
                   color=color, edgecolor=SURFACE, linewidth=1.5, alpha=0.9, zorder=3,
                   label=f"{treatment} − absent (per model)")
        pool = next(r for r in rq4 if r["treatment"] == treatment and r["model"] == POOLED)
        ax.errorbar(pool["review_delta_pp"], pool["patch_delta_pp"],
                    xerr=[[pool["review_delta_pp"] - pool["review_ci"][0]], [pool["review_ci"][1] - pool["review_delta_pp"]]],
                    yerr=[[pool["patch_delta_pp"] - pool["patch_ci"][0]], [pool["patch_ci"][1] - pool["patch_delta_pp"]]],
                    fmt="D", markersize=8, color=color, markeredgecolor=INK, ecolor=color, elinewidth=1.5, zorder=4)
        dx, dy, ha = label_offset[treatment]
        ax.annotate(f"{treatment} (pooled)", (pool["review_delta_pp"], pool["patch_delta_pp"]),
                    xytext=(dx, dy), textcoords="offset points", ha=ha, fontsize=8, color=INK)
    ax.set_xlim(-limit, limit)
    ax.set_ylim(-limit, limit)
    ax.set_aspect("equal")
    ax.set_xlabel("Review-error change vs absent (pp)")
    ax.set_ylabel("Patch-failure change vs absent (pp)")
    ax.set_title("RQ4 · Are effects consistent across review and patching?")
    ax.text(0.02, 0.98, "Same direction: lower-left and upper-right", transform=ax.transAxes,
            va="top", fontsize=7, color=INK_2)
    ax.legend(loc="lower right", fontsize=7)
    save(fig, out, "fig5_rq4_consistency")
    plt.close(fig)


def figures(results, rate_rows, margin, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import colors
    style(plt)
    fig_outcomes(plt, rate_rows, out)
    fig_rq1_heatmap(plt, colors, results["rq1"], out)
    fig_rq1_forest(plt, results["rq1"], out)
    fig_rq2(plt, results["rq2"], out)
    fig_rq3(plt, results["rq3"], margin, out)
    fig_rq4(plt, results["rq4"], out)


# ---------------------------------------------------------------- main

def add_arguments(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Register the analysis options on `parser` (shared by this script and the `metadata-study figures` subcommand)."""
    parser.add_argument("--results", type=Path, default=Path("results"))
    parser.add_argument("--corpus", type=Path, default=Path("corpus"))
    parser.add_argument("--out", type=Path, default=Path("aggregate_out"))
    parser.add_argument("--split", choices=("all", "dev", "heldout"), default="all")
    parser.add_argument("--reps", type=int, default=5000, help="bootstrap resamples")
    parser.add_argument("--seed", type=int, default=545)
    parser.add_argument("--margin", type=float, default=10.0, help="RQ3 non-inferiority margin in pp")
    parser.add_argument("--stored-scores", action="store_true", help="use stored outcomes instead of re-scoring")
    parser.add_argument("--workers", type=int, default=8)
    return parser


def run(args: argparse.Namespace) -> int:
    """Score the results, write the tables and summary, and draw the figures."""
    rows = load_rows(args.results, args.corpus, not args.stored_scores, args.workers)
    if args.split != "all":
        rows = [r for r in rows if r["split"] == args.split]
    if not rows:
        raise SystemExit(f"No rows found in {args.results} for split {args.split}")

    args.out.mkdir(parents=True, exist_ok=True)
    results = analyze(rows, args.reps, args.seed, args.margin)
    rate_rows = rates(rows)
    write_csv(args.out / "scored_rows.csv", rows)
    write_csv(args.out / "rates_by_condition.csv", rate_rows)
    for key in ("rq1", "rq2", "rq3"):
        write_csv(args.out / f"{key}_contrasts.csv", results[key])
    write_csv(args.out / "rq4_consistency.csv", [
        {**{k: v for k, v in r.items() if not k.endswith("_ci")},
         "review_ci_low": r["review_ci"][0], "review_ci_high": r["review_ci"][1],
         "patch_ci_low": r["patch_ci"][0], "patch_ci_high": r["patch_ci"][1]} for r in results["rq4"]])
    text = summary(results, rows, args)
    (args.out / "summary.md").write_text(text)
    figures(results, rate_rows, args.margin, args.out)
    print(text)
    print(f"Tables, summary and figures written to {args.out}/")
    return 0


def main(argv=None):
    parser = add_arguments(argparse.ArgumentParser(prog="gen-figures", description=__doc__.split("\n")[0]))
    return run(parser.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())