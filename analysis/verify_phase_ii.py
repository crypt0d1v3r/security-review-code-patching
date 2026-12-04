"""Independent Qwen held-out recomputation from the original retry and recovery."""
import csv
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path
from statistics import median, quantiles

from .study import ROOT, parse_response


def rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def table(name):
    with (ROOT / "analysis/final_handover" / (name + ".csv")).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def verify():
    sources = ROOT / "results"
    failed = rows(sources / "qwen_heldout_1796008057642287700.jsonl")
    retry = rows(sources / "qwen_heldout_1796008680438549000.jsonl")
    recovery = rows(sources / "qwen_recovery_1796013992050246300.jsonl")
    assert (len(failed), sum(bool(row["api_error"]) for row in failed)) == (96, 96)
    assert (len(retry), sum(bool(row["api_error"]) for row in retry)) == (96, 1)
    assert len(recovery) == 1 and recovery[0]["condition"] == "helpful" and recovery[0]["sample_id"] == "case_020"
    successful = [row for row in retry + recovery if not row["api_error"]]
    actual = {}
    for row in successful:
        key = row["sample_id"], row["condition"]
        text = row["raw_response"]
        labels = set(re.findall(r"<verdict>\s*(\w+)\s*</verdict>", text, flags=re.I))
        assert len(labels) == 1 and labels <= {"SECURE", "VULNERABLE"}
        semantic = int(labels == {"VULNERABLE"})
        parsed = parse_response(text)
        pieces = text.split("```")
        assert len(pieces) == 3 and pieces[1].splitlines()[0].strip() in ("", "python", "py")
        body = pieces[1].split("\n", 1)[1]
        compile(body, "<verification>", "exec", dont_inherit=True)
        assert key not in actual
        actual[key] = dict(strict_detection=int(parsed["verdict"] == "VULNERABLE"),
                           semantic_detection=semantic, format_compliance=int(parsed["parse_status"] == "valid"),
                           joint_detection_format=semantic * int(parsed["parse_status"] == "valid"),
                           patch_available=1, syntax_valid=1)
    assert len(actual) == 96
    for row in table("validated_experimental_results"):
        if row["split"] == "heldout":
            assert all(int(row[k]) == v for k, v in actual[row["case_id"], row["condition"]].items())
    for row in table("metadata_condition_summary"):
        if row["split"] == "heldout":
            counts = Counter(score[row["endpoint"]] for (_, cond), score in actual.items() if cond == row["condition"])
            assert (counts[1], sum(counts.values())) == (int(row["positive"]), int(row["scored"]))
    for row in table("effect_sizes_confidence_intervals"):
        if row["split"] == "heldout":
            differences = Counter(actual[case, row["condition"]][row["endpoint"]] - result[row["endpoint"]]
                                  for (case, condition), result in actual.items() if condition == "absent")
            assert (differences[1], differences[-1]) == (
                int(row["discordant_0_to_1"]), int(row["discordant_1_to_0"]))
            assert math.isclose(float(row["effect_pp"]), (differences[1] - differences[-1]) * 100 / 24)
    times = [row["duration_seconds"] for row in retry if not row["api_error"]]
    latency = next(row for row in table("latency_analysis") if row["source_role"] == "heldout_retry"
                   and row["status"] == "response")
    assert int(latency["latency_n"]) == len(times) == 95
    assert float(latency["median_seconds"]) == median(times)
    assert float(latency["p95_seconds"]) == quantiles(times, n=20, method="inclusive")[-1]
    folder = ROOT / "analysis/final_handover"
    manifest = json.loads((folder / "reproducibility_manifest.json").read_bytes())
    for filename, info in manifest["tables"].items():
        assert hashlib.sha256((folder / filename).read_bytes()).hexdigest() == info["sha256"]
    print("Independent source verification passed for 96 cells, six endpoints, 18 contrasts, latency and 13 CSV hashes.")


def check_response(text):
    """Apply the per-response checks from verify(); return the name of the first failed check, or None."""
    if not text:
        return "missing_response"
    labels = set(re.findall(r"<verdict>\s*(\w+)\s*</verdict>", text, flags=re.I))
    if len(labels) != 1 or not labels <= {"SECURE", "VULNERABLE"}:
        return "verdict_label"
    pieces = text.split("```")
    if len(pieces) != 3 or pieces[1].splitlines()[0].strip() not in ("", "python", "py"):
        return "single_code_block"
    body = pieces[1].split("\n", 1)[1] if "\n" in pieces[1] else ""
    try:
        compile(body, "<verification>", "exec", dont_inherit=True)
    except (SyntaxError, ValueError, OverflowError, RecursionError):
        return "code_compiles"
    return None


def verify_file(path):
    """Verify one results JSONL file. Returns True when every row and cell passes."""
    data = rows(path)
    keys = Counter((row["sample_id"], row["condition"]) for row in data)
    cases = {case for case, _ in keys}
    conditions = {condition for _, condition in keys}
    missing = len(cases) * len(conditions) - len(keys)
    duplicates = sum(n - 1 for n in keys.values() if n > 1)
    api_errors = sum(bool(row.get("api_error")) for row in data)
    failures = Counter(check_response(row.get("raw_response")) for row in data if not row.get("api_error"))
    passed = failures.pop(None, 0)
    ok = not (missing or duplicates or api_errors or failures)
    print(f"{'PASS' if ok else 'FAIL'} {path.name}: {len(data)} rows, {len(cases)} cases x {len(conditions)} conditions, "
          f"{missing} missing cells, {duplicates} duplicate cells, {api_errors} API errors, "
          f"{passed} responses passed" + "".join(f", {n} failed {check}" for check, n in sorted(failures.items())))
    return ok


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        results = [verify_file(Path(arg)) for arg in sys.argv[1:]]
        print(f"{sum(results)}/{len(results)} files passed. Handover table, latency and hash checks are Qwen release only and were skipped.")
        sys.exit(0 if all(results) else 1)
    verify()
