from __future__ import annotations

import math
import unittest

import _bootstrap  # noqa: F401
import torch
from torch.nn import functional as F

from ml002.losses import AsymmetricLoss, asymmetric_loss_with_logits


class AsymmetricLossTests(unittest.TestCase):
    def test_matches_hand_calculation_for_both_classes(self):
        logits = torch.tensor([[0.0, 0.0]], dtype=torch.float64)
        labels = torch.tensor([[1.0, 0.0]], dtype=torch.float64)
        got = asymmetric_loss_with_logits(logits, labels, gamma_pos=1, gamma_neg=2,
                                          clip=0.1, detach_focal_weight=False, reduction='none')
        expected = torch.tensor([[-0.5 * math.log(0.5), -(0.4 ** 2) * math.log(0.6)]], dtype=torch.float64)
        torch.testing.assert_close(got, expected, rtol=1e-12, atol=1e-12)

    def test_bce_equivalence_and_gradient_without_focal_or_clipping(self):
        logits = torch.tensor([[-5.0, 0.0, 7.0], [1.0, -2.0, 4.0]], dtype=torch.float64, requires_grad=True)
        labels = torch.tensor([[0., 1., 0.], [1., 0., 1.]], dtype=torch.float64)
        result = asymmetric_loss_with_logits(logits, labels, gamma_pos=0, gamma_neg=0,
                                             clip=0, detach_focal_weight=False)
        expected = F.binary_cross_entropy_with_logits(logits, labels)
        torch.testing.assert_close(result, expected, rtol=1e-12, atol=1e-12)
        got_grad, = torch.autograd.grad(result, logits, retain_graph=True)
        expected_grad, = torch.autograd.grad(expected, logits)
        torch.testing.assert_close(got_grad, expected_grad, rtol=1e-12, atol=1e-12)

    def test_extreme_logits_and_fractional_gamma_have_finite_gradients(self):
        for detached in (False, True):
            logits = torch.tensor([[-1000., 1000., 1000., -1000., 0.]], requires_grad=True)
            labels = torch.tensor([[1., 0., 1., 0., 0.]])
            result = AsymmetricLoss(gamma_pos=0.5, gamma_neg=0.5, clip=0.05,
                                    detach_focal_weight=detached)(logits, labels)
            result.backward()
            self.assertTrue(torch.isfinite(result))
            self.assertTrue(bool(torch.isfinite(logits.grad).all()))

    def test_detach_changes_gradient_but_not_forward(self):
        first = torch.tensor([[0.2, 0.4]], dtype=torch.float64, requires_grad=True)
        second = first.detach().clone().requires_grad_()
        labels = torch.tensor([[1., 0.]], dtype=torch.float64)
        args = dict(gamma_pos=1, gamma_neg=2, clip=0.05)
        normal = asymmetric_loss_with_logits(first, labels, **args, detach_focal_weight=False)
        detached = asymmetric_loss_with_logits(second, labels, **args, detach_focal_weight=True)
        torch.testing.assert_close(normal, detached)
        normal.backward(); detached.backward()
        self.assertFalse(torch.allclose(first.grad, second.grad))

    def test_reductions_and_clipping_of_easy_negative(self):
        logits = torch.tensor([[-10., 0.]], requires_grad=True)
        labels = torch.tensor([[0., 1.]])
        args = dict(gamma_pos=0, gamma_neg=4, clip=0.05, detach_focal_weight=False)
        values = asymmetric_loss_with_logits(logits, labels, **args, reduction='none')
        self.assertEqual(values[0, 0].item(), 0.0)
        torch.testing.assert_close(asymmetric_loss_with_logits(logits, labels, **args, reduction='sum'), values.sum())
        torch.testing.assert_close(asymmetric_loss_with_logits(logits, labels, **args), values.mean())

    def test_rejects_nonbinary_nonfinite_and_invalid_parameters(self):
        defaults = dict(gamma_pos=0, gamma_neg=4, clip=0.05, detach_focal_weight=True)
        with self.assertRaises(ValueError):
            asymmetric_loss_with_logits(torch.tensor([0.]), torch.tensor([0.2]), **defaults)
        with self.assertRaises(ValueError):
            asymmetric_loss_with_logits(torch.tensor([float('nan')]), torch.tensor([0.]), **defaults)
        with self.assertRaises(ValueError):
            asymmetric_loss_with_logits(torch.tensor([0.]), torch.tensor([0., 1.]), **defaults)
        for invalid in ({'gamma_neg': -1}, {'gamma_pos': float('nan')}, {'clip': 1.1}, {'detach_focal_weight': 'false'}, {'reduction': 'bad'}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                asymmetric_loss_with_logits(torch.tensor([0.]), torch.tensor([0.]), **{**defaults, **invalid})


if __name__ == '__main__':
    unittest.main()
