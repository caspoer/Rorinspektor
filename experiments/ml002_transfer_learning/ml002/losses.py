"""Logits-based asymmetric loss for experimental multilabel heads.

For p = sigmoid(logit), q = min(1, sigmoid(-logit) + clip), this implements
  -y * (1-p)^gamma_pos * log(p)
  -(1-y) * (1-q)^gamma_neg * log(q).
Detach, when enabled, applies only to the two focal factors, not to the log
terms. Targets must be observed binary labels; missing labels are unsupported.
"""

from __future__ import annotations

import math

import torch
from torch import nn
from torch.nn import functional as F


def _parameters(gamma_pos: float, gamma_neg: float, clip: float, reduction: str) -> tuple[float, float, float]:
    gamma_pos, gamma_neg, clip = float(gamma_pos), float(gamma_neg), float(clip)
    if not all(math.isfinite(v) for v in (gamma_pos, gamma_neg, clip)):
        raise ValueError("ASL-parametre må være endelige")
    if gamma_pos < 0 or gamma_neg < 0 or not 0 <= clip <= 1:
        raise ValueError("ASL krever gamma >= 0 og clip mellom 0 og 1")
    if reduction not in {"none", "mean", "sum"}:
        raise ValueError("reduction må være none, mean eller sum")
    return gamma_pos, gamma_neg, clip


def _focal_power(base: torch.Tensor, gamma: float) -> torch.Tensor:
    if gamma == 0:
        return torch.ones_like(base)
    # Avoid an infinite derivative at zero for 0 < gamma < 1.  A clipped
    # negative with base zero has focal weight and gradient exactly zero.
    return torch.where(base > 0, base.clamp_min(torch.finfo(base.dtype).tiny).pow(gamma), torch.zeros_like(base))


def asymmetric_loss_with_logits(
    logits: torch.Tensor,
    targets: torch.Tensor,
    *,
    gamma_pos: float,
    gamma_neg: float,
    clip: float,
    detach_focal_weight: bool,
    reduction: str = "mean",
) -> torch.Tensor:
    """Compute independent binary ASL per sample/class without sigmoid logs.

    ``mean`` averages over all elements just like BCEWithLogitsLoss. No
    positive class weights are applied; callers must not silently combine
    ASL with BCE's ``pos_weight``. Hyperparameters are experiment choices.
    """
    gamma_pos, gamma_neg, clip = _parameters(gamma_pos, gamma_neg, clip, reduction)
    if not isinstance(detach_focal_weight, bool):
        raise ValueError("detach_focal_weight må være true eller false")
    if not torch.is_floating_point(logits):
        raise ValueError("logits må være flyttall")
    if logits.shape != targets.shape or logits.numel() == 0:
        raise ValueError("logits og targets må ha samme ikke-tomme form")
    if not bool(torch.isfinite(logits).all()) or not bool(((targets == 0) | (targets == 1)).all()):
        raise ValueError("logits må være endelige og targets binære")
    targets = targets.to(device=logits.device, dtype=logits.dtype)
    log_pos = F.logsigmoid(logits)
    log_neg = F.logsigmoid(-logits)
    if clip:
        log_neg = torch.clamp(torch.logaddexp(log_neg, logits.new_tensor(math.log(clip))), max=0.0)
    pos_factor = _focal_power(torch.sigmoid(-logits), gamma_pos)
    neg_factor = _focal_power(-torch.expm1(log_neg), gamma_neg)
    if detach_focal_weight:
        pos_factor = pos_factor.detach()
        neg_factor = neg_factor.detach()
    result = -(targets * pos_factor * log_pos + (1 - targets) * neg_factor * log_neg)
    if reduction == "mean":
        return result.mean()
    if reduction == "sum":
        return result.sum()
    return result


class AsymmetricLoss(nn.Module):
    def __init__(self, *, gamma_pos: float, gamma_neg: float, clip: float,
                 detach_focal_weight: bool, reduction: str = "mean") -> None:
        super().__init__()
        self.gamma_pos, self.gamma_neg, self.clip = _parameters(gamma_pos, gamma_neg, clip, reduction)
        if not isinstance(detach_focal_weight, bool):
            raise ValueError("detach_focal_weight må være true eller false")
        self.detach_focal_weight = detach_focal_weight
        self.reduction = reduction

    def forward(self, logits: torch.Tensor, targets: torch.Tensor) -> torch.Tensor:
        return asymmetric_loss_with_logits(
            logits, targets, gamma_pos=self.gamma_pos, gamma_neg=self.gamma_neg,
            clip=self.clip, detach_focal_weight=self.detach_focal_weight, reduction=self.reduction,
        )
