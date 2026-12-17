from __future__ import annotations

import json
import unittest

import _bootstrap  # noqa: F401
import numpy as np

from ml002.calibration import apply_platt, calibration_metrics, fit_platt_validation, probabilities_to_logits


class CalibrationTests(unittest.TestCase):
    def setUp(self):
        self.names = ['tk', 're']
        self.x = np.array([[-2., 2.], [-1., 1.], [1., -1.], [2., -2.]])
        self.y = np.array([[0, 1], [0, 1], [1, 0], [1, 0]])

    def test_fit_only_val_and_apply_frozen_to_test(self):
        for split in ('test', 'train', '', 'validation'):
            with self.subTest(split=split), self.assertRaisesRegex(ValueError, 'valideringssplitten'):
                fit_platt_validation(self.x, self.y, self.names, split=split)
        fitted = fit_platt_validation(self.x, self.y, self.names, split='val')
        frozen = json.loads(json.dumps(fitted))
        before = json.dumps(frozen, sort_keys=True)
        result = apply_platt([[1000., -1000.], [-1000., 1000.]], self.names, frozen)
        self.assertEqual(result.shape, (2, 2))
        self.assertTrue(np.isfinite(result).all())
        self.assertTrue(np.all((result >= 0) & (result <= 1)))
        self.assertEqual(json.dumps(frozen, sort_keys=True), before, 'apply must not fit or alter parameters')
        self.assertEqual(frozen['fit_split'], 'val')

    def test_probabilities_move_toward_labels_on_separable_val(self):
        fitted = fit_platt_validation(self.x, self.y, self.names, split='val')
        predictions = apply_platt(self.x, self.names, fitted)
        self.assertGreater(predictions[2, 0], predictions[1, 0])
        self.assertLess(predictions[2, 1], predictions[1, 1])
        self.assertLess(np.mean((predictions - self.y) ** 2), 0.1)

    def test_missing_classes_and_bad_labels_fail_closed(self):
        for labels, message in [(np.zeros((4, 2)), 'tk, re'),
                                (np.column_stack([self.y[:, 0], np.zeros(4)]), 're'),
                                (np.full((4, 2), 0.5), 'binære')]:
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                fit_platt_validation(self.x, labels, self.names, split='val')
        with self.assertRaises(ValueError):
            fit_platt_validation([], [], self.names, split='val')
        with self.assertRaises(ValueError):
            fit_platt_validation([[float('nan'), 1]], [[0, 1]], self.names, split='val')

    def test_class_order_and_invalid_parameters_rejected(self):
        fitted = fit_platt_validation(self.x, self.y, self.names, split='val')
        with self.assertRaisesRegex(ValueError, 'klasserekkefølge'):
            apply_platt(self.x, ['re', 'tk'], fitted)
        invalid = json.loads(json.dumps(fitted))
        invalid['classes'][0]['scale'] = 0
        with self.assertRaisesRegex(ValueError, 'parametere'):
            apply_platt(self.x, self.names, invalid)
        with self.assertRaises(ValueError):
            apply_platt([[0., float('inf')]], self.names, fitted)

    def test_brier_and_ece_are_correct_including_probability_one(self):
        report = calibration_metrics([[0], [1], [1], [0]], [[0.], [1.], [0.5], [0.5]], ['tk'], bins=2)
        self.assertAlmostEqual(report['per_class']['tk']['brier'], 0.125)
        self.assertAlmostEqual(report['per_class']['tk']['ece'], 0.0)
        self.assertEqual(report['binning'], 'uniform_equal_width')
        with self.assertRaises(ValueError):
            calibration_metrics([[0]], [[1.1]], ['tk'])

    def test_probability_to_logit_clips_only_at_explicit_boundaries(self):
        logits = probabilities_to_logits([[0., 1.], [0.5, 0.5]], self.names)
        self.assertTrue(np.isfinite(logits).all())
        self.assertEqual(logits[1, 0], 0.0)
        with self.assertRaises(ValueError):
            probabilities_to_logits([[0., 1.1]], self.names)


if __name__ == '__main__':
    unittest.main()
