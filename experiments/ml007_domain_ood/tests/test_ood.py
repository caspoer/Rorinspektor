"""Synthetic checks for OOD scores; no inspection images or models."""

import unittest

import numpy as np

from ml007.ood import (cosine_distance, knn_distance, mahalanobis_distance,
                       model_disagreement, ood_metrics, predictive_entropy)


class OODTests(unittest.TestCase):
    def test_cosine_and_knn_distances(self):
        ref = np.array([[1, 0], [2, 0]])
        np.testing.assert_allclose(cosine_distance(ref, [[1, 0], [0, 1], [-1, 0]]), [0, 1, 2])
        np.testing.assert_allclose(knn_distance(ref, [[1, 0], [4, 0]], k=2), [1, 3])
        with self.assertRaises(ValueError):
            cosine_distance([[0, 0]], [[1, 0]])
        with self.assertRaises(ValueError):
            knn_distance(ref, [[1, 0]], k=3)

    def test_mahalanobis_singular_reference(self):
        ref = [[1, 1], [1, 1], [1, 1]]
        result = mahalanobis_distance(ref, [[1, 1], [2, 1]])
        self.assertEqual(result[0], 0)
        self.assertTrue(np.isfinite(result).all())
        self.assertGreater(result[1], 0)
        with self.assertRaises(ValueError):
            mahalanobis_distance([[1, 1]], [[2, 1]])
        with self.assertRaises(ValueError):
            mahalanobis_distance(ref, [[2, 1]], regularization=0)

    def test_entropy_and_disagreement(self):
        np.testing.assert_allclose(predictive_entropy([[0, 1], [0.5, 0.5]]), [0, np.log(2)])
        np.testing.assert_allclose(model_disagreement([[0, 1], [0.5, 0.5]], [[1, 0], [0.5, 0.5]]), [1, 0])
        with self.assertRaises(ValueError):
            predictive_entropy([[1.1, 0]])
        with self.assertRaises(ValueError):
            model_disagreement([[0.2, 0.4]], [[0.2]])

    def test_ood_metrics_direction_and_ties(self):
        perfect = ood_metrics([0, 1], [2, 3])
        self.assertEqual(perfect['auroc'], 1)
        self.assertEqual(perfect['fpr95'], 0)
        ties = ood_metrics([0, 1, 2], [1, 1, 3])
        self.assertAlmostEqual(ties['auroc'], 2 / 3)
        self.assertAlmostEqual(ties['fpr95'], 2 / 3)
        self.assertEqual(ties['fpr95_threshold'], 1)
        self.assertEqual(ties['ood_recall_at_threshold'], 1)
        with self.assertRaises(ValueError):
            ood_metrics([], [1])

    def test_numerical_and_shape_validation(self):
        for invalid in ([[np.nan, 1]], [], [1, 2]):
            with self.assertRaises(ValueError):
                cosine_distance(invalid, [[1, 2]])
        with self.assertRaises(ValueError):
            knn_distance([[1, 2]], [[1]])


if __name__ == '__main__':
    unittest.main()
