import itertools
import math
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from analysis import study
from analysis.study_stats import bounds, holm, sign_flip, summarize


def response(code="raise RuntimeError('must never execute')", verdict="VULNERABLE"):
    return (
        f"<verdict>{verdict}</verdict>\n<explanation>Reason.</explanation>\n"
        f"<code>\n```python\n{code}\n```\n</code>"
    )


class ParsingTests(unittest.TestCase):
    def test_compiles_without_executing(self):
        self.assertEqual(study.parse_response(response()), {
            "parse_status": "valid", "verdict": "VULNERABLE", "syntax_status": "valid",
        })
        self.assertEqual(study.parse_response(response("return 1"))["syntax_status"], "invalid")

    def test_rejects_extra_or_ambiguous_format(self):
        for text in ("prefix" + response(), response() * 2, response(verdict="secure"),
                     response(code=""), response(code="# ```\nx = 1")):
            with self.subTest(length=len(text)):
                self.assertEqual(study.parse_response(text)["parse_status"], "invalid_format")

    def test_finish_reason_precedes_text(self):
        self.assertEqual(study.parse_response(response(), "length")["parse_status"], "truncated")
        self.assertEqual(study.parse_response("", "refusal")["parse_status"], "refused")

    def test_rejects_duplicate_json_fields(self):
        with self.assertRaises(ValueError):
            study.read_json('{"field": 1, "field": 2}')


class StatisticsTests(unittest.TestCase):
    def test_bounds_against_enumeration(self):
        for left, right in itertools.product((None, 0, 1), repeat=2):
            results = [b - a for a in ((0, 1) if left is None else (left,))
                       for b in ((0, 1) if right is None else (right,))]
            self.assertEqual(bounds(left, right), (min(results), max(results)))

    def test_group_weighting_discordance_and_missingness(self):
        pairs = []
        for group, left, right in ((1, 0, 1), (2, 1, 0), (2, 1, 1), (2, None, 1)):
            lower, upper = bounds(left, right)
            pairs.append(dict(template_group=group, left=left, right=right, lower=lower, upper=upper,
                              difference=None if left is None else right - left))
        rows, loo = summarize(pairs, test_sign_flip=True)
        result = rows[-1]
        self.assertEqual(result["effect_pp"], 25)
        self.assertTrue(math.isclose(result["lower_bound_pp"], 100 / 3))
        self.assertEqual(result["upper_bound_pp"], 50)
        self.assertEqual((result["discordant_0_to_1"], result["discordant_1_to_0"]), (1, 1))
        self.assertEqual(loo, [(1, -50), (2, 100)])
        self.assertIsNone(result["p_raw"])

    def test_sign_flip_against_binomial_and_holm(self):
        for n in range(2, 8):
            self.assertEqual(sign_flip([1] * n), 2 / 2 ** n)
        values = (1, -2, 3)
        subset_sums = [sum(part) for size in range(len(values) + 1)
                       for part in itertools.combinations(values, size)]
        self.assertEqual(sign_flip(values), sum(abs(2 - 2 * x) >= 2 for x in subset_sums) / 8)
        self.assertEqual(holm({"a": .01, "b": .03, "c": .04}, 3), {"a": .03, "b": .06, "c": .06})
        self.assertEqual(holm({"a": .1}, 2), {"a": .2})


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        manifest = {}
        cls.cases = study.load_cases(manifest)
        cls.plan = study.read_json((study.ROOT / "analysis/study_plan.json").read_bytes())

    def test_reconciliation_and_heldout_gate(self):
        attempts, cells, selected = study.reconcile(self.plan, self.cases, {})
        with patch.object(study, "parse_response", wraps=study.parse_response) as parse:
            study.score_cells(cells, selected)
        self.assertEqual(parse.call_count, 32)
        self.assertEqual(Counter((row["split"], row["capture_status"]) for row in cells),
                         {("dev", "captured"): 32, ("heldout", "captured"): 96})
        self.assertEqual(len(attempts), 229)
        target = [row for row in cells if row["case_id"] == "case_020" and row["condition"] == "helpful"][0]
        self.assertIn("qwen_recovery", target["selected_attempt_id"])
        self.assertEqual(target["attempts"], 3)
        self.assertTrue(all(row["verdict"] is None and row["detection"] is None
                            for row in cells if row["split"] == "heldout"))
        pairs, effects, _, performance = study.detection_analysis(cells)
        study.validate_tables(attempts, cells, pairs, effects, performance)
        self.assertEqual(len(pairs), 24)

    def test_matched_panels_retain_modes_and_hashes(self):
        _, cells, _ = study.reconcile(self.plan, self.cases, {})
        other = [{**row, "dataset_id": "agent", "mode": "agent"} for row in cells]
        other[0]["prompt_sha256"] = "different"
        dev = [row for row in study.comparable_panels(cells + other) if row["split"] == "dev"][0]
        self.assertFalse(dev["common_panel"])
        self.assertEqual((dev["left_mode"], dev["right_mode"], dev["matched_cells"]), ("agent", "api", 31))

    def test_csv_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "out.csv"
            study.write_csv(path, [{"number": 7, "missing": None}, {"number": 1, "flag": False}])
            self.assertEqual(path.read_text().splitlines(), ["number,missing,flag", "7,,", "1,,False"])


if __name__ == "__main__":
    unittest.main()
