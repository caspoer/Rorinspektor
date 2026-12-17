"""Known examples for fixed-threshold multilabel evaluation."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from ml007.metrics import evaluate_multilabel, generalization_gap, worst_group_f1


class MetricsTests(unittest.TestCase):
    def test_known_metrics(self):
        y = [[1, 0], [0, 1], [1, 1], [0, 0]]
        p = [[.9, .1], [.6, .7], [.4, .8], [.2, .2]]
        r = evaluate_multilabel(y, p, [.5, .5], bins=2)
        self.assertAlmostEqual(r['per_class']['TK']['f1'], .5)
        self.assertAlmostEqual(r['per_class']['TK']['recall'], .5)
        self.assertAlmostEqual(r['per_class']['TK']['pr_auc'], 5 / 6)
        self.assertEqual(r['per_class']['RE']['f1'], 1.)
        self.assertAlmostEqual(r['macro']['f1'], .75)
        self.assertAlmostEqual(r['per_class']['TK']['brier'], (.01 + .36 + .36 + .04) / 4)
        self.assertAlmostEqual(r['per_class']['TK']['ece'], .225)

    def test_average_precision_ties_and_absent_class(self):
        r = evaluate_multilabel([[1, 0], [0, 0], [1, 0]], [[.8, .1], [.8, .2], [.4, .3]], [.5, .5])
        self.assertAlmostEqual(r['per_class']['TK']['pr_auc'], (1 / 2 + 2 / 3) / 2)
        self.assertIsNone(r['per_class']['RE']['pr_auc'])
        self.assertIsNone(r['per_class']['RE']['f1'])
        self.assertIsNone(r['per_class']['RE']['recall'])
        self.assertEqual(r['macro']['f1_included_classes'], ['TK'])

    def test_worst_group_excludes_insufficient_support(self):
        y = [[1, 0], [0, 1], [1, 0], [0, 1], [0, 0]]
        p = [[.9, .1], [.1, .9], [.1, .9], [.9, .1], [.1, .1]]
        result = worst_group_f1(y, p, [.5, .5], ['a', 'a', 'b', 'b', 'c'])
        self.assertEqual(result['eligible'], {'a': 1.0, 'b': 0.0})
        self.assertEqual(result['worst_group_f1'], 0.0)
        self.assertIn('c', result['excluded_insufficient_support'])
        self.assertIsNone(worst_group_f1(y, p, [.5, .5], ['a'] * 5, min_per_outcome=3)['worst_group_f1'])

    def test_gap(self):
        self.assertAlmostEqual(generalization_gap(.8, .6), .2)
        self.assertIsNone(generalization_gap(None, .6))
        with self.assertRaises(ValueError):
            generalization_gap(float('nan'), .6)

    def test_bad_inputs_are_rejected(self):
        for y, p, t in [([[1, None]], [[.1, .2]], [.5, .5]),
                        ([[1, 0]], [[float('nan'), .2]], [.5, .5]),
                        ([[1, 0]], [[.1, .2]], [.5]),
                        ([[1, 0]], [[1.1, .2]], [.5, .5])]:
            with self.assertRaises(ValueError):
                evaluate_multilabel(y, p, t)
        with self.assertRaises(ValueError):
            worst_group_f1([[1, 0]], [[.5, .5]], [.5, .5], [''])


if __name__ == '__main__':
    unittest.main()
