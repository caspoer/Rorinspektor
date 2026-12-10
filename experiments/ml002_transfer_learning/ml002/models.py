"""Lokale, offline-sikre transfer-learning-backbones for ML-002."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any


class OfflineWeightsUnavailable(RuntimeError):
    pass


def _torch():
    try:
        import torch
        from torch import nn
    except ImportError as exc:  # pragma: no cover - local runtime dependent
        raise RuntimeError("PyTorch mangler i valgt miljø; ML-002 installerer ikke pakker automatisk.") from exc
    return torch, nn


def _checkpoint_path(url: str) -> Path:
    torch, _ = _torch()
    return Path(torch.hub.get_dir()) / "checkpoints" / url.rsplit("/", 1)[-1]


def _offline_error(label: str, expected: list[Path]) -> OfflineWeightsUnavailable:
    paths = "\n".join(f"  - {path}" for path in expected)
    return OfflineWeightsUnavailable(
        f"{label} finnes ikke komplett i lokal Torch-cache. Ingen nedlasting ble forsøkt. "
        f"Legg vektene lokalt eller bruk eksplisitt --allow-download senere. Forventet minst:\n{paths}"
    )


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
    except OSError as exc:
        raise OfflineWeightsUnavailable(f"Kan ikke lese lokal DINOv2-ressurs for fingerprint: {path}: {exc}") from exc
    return digest.hexdigest()


def _repository_code_sha256(repository: Path) -> tuple[str, int]:
    """Fingerprint local Torch-Hub DINO code without trusting its pathname.

    Git metadata and bytecode are intentionally excluded.  Hashing the tracked
    source/resource tree is robust even when a cache was copied without `.git`.
    """
    try:
        files = sorted(
            (
                path
                for path in repository.rglob("*")
                if path.is_file() and ".git" not in path.parts and "__pycache__" not in path.parts
            ),
            key=lambda path: path.relative_to(repository).as_posix(),
        )
    except OSError as exc:
        raise OfflineWeightsUnavailable(f"Kan ikke lese lokal DINOv2-kode for fingerprint: {repository}: {exc}") from exc
    if not files:
        raise OfflineWeightsUnavailable(f"Lokal DINOv2-kode inneholder ingen fingerprintbare filer: {repository}")
    digest = hashlib.sha256()
    for path in files:
        relative = path.relative_to(repository).as_posix().encode("utf-8")
        digest.update(len(relative).to_bytes(8, "big"))
        digest.update(relative)
        digest.update(bytes.fromhex(_file_sha256(path)))
    return digest.hexdigest(), len(files)


def dinov2_local_asset_identity(model_config: dict[str, Any]) -> dict[str, Any]:
    """Fingerprint the exact local DINOv2 code and checkpoint used for a cache.

    This is intentionally offline-only.  It fails before a cache is written if
    either asset is absent or cannot be read, preventing a reused cache from
    silently representing different model bytes.
    """
    if model_config.get("kind") != "dinov2_vits14":
        raise ValueError("DINOv2 asset identity krever kind=dinov2_vits14")
    torch, _ = _torch()
    hub_root = Path(torch.hub.get_dir())
    repository = hub_root / "facebookresearch_dinov2_main"
    checkpoint = hub_root / "checkpoints" / model_config.get("checkpoint_name", "dinov2_vits14_pretrain.pth")
    hubconf = repository / "hubconf.py"
    if not hubconf.is_file() or not checkpoint.is_file():
        raise _offline_error("DINOv2 ViT-S/14", [hubconf, checkpoint])
    repository_sha256, repository_file_count = _repository_code_sha256(repository)
    return {
        "repository_code_sha256": repository_sha256,
        "repository_file_count": repository_file_count,
        "checkpoint_sha256": _file_sha256(checkpoint),
        "checkpoint_name": checkpoint.name,
    }


def local_backbone_status(model_config: dict[str, Any]) -> dict[str, Any]:
    """Les kun cachefilnavn; laster eller laster aldri ned vekter."""
    torch, _ = _torch()
    kind = model_config["kind"]
    hub_root = Path(torch.hub.get_dir())
    if kind == "resnet50":
        try:
            from torchvision.models import ResNet50_Weights
        except ImportError as exc:
            return {"kind": kind, "available": False, "reason": f"torchvision mangler: {exc}"}
        weights = getattr(ResNet50_Weights, model_config.get("weights", "IMAGENET1K_V2"))
        checkpoint = _checkpoint_path(weights.url)
        return {"kind": kind, "available": checkpoint.is_file(), "checkpoint": str(checkpoint)}
    if kind == "dinov2_vits14":
        repo = hub_root / "facebookresearch_dinov2_main"
        checkpoint = hub_root / "checkpoints" / model_config.get("checkpoint_name", "dinov2_vits14_pretrain.pth")
        return {
            "kind": kind,
            "available": (repo / "hubconf.py").is_file() and checkpoint.is_file(),
            "repository": str(repo),
            "checkpoint": str(checkpoint),
        }
    return {"kind": kind, "available": False, "reason": "ukjent backbone"}


def _separate_heads(feature_dim: int, class_names: list[str]):
    _, nn = _torch()

    class SeparateBinaryHeads(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.heads = nn.ModuleList([nn.Linear(feature_dim, 1) for _ in class_names])

        def forward(self, features):
            return __import__("torch").cat([head(features) for head in self.heads], dim=1)

    return SeparateBinaryHeads()


def build_model(model_config: dict[str, Any], class_names: list[str], *, allow_download: bool = False):
    """Bygg en pretrained modell, men aldri hent data fra nett uten eksplisitt flagg."""
    torch, nn = _torch()
    kind = model_config["kind"]
    pretrained = bool(model_config.get("pretrained", True))
    if kind == "resnet50":
        try:
            from torchvision.models import ResNet50_Weights, resnet50
        except ImportError as exc:
            raise RuntimeError("ResNet-50 krever lokalt torchvision.") from exc
        weights = getattr(ResNet50_Weights, model_config.get("weights", "IMAGENET1K_V2")) if pretrained else None
        if weights and not allow_download:
            checkpoint = _checkpoint_path(weights.url)
            if not checkpoint.is_file():
                raise _offline_error("ImageNet ResNet-50", [checkpoint])
        backbone = resnet50(weights=weights)
        feature_dim = int(backbone.fc.in_features)
        backbone.fc = nn.Identity()
        frozen = bool(model_config.get("freeze_backbone", False))
    elif kind == "dinov2_vits14":
        hub_root = Path(torch.hub.get_dir())
        repository = hub_root / "facebookresearch_dinov2_main"
        checkpoint = hub_root / "checkpoints" / model_config.get("checkpoint_name", "dinov2_vits14_pretrain.pth")
        if not allow_download and (not (repository / "hubconf.py").is_file() or not checkpoint.is_file()):
            raise _offline_error("DINOv2 ViT-S/14", [repository / "hubconf.py", checkpoint])
        if allow_download:
            backbone = torch.hub.load(model_config.get("hub_repo", "facebookresearch/dinov2"), "dinov2_vits14", pretrained=True)
        else:
            # Never delegate checkpoint selection or downloading to Hub code.
            backbone = torch.hub.load(str(repository), "dinov2_vits14", source="local", pretrained=False)
            state = torch.load(checkpoint, map_location="cpu", weights_only=True)
            backbone.load_state_dict(state, strict=True)
        feature_dim = int(model_config.get("embedding_dim", 384))
        frozen = True
    else:
        raise ValueError(f"Ukjent ML-002 backbone: {kind}")

    if frozen:
        for parameter in backbone.parameters():
            parameter.requires_grad_(False)
    heads = _separate_heads(feature_dim, class_names)

    class TransferClassifier(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.backbone = backbone
            self.heads = heads
            self.backbone_frozen = frozen
            self.backbone_kind = kind
            self.feature_dim = feature_dim

        def extract_features(self, images):
            if self.backbone_kind == "dinov2_vits14":
                features = self.backbone.forward_features(images)
                if isinstance(features, dict):
                    return features["x_norm_clstoken"]
                return features
            return self.backbone(images)

        def forward(self, images):
            return self.heads(self.extract_features(images))

        def train(self, mode: bool = True):
            super().train(mode)
            if self.backbone_frozen:
                self.backbone.eval()
            return self

    return TransferClassifier()
