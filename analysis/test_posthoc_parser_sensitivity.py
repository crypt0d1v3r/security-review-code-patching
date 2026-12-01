"""Targeted tests for the POST HOC parser-sensitivity analysis. Fixtures are SYNTHETIC."""
import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from . import posthoc_parser_sensitivity as ph, study

BODY = "<code>\n```python\ndef f(value):\n    return 1 <= value <= 10\n```\n</code>"


def response(explanation, body=BODY):
    return f"<verdict>VULNERABLE</verdict>\n<explanation>{explanation}</explanation>\n{body}"


class VariantTests(unittest.TestCase):
    def status(self, text):
        return study.parse_response(text)["parse_status"]

    def test_variant_only_admits_angle_brackets_in_explanation(self):
        angle = response("Accepts values >10.")
        plain = response("Accepts values above 10.")
        self.assertEqual(self.status(angle), "invalid_format")
        self.assertEqual(self.status(plain), "valid")
        with ph.angle_brackets_allowed():
            self.assertEqual(self.status(angle), "valid")
            self.assertEqual(self.status(plain), "valid")

    def test_variant_keeps_every_other_strict_check(self):
        missing_close = response("Accepts values >10.", BODY.replace("\n</code>", ""))
        repeated = response("Bad.") + "\n<verdict>SECURE</verdict>"
        prose = "Here is my review.\n" + response("Bad.")
        empty = response("   ")
        with ph.angle_brackets_allowed():
            for text in (missing_close, repeated, prose, empty):
                self.assertEqual(self.status(text), "invalid_format", text)

    def test_frozen_pattern_restored(self):
        frozen = study.RESPONSE
        with self.assertRaises(RuntimeError):
            with ph.angle_brackets_allowed():
                raise RuntimeError
        self.assertIs(study.RESPONSE, frozen)


@unittest.skipUnless((study.ROOT / "results/qwen_heldout_1796008680438549000.jsonl").exists(),
                     "private Qwen ledgers not present")
class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.tables = ph.run(cls.tmp / "out")  # raises unless the frozen rubric reproduces the release

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def row(self, variant, endpoint, condition):
        return next(r for r in self.tables["parser_sensitivity.csv"]
                    if (r["variant"], r["endpoint"], r["condition"]) == (variant, endpoint, condition))

    def test_primary_frozen_and_variant(self):
        frozen = self.row("frozen_strict_rubric", "strict_detection", "misleading")
        variant = self.row("angle_brackets_allowed_in_explanation", "strict_detection", "misleading")
        self.assertAlmostEqual(frozen["effect_pp"], -25 / 3)
        self.assertEqual((frozen["improved"], frozen["declined"]), (1, 3))
        self.assertEqual(variant["effect_pp"], 0)
        self.assertEqual((variant["improved"], variant["declined"]), (2, 2))

    def test_no_verdict_changes(self):
        for condition in ph.CONTRASTS:
            row = self.row("explicit_verdict", "semantic_detection", condition)
            self.assertEqual((row["effect_pp"], row["improved"], row["declined"]), (0, 0, 0))

    def test_failure_causes_account_for_every_format_failure(self):
        total = next(r for r in self.tables["format_failure_causes.csv"] if r["condition"] == "all")
        self.assertEqual((total["missing_close_code_only"], total["angle_bracket_in_explanation_only"],
                          total["both"], total["other"], total["invalid_format"]), (14, 10, 4, 0, 28))
        provenance = json.loads((self.tmp / "out/provenance.json").read_text())
        self.assertEqual(provenance["angle_bracket_failures_by_template_group"], {"7": 14})
        self.assertEqual(provenance["status"], "POST HOC")

    def test_outputs_match_committed_release(self):
        published = study.ROOT / "analysis/posthoc_sensitivity"
        if not published.exists():
            self.skipTest("published post hoc outputs not present")
        for name in ("parser_sensitivity.csv", "format_failure_causes.csv", "template_uncertainty.csv"):
            self.assertEqual((self.tmp / "out" / name).read_bytes(), (published / name).read_bytes(), name)


if __name__ == "__main__":
    unittest.main()
