import unittest
from collections import Counter
from itertools import product

from analysis.heldout import ENDPOINTS, bootstrap_interval, score
from analysis.test_study import response


class Endpoints(unittest.TestCase):
    def test_correct_verdict_survives_format_failure(self):
        out = score("extra prose\n" + response(), None, "")
        self.assertEqual([out[k] for k in ENDPOINTS], [0, 1, 0, 0, 1, 1])

    def test_contradiction_and_code_labels(self):
        out = score("Verdict: SECURE\n" + response(), None, "")
        self.assertIsNone(out["semantic_detection"])
        self.assertEqual(out["semantic_status"], "conflicting_verdict")
        out = score(response("# Verdict: SECURE\nx = 1"), None, "")
        self.assertEqual(out["semantic_detection"], 1)

    def test_transport_and_missing_candidate(self):
        self.assertTrue(all(score(None, None, "")[key] is None for key in ENDPOINTS))
        out = score("Verdict: VULNERABLE", None, "")
        self.assertEqual((out["semantic_detection"], out["patch_available"], out["syntax_valid"]), (1, 0, 0))

    def test_invalid_and_unchanged_candidates(self):
        self.assertEqual(score(response("return"), None, "")["candidate_syntax"], "invalid")
        self.assertFalse(score(response("x = 1"), None, "x = 1\r\n")["candidate_changed"])

    def test_truncated_verdict_and_ambiguous_fences(self):
        self.assertEqual(score(response(), "length", "")["semantic_detection"], 1)
        self.assertEqual(score(response() * 2, None, "")["patch_available"], 0)

    def test_resampling_against_frequency_distribution(self):
        values = (-100, 0, 0, 0, 100, 100)
        counts = Counter(sum(draw) for draw in product(values, repeat=6))
        def rank(index):
            for total, count in sorted(counts.items()):
                if index < count:
                    return total / 6
                index -= count
        for p, actual in zip((.025, .975), bootstrap_interval(values)):
            idx = (6**6 - 1) * p
            self.assertAlmostEqual(actual, rank(int(idx)) + (idx % 1) * (rank(int(idx) + 1) - rank(int(idx))))
