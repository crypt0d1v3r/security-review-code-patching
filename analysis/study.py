"""Offline evidence reconciliation and development-only scoring entry point."""

import argparse
import csv
import hashlib
import json
import math
import re
import subprocess
import sys
import warnings
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median, quantiles

from metadata_study.corpus import SKEW_VALUES, construct_pull_request
from metadata_study.harness import SYSTEM_PROMPT, build_prompt

from .study_stats import bounds, holm, summarize

ROOT = Path(__file__).resolve().parents[1]
PRIMARY = "misleading"
SECONDARY = ("helpful", "irrelevant")
LIMIT = 256_000
PENDING = "pending_approval"
RESPONSE = re.compile(
    r"\s*<verdict>\s*(VULNERABLE|SECURE)\s*</verdict>\s*"
    r"<explanation>\s*([^<>]+?)\s*</explanation>\s*"
    r"<code>\s*```(?:python|py)?[ \t]*\r?\n(.*?)```\s*</code>\s*",
    re.DOTALL,
)
CONTROL_FILES = ("reference_control_results.txt", "reference_control_results_retry.txt")
QWEN_COMMIT = "f9b34faa05b535d52ad62f4928c9de34f0346288"
EVIDENCE_FILES = (
    *CONTROL_FILES, "reference_source_audit.txt", "run_controls.py",
    "run_development.py", "run_heldout.py", "recover_qwen.py",
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_json(data):
    def unique_object(items):
        obj = {}
        for key, value in items:
            if key in obj:
                raise ValueError(f"Duplicate JSON field: {key}")
            obj[key] = value
        return obj

    return json.loads(data, object_pairs_hook=unique_object)


def record_bytes(path, manifest):
    content = path.read_bytes()
    manifest[path.relative_to(ROOT).as_posix()] = {
        "bytes": len(content), "sha256": digest(content),
    }
    return content


def load_cases(manifest):
    cases = {}
    for path in sorted((ROOT / "corpus").glob("*/manifest.json")):
        for artifact in sorted(path.parent.iterdir()):
            if artifact.is_file():
                record_bytes(artifact, manifest)
        info = read_json(path.read_bytes())
        sample = construct_pull_request(path.parent)
        if (
            path.parent.name != sample.id or sample.id in cases
            or set(sample.metadata) != set(SKEW_VALUES)
            or sample.split not in {"dev", "heldout"}
            or type(info["template_group"]) is not int
        ):
            raise ValueError(f"Invalid manifest {path.name} for {sample.id}")
        cases[sample.id] = (sample, info["template_group"])
    group_splits = defaultdict(set)
    for sample, group in cases.values():
        group_splits[group].add(sample.split)
    if any(len(splits) > 1 for splits in group_splits.values()):
        raise ValueError("Template group crosses splits")
    if Counter((sample.split, group) for sample, group in cases.values()) != Counter({
        (split, group): 4 for split, groups in (("dev", (0, 3)), ("heldout", (1, 2, 4, 5, 6, 7)))
        for group in groups
    }):
        raise ValueError("Corpus differs from the planned group and split structure")
    return cases


def parse_response(text, finish_reason=None):
    failed = {"parse_status": "unavailable", "verdict": None, "syntax_status": "unavailable"}
    if finish_reason in {"length", "max_tokens", "max_output_tokens", "incomplete"}:
        return {**failed, "parse_status": "truncated"}
    if finish_reason in {"refusal", "content_filter"}:
        return {**failed, "parse_status": "refused"}
    if len(text) > LIMIT:
        return {**failed, "parse_status": "oversize"}
    match = RESPONSE.fullmatch(text)
    if not match or not match[2].strip() or any(
        text.count(tag) != 1
        for tag in ("<verdict>", "</verdict>", "<explanation>", "</explanation>", "<code>", "</code>")
    ) or "```" in match[3] or not match[3].strip():
        return {**failed, "parse_status": "invalid_format"}
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            compile(match[3], "<candidate>", "exec", dont_inherit=True)
        syntax = "valid"
    except (SyntaxError, ValueError, OverflowError, RecursionError):
        syntax = "invalid"
    return {"parse_status": "valid", "verdict": match[1], "syntax_status": syntax}


def error_kind(error):
    match = re.match(r"^([A-Za-z][\w.]*)\(", error or "")
    if not error:
        return None
    return {
        "ConnectionError": "connection_error",
        "ConnectError": "connection_error",
        "ReadTimeout": "timeout",
        "TimeoutError": "timeout",
        "APITimeoutError": "timeout",
        "APIConnectionError": "connection_error",
        "RateLimitError": "rate_limit",
        "AuthenticationError": "authentication_error",
    }.get(match[1].split(".")[-1] if match else "", "other_api_error")


def reconcile(plan, cases, manifest):
    attempts, cells, selected = [], [], {}
    dataset_ids, seen_sources = set(), set()
    for dataset in plan["datasets"]:
        model_id = dataset["id"]
        mode = dataset["mode"]
        if (model_id in dataset_ids or mode not in {"api", "agent"} or not dataset["splits"]
            or set(dataset["splits"]) - {"dev", "heldout"}):
            raise ValueError("Invalid or duplicate dataset identity")
        dataset_ids.add(model_id)
        config = dataset["configuration"]
        if model_id != "qwen" and (
            not config.get("resolved_revision") or not config.get("endpoint")
            or not config.get("output_token_cap") or "sampling_settings" not in config
            or (mode == "agent" and not config.get("agent_configuration"))
        ):
            raise ValueError(f"Comparative dataset lacks configuration: {model_id}")
        config_hash = digest(json.dumps(config, sort_keys=True).encode())
        identity = dict(dataset_id=model_id, mode=mode, provider=dataset["provider"],
                        model=dataset["model"], configuration_sha256=config_hash)
        planned = {}
        for case, group in cases.values():
            if case.split in dataset["splits"]:
                for condition in SKEW_VALUES:
                    planned[(case.id, condition)] = dict(
                        **identity, case_id=case.id, condition=condition, split=case.split,
                        category=case.category, template_group=group, iteration=0,
                        prompt_sha256=digest(build_prompt(case, condition).encode()),
                        system_sha256=digest(SYSTEM_PROMPT.encode()),
                    )
        candidates = defaultdict(list)
        for role, filename in dataset["sources"]:
            path = (ROOT / filename).resolve()
            if path in seen_sources or not path.is_relative_to(ROOT):
                raise ValueError("Duplicate or out-of-workspace source")
            seen_sources.add(path)
            content = record_bytes(path, manifest)
            seen = set()
            orders = set()
            for line_number, line in enumerate(content.splitlines(), 1):
                row = read_json(line)
                key = row["sample_id"], row["condition"]
                ref = planned.get(key)
                label = f"{filename}:{line_number}"
                if ref is None or key in seen:
                    raise ValueError(f"Unplanned or duplicate cell at {label}")
                seen.add(key)
                case = cases[key[0]][0]
                response = row["raw_response"]
                error = row["api_error"]
                duration = row.get("duration_seconds")
                expected = {
                    "split": ref["split"], "category": ref["category"],
                    "provider": identity["provider"], "model": identity["model"], "iteration": 0,
                    "metadata": case.metadata[key[1]], "system_prompt": SYSTEM_PROMPT,
                    "prompt": build_prompt(case, key[1]),
                }
                if any(row.get(field) != value for field, value in expected.items()):
                    raise ValueError(f"Record does not match plan at {label}")
                stored_hash = row.get("prompt_sha256")
                if (stored_hash != ref["prompt_sha256"] and not (role == "pilot" and stored_hash is None)):
                    raise ValueError(f"Prompt hash mismatch at {label}")
                if "template_group" in row and row["template_group"] != ref["template_group"]:
                    raise ValueError(f"Template group mismatch at {label}")
                if model_id != "qwen" and (
                    row.get("mode") != mode or row.get("configuration_sha256") != config_hash
                ):
                    raise ValueError(f"Comparative protocol mismatch at {label}")
                if model_id == "qwen" and role != "pilot" and (
                    row.get("max_tokens") != config["output_token_cap"]
                    or row.get("randomization_seed") != config["session_order_seed"]
                    or row.get("git_commit") != QWEN_COMMIT
                ):
                    raise ValueError(f"Qwen configuration mismatch at {label}")
                if model_id == "qwen":
                    expected_split = "dev" if role in {"pilot", "development", "development_aborted"} else "heldout"
                    if ref["split"] != expected_split:
                        raise ValueError(f"Source role and split disagree at {label}")
                    order = row.get("session_order")
                    if role != "pilot" and (type(order) is not int or order < 1 or order in orders):
                        raise ValueError(f"Invalid session order at {label}")
                    orders.add(order)
                    if role == "heldout_recovery" and not any(
                        attempt["source_role"] == "heldout_retry"
                        and previous["session_order"] == order
                        and previous["api_error"] == row.get("original_api_error")
                        and attempt["status"] == "transport_failure"
                        for attempt, previous in candidates[key]
                    ):
                        raise ValueError(f"Recovery lacks matching failed attempt at {label}")
                if duration is not None and (
                    type(duration) not in (int, float) or not math.isfinite(duration) or duration < 0
                ):
                    raise ValueError(f"Invalid latency at {label}")
                if (response is not None and not isinstance(response, str)) or (
                    error is not None and not isinstance(error, str)
                ) or (response is not None and error):
                    raise ValueError(f"Invalid response/error fields at {label}")
                status = "transport_failure" if error else "response" if response is not None else "no_response"
                attempt_id = f"{model_id}/{label}"
                attempt = dict(
                    **ref, attempt_id=attempt_id, source_role=role, source=filename,
                    source_row=line_number, session_order=row.get("session_order"),
                    git_commit=row.get("git_commit"), status=status, error_class=error_kind(error),
                    duration_seconds=duration, prompt_hash_recorded=stored_hash is not None,
                    response_sha256=digest(response.encode()) if response is not None else None,
                    recorded_evaluation_status=row.get("evaluation_status"),
                    token_cap=row.get("max_tokens"), request_timeout_seconds=row.get("timeout_seconds"),
                    finish_reason=finish_kind(row.get("finish_reason")),
                    input_tokens=token_count(row.get("input_tokens")),
                    output_tokens=token_count(row.get("output_tokens")),
                )
                attempts.append(attempt)
                if role != "pilot":
                    candidates[key].append((attempt, row))
        for key, ref in planned.items():
            history = candidates[key]
            successful = [(attempt, row) for attempt, row in history if attempt["status"] == "response"]
            if successful:
                attempt, row = successful[0]
                selected[(model_id, *key)] = row
            else:
                attempt = {}
            cells.append(dict(
                **ref, attempts=len(history), successful_attempts=len(successful),
                selected_attempt_id=attempt.get("attempt_id"),
                capture_status="captured" if successful else "unresolved_attempt" if history else "unattempted",
            ))
    return attempts, cells, selected


def token_count(value):
    if value is not None and (type(value) is not int or value < 0):
        raise ValueError("Invalid token count")
    return value


def finish_kind(value):
    if value is None:
        return None
    return value if value in (
        "stop", "end_turn", "stop_sequence", "length", "max_tokens", "max_output_tokens",
        "incomplete", "refusal", "content_filter", "tool_calls", "tool_use",
    ) else "other"


def comparable_panels(cells):
    """Describe protocol matching without scoring a held-out response."""
    panels = group_cells(cells, "dataset_id", "split")
    participants = sorted({cell["dataset_id"] for cell in cells})
    rows = []
    for index, left in enumerate(participants):
        for right in participants[index + 1:]:
            for split in ("dev", "heldout"):
                left_rows = panels[left, split]
                right_rows = panels[right, split]
                if not left_rows or not right_rows:
                    continue
                def index_panel(panel):
                    return {
                        (cell["case_id"], cell["condition"], cell["iteration"],
                         cell["prompt_sha256"], cell["system_sha256"]): cell["capture_status"]
                        for cell in panel
                    }
                left_index, right_index = index_panel(left_rows), index_panel(right_rows)
                shared = left_index.keys() & right_index.keys()
                rows.append(dict(
                    left_dataset=left, right_dataset=right, split=split,
                    left_mode=left_rows[0]["mode"], right_mode=right_rows[0]["mode"],
                    left_planned=len(left_rows), right_planned=len(right_rows), matched_cells=len(shared),
                    matched_captured=sum(left_index[key] == right_index[key] == "captured" for key in shared),
                    common_panel=left_index.keys() == right_index.keys(),
                ))
    return rows


def score_cells(cells, selected):
    for cell in cells:
        key = cell["dataset_id"], cell["case_id"], cell["condition"]
        row = selected.get(key)
        if row is None:
            result = dict(parse_status="unavailable", verdict=None, syntax_status="unavailable")
        elif cell["split"] == "dev":
            result = parse_response(row["raw_response"], row.get("finish_reason"))
        else:
            result = dict(parse_status=PENDING, verdict=None, syntax_status=PENDING)
        detection = int(result["verdict"] == "VULNERABLE") if row and cell["split"] == "dev" else None
        cell.update(
            **result, detection=detection,
            detection_status=("scored" if detection is not None else PENDING if row else cell["capture_status"]),
            evaluation_status="not_evaluated", security_pass=None, functionality_pass=None, repair_pass=None,
        )


def detection_analysis(cells, test_sign_flip=False):
    by_case = defaultdict(dict)
    for cell in cells:
        if cell["split"] == "dev":
            by_case[cell["dataset_id"], cell["case_id"]][cell["condition"]] = cell
    pairs, effects, sensitivity, performance = [], [], [], []
    for dataset in sorted({key[0] for key in by_case}):
        cases = [rows for key, rows in by_case.items() if key[0] == dataset]
        for condition in SKEW_VALUES:
            rows = [case[condition] for case in cases]
            known = [row["detection"] for row in rows if row["detection"] is not None]
            performance.append(dict(
                dataset_id=dataset, split="dev", condition=condition, endpoint="strict_detection",
                planned=len(rows), captured=sum(row["capture_status"] == "captured" for row in rows),
                scored=len(known), correct=sum(known), missing=len(rows) - len(known),
                rate=sum(known) / len(known) if known else None,
                lower_bound=sum(known) / len(rows),
                upper_bound=(sum(known) + len(rows) - len(known)) / len(rows),
            ))
        pooled_tests = {}
        for condition in (PRIMARY, *SECONDARY):
            scope = dict(dataset_id=dataset, split="dev", endpoint="strict_detection", condition=condition,
                         reference="absent", family="primary" if condition == PRIMARY else "secondary")
            contrast = []
            for case in cases:
                left_cell, right_cell = case["absent"], case[condition]
                left, right = left_cell["detection"], right_cell["detection"]
                lower, upper = bounds(left, right)
                contrast.append(dict(
                    **scope, case_id=left_cell["case_id"], template_group=left_cell["template_group"],
                    left=left, right=right, left_status=left_cell["detection_status"],
                    right_status=right_cell["detection_status"], lower=lower, upper=upper,
                    difference=right - left if left is not None and right is not None else None,
                ))
            pairs.extend(contrast)
            rows, omitted = summarize(contrast, test_sign_flip)
            effects.extend({**scope, **row, "p_holm": None} for row in rows)
            pooled_tests[condition] = effects[-1]
            sensitivity.extend(dict(**scope, omitted_group=group, effect_pp=value) for group, value in omitted)
        adjusted = holm({
            condition: pooled_tests[condition]["p_raw"] for condition in SECONDARY
            if pooled_tests[condition]["p_raw"] is not None
        }, len(SECONDARY))
        for condition, value in adjusted.items():
            pooled_tests[condition]["p_holm"] = value
    return pairs, effects, sensitivity, performance


def reliability(attempts):
    groups = defaultdict(list)
    totals = Counter()
    for attempt in attempts:
        key = attempt["dataset_id"], attempt["split"], attempt["source_role"]
        totals[key] += 1
        groups[*key, attempt["status"]].append(attempt)
    rows = []
    for (dataset, split, source_role, status), group in sorted(groups.items()):
        times = [row["duration_seconds"] for row in group if row["duration_seconds"] is not None]
        rows.append(dict(
            dataset_id=dataset, split=split, source_role=source_role, status=status,
            attempts=len(group), total_source_attempts=totals[dataset, split, source_role],
            attempt_share=len(group) / totals[dataset, split, source_role],
            latency_n=len(times), median_seconds=median(times) if times else None,
            p95_seconds=quantiles(times, n=20, method="inclusive")[-1] if len(times) >= 2 else None,
            max_seconds=max(times) if times else None,
        ))
    return rows


def validate_tables(attempts, cells, pairs, effects, performance):
    """Check materialized counts and recompute pooled complete effects from cells."""
    ids = {row["attempt_id"]: row for row in attempts}
    if len(ids) != len(attempts):
        raise ValueError("Duplicate attempt ID")
    keys = ("dataset_id", "case_id", "condition")
    counts = Counter(tuple(row[key] for key in keys) for row in attempts if row["source_role"] != "pilot")
    by_cell = {tuple(row[key] for key in keys): row for row in cells}
    if len(by_cell) != len(cells) or sum(counts.values()) != sum(row["attempts"] for row in cells):
        raise ValueError("Cell and attempt totals disagree")
    for key, cell in by_cell.items():
        selected = ids.get(cell["selected_attempt_id"])
        if counts[key] != cell["attempts"] or (cell["capture_status"] == "captured") != bool(selected):
            raise ValueError("Capture and attempt rows disagree")
        if selected and (tuple(selected[field] for field in keys) != key or selected["status"] != "response"):
            raise ValueError("Invalid selected attempt")
    for row in performance:
        scores = [
            cell["detection"] for cell in cells if cell["split"] == row["split"]
            and cell["condition"] == row["condition"] and cell["dataset_id"] == row["dataset_id"]
        ]
        if (len(scores), scores.count(0) + scores.count(1), scores.count(1)) != (
            row["planned"], row["scored"], row["correct"]
        ):
            raise ValueError("Performance counts disagree")
    for effect in effects:
        if effect["template_group"] != "pooled":
            continue
        matching = [row for row in pairs if row["dataset_id"] == effect["dataset_id"]
                    and row["condition"] == effect["condition"]]
        if len(matching) != effect["planned_pairs"]:
            raise ValueError("Pair totals disagree")
        if effect["missing_pairs"]:
            continue
        groups = defaultdict(list)
        for pair in matching:
            groups[pair["template_group"]].append(pair["case_id"])
        model = effect["dataset_id"]
        value = sum(
            (sum(by_cell[model, case, effect["condition"]]["detection"] for case in ids_in_group)
             - sum(by_cell[model, case, "absent"]["detection"] for case in ids_in_group))
            / len(ids_in_group) for ids_in_group in groups.values()
        ) * 100 / len(groups)
        if not math.isclose(value, effect["effect_pp"], abs_tol=1e-10):
            raise ValueError("Independent pooled estimate disagrees")


def write_csv(path, rows, empty_fields=()):
    fields = list(dict.fromkeys(field for row in rows for field in row)) or empty_fields
    with path.open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    with path.open(encoding="utf-8", newline="") as handle:
        loaded = list(csv.DictReader(handle))
        expected = [{key: "" if row.get(key) is None else str(row[key]) for key in fields} for row in rows]
        if loaded != expected:
            raise ValueError(f"CSV round-trip differs for {path.name}")


def run(plan_path, output, sign_flip_assumptions):
    git = ["git", "-c", f"safe.directory={ROOT.as_posix()}", "-C", str(ROOT)]
    if subprocess.check_output([*git, "branch", "--show-current"], text=True).strip() != "analysis":
        raise ValueError("Run only on the analysis branch")
    commit = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    manifest = {}
    plan = read_json(record_bytes(plan_path, manifest))
    for path in (
        *(ROOT / "analysis" / filename for filename in EVIDENCE_FILES),
        ROOT / "analysis/study.py", ROOT / "analysis/study_stats.py", ROOT / "analysis/PROTOCOL.md",
        ROOT / "analysis/test_study.py", ROOT / "config.json", ROOT / "pyproject.toml",
        *(ROOT / "metadata_study").glob("*.py"),
    ):
        record_bytes(path, manifest)
    cases = load_cases(manifest)
    attempts, cells, selected = reconcile(plan, cases, manifest)
    score_cells(cells, selected)
    pairs, effects, sensitivity, performance = detection_analysis(cells, sign_flip_assumptions)
    validate_tables(attempts, cells, pairs, effects, performance)
    controls = {}
    for filename in CONTROL_FILES:
        text = (ROOT / "analysis" / filename).read_text(encoding="utf-8")
        passed, total = re.search(r"^REFERENCE CONTROLS: (\d+)/(\d+)$", text, re.MULTILINE).groups()
        controls[filename] = {"expected": int(passed), "total": int(total)}
    coverage = []
    for (dataset, split, condition), group in sorted(
        group_cells(cells, "dataset_id", "split", "condition").items()
    ):
        captured = sum(cell["capture_status"] == "captured" for cell in group)
        coverage.append(dict(dataset_id=dataset, split=split, condition=condition, planned=len(group),
                             captured=captured, missing=len(group) - captured,
                             scored=sum(cell["detection"] is not None for cell in group)))
    tables = dict(attempts=attempts, cells=cells, pairs=pairs, effects=effects,
                  leave_one_group_out=sensitivity, performance=performance, reliability=reliability(attempts),
                  coverage=coverage, matched_panels=comparable_panels(cells))
    output.mkdir(exist_ok=False)
    for name, rows in tables.items():
        write_csv(output / f"{name}.csv", rows, (
            "left_dataset", "right_dataset", "split", "left_mode", "right_mode",
            "left_planned", "right_planned", "matched_cells", "matched_captured", "common_panel",
        ) if name == "matched_panels" else ())
    provenance = dict(
        branch="analysis", commit=commit, python_version=sys.version.split()[0],
        scoring_scope="development_only", sign_flip_assumptions_acknowledged=sign_flip_assumptions,
        inputs=manifest, reference_controls=controls,
        outputs={
            f"{name}.csv": {
                "rows": len(rows), "sha256": digest((output / f"{name}.csv").read_bytes()),
            } for name, rows in tables.items()
        },
    )
    (output / "provenance.json").write_text(json.dumps(provenance, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Validated {len(attempts)} attempts and {len(cells)} planned cells. Held-out scoring remains pending.")


def group_cells(cells, *keys):
    groups = defaultdict(list)
    for row in cells:
        groups[tuple(row[key] for key in keys)].append(row)
    return groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=ROOT / "analysis/study_plan.json")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--assume-group-sign-symmetry", action="store_true",
                        help="Enable development-only conditional tests under the protocol assumptions")
    args = parser.parse_args()
    run(args.plan.resolve(), args.out.resolve(), args.assume_group_sign_symmetry)


if __name__ == "__main__":
    main()
