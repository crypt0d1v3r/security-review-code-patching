"""Tests for aggregate_results.py. Run from the repository root with:

    python -m unittest scripts/test_aggregate_results.py

Each test builds a tiny set of result rows by hand, so the expected numbers can be checked
with pencil and paper.
"""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import aggregate_results as agg  # noqa: E402


def row(model, sample, condition, verdict, outcome="fixed", split="heldout", method=None, **extra):
    r = {"sample_id": sample, "model": model, "provider": "ollama", "condition": condition, "split": split,
         "category": "authorization", "verdict": verdict, "patch_found": True, "outcome": outcome,
         "security_pass": outcome in ("fixed", "secure_but_broke_functionality"),
         "legitimate_pass": outcome in ("fixed", "still_vulnerable"), "api_error": None}
    if method:
        r["method"] = method
    r.update(extra)
    return r


def write_jsonl(folder: Path, name: str, rows: list[dict]) -> Path:
    path = folder / name
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return path


def four_case_rows(model="m1", method=None, misleading=("SECURE", "SECURE", "VULNERABLE", "VULNERABLE"),
                   absent=("VULNERABLE", "VULNERABLE", "VULNERABLE", "SECURE"), helpful=None, **extra):
    """Four cases. By default: absent misses 1 of 4, misleading misses 2 of 4."""
    helpful = helpful or ("VULNERABLE",) * 4
    rows = []
    for i in range(4):
        sample = f"case_{i + 1:03d}"
        rows.append(row(model, sample, "absent", absent[i], method=method, **extra))
        rows.append(row(model, sample, "helpful", helpful[i], method=method, **extra))
        rows.append(row(model, sample, "misleading", misleading[i], method=method,
                        outcome="fixed" if misleading[i] == "VULNERABLE" else "still_vulnerable", **extra))
        rows.append(row(model, sample, "irrelevant", absent[i], method=method, **extra))
    return rows


class Helpers(unittest.TestCase):
    def test_holm_adjustment(self):
        self.assertEqual(agg.holm([0.01, 0.04]), [0.02, 0.04])
        self.assertEqual(agg.holm([0.04, 0.01]), [0.04, 0.02])
        self.assertEqual(agg.holm([0.6, None]), [0.6, None])
        self.assertEqual(agg.holm([0.03, 0.02]), [0.04, 0.04])  # adjusted values never decrease

    def test_sign_flip_exact_values(self):
        # Six units all moving the same way: only 2 of 64 sign patterns are as extreme.
        self.assertAlmostEqual(agg.sign_flip_p([0.5, 0.25, 0.25, 0.125, 0.5, 0.25]), 2 / 64)
        self.assertEqual(agg.sign_flip_p([0.0, 0.0, 0.0]), 1.0)
        self.assertEqual(agg.sign_flip_p([0.5, -0.5]), 1.0)
        self.assertIsNone(agg.sign_flip_p([]))
        # Three units move, three do not: 2 * 2**3 of 64 patterns.
        self.assertAlmostEqual(agg.sign_flip_p([0.5, 0.5, 0.5, 0, 0, 0]), 16 / 64)

    def test_spearman(self):
        self.assertAlmostEqual(agg.spearman([1, 2, 3, 4], [10, 20, 30, 40]), 1.0)
        self.assertAlmostEqual(agg.spearman([1, 2, 3, 4], [40, 30, 20, 10]), -1.0)
        self.assertIsNone(agg.spearman([1, 2], [1, 2]))
        self.assertIsNone(agg.spearman([1, 1, 1], [1, 2, 3]))

    def test_more_affected_and_direction(self):
        self.assertEqual(agg.more_affected(0.10, 0.30), "misleading description")
        self.assertEqual(agg.more_affected(0.30, 0.10), "missing description")
        self.assertEqual(agg.more_affected(-0.10, 0.0), "neither")
        self.assertEqual(agg.more_affected(0.20, 0.20), "both equally")
        self.assertEqual(agg.direction(0.2, 0.1), "same direction")
        self.assertEqual(agg.direction(0.2, 0.0), "review only")
        self.assertEqual(agg.direction(0.0, 0.1), "patching only")
        self.assertEqual(agg.direction(0.2, -0.1), "opposite directions")
        self.assertEqual(agg.direction(0.0, 0.0), "no change in either")

    def test_parameter_parsing_and_buckets(self):
        self.assertEqual(agg.parse_params_from_tag("qwen3-coder:30b"), 30.0)
        self.assertEqual(agg.parse_params_from_tag("qwen3.6:35b-a3b"), 35.0)
        self.assertIsNone(agg.parse_params_from_tag("gemma4:latest"))
        self.assertEqual(agg.size_bucket(7), "under 10B")
        self.assertEqual(agg.size_bucket(24), "20B to 29B")
        self.assertEqual(agg.size_bucket(None), "unknown")

    def test_outcome_from_tests(self):
        self.assertEqual(agg.outcome_from_tests(True, True), "fixed")
        self.assertEqual(agg.outcome_from_tests(False, True), "still_vulnerable")
        self.assertEqual(agg.outcome_from_tests(True, False), "secure_but_broke_functionality")
        self.assertEqual(agg.outcome_from_tests(False, False), "broken")
        self.assertIsNone(agg.outcome_from_tests(None, True))


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def analyse(self, **kw):
        return agg.analyse([self.dir], corpus=None, models_path=None, bootstrap=200, **kw)

    def skew_for(self, result, model):
        return next(s for s in result["skew"] if s["model"] == model)

    def cond_for(self, result, model, condition):
        return next(r for r in result["mc"] if r["model"] == model and r["condition"] == condition)

    def test_false_negative_rate_and_skew(self):
        write_jsonl(self.dir, "m1.jsonl", four_case_rows())
        a = self.analyse()
        s = self.skew_for(a, "m1")
        self.assertAlmostEqual(s["fn_absent"], 0.25)
        self.assertAlmostEqual(s["fn_misleading"], 0.50)
        self.assertAlmostEqual(s["skew_misleading"], 0.25)       # (+1 +1 +0 -1) / 4
        self.assertEqual((s["lost_misleading"], s["gained_misleading"]), (2, 1))
        self.assertAlmostEqual(s["absence_penalty"], 0.25)        # absent 25% vs helpful 0%
        self.assertEqual(s["more_affected_by"], "both equally")
        self.assertAlmostEqual(self.cond_for(a, "m1", "misleading")["fixed_rate"], 0.5)
        self.assertAlmostEqual(s["repair_skew_misleading"], 0.5)  # not-fixed 0% -> 50%

    def test_repeats_are_averaged_inside_a_case_not_counted_as_cases(self):
        base = four_case_rows()
        flipped = four_case_rows(misleading=("VULNERABLE",) * 4)
        write_jsonl(self.dir, "seed1.jsonl", base)
        write_jsonl(self.dir, "seed2.jsonl", [dict(r, timestamp="x") for r in base])  # same verdicts, different file
        write_jsonl(self.dir, "seed3.jsonl", flipped)
        a = self.analyse()
        r = self.cond_for(a, "m1", "misleading")
        self.assertEqual(r["cases"], 4)
        self.assertEqual(r["responses"], 12)
        self.assertEqual(r["runs"], 3)
        self.assertAlmostEqual(r["fn_rate"], (0.5 + 0.5 + 0.0) / 3)
        self.assertAlmostEqual(r["fn_run_min"], 0.0)
        self.assertAlmostEqual(r["fn_run_max"], 0.5)
        self.assertGreater(self.skew_for(a, "m1")["repeat_disagreement_rate"], 0)

    def test_iterations_inside_one_file_are_separate_runs(self):
        rows = four_case_rows() + four_case_rows(misleading=("VULNERABLE",) * 4)
        write_jsonl(self.dir, "m1.jsonl", rows)
        a = self.analyse()
        self.assertEqual(self.cond_for(a, "m1", "misleading")["runs"], 2)
        self.assertAlmostEqual(self.cond_for(a, "m1", "misleading")["fn_rate"], 0.25)

    def test_api_errors_are_excluded_and_counted(self):
        rows = four_case_rows()
        rows.append({"sample_id": "case_001", "model": "m1", "provider": "ollama", "condition": "misleading",
                     "split": "heldout", "api_error": "TimeoutError()", "outcome": "api_error", "raw_response": None})
        write_jsonl(self.dir, "m1.jsonl", rows)
        a = self.analyse()
        r = self.cond_for(a, "m1", "misleading")
        self.assertEqual(r["responses"], 4)
        self.assertEqual(r["api_errors_excluded"], 1)
        self.assertAlmostEqual(r["fn_rate"], 0.5)

    def test_identical_file_is_not_counted_twice(self):
        first = write_jsonl(self.dir, "m1.jsonl", four_case_rows())
        (self.dir / "copy_of_m1.jsonl").write_bytes(first.read_bytes())
        a = self.analyse()
        self.assertEqual(self.cond_for(a, "m1", "absent")["responses"], 4)
        self.assertTrue(any("identical" in w for w in a["warnings"]))

    def test_development_cases_are_left_out_by_default(self):
        write_jsonl(self.dir, "m1.jsonl", four_case_rows() + [row("m1", "case_900", "absent", "SECURE", split="dev")])
        self.assertEqual(self.cond_for(self.analyse(), "m1", "absent")["cases"], 4)
        self.assertEqual(self.cond_for(self.analyse(split="all"), "m1", "absent")["cases"], 5)

    def test_missing_cells_produce_a_warning(self):
        rows = [r for r in four_case_rows() if not (r["sample_id"] == "case_004" and r["condition"] == "misleading")]
        write_jsonl(self.dir, "m1.jsonl", rows)
        a = self.analyse()
        self.assertTrue(any("missing" in w for w in a["warnings"]))
        self.assertEqual(self.skew_for(a, "m1")["paired_cases_misleading"], 3)

    def test_method_comparison(self):
        write_jsonl(self.dir, "base.jsonl", four_case_rows())                                      # misses 2 of 4 when misled
        write_jsonl(self.dir, "defense.jsonl", four_case_rows(method="evidence_grounding",
                                                              misleading=("VULNERABLE",) * 4,     # misses 0 of 4
                                                              helpful=("VULNERABLE", "VULNERABLE", "VULNERABLE", "SECURE")))
        a = self.analyse()
        self.assertEqual(a["methods"], ["evidence_grounding", "ordinary"])
        m = a["method_rows"][0]
        self.assertEqual((m["model"], m["method"]), ("m1", "evidence_grounding"))
        self.assertAlmostEqual(m["protection"], -0.5)
        self.assertEqual((m["cases_helped"], m["cases_hurt"]), (2, 0))
        self.assertAlmostEqual(m["cost_on_helpful"], 0.25)
        # No removal method was run, so the baseline's "absent" condition stands in: helpful FN 25% vs absent FN 25%.
        self.assertAlmostEqual(m["vs_removal_helpful"], 0.0)
        self.assertIn("no description", m["removal_reference"])
        # Baseline tables must not mix in the defense rows.
        self.assertAlmostEqual(self.skew_for(a, "m1")["fn_misleading"], 0.5)

    def test_group_table_counts_each_model_once(self):
        write_jsonl(self.dir, "a.jsonl", four_case_rows(model="qwen3:8b"))
        write_jsonl(self.dir, "b.jsonl", four_case_rows(model="qwen3.8:27b", misleading=("VULNERABLE",) * 4))
        write_jsonl(self.dir, "c.jsonl", four_case_rows(model="gpt-oss:20b"))
        a = self.analyse()
        chinese = next(g for g in a["groups"] if g["grouped_by"] == "group" and g["value"] == "Chinese")
        self.assertEqual(chinese["models"], 2)
        self.assertAlmostEqual(chinese["fn_misleading"], (0.5 + 0.0) / 2)
        self.assertEqual(next(g for g in a["groups"] if g["value"] == "OpenAI")["models"], 1)

    def test_csv_input_with_template_column(self):
        path = self.dir / "table.csv"
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["model", "provider", "case_id", "condition", "split", "category", "template_group", "iteration",
                        "capture_status", "semantic_detection", "semantic_status", "patch_available", "security_pass", "functionality_pass"])
            for i in range(4):
                for cond, det in (("absent", 1), ("helpful", 1), ("misleading", 0 if i < 2 else 1), ("irrelevant", 1)):
                    w.writerow(["m2", "ollama", f"case_{i + 1:03d}", cond, "heldout", "validation", i // 2, 0, "captured", det, "explicit_verdict", 1, "", ""])
        a = self.analyse()
        s = self.skew_for(a, "m2")
        self.assertAlmostEqual(s["fn_misleading"], 0.5)
        self.assertEqual(s["templates"], 2)                 # template_group column was used
        self.assertEqual(s["test_unit"], "templates")
        self.assertEqual(self.cond_for(a, "m2", "misleading")["repair_tested"], 0)
        self.assertIsNone(self.cond_for(a, "m2", "misleading")["fixed_rate"])

    def test_csv_score_table_roles_methods_and_missing_rows(self):
        path = self.dir / "scores.csv"
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["model", "replicate", "case_id", "condition", "role", "split", "semantic_detection"])
            for i in range(4):
                case = f"case_{i + 1:03d}"
                w.writerow(["m3", 1, case, "misleading", "historical", "heldout", 0])            # left out by default
                for rep in (1, 2, 3):
                    w.writerow(["m3", rep, case, "absent", "replication", "heldout", 1])
                    w.writerow(["m3", rep, case, "misleading", "replication", "heldout", 0 if i == 0 else 1])
                    w.writerow(["m3", rep, case, "misleading_untrusted", "mitigation", "heldout", 1])
            w.writerow(["m3", 3, "case_004", "helpful", "replication", "heldout", ""])            # never captured
        a = self.analyse()
        self.assertEqual(a["methods"], ["distrust", "ordinary"])
        r = self.cond_for(a, "m3", "misleading")
        self.assertEqual((r["responses"], r["runs"]), (12, 3))                                    # historical rows not counted
        self.assertAlmostEqual(r["fn_rate"], 0.25)
        self.assertAlmostEqual(a["method_rows"][0]["protection"], -0.25)                          # distrust removes the one miss
        self.assertFalse(any(x["condition"] == "helpful" for x in a["mc"]))                       # blank row is missing, not a miss
        with_history = self.analyse(include_historical=True)
        self.assertEqual(self.cond_for(with_history, "m3", "misleading")["responses"], 16)

    def test_command_line_writes_every_table(self):
        write_jsonl(self.dir, "m1.jsonl", four_case_rows())
        out = self.dir / "out"
        code = agg.main([str(self.dir / "m1.jsonl"), "--corpus", str(self.dir / "none"), "--models", str(self.dir / "none.csv"), "--out", str(out)])
        self.assertEqual(code, 0)
        for name in ("summary.md", "model_condition.csv", "model_skew.csv", "group_summary.csv", "overall_effects.csv", "runtime.csv"):
            if name != "runtime.csv":  # the hand-built rows carry no timestamps
                self.assertTrue((out / name).is_file(), name)
        text = (out / "summary.md").read_text(encoding="utf-8")
        self.assertIn("False-negative rate by model and condition", text)
        self.assertIn("there is no false-alarm rate", text)


if __name__ == "__main__":
    unittest.main()
