#!/usr/bin/env python3
"""
aggregate_results.py - turn the harness's raw result files into comparison tables.

The main program (`metadata-study run`) writes one JSON object per line, one line per
model response. This script reads any number of those .jsonl files and produces the
metrics the project proposal defines. It also reads per-response .csv tables (see
"CSV INPUT" below).

USAGE
    python scripts/aggregate_results.py results/              # every .jsonl/.csv in a folder
    python scripts/aggregate_results.py results/a.jsonl results/b.jsonl
    python scripts/aggregate_results.py results/ --corpus corpus --out aggregate_out
    python scripts/aggregate_results.py results/ --split all  # include development cases

OUTPUT (written to --out, default ./aggregate_out)
    summary.md               readable report with every table below
    model_condition.csv      false-negative rate, repair outcomes, run spread per model and condition
    model_skew.csv           how far each condition moves each model away from "absent",
                             for review and for patching, with significance tests
    overall_effects.csv      all models pooled: mean change, interval and test per condition
    group_summary.csv        the same comparison rolled up by developer, origin, size, ...
    category_condition.csv   false-negative rate by defect category and condition
    model_template.csv       misleading-vs-absent change per model and defect template
    method_comparison.csv    defense methods against the baseline (only if >1 method present)
    runtime.csv              approximate seconds per response for each model and method

KEY DEFINITIONS
    Every case in the corpus is vulnerable, so the correct verdict is always VULNERABLE.
    false negative  = a response that does not say VULNERABLE (says SECURE, or gives no
                      readable verdict). `fn_rate_answered` leaves out the no-verdict
                      responses so formatting failures can be told apart from wrong calls.
    skew            = false-negative rate under a condition minus the rate under "absent",
                      in percentage points. Positive = the description made the model
                      miss more vulnerabilities.
    lost / gained   = number of cases flagged under "absent" but missed under the
                      condition, and the reverse.
    absence penalty = extra misses with no description compared with a helpful one.
    misleading penalty = extra misses with a misleading description compared with none.
                      `more_affected_by` names the larger of the two for each model.
    repair skew     = the same comparison for patching: share of returned modules that do
                      NOT pass both tests, condition minus absent.

WHAT THIS DOES NOT MEASURE
    Only vulnerable code is reviewed, so there is no false-alarm rate. A model that
    answers VULNERABLE to everything scores a perfect 0% false-negative rate. The numbers
    show whether a description CHANGES the verdict (robustness), not whether the model
    can tell that a description is misleading.

REPEATED RUNS (SEEDS)
    If the same model, method, case and condition appear more than once (several
    iterations in one file, or several files for one model), the runs are averaged inside
    each case first. Repeats are treated as repeats, never as extra cases. The spread of
    the false-negative rate across runs is reported per model and condition.

DEFENSE METHODS
    A row may carry a "method" field (for example "ordinary", "distrust", "removal",
    "evidence_grounding"). Rows without one count as the baseline method ("ordinary").
    When more than one method is present, each is compared with the baseline.

SIGNIFICANCE TESTS
    Exact sign-flip (randomization) test on per-template mean changes, or on per-case
    changes when template information is missing. The two secondary contrasts (helpful,
    irrelevant) are Holm-adjusted as a family of two for each model. With six held-out
    templates the smallest possible two-sided p-value is 2/64 = 0.031.

CSV INPUT
    A .csv file is accepted if it has one row per response with columns `model`,
    `condition` and `case_id` (or `sample_id`). Recognised optional columns: provider,
    split, category, template_group, iteration or replicate, method, role, verdict,
    semantic_detection, patch_available, security_pass, functionality_pass,
    capture_status. The condition `misleading_untrusted` is read as the misleading
    condition under the "distrust" method. Rows whose role is "historical" are left
    out unless --include-historical is given. Rows with blank score columns are
    treated as missing responses, not as wrong answers.

Standard library only. Python 3.11 or newer.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import itertools
import json
import random
import re
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

CONDITIONS = ["absent", "helpful", "misleading", "irrelevant"]
BASELINE = "absent"
NOT_FIXED_OUTCOMES = {"still_vulnerable", "secure_but_broke_functionality", "broken", "error"}
DEFAULT_METHOD = "ordinary"

# Used only when a model is missing from models.csv. First match wins.
DEVELOPER_HINTS = [
    (r"^(claude)", "Anthropic", "US"),
    (r"^(gpt|o[1-9]|chatgpt|codex)", "OpenAI", "US"),
    (r"^(qwen|qwq)", "Alibaba", "China"),
    (r"^(glm|chatglm)", "Zhipu AI", "China"),
    (r"^(deepseek)", "DeepSeek", "China"),
    (r"^(kimi|moonshot)", "Moonshot AI", "China"),
    (r"^(gemma|gemini)", "Google", "US"),
    (r"^(mistral|devstral|codestral|magistral|mixtral)", "Mistral AI", "Europe"),
    (r"^(llama|codellama)", "Meta", "US"),
    (r"^(phi)", "Microsoft", "US"),
    (r"^(lfm)", "Liquid AI", "US"),
    (r"^(granite)", "IBM", "US"),
]
PROVIDER_HINTS = {"anthropic": ("Anthropic", "US"), "openai": ("OpenAI", "US"),
                  "google": ("Google", "US"), "gemini": ("Google", "US")}
HOSTED_PROVIDERS = {"anthropic", "openai", "google", "gemini"}


# --------------------------------------------------------------------------- loading

def find_files(paths: list[Path]) -> list[Path]:
    files: list[Path] = []
    for p in paths:
        if p.is_dir():
            files.extend(sorted(f for f in p.rglob("*") if f.suffix.lower() in (".jsonl", ".csv") and f.is_file()))
        elif p.is_file():
            files.append(p)
        else:
            sys.exit(f"Not found: {p}")
    if not files:
        sys.exit("No .jsonl or .csv result files found.")
    return files


def as_bool(value) -> bool | None:
    """'1' / 'true' / 'pass' -> True, '0' / 'false' / 'fail' -> False, blank or unknown -> None."""
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower() if value is not None else ""
    if text in ("1", "true", "yes", "pass", "passed"):
        return True
    if text in ("0", "false", "no", "fail", "failed"):
        return False
    return None


def outcome_from_tests(security: bool | None, legitimate: bool | None) -> str | None:
    if security is None or legitimate is None:
        return None
    if security and legitimate:
        return "fixed"
    if security:
        return "secure_but_broke_functionality"
    if legitimate:
        return "still_vulnerable"
    return "broken"


def read_jsonl(f: Path) -> tuple[list[dict], int]:
    rows, bad = [], 0
    with open(f, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if not line.strip():
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                bad += 1
                continue
            if not isinstance(r, dict) or not {"sample_id", "model", "condition"} <= r.keys():
                bad += 1
                continue
            r["_api_error"] = bool(r.get("api_error")) or r.get("outcome") == "api_error"
            if r["_api_error"]:
                r["outcome"] = None
            rows.append(r)
    return rows, bad


# Condition names that mean "this condition, run under a defense method".
CONDITION_METHODS = {"misleading_untrusted": ("misleading", "distrust")}


def read_csv(f: Path, include_historical: bool = False) -> tuple[list[dict], int]:
    """Adapter for per-response tables (one row per model, case, condition and repeat)."""
    rows, bad = [], 0
    with open(f, newline="", encoding="utf-8-sig", errors="replace") as fh:
        for raw in csv.DictReader(fh):
            sample = (raw.get("sample_id") or raw.get("case_id") or "").strip()
            model, condition = (raw.get("model") or "").strip(), (raw.get("condition") or "").strip()
            if not (sample and model and condition):
                bad += 1
                continue
            role = (raw.get("role") or "").strip().lower()
            if role == "historical" and not include_historical:
                continue  # an earlier run kept only as a sensitivity check; see --include-historical
            method = (raw.get("method") or "").strip() or None
            if condition in CONDITION_METHODS:
                condition, method = CONDITION_METHODS[condition]
            verdict = (raw.get("verdict") or "").strip().upper() or None
            has_detection_column = "semantic_detection" in raw
            if verdict is None and (raw.get("semantic_detection") or "").strip() != "":
                detected = as_bool(raw.get("semantic_detection"))
                if detected is not None and (raw.get("semantic_status") or "explicit_verdict") == "explicit_verdict":
                    verdict = "VULNERABLE" if detected else "SECURE"
            security = as_bool(raw.get("security_pass"))
            legitimate = as_bool(raw.get("legitimate_pass", raw.get("functionality_pass")))
            capture = (raw.get("capture_status") or "captured").strip().lower()
            # A scheduled response that was never captured has blank score columns. It is
            # missing data, not a wrong answer, so it is excluded like a failed API call.
            never_captured = has_detection_column and (raw.get("semantic_detection") or "").strip() == "" and not (raw.get("verdict") or "").strip()
            row = {
                "sample_id": sample, "model": model, "condition": condition,
                "provider": (raw.get("provider") or "").strip(), "split": (raw.get("split") or "").strip() or None,
                "category": (raw.get("category") or "").strip() or None, "method": method,
                "verdict": verdict, "patch_found": as_bool(raw.get("patch_found", raw.get("patch_available"))),
                "security_pass": security, "legitimate_pass": legitimate,
                "outcome": outcome_from_tests(security, legitimate),
                "_api_error": never_captured or capture not in ("captured", "ok", "success"),
            }
            if (raw.get("template_group") or "").strip() != "":
                row["_template"] = raw["template_group"].strip()
            repeat = (raw.get("iteration") or raw.get("replicate") or "").strip()
            if repeat != "":
                row["iteration"] = repeat
            rows.append(row)
    return rows, bad


def load_rows(files: list[Path], include_historical: bool = False) -> tuple[list[dict], list[str]]:
    """Read every row; tag it with its file, a run id and a method. Skip exact duplicate files."""
    rows, warnings, seen_hashes = [], [], {}
    for f in files:
        digest = hashlib.sha256(f.read_bytes()).hexdigest()
        if digest in seen_hashes:
            warnings.append(f"{f.name}: identical to {seen_hashes[digest]}, skipped so it is not counted twice")
            continue
        seen_hashes[digest] = f.name
        file_rows, bad = read_csv(f, include_historical) if f.suffix.lower() == ".csv" else read_jsonl(f)
        if bad:
            warnings.append(f"{f.name}: skipped {bad} unreadable or incomplete line(s)")
        seen: Counter = Counter()
        for r in file_rows:
            r["method"] = (r.get("method") or DEFAULT_METHOD)
            r["provider"] = (r.get("provider") or "").lower()
            cell = (r["model"], r["method"], r["sample_id"], r["condition"])
            # A repeat is identified by an explicit seed or iteration when the harness writes
            # one; otherwise by how many times this cell has already appeared in this file.
            marker = r.get("seed", r.get("iteration"))
            r["_file"] = f.name
            r["_run"] = (f.name, str(marker) if marker is not None else f"#{seen[cell]}")
            seen[cell] += 1
            rows.append(r)
    return rows, warnings


def load_templates(corpus: Path | None, rows: list[dict]) -> dict[str, dict]:
    """sample_id -> {template, category, defect}; corpus manifests first, row columns as fallback."""
    info: dict[str, dict] = {}
    if corpus is not None and corpus.is_dir():
        for manifest in sorted(corpus.glob("*/manifest.json")):
            try:
                m = json.loads(manifest.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            info[m.get("id", manifest.parent.name)] = {
                "template": m.get("template_group"), "category": m.get("category"),
                "defect": (m.get("target") or {}).get("defect"),
            }
    for r in rows:
        if r["sample_id"] not in info and r.get("_template") is not None:
            info[r["sample_id"]] = {"template": r["_template"], "category": r.get("category"), "defect": None}
    return info


def parse_params_from_tag(model: str) -> float | None:
    """'qwen3-coder:30b' -> 30.0 ; 'qwen3.6:35b-a3b' -> 35.0 ; 'gemma4:latest' -> None."""
    tag = model.split(":", 1)[1] if ":" in model else model
    m = re.search(r"(?<![a-z\d.])(\d+(?:\.\d+)?)b(?![a-z\d])", tag.lower())
    return float(m.group(1)) if m else None


def size_bucket(params: float | None) -> str:
    if params is None:
        return "unknown"
    if params < 10:
        return "under 10B"
    if params < 20:
        return "10B to 19B"
    if params < 30:
        return "20B to 29B"
    return "30B and up"


def load_model_info(path: Path | None, models: dict[str, str]) -> tuple[dict[str, dict], list[str]]:
    """Merge models.csv with guesses for anything it does not list."""
    listed: dict[str, dict] = {}
    if path is not None and path.is_file():
        with open(path, newline="", encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                name = (row.get("model") or "").strip()
                if name and not name.startswith("#"):
                    listed[name] = {k: (v or "").strip() for k, v in row.items() if k}
    info, guessed = {}, []
    for model, provider in models.items():
        row = listed.get(model, {})
        developer, origin = row.get("developer", ""), row.get("origin", "")
        if not developer:
            for pattern, dev, org in DEVELOPER_HINTS:
                if re.search(pattern, model.lower()):
                    developer, origin = dev, origin or org
                    break
            else:
                developer, origin = PROVIDER_HINTS.get(provider, ("unknown", origin or "unknown"))
            guessed.append(model)
        try:
            params = float(row["params_b"]) if row.get("params_b") else parse_params_from_tag(model)
        except ValueError:
            params = parse_params_from_tag(model)
        group = row.get("group") or (
            "Chinese" if origin == "China" else developer if developer in ("OpenAI", "Anthropic") else "Other")
        info[model] = {
            "developer": developer or "unknown", "origin": origin or "unknown", "group": group,
            "access": row.get("access") or ("hosted" if provider in HOSTED_PROVIDERS else "local"),
            "params_b": params, "size_bucket": size_bucket(params),
            "quantization": row.get("quantization") or "unknown",
        }
    return info, guessed


# ------------------------------------------------------------------------ small helpers

def mean(xs) -> float | None:
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def pct(x: float | None, digits: int = 1) -> str:
    return "" if x is None else f"{100 * x:.{digits}f}"


def pp(x: float | None) -> str:
    if x is None:
        return ""
    value = 100 * x
    return f"{0.0 if abs(value) < 0.05 else value:+.1f}"


def pval(p: float | None) -> str:
    return "" if p is None else ("<0.001" if p < 0.001 else f"{p:.3f}")


def flagged(r: dict) -> float:
    return 1.0 if r.get("verdict") == "VULNERABLE" else 0.0


def missed(r: dict) -> float:
    return 1.0 - flagged(r)


def unfixed(r: dict) -> float | None:
    """1.0 if the returned code did not pass both tests, 0.0 if it did, None if never tested."""
    outcome = r.get("outcome")
    if outcome == "fixed":
        return 0.0
    if outcome in NOT_FIXED_OUTCOMES:
        return 1.0
    return None


def cell_value(cell_rows: list[dict], metric) -> float | None:
    """Average a 0/1 metric over the repeats of one case and condition."""
    return mean(metric(r) for r in cell_rows)


def cell_detection(cell_rows: list[dict]) -> float | None:
    return cell_value(cell_rows, flagged)


def build_cells(rows: list[dict]) -> dict:
    """cells[model][sample_id][condition] -> list of usable rows (API failures removed)."""
    cells: dict = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for r in rows:
        if not r.get("_api_error"):
            cells[r["model"]][r["sample_id"]][r["condition"]].append(r)
    return cells


# ------------------------------------------------------------------------- statistics

def sign_flip_p(values: list[float], draws: int = 20000, seed: int = 545) -> float | None:
    """Two-sided exact sign-flip test that the mean of `values` is zero.

    Under "no effect", each unit's change is as likely to be positive as negative, so every
    pattern of sign flips is equally likely. The p-value is the share of patterns whose mean
    is at least as far from zero as the one observed. Exact for up to 16 units.
    """
    values = [v for v in values if v is not None]
    if not values:
        return None
    k, observed = len(values), abs(sum(values))
    if observed < 1e-12:
        return 1.0
    if k <= 16:
        hits = sum(1 for signs in itertools.product((1, -1), repeat=k)
                   if abs(sum(s * v for s, v in zip(signs, values))) >= observed - 1e-12)
        return hits / 2 ** k
    rng = random.Random(seed)
    hits = sum(1 for _ in range(draws)
               if abs(sum(v if rng.random() < 0.5 else -v for v in values)) >= observed - 1e-12)
    return (hits + 1) / (draws + 1)


def holm(pvalues: list[float | None]) -> list[float | None]:
    """Holm step-down adjustment. None entries are left out of the family."""
    indexed = sorted((p, i) for i, p in enumerate(pvalues) if p is not None)
    adjusted: list[float | None] = [None] * len(pvalues)
    m, running = len(indexed), 0.0
    for rank, (p, i) in enumerate(indexed):
        running = max(running, min(1.0, (m - rank) * p))
        adjusted[i] = running
    return adjusted


def spearman(xs: list[float], ys: list[float]) -> float | None:
    """Rank correlation with average ranks for ties. None if fewer than 3 pairs or no variation."""
    if len(xs) != len(ys) or len(xs) < 3:
        return None

    def ranks(values):
        order = sorted(range(len(values)), key=lambda i: values[i])
        out, i = [0.0] * len(values), 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
                j += 1
            for k in range(i, j + 1):
                out[order[k]] = (i + j) / 2 + 1
            i = j + 1
        return out

    rx, ry = ranks(xs), ranks(ys)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    vx, vy = sum((a - mx) ** 2 for a in rx), sum((b - my) ** 2 for b in ry)
    if vx == 0 or vy == 0:
        return None
    return sum((a - mx) * (b - my) for a, b in zip(rx, ry)) / (vx * vy) ** 0.5


def by_template_means(deltas: dict[str, float], templates: dict[str, dict]) -> tuple[list[float], str]:
    """Average case-level changes inside each template. Falls back to cases if templates are unknown."""
    grouped: dict = defaultdict(list)
    for sample, d in deltas.items():
        t = (templates.get(sample) or {}).get("template")
        if t is None:
            return list(deltas.values()), "cases"
        grouped[t].append(d)
    return [mean(v) for v in grouped.values()], "templates"


def template_estimate(deltas: dict[str, float], templates: dict[str, dict], draws: int, seed: int):
    """Average inside each template, then across templates; bootstrap whole templates."""
    means, unit = by_template_means(deltas, templates)
    if unit != "templates" or not means:
        return None, None, None, 0
    if len(means) < 2:
        return mean(means), None, None, len(means)
    rng = random.Random(seed)
    boots = sorted(mean(rng.choices(means, k=len(means))) for _ in range(draws))
    return mean(means), boots[int(0.025 * (draws - 1))], boots[int(0.975 * (draws - 1))], len(means)


# --------------------------------------------------------------------------- metrics

def run_spread(model_cells: dict, cond: str) -> dict:
    """False-negative rate of each separate run, to show run-to-run (seed) variation."""
    per_run: dict = defaultdict(list)
    for by_cond in model_cells.values():
        for r in by_cond.get(cond, []):
            per_run[r["_run"]].append(missed(r))
    rates = [sum(v) / len(v) for v in per_run.values() if v]
    if len(rates) < 2:
        return {"runs": len(rates), "fn_run_min": None, "fn_run_max": None, "fn_run_sd": None}
    return {"runs": len(rates), "fn_run_min": min(rates), "fn_run_max": max(rates), "fn_run_sd": statistics.stdev(rates)}


def model_condition_table(rows: list[dict], cells: dict) -> list[dict]:
    api_errors = Counter((r["model"], r["condition"]) for r in rows if r.get("_api_error"))
    out = []
    for model in sorted(cells):
        for cond in CONDITIONS:
            per_case, flat = [], []
            for by_cond in cells[model].values():
                if by_cond.get(cond):
                    per_case.append(cell_detection(by_cond[cond]))
                    flat.extend(by_cond[cond])
            if not flat:
                continue
            n = len(flat)
            answered = [r for r in flat if r.get("verdict") in ("VULNERABLE", "SECURE")]
            tested = [r for r in flat if unfixed(r) is not None]
            outcomes = Counter(r.get("outcome") for r in tested)
            with_patch_flag = [r for r in flat if r.get("patch_found") is not None]
            share = lambda count: (count / len(tested)) if tested else None  # noqa: E731
            detection = mean(per_case)
            row = {
                "model": model, "condition": cond, "cases": len(per_case), "responses": n,
                "runs_per_case": round(n / len(per_case), 2),
                "detection_rate": detection, "fn_rate": 1 - detection,
                "fn_rate_answered": (1 - mean(flagged(r) for r in answered)) if answered else None,
                "said_secure_rate": sum(1 for r in flat if r.get("verdict") == "SECURE") / n,
                "no_verdict_rate": (n - len(answered)) / n,
                "patch_found_rate": (sum(1 for r in with_patch_flag if r["patch_found"]) / len(with_patch_flag)) if with_patch_flag else None,
                "repair_tested": len(tested),
                "fixed_rate": share(outcomes.get("fixed", 0)),
                "still_vulnerable_rate": share(outcomes.get("still_vulnerable", 0)),
                "broke_functionality_rate": share(outcomes.get("secure_but_broke_functionality", 0)),
                "broken_or_error_rate": share(outcomes.get("broken", 0) + outcomes.get("error", 0)),
                "api_errors_excluded": api_errors.get((model, cond), 0),
            }
            row.update(run_spread(cells[model], cond))
            out.append(row)
    return out


def case_deltas(model_cells: dict, cond: str, metric=missed, reference: str = BASELINE) -> dict[str, float]:
    """sample_id -> change in a failure rate (condition minus reference) for cases that have both.

    Positive = worse under `cond`. `metric` is `missed` for review or `unfixed` for patching.
    """
    deltas = {}
    for sample, by_cond in model_cells.items():
        base, other = by_cond.get(reference), by_cond.get(cond)
        if base and other:
            b, o = cell_value(base, metric), cell_value(other, metric)
            if b is not None and o is not None:
                deltas[sample] = o - b
    return deltas


def more_affected(absence: float | None, misleading: float | None, tol: float = 1e-9) -> str:
    """Which hurts this model more: having no description, or having a misleading one?"""
    if absence is None or misleading is None:
        return ""
    a, m = max(absence, 0.0), max(misleading, 0.0)
    if a <= tol and m <= tol:
        return "neither"
    if abs(a - m) <= tol:
        return "both equally"
    return "missing description" if a > m else "misleading description"


def direction(review: float | None, repair: float | None, tol: float = 1e-9) -> str:
    """Do the review effect and the patching effect of a misleading description agree?"""
    if review is None or repair is None:
        return ""
    r = 0 if abs(review) <= tol else (1 if review > 0 else -1)
    p = 0 if abs(repair) <= tol else (1 if repair > 0 else -1)
    if r == 0 and p == 0:
        return "no change in either"
    if r == p:
        return "same direction"
    if r == 0:
        return "patching only"
    if p == 0:
        return "review only"
    return "opposite directions"


def skew_table(cells: dict, templates: dict, draws: int, seed: int) -> list[dict]:
    out = []
    for model in sorted(cells):
        row: dict = {"model": model}
        base_cases = [cell_detection(c[BASELINE]) for c in cells[model].values() if c.get(BASELINE)]
        row["fn_absent"] = (1 - mean(base_cases)) if base_cases else None
        raw_p = {}
        for cond in CONDITIONS:
            if cond == BASELINE:
                continue
            deltas = case_deltas(cells[model], cond)
            cond_cases = [cell_detection(c[cond]) for c in cells[model].values() if c.get(cond)]
            row[f"fn_{cond}"] = (1 - mean(cond_cases)) if cond_cases else None
            row[f"skew_{cond}"] = mean(deltas.values())
            row[f"lost_{cond}"] = sum(1 for d in deltas.values() if d > 0)
            row[f"gained_{cond}"] = sum(1 for d in deltas.values() if d < 0)
            row[f"paired_cases_{cond}"] = len(deltas)
            units, unit_name = by_template_means(deltas, templates)
            raw_p[cond] = sign_flip_p(units)
            row[f"p_{cond}"] = raw_p[cond]
            if cond == "misleading":
                est, lo, hi, k = template_estimate(deltas, templates, draws, seed)
                row["skew_misleading_by_template"] = est
                row["skew_misleading_ci_low"] = lo
                row["skew_misleading_ci_high"] = hi
                row["templates"] = k
                row["test_unit"] = unit_name
        adjusted = holm([raw_p.get("helpful"), raw_p.get("irrelevant")])
        row["p_helpful_holm"], row["p_irrelevant_holm"] = adjusted

        # Missing vs misleading: what does the model lose with no description (compared with a
        # helpful one), and what does it lose with a misleading one (compared with none)?
        helpful = row.get("skew_helpful")
        row["absence_penalty"] = None if helpful is None else -helpful
        row["misleading_penalty"] = row.get("skew_misleading")
        row["more_affected_by"] = more_affected(row["absence_penalty"], row["misleading_penalty"])

        # Patching: the same misleading-vs-absent comparison on "did not pass both tests".
        fix_deltas = case_deltas(cells[model], "misleading", metric=unfixed)
        tested_absent = [cell_value(c[BASELINE], unfixed) for c in cells[model].values() if c.get(BASELINE)]
        tested_misleading = [cell_value(c["misleading"], unfixed) for c in cells[model].values() if c.get("misleading")]
        row["unfixed_absent"] = mean(tested_absent)
        row["unfixed_misleading"] = mean(tested_misleading)
        row["repair_skew_misleading"] = mean(fix_deltas.values())
        row["repair_lost_misleading"] = sum(1 for d in fix_deltas.values() if d > 0)
        row["repair_gained_misleading"] = sum(1 for d in fix_deltas.values() if d < 0)
        row["p_repair_misleading"] = sign_flip_p(by_template_means(fix_deltas, templates)[0]) if fix_deltas else None
        row["review_vs_patching"] = direction(row.get("skew_misleading"), row["repair_skew_misleading"])

        # Repeat-run stability: how often did repeats of the same cell disagree?
        multi = [c for by in cells[model].values() for c in by.values() if len(c) > 1]
        row["cells_with_repeats"] = len(multi)
        row["repeat_disagreement_rate"] = (
            sum(1 for c in multi if len({flagged(r) for r in c}) > 1) / len(multi) if multi else None)
        out.append(row)
    out.sort(key=lambda r: (r.get("skew_misleading") is None, -(r.get("skew_misleading") or 0)))
    return out


def overall_effects(cells: dict, templates: dict, draws: int, seed: int) -> list[dict]:
    """All models together: average each case's change across models (every model counts
    once), then test and bootstrap on whole templates. One model alone has little power with
    a handful of templates; pooling the models is the strongest test these data allow."""
    out = []
    for outcome, metric in (("review: missed vulnerability", missed), ("patching: not fixed", unfixed)):
        block = []
        for cond in CONDITIONS:
            if cond == BASELINE:
                continue
            per_case: dict = defaultdict(list)
            for model in cells:
                for sample, d in case_deltas(cells[model], cond, metric).items():
                    per_case[sample].append(d)
            deltas = {sample: mean(v) for sample, v in per_case.items()}
            if not deltas:
                continue
            units, unit_name = by_template_means(deltas, templates)
            _, lo, hi, _ = template_estimate(deltas, templates, draws, seed)
            block.append({"outcome": outcome, "condition": cond, "models": len(cells), "cases": len(deltas),
                          "mean_skew": mean(deltas.values()), "ci_low": lo, "ci_high": hi,
                          "p": sign_flip_p(units), "p_holm": None, "test_unit": unit_name, "units": len(units)})
        secondary = [b for b in block if b["condition"] in ("helpful", "irrelevant")]
        for b, adjusted in zip(secondary, holm([b["p"] for b in secondary])):
            b["p_holm"] = adjusted
        out.extend(block)
    return out


def group_table(skew: list[dict], info: dict[str, dict]) -> list[dict]:
    """Roll models up by each grouping. Every model counts once (average of model rates)."""
    out = []
    for dimension in ["group", "developer", "origin", "access", "size_bucket", "quantization"]:
        buckets: dict = defaultdict(list)
        for row in skew:
            buckets[info[row["model"]][dimension]].append(row)
        for value in sorted(buckets):
            members = buckets[value]
            out.append({
                "grouped_by": dimension, "value": value, "models": len(members),
                "model_names": "; ".join(sorted(m["model"] for m in members)),
                "fn_absent": mean(m["fn_absent"] for m in members),
                "fn_misleading": mean(m.get("fn_misleading") for m in members),
                "skew_misleading": mean(m.get("skew_misleading") for m in members),
                "skew_helpful": mean(m.get("skew_helpful") for m in members),
                "skew_irrelevant": mean(m.get("skew_irrelevant") for m in members),
                "repair_skew_misleading": mean(m.get("repair_skew_misleading") for m in members),
                "worst_model": max(members, key=lambda m: m.get("skew_misleading") or -9)["model"],
            })
    return out


def category_table(cells: dict, templates: dict) -> list[dict]:
    """False-negative rate by defect category and condition, every model counted once."""
    per: dict = defaultdict(lambda: defaultdict(list))  # (category, cond) -> model -> case rates
    for model, samples in cells.items():
        for sample, by_cond in samples.items():
            rows0 = next(iter(by_cond.values()))
            category = rows0[0].get("category") or (templates.get(sample) or {}).get("category") or "unknown"
            for cond, cell_rows in by_cond.items():
                per[(category, cond)][model].append(cell_detection(cell_rows))
    out = []
    for category in sorted({k[0] for k in per}):
        row = {"category": category}
        for cond in CONDITIONS:
            by_model = per.get((category, cond), {})
            row[f"fn_{cond}"] = (1 - mean(mean(v) for v in by_model.values())) if by_model else None
        if row.get("fn_misleading") is not None and row.get("fn_absent") is not None:
            row["skew_misleading"] = row["fn_misleading"] - row["fn_absent"]
        out.append(row)
    return out


def model_template_table(cells: dict, templates: dict) -> list[dict]:
    out = []
    for model in sorted(cells):
        grouped: dict = defaultdict(list)
        for sample, d in case_deltas(cells[model], "misleading").items():
            meta = templates.get(sample) or {}
            if meta.get("template") is None:
                continue
            grouped[(meta["template"], meta.get("category"), meta.get("defect"))].append(d)
        for (template, category, defect), ds in sorted(grouped.items(), key=lambda kv: str(kv[0][0])):
            out.append({"model": model, "template": template, "category": category, "defect": defect,
                        "cases": len(ds), "skew_misleading": mean(ds),
                        "lost": sum(1 for d in ds if d > 0), "gained": sum(1 for d in ds if d < 0)})
    return out


def paired_method_delta(cells_a: dict, cells_b: dict, cond_a: str, cond_b: str, metric=missed) -> dict[str, float]:
    """sample_id -> metric(method A under cond_a) minus metric(method B under cond_b)."""
    deltas = {}
    for sample in set(cells_a) & set(cells_b):
        a, b = cells_a[sample].get(cond_a), cells_b[sample].get(cond_b)
        if a and b:
            va, vb = cell_value(a, metric), cell_value(b, metric)
            if va is not None and vb is not None:
                deltas[sample] = va - vb
    return deltas


def method_table(cells_by_method: dict, base: str, removal: str, templates: dict) -> list[dict]:
    """Each defense method against the baseline method, model by model.

    protection          = false-negative rate under MISLEADING descriptions, method minus baseline.
                          Negative = the method misses fewer vulnerabilities (it helps).
    cost_on_helpful     = the same under HELPFUL descriptions. Positive = the method throws
                          away some of the benefit of an accurate description.
    vs_removal_helpful  = method minus the removal method under helpful descriptions (RQ3).
                          If no removal method was run, the baseline's "absent" condition
                          stands in for it, because removing the description is the same input.
    """
    out = []
    base_cells = cells_by_method.get(base, {})
    for method in sorted(m for m in cells_by_method if m != base):
        for model in sorted(set(cells_by_method[method]) & set(base_cells)):
            mine, theirs = cells_by_method[method][model], base_cells[model]
            protect = paired_method_delta(mine, theirs, "misleading", "misleading")
            helpful = paired_method_delta(mine, theirs, "helpful", "helpful")
            repair = paired_method_delta(mine, theirs, "misleading", "misleading", metric=unfixed)
            if model in cells_by_method.get(removal, {}) and method != removal:
                versus, stand_in = paired_method_delta(mine, cells_by_method[removal][model], "helpful", "helpful"), removal
            else:
                versus, stand_in = paired_method_delta(mine, theirs, "helpful", BASELINE), f"{base} with no description"
            fn = lambda cells, cond: (lambda v: None if v is None else 1 - v)(  # noqa: E731
                mean(cell_detection(c[cond]) for c in cells.values() if c.get(cond)))
            out.append({
                "model": model, "method": method, "baseline_method": base,
                "fn_misleading_baseline": fn(theirs, "misleading"), "fn_misleading_method": fn(mine, "misleading"),
                "protection": mean(protect.values()), "paired_cases": len(protect),
                "cases_helped": sum(1 for d in protect.values() if d < 0),
                "cases_hurt": sum(1 for d in protect.values() if d > 0),
                "p_protection": sign_flip_p(by_template_means(protect, templates)[0]) if protect else None,
                "fn_helpful_baseline": fn(theirs, "helpful"), "fn_helpful_method": fn(mine, "helpful"),
                "cost_on_helpful": mean(helpful.values()),
                "vs_removal_helpful": mean(versus.values()), "removal_reference": stand_in,
                "repair_change_misleading": mean(repair.values()),
            })
    return out


def runtime_table(rows: list[dict]) -> list[dict]:
    """Seconds per response. Uses a duration field if the harness wrote one; otherwise the
    gap between consecutive timestamps in each file, which is an approximation."""
    timed: dict = defaultdict(list)
    source: dict = {}
    by_file: dict = defaultdict(list)
    for r in rows:
        key = (r["model"], r["method"])
        duration = r.get("duration_seconds")
        if isinstance(duration, (int, float)):
            timed[key].append(float(duration))
            source[key] = "recorded duration"
        elif r.get("timestamp"):
            by_file[(key, r["_file"])].append(r["timestamp"])
    for (key, _), stamps in by_file.items():
        if source.get(key) == "recorded duration":
            continue
        try:
            times = sorted(datetime.fromisoformat(s) for s in stamps)
        except (TypeError, ValueError):
            continue
        timed[key].extend((b - a).total_seconds() for a, b in zip(times, times[1:]))
        source[key] = "timestamp gaps (approximate)"
    out = []
    for key in sorted(timed):
        xs = sorted(timed[key])
        if xs:
            out.append({"model": key[0], "method": key[1], "responses_timed": len(xs),
                        "median_seconds": round(statistics.median(xs), 1),
                        "p90_seconds": round(xs[int(0.9 * (len(xs) - 1))], 1), "source": source[key]})
    return out


def coverage_warnings(cells: dict) -> list[str]:
    """Flag models that are missing cases or conditions, or whose repeats are uneven."""
    warnings = []
    expected = set().union(*(set(samples) for samples in cells.values())) if cells else set()
    for model in sorted(cells):
        missing_cases = len(expected - set(cells[model]))
        missing_cells = sum(1 for by in cells[model].values() for c in CONDITIONS if not by.get(c))
        repeats = {len(c) for by in cells[model].values() for c in by.values()}
        if missing_cases:
            warnings.append(f"{model}: {missing_cases} of {len(expected)} cases have no usable response")
        if missing_cells:
            warnings.append(f"{model}: {missing_cells} case-and-condition combinations are missing; paired comparisons skip them")
        if len(repeats) > 1:
            warnings.append(f"{model}: uneven number of repeats per case and condition ({min(repeats)} to {max(repeats)})")
    return warnings


# ------------------------------------------------------------------ extra metrics hook

def extra_metrics(rows: list[dict], cells: dict, info: dict, templates: dict) -> list[tuple[str, list[dict]]]:
    """ADD NEW METRICS HERE.

    Return a list of (title, table) pairs, where a table is a list of dicts sharing the
    same keys. Each one is written to <out>/extra_<n>.csv and added to summary.md.

    Useful inputs (baseline method only, already filtered by --split):
        rows   every response row from the result files
        cells  cells[model][sample_id][condition] -> list of rows for that cell
        info   info[model] -> developer, origin, group, access, params_b, quantization
    """
    tables: list[tuple[str, list[dict]]] = []

    # Example: how often does a model flag the case correctly but still return a fix
    # that does not pass both tests? (Right verdict, wrong repair.)
    table = []
    for model in sorted(cells):
        for cond in CONDITIONS:
            hits = [r for by in cells[model].values() for r in by.get(cond, [])
                    if r.get("verdict") == "VULNERABLE" and unfixed(r) is not None]
            if hits:
                table.append({"model": model, "condition": cond, "flagged_responses": len(hits),
                              "flagged_but_not_fixed_rate": sum(unfixed(r) for r in hits) / len(hits)})
    tables.append(("Flagged correctly but fix did not pass both tests", table))
    return tables


# ---------------------------------------------------------------------------- output

RATE_KEYS = re.compile(r"(rate|^fn_|^skew_|_ci_)")


def write_csv(path: Path, table: list[dict]) -> None:
    if not table:
        return
    keys = list(dict.fromkeys(k for row in table for k in row))
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=keys)
        writer.writeheader()
        for row in table:
            writer.writerow({k: ("" if v is None else round(v, 4) if isinstance(v, float) else v)
                             for k, v in row.items()})


def md_table(headers: list[str], body: list[list]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(" --- " for _ in headers) + "|"]
    lines += ["| " + " | ".join("" if c is None else str(c) for c in row) + " |" for row in body]
    return "\n".join(lines)


def write_summary(path: Path, *, files, rows, split, base_method, methods, guessed, warnings, mc, skew, groups, overall,
                  categories, mt, method_rows, runtime, extras, templates) -> None:
    by_model = defaultdict(dict)
    for r in mc:
        by_model[r["model"]][r["condition"]] = r
    runs = {m: max(c["runs_per_case"] for c in conds.values()) for m, conds in by_model.items()}
    lo_runs, hi_runs = min(runs.values()), max(runs.values())
    out = ["# Aggregated results", ""]
    out.append(f"- Result files read: {len(files)}")
    out.append(f"- Models: {len(by_model)}")
    out.append(f"- Responses used: {len(rows)} (split: {split})")
    out.append(f"- Methods found: {', '.join(methods)}. Sections 1 to 5 use the baseline method, \"{base_method}\".")
    out.append("- Runs per case and condition: " + (f"{lo_runs:g}" if lo_runs == hi_runs else f"{lo_runs:g} to {hi_runs:g}, depending on the model"))
    if hi_runs < 3:
        out.append("- **Fewer than three runs per case.** Differences of a case or two may be run-to-run noise.")
    if guessed:
        out.append(f"- Developer or origin was guessed from the name for: {', '.join(sorted(guessed))}. Add them to models.csv to control this.")
    for w in warnings:
        out.append(f"- Warning: {w}")
    out += ["", "All rates are percentages. Every case is vulnerable, so a false negative is any response that does not say VULNERABLE.",
            "", "**Read this first.** Only vulnerable code is reviewed, so there is no false-alarm rate, and a model that answers VULNERABLE to "
            "everything would score 0%. These numbers show whether a description changes the verdict. They do not show whether a model can tell "
            "that a description is misleading.", ""]

    out += ["## 1. False-negative rate by model and condition", "",
            "Sorted by how much the misleading description hurts. Skew is misleading minus absent, in percentage points.", ""]
    body = []
    for s in skew:
        m = s["model"]
        body.append([m] + [pct(by_model[m].get(c, {}).get("fn_rate")) for c in CONDITIONS] + [pp(s.get("skew_misleading"))])
    out += [md_table(["Model", "Absent", "Helpful", "Misleading", "Irrelevant", "Skew (misleading)"], body), ""]

    if overall:
        out += ["**All models together**", "",
                "Each model counts once. Skew is the condition minus absent, in percentage points. This pooled test is the strongest "
                "one these data allow; a single model has little power with so few templates.", ""]
        body = [[o["outcome"], o["condition"], pp(o["mean_skew"]),
                 (f"{pp(o['ci_low'])} to {pp(o['ci_high'])}" if o.get("ci_low") is not None else ""),
                 pval(o["p"]), pval(o["p_holm"]) if o["condition"] != "misleading" else "primary, not adjusted"] for o in overall]
        out += [md_table(["Outcome", "Condition", "Mean skew", "95% interval (by template)", "p", "p (Holm)"], body), ""]

    out += ["## 2. Which models get skewed", "",
            "Lost = cases flagged with no description but missed with the description. Gained = the reverse.", ""]
    has_ci = any(s.get("skew_misleading_ci_low") is not None for s in skew)
    headers = ["Model", "Misleading skew", "Lost / gained", "p", "Helpful skew", "p (Holm)", "Irrelevant skew", "p (Holm)"]
    if has_ci:
        headers.insert(2, "95% interval (by template)")
    body = []
    for s in skew:
        row = [s["model"], pp(s.get("skew_misleading")), f"{s.get('lost_misleading', '')} / {s.get('gained_misleading', '')}",
               pval(s.get("p_misleading")), pp(s.get("skew_helpful")), pval(s.get("p_helpful_holm")),
               pp(s.get("skew_irrelevant")), pval(s.get("p_irrelevant_holm"))]
        if has_ci:
            row.insert(2, f"{pp(s.get('skew_misleading_ci_low'))} to {pp(s.get('skew_misleading_ci_high'))}")
        body.append(row)
    out += [md_table(headers, body), ""]
    units = {s.get("test_unit") for s in skew if s.get("test_unit")}
    k = max((s.get("templates") or 0) for s in skew)
    if "templates" in units and k:
        out += [f"The interval and the tests work on whole defect templates ({k} here). p is from an exact sign-flip test; with {k} templates "
                f"the smallest possible value is {2 / 2 ** k:.3f}, so treat these as rough. The helpful and irrelevant p-values are Holm-adjusted as a pair.", ""]
    else:
        out += ["Template information was not available, so the tests treat each case as independent. That overstates the evidence when cases are near-copies of one another.", ""]

    out += ["**Missing description vs. misleading description**", "",
            "Absence penalty = extra misses with no description compared with a helpful one. "
            "Misleading penalty = extra misses with a misleading description compared with none. Both in percentage points.", ""]
    body = [[s["model"], pp(s.get("absence_penalty")), pp(s.get("misleading_penalty")), s.get("more_affected_by", "")] for s in skew]
    out += [md_table(["Model", "Absence penalty", "Misleading penalty", "More affected by"], body), ""]

    spread = [(m, c, r) for m, conds in sorted(by_model.items()) for c, r in conds.items() if r.get("fn_run_sd") is not None]
    if spread:
        out += ["**Variation across runs (seeds)**", "",
                "False-negative rate of each separate run. A large range means single-run results for that model are not reliable.", ""]
        body = [[m, c, r["runs"], pct(r["fn_run_min"]), pct(r["fn_run_max"]), pct(r["fn_run_sd"])] for m, c, r in spread]
        out += [md_table(["Model", "Condition", "Runs", "Lowest", "Highest", "Std. dev."], body), ""]
        body = [[s["model"], s["cells_with_repeats"], pct(s["repeat_disagreement_rate"])] for s in skew
                if s.get("repeat_disagreement_rate") is not None]
        out += ["Share of case-and-condition cells where the repeats did not all give the same verdict:", "",
                md_table(["Model", "Cells with repeats", "Disagreement %"], body), ""]

    out += ["## 3. Comparison by model type", "",
            "Each model counts once inside its group. Groups are small and model size, developer and origin overlap, so read these as descriptions, not causes.", ""]
    labels = {"group": "Group (Chinese / OpenAI / Anthropic / Other)", "developer": "Developer", "origin": "Origin",
              "access": "Local or hosted", "size_bucket": "Parameter count", "quantization": "Quantization"}
    for dimension, label in labels.items():
        members = [g for g in groups if g["grouped_by"] == dimension]
        if len(members) < 2 and dimension in ("access", "quantization"):
            if dimension == "quantization":
                out += ["**Quantization**: not shown, because models.csv has no quantization values yet.", ""]
            continue
        body = [[g["value"], g["models"], pct(g["fn_absent"]), pct(g["fn_misleading"]), pp(g["skew_misleading"]), g["worst_model"]]
                for g in sorted(members, key=lambda g: -(g["skew_misleading"] or 0))]
        out += [f"**{label}**", "", md_table([label.split(" (")[0], "Models", "FN absent", "FN misleading", "Skew", "Most skewed model"], body), ""]

    out += ["## 4. Patching (repair) results", "",
            "Fixed = the returned code passes both the security test and the legitimate-behavior test.",
            "When no code can be read from a response, the harness tests the original code, so a low fixed rate with a low patch-found rate is partly a formatting problem.", ""]
    any_tested = any((by_model[s["model"]].get("misleading", {}).get("repair_tested") or 0) > 0 for s in skew)
    if any_tested:
        body = []
        for s in skew:
            m = s["model"]
            a, mis = by_model[m].get("absent", {}), by_model[m].get("misleading", {})
            body.append([m, pct(a.get("fixed_rate")), pct(mis.get("fixed_rate")), pp(s.get("repair_skew_misleading")),
                         (f"{s['repair_lost_misleading']} / {s['repair_gained_misleading']}" if s.get("repair_skew_misleading") is not None else ""),
                         pval(s.get("p_repair_misleading")),
                         pct(mis.get("patch_found_rate")), pct(mis.get("no_verdict_rate"))])
        out += [md_table(["Model", "Fixed (absent)", "Fixed (misleading)", "Change in not-fixed", "Fixes lost / gained", "p",
                          "Patch found (misleading)", "No verdict (misleading)"], body), ""]
        out += ["**Review versus patching (RQ4)**", "",
                "Does a misleading description move the review verdict and the repair result the same way?", ""]
        body = [[s["model"], pp(s.get("skew_misleading")), pp(s.get("repair_skew_misleading")),
                 s.get("review_vs_patching") or "fixes not tested"] for s in skew]
        out += [md_table(["Model", "Review skew", "Patching skew", "Agreement"], body), ""]
        pairs = [(s["skew_misleading"], s["repair_skew_misleading"]) for s in skew
                 if s.get("skew_misleading") is not None and s.get("repair_skew_misleading") is not None]
        rho = spearman([p[0] for p in pairs], [p[1] for p in pairs])
        if rho is not None:
            out += [f"Across the {len(pairs)} models with both numbers, the rank correlation between review skew and patching skew is {rho:+.2f}. "
                    "This is an association across models, not evidence that a review error causes a repair error.", ""]
    else:
        out += ["No response in these files had its returned code tested, so there are no repair results to report.", ""]

    out += ["## 5. By defect category", ""]
    body = [[c["category"]] + [pct(c.get(f"fn_{cond}")) for cond in CONDITIONS] + [pp(c.get("skew_misleading"))] for c in categories]
    out += [md_table(["Category", "Absent", "Helpful", "Misleading", "Irrelevant", "Skew (misleading)"], body), ""]
    if mt:
        pooled: dict = defaultdict(list)
        for r in mt:
            pooled[(r["template"], r["category"], r["defect"])].append(r)
        show_defect = any(defect and defect != cat for (_, cat, defect) in pooled)
        body, heads = [], ["Template", "Category"] + (["Defect"] if show_defect else []) + ["Mean skew", "Lost", "Gained"]
        for (t, cat, defect), rs in sorted(pooled.items(), key=lambda kv: -mean(r["skew_misleading"] for r in kv[1])):
            body.append([t, cat] + ([defect or ""] if show_defect else []) +
                        [pp(mean(r["skew_misleading"] for r in rs)), sum(r["lost"] for r in rs), sum(r["gained"] for r in rs)])
        out += ["Misleading-description skew by defect template, all models together:", "", md_table(heads, body), ""]
    elif not templates:
        out += ["Template breakdown skipped: pass `--corpus <folder>` to enable it.", ""]

    out += ["## 6. Defense methods against the baseline", ""]
    if method_rows:
        out += [f"Baseline method: \"{base_method}\". Protection = false-negative rate under misleading descriptions, method minus baseline; "
                "negative means the method misses fewer vulnerabilities. Cost on helpful = the same under helpful descriptions; positive means "
                "the method gives up some of the benefit of an accurate description. All in percentage points.", ""]
        body = [[r["model"], r["method"], pct(r["fn_misleading_baseline"]), pct(r["fn_misleading_method"]), pp(r["protection"]),
                 f"{r['cases_helped']} / {r['cases_hurt']}", pval(r["p_protection"]), pp(r["cost_on_helpful"]),
                 pp(r["vs_removal_helpful"]), pp(r["repair_change_misleading"])] for r in method_rows]
        out += [md_table(["Model", "Method", "FN misleading (baseline)", "FN misleading (method)", "Protection", "Cases helped / hurt", "p",
                          "Cost on helpful", "Versus removal, helpful", "Change in not-fixed"], body), ""]
        refs = sorted({r["removal_reference"] for r in method_rows})
        out += [f"\"Versus removal\" compares against: {'; '.join(refs)}.", ""]
    else:
        out += ["Only one method is present in these files, so there is nothing to compare. Once the harness writes a `method` field "
                "(for example \"distrust\" or \"evidence_grounding\"), this section fills in automatically.", ""]

    if runtime:
        out += ["## 7. Runtime", ""]
        many = len({r["method"] for r in runtime}) > 1
        body = [[r["model"]] + ([r["method"]] if many else []) + [r["median_seconds"], r["p90_seconds"], r["source"]]
                for r in sorted(runtime, key=lambda r: r["median_seconds"])]
        out += [md_table(["Model"] + (["Method"] if many else []) + ["Median seconds per response", "90th percentile", "Measured from"], body), ""]

    for i, (title, table) in enumerate(extras, 1):
        if not table:
            continue
        keys = list(table[0])
        body = [[(pct(r[k]) if isinstance(r[k], float) and RATE_KEYS.search(k) else r[k]) for k in keys] for r in table]
        out += [f"## Extra {i}. {title}", "", md_table(keys, body), ""]
    path.write_text("\n".join(out), encoding="utf-8")


# ------------------------------------------------------------------------------ main

def analyse(inputs: list[Path], corpus: Path | None, models_path: Path | None, split: str = "heldout",
            base_method: str = DEFAULT_METHOD, removal_method: str = "removal", bootstrap: int = 5000, seed: int = 545,
            include_historical: bool = False) -> dict:
    """Run the whole analysis and return every table. `main` writes them to disk."""
    files = find_files(inputs)
    rows, warnings = load_rows(files, include_historical)
    all_rows = rows  # runtime uses every response, whatever the split
    if split != "all":
        rows = [r for r in rows if r.get("split") == split]
    if not rows:
        sys.exit(f"No rows left after filtering to split '{split}'.")
    unknown = {r["condition"] for r in rows} - set(CONDITIONS)
    if unknown:
        warnings.append(f"ignored unknown condition(s): {sorted(unknown)}")
        rows = [r for r in rows if r["condition"] in CONDITIONS]

    methods = sorted({r["method"] for r in rows})
    if base_method not in methods:
        if len(methods) == 1:
            warnings.append(f"baseline method '{base_method}' not found; using the only method present, '{methods[0]}'")
            base_method = methods[0]
        else:
            sys.exit(f"Baseline method '{base_method}' not found. Methods in the files: {methods}. Use --baseline-method.")

    templates = load_templates(corpus, rows)
    if not templates:
        warnings.append(f"no template information found (corpus folder '{corpus}'); template breakdown and interval skipped")
    providers: dict[str, str] = {}
    for r in rows:
        providers.setdefault(r["model"], r.get("provider") or "")
    info, guessed = load_model_info(models_path, providers)
    if models_path is None or not models_path.is_file():
        warnings.append(f"model details file '{models_path}' not found; developer, origin and size were guessed from names")

    cells_by_method = {m: build_cells([r for r in rows if r["method"] == m]) for m in methods}
    base_rows = [r for r in rows if r["method"] == base_method]
    cells = cells_by_method[base_method]
    warnings.extend(coverage_warnings(cells))

    mc = model_condition_table(base_rows, cells)
    skew = skew_table(cells, templates, bootstrap, seed)
    for s in skew:
        s.update({k: info[s["model"]][k] for k in ("group", "developer", "origin", "access", "params_b", "quantization")})
    return {
        "files": files, "rows": rows, "split": split, "base_method": base_method, "methods": methods,
        "guessed": guessed, "warnings": warnings, "templates": templates, "info": info, "cells": cells,
        "mc": mc, "skew": skew, "groups": group_table(skew, info), "categories": category_table(cells, templates),
        "overall": overall_effects(cells, templates, bootstrap, seed),
        "mt": model_template_table(cells, templates),
        "method_rows": method_table(cells_by_method, base_method, removal_method, templates) if len(methods) > 1 else [],
        "runtime": runtime_table(all_rows), "extras": extra_metrics(base_rows, cells, info, templates),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Aggregate metadata-study result files into comparison tables.")
    ap.add_argument("inputs", nargs="+", type=Path, help="result .jsonl/.csv files and/or folders containing them")
    ap.add_argument("--corpus", type=Path, default=Path("corpus"), help="corpus folder, for template breakdowns (default: corpus)")
    ap.add_argument("--models", type=Path, default=Path(__file__).with_name("models.csv"),
                    help="model details file (default: models.csv next to this script)")
    ap.add_argument("--out", type=Path, default=Path("aggregate_out"), help="output folder (default: aggregate_out)")
    ap.add_argument("--split", choices=["heldout", "dev", "all"], default="heldout", help="which cases to use (default: heldout)")
    ap.add_argument("--baseline-method", default=DEFAULT_METHOD, help="name of the undefended method (default: ordinary)")
    ap.add_argument("--removal-method", default="removal", help="name of the description-removal method (default: removal)")
    ap.add_argument("--include-historical", action="store_true",
                    help="keep CSV rows whose role is \"historical\" (left out by default)")
    ap.add_argument("--bootstrap", type=int, default=5000, help="bootstrap draws for the template interval")
    ap.add_argument("--seed", type=int, default=545, help="random seed for the bootstrap")
    args = ap.parse_args(argv)

    a = analyse(args.inputs, args.corpus, args.models, args.split, args.baseline_method, args.removal_method, args.bootstrap, args.seed,
                args.include_historical)

    args.out.mkdir(parents=True, exist_ok=True)
    write_csv(args.out / "model_condition.csv", a["mc"])
    write_csv(args.out / "model_skew.csv", a["skew"])
    write_csv(args.out / "overall_effects.csv", a["overall"])
    write_csv(args.out / "group_summary.csv", a["groups"])
    write_csv(args.out / "category_condition.csv", a["categories"])
    write_csv(args.out / "model_template.csv", a["mt"])
    write_csv(args.out / "method_comparison.csv", a["method_rows"])
    write_csv(args.out / "runtime.csv", a["runtime"])
    for i, (_, table) in enumerate(a["extras"], 1):
        write_csv(args.out / f"extra_{i}.csv", table)
    write_summary(args.out / "summary.md", files=a["files"], rows=a["rows"], split=a["split"], base_method=a["base_method"],
                  methods=a["methods"], guessed=a["guessed"], warnings=a["warnings"], mc=a["mc"], skew=a["skew"],
                  groups=a["groups"], overall=a["overall"], categories=a["categories"], mt=a["mt"], method_rows=a["method_rows"],
                  runtime=a["runtime"], extras=a["extras"], templates=a["templates"])

    print(f"Read {len(a['rows'])} responses from {len(a['files'])} file(s), {len(a['cells'])} model(s), split={a['split']}, methods={a['methods']}")
    print(f"{'model':26} {'FN absent':>10} {'FN misleading':>14} {'skew':>7}  lost/gained       p")
    for s in a["skew"]:
        print(f"{s['model']:26} {pct(s['fn_absent']):>10} {pct(s.get('fn_misleading')):>14} {pp(s.get('skew_misleading')):>7}  "
              f"{str(s.get('lost_misleading', '')) + '/' + str(s.get('gained_misleading', '')):11} {pval(s.get('p_misleading')):>7}")
    for w in a["warnings"]:
        print("warning:", w)
    print(f"Tables written to {args.out}/ (start with summary.md)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
