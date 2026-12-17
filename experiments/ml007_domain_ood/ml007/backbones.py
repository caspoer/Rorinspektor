"""Eksplisitt lokal, fryst feature-ekstraksjon uten automatiske nedlastinger.

Ingen funksjon her leser prosjektbilder eller utføres ved import. Brukeren må
først ha godkjent data/preprosessering og levert bilder som tensorer selv.
"""

from __future__ import annotations

import hashlib
import hmac
import sys
from pathlib import Path


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def tree_sha256(directory):
    """Fingeravtrykk for lokal DINO-kode; avvis symlinks i treet."""
    root = Path(directory)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("modellkode må være en lokal mappe uten symlink som rot")
    entries = [p for p in root.rglob("*") if ".git" not in p.relative_to(root).parts]
    if any(p.is_symlink() for p in entries):
        raise ValueError("modellkode kan ikke inneholde symlinks")
    files = sorted(p for p in entries if p.is_file())
    if not files:
        raise ValueError("lokal modellkode er tom")
    digest = hashlib.sha256()
    for path in files:
        name = path.relative_to(root).as_posix().encode("utf-8")
        digest.update(len(name).to_bytes(8, "big"))
        digest.update(name)
        digest.update(bytes.fromhex(file_sha256(path)))
    return digest.hexdigest()


def _require_sha(actual, expected, label):
    if not isinstance(expected, str) or len(expected) != 64 or any(c not in "0123456789abcdefABCDEF" for c in expected):
        raise ValueError(f"{label} krever forventet SHA-256 fra en betrodd kilde")
    if not hmac.compare_digest(actual, expected.lower()):
        raise ValueError(f"{label} SHA-256 stemmer ikke")


def load_frozen_backbone(kind, checkpoint, *, expected_checkpoint_sha256,
                         dino_repository=None, expected_repository_sha256=None, device="cpu"):
    """Last eksplisitte lokale vekter etter kontroll mot forhåndskjente hasher.

    DINO-repoet er kjørbar kode og må være lokalt betrodd. ``source=local``
    hindrer ikke vilkårlig repo-kode i å bruke nettverk eller aksessere filer;
    frakoble/sperr nettverk på miljønivå dersom offline må garanteres. Hashene
    må stamme fra en uavhengig betrodd kilde. Dette er ikke en kode-sandkasse.
    """
    if kind not in {"dinov2_vits14", "resnet50_imagenet"}:
        raise ValueError("ukjent backbone")
    path = Path(checkpoint)
    if not path.is_file():
        raise FileNotFoundError(f"lokal checkpoint mangler: {path}")
    checkpoint_sha = file_sha256(path)
    _require_sha(checkpoint_sha, expected_checkpoint_sha256, "checkpoint")
    repo = None
    repository_sha = None
    if kind == "dinov2_vits14":
        if dino_repository is None:
            raise ValueError("DINO krever eksplisitt lokal kode")
        repo = Path(dino_repository)
        if not (repo / "hubconf.py").is_file():
            raise FileNotFoundError("lokal DINO hubconf.py mangler")
        repository_sha = tree_sha256(repo)
        _require_sha(repository_sha, expected_repository_sha256, "DINO-kode")
    import torch
    if kind == "resnet50_imagenet":
        from torchvision.models import resnet50
        model = resnet50(weights=None)
    else:
        previous = sys.dont_write_bytecode
        try:
            sys.dont_write_bytecode = True
            model = torch.hub.load(str(repo.resolve()), "dinov2_vits14", source="local", pretrained=False)
        finally:
            sys.dont_write_bytecode = previous
    state = torch.load(path, map_location="cpu", weights_only=True)
    if file_sha256(path) != checkpoint_sha or (repo is not None and tree_sha256(repo) != repository_sha):
        raise RuntimeError("modellressurser ble endret under innlasting")
    model.load_state_dict(state, strict=True)
    if kind == "resnet50_imagenet":
        model.fc = torch.nn.Identity()
    for parameter in model.parameters():
        parameter.requires_grad_(False)
    model.to(device).eval()
    identity = {"kind": kind, "checkpoint_sha256": checkpoint_sha,
                "repository_sha256": repository_sha,
                "frozen": True, "device": str(device)}
    return model, identity


def extract_features(model, kind, batch):
    """Kun inferens på en ferdig normalisert batch; lagrer ingen data."""
    import torch
    if kind not in {"dinov2_vits14", "resnet50_imagenet"}:
        raise ValueError("ukjent backbone")
    if any(module.training for module in model.modules()) or any(p.requires_grad for p in model.parameters()):
        raise ValueError("feature-ekstraksjon krever fryst modell i eval-modus")
    with torch.inference_mode():
        if kind == "dinov2_vits14":
            out = model.forward_features(batch)
            return out["x_norm_clstoken"] if isinstance(out, dict) else out
        return model(batch)
