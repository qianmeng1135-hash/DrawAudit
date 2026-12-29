import math
import unittest
from fractions import Fraction

from drawaudit.stats import binomial_survival, brier, paired, probability_metrics, wilson


class StatisticsTests(unittest.TestCase):
    def test_exact_binomial_against_rational_sum(self):
        for n in (1, 2, 7, 24, 61):
            for p in (Fraction(1, 2), Fraction(3, 50), Fraction(19, 20)):
                for k in range(n + 1):
                    exact = sum(math.comb(n, j) * p**j * (1 - p) ** (n - j) for j in range(k, n + 1))
                    got = binomial_survival(k, n, float(p))
                    self.assertTrue(math.isclose(got, float(exact), rel_tol=2e-13), (k, n, p))

    def test_binomial_edges(self):
        for k, n, p, value in [(0, 0, 0, 1), (1, 0, 1, 0), (1, 5, 0, 0), (5, 5, 1, 1), (11, 10, 0.4, 0)]:
            self.assertEqual(binomial_survival(k, n, p), value)
        for n, p in [(-1, 0.3), (3, -0.1), (3, 1.1), (3, math.nan)]:
            with self.assertRaises(ValueError):
                binomial_survival(1, n, p)

    def test_large_n_no_factorial_overflow(self):
        self.assertEqual(binomial_survival(50000, 99999, 0.5), 0.5)
        self.assertAlmostEqual(binomial_survival(458, 7322, 0.06), 0.185097543858694, places=12)
        self.assertGreater(binomial_survival(1000, 1000, 0.5), 0)
        self.assertAlmostEqual(binomial_survival(49999, 100000, 0.5), 0.5037846388597801, places=12)

    def test_wilson_boundaries(self):
        self.assertIsNone(wilson(0, 0))
        self.assertEqual(wilson(0, 15)[0], 0)
        self.assertEqual(wilson(15, 15)[1], 1)
        self.assertAlmostEqual(wilson(0, 30)[1], 0.1135133931739688)
        self.assertAlmostEqual(wilson(5, 10)[0], 0.236593090512564)
        with self.assertRaises(ValueError):
            wilson(4, 3)

    def test_paired_conditional(self):
        self.assertIsNone(paired(0, 0, 10)["p_one_sided"])
        self.assertEqual(paired(3, 0, 100)["p_one_sided"], 1 / 8)
        self.assertAlmostEqual(paired(1, 2, 1)["p_one_sided"], 7 / 8)
        self.assertEqual(paired(223, 222, 6877)["p_one_sided"], 0.5)
        with self.assertRaises(ValueError):
            paired(-1, 2, 0)

    def test_brier_mismatched_lengths(self):
        with self.assertRaises(ValueError):
            brier([0.1, 0.2], [1])

    def test_log_and_calibration(self):
        scores = probability_metrics([0, 0.1, 0.99, 1], [0, 0, 1, 1])
        self.assertAlmostEqual(scores["log_loss"], -(math.log(0.9) + math.log(0.99)) / 4)
        self.assertEqual([r["bin"] for r in scores["calibration"]], [0, 1, 9])
        self.assertEqual(scores["calibration"][-1]["n"], 2)
        self.assertAlmostEqual(scores["ece10"], 0.0275)
        self.assertEqual(scores["impossible"], 0)

    def test_infinite_loss_does_not_leak_non_finite_json(self):
        scores = probability_metrics([0, 1], [1, 0])
        self.assertEqual(scores["impossible"], 2)
        self.assertIsNone(scores["log_loss"])
        self.assertEqual(scores["brier"], 1.0)
