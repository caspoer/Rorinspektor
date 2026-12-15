"""Trening, evaluering og embedding-cache for isolert ML-002."""

from __future__ import annotations

import hashlib
import io
import itertools
import json
import os
import random
import re
import time
from pathlib import Path
from typing import Any

from .core import EXPERIMENT_ROOT, SourceRead, file_sha256, write_json
from .calibration import calibration_metrics
from .dataset import make_dataset
from .metrics import choose_threshold, evaluate_multilabel, validate_threshold_selection
from .models import build_model, dinov2_local_asset_identity, local_backbone_status
from .preprocessing_identity import preprocessing_identity


def _runtime():
    try:
        import numpy as np
        import torch
    except ImportError as exc:  # pragma: no cover - depends on local environment
        raise RuntimeError("ML-002 runtime trenger lokale NumPy og PyTorch.") from exc
    return np, torch


def device_for_run() -> str:
    _, torch = _runtime()
    return "cuda" if torch.cuda.is_available() else "cpu"


def set_seed(seed: int) -> None:
    _, torch = _runtime()
    random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def _loader(source: SourceRead, config: dict[str, Any], split: str, *, shuffle: bool):
    _, torch = _runtime()
    dataset = make_dataset(source.samples, config["preprocessing"], split)
    return torch.utils.data.DataLoader(
        dataset,
        batch_size=int(config["training"]["batch_size"]),
        shuffle=shuffle,
        num_workers=int(config["training"].get("num_workers", 0)),
    )


def _pos_weight(source: SourceRead, class_count: int, device: str):
    _, torch = _runtime()
    train = [row.labels for row in source.samples if row.split == "train"]
    positives = torch.tensor(train, dtype=torch.float32).sum(dim=0)
    negatives = len(train) - positives
    # Oppgi 1 i stedet for uendelig vekt dersom en klasse mangler i train.
    return torch.where(positives > 0, negatives / positives.clamp(min=1), torch.ones(class_count)).to(device)


def _criterion(training: dict[str, Any], *, pos_weight=None):
    """Construct an explicitly configured loss; older configs retain weighted BCE."""
    _, torch = _runtime()
    loss = training.get("loss", {"kind": "bce"})
    if not isinstance(loss, dict):
        raise ValueError("training.loss må være et konfigurasjonsobjekt")
    kind = loss.get("kind", "bce")
    weighting = training.get("pos_weight", "auto_train_only")
    if weighting not in {"none", "auto_train_only"}:
        raise ValueError("pos_weight må være none eller auto_train_only")
    if kind == "bce":
        return torch.nn.BCEWithLogitsLoss(pos_weight=pos_weight if weighting == "auto_train_only" else None)
    if kind == "asymmetric":
        if weighting != "none":
            raise ValueError("ASL krever eksplisitt pos_weight: none; kombinasjonen er ikke implementert")
        if loss.get("reduction", "mean") != "mean":
            raise ValueError("ML-004 krever reduction: mean")
        from .losses import AsymmetricLoss
        required = ("gamma_pos", "gamma_neg", "clip", "detach_focal_weight")
        if any(key not in loss for key in required):
            raise ValueError(f"ASL krever eksplisitte parametre: {', '.join(required)}")
        return AsymmetricLoss(**{key: loss[key] for key in required}, reduction="mean")
    raise ValueError(f"Ukjent tapsfunksjon: {kind}")


def _predict(model, loader, device: str, *, cached: bool = False):
    np, torch = _runtime()
    model.eval()
    logits_batches, labels = [], []
    with torch.no_grad():
        for batch in loader:
            logits = model.heads(batch["embedding"].to(device)) if cached else model(batch["image"].to(device))
            logits_batches.append(logits.cpu().numpy())
            labels.append(batch["target"].numpy())
    if not logits_batches:
        return np.empty((0, 0)), np.empty((0, 0), dtype=int)
    return np.concatenate(logits_batches), np.concatenate(labels).astype(int)


def _inference_speed(model, loader, device: str, *, warmup_batches: int, timed_batches: int) -> dict[str, Any]:
    _, torch = _runtime()
    model.eval()
    # Les bare de batchene målingen faktisk bruker (warmup og timing gjenbruker
    # de samme første batchene), i stedet for å dekode hele testsplitten i minnet.
    needed = max(int(warmup_batches), int(timed_batches), 1)
    batches = list(itertools.islice(loader, needed))
    if not batches:
        return {"images": 0, "ms_per_image": None, "images_per_second": None}
    with torch.no_grad():
        for batch in batches[:warmup_batches]:
            _ = model(batch["image"].to(device))
        if device == "cuda":
            torch.cuda.synchronize()
        started = time.perf_counter()
        images = 0
        for batch in batches[:timed_batches]:
            _ = model(batch["image"].to(device))
            images += int(batch["image"].shape[0])
        if device == "cuda":
            torch.cuda.synchronize()
        elapsed = time.perf_counter() - started
    return {
        "images": images,
        "seconds": elapsed,
        "ms_per_image": 1000 * elapsed / images if images else None,
        "images_per_second": images / elapsed if elapsed else None,
    }


def synthetic_smoke(config: dict[str, Any]) -> dict[str, Any]:
    """Én lokal testoppdatering; verken bilde- eller pretrained-backbone blir brukt."""
    _, torch = _runtime()
    set_seed(int(config["training"]["seed"]))
    labels = list(config["source"]["labels"])
    if not labels:
        raise ValueError("Syntetisk smoke-test krever minst én klasselabel")
    feature_dim = min(16, int(config["model"]["embedding_dim"]))
    features = torch.randn(4, feature_dim)
    targets = torch.zeros((4, len(labels)), dtype=torch.float32)
    for class_index in range(len(labels)):
        targets[class_index % len(targets), class_index] = 1.0
    heads = torch.nn.ModuleList([torch.nn.Linear(feature_dim, 1) for _ in labels])
    optimizer = torch.optim.SGD(heads.parameters(), lr=0.01)
    started = time.perf_counter()
    logits = torch.cat([head(features) for head in heads], dim=1)
    loss = _criterion(config["training"])(logits, targets)
    loss.backward()
    optimizer.step()
    return {
        "kind": "synthetic_heads_one_step",
        "pretrained_backbone_loaded": False,
        "source_images_used_for_training": False,
        "optimization_steps": 1,
        "loss_kind": config["training"].get("loss", {}).get("kind", "bce"),
        "loss": float(loss.detach()),
        "seconds": time.perf_counter() - started,
        "class_names": labels,
    }


def dry_run_backbone(config: dict[str, Any], source: SourceRead, *, allow_download: bool) -> dict[str, Any]:
    """Kjør ett reelt forward-pass kun dersom modellen allerede er lokalt tilgjengelig."""
    status = local_backbone_status(config["model"])
    result: dict[str, Any] = {"cache_status": status, "forward_pass": "not_requested_or_not_available"}
    if not status.get("available") and not allow_download:
        return result
    _, torch = _runtime()
    model = build_model(config["model"], source.class_names, allow_download=allow_download)
    device = device_for_run()
    model.to(device).eval()
    loader = _loader(source, config, "train", shuffle=False)
    batch = next(iter(loader))
    with torch.no_grad():
        logits = model(batch["image"].to(device))
    result.update(
        {
            "forward_pass": "passed",
            "device": device,
            "logits_shape": list(logits.shape),
            "backbone_frozen": bool(getattr(model, "backbone_frozen", False)),
        }
    )
    return result


def train_and_evaluate(
    config: dict[str, Any], source: SourceRead, output: Path, *, allow_download: bool
) -> dict[str, Any]:
    """Full benchmark – skal bare kalles etter CLI readiness-gate."""
    np, torch = _runtime()
    validate_threshold_selection(config)
    calibration = config.get("evaluation", {}).get("calibration", {"kind": "none"})
    if not isinstance(calibration, dict) or calibration.get("kind", "none") not in {"none", "platt"}:
        raise ValueError("Ukjent kalibreringskonfigurasjon")
    set_seed(int(config["training"]["seed"]))
    device = device_for_run()
    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()
    use_cache = bool(config["training"].get("use_embedding_cache", False))
    if config["training"].get("loss", {}).get("kind") == "asymmetric" and not use_cache:
        raise ValueError("ASL-eksperimentet krever validert fryst DINO-cache")
    if use_cache and config["model"]["kind"] != "dinov2_vits14":
        raise ValueError("Embedding-cache kan bare brukes med fryst DINOv2")
    if use_cache:
        assets = dinov2_local_asset_identity(config["model"])
        identity = dino_cache_identity(config, source, assets)
        cached = load_dino_cache(config, source, identity)
        # Use exactly the local backbone corresponding to the cache identity.
        model = build_model(config["model"], source.class_names, allow_download=False).to(device)
        if not model.backbone_frozen:
            raise RuntimeError("Cachetrening krever fryst backbone")
        train_loader = _embedding_loader(cached["train"], config, shuffle=True)
        val_loader = _embedding_loader(cached["val"], config, shuffle=False)
        test_loader = _embedding_loader(cached["test"], config, shuffle=False)
    else:
        model = build_model(config["model"], source.class_names, allow_download=allow_download).to(device)
        train_loader = _loader(source, config, "train", shuffle=True)
        val_loader = _loader(source, config, "val", shuffle=False)
        test_loader = _loader(source, config, "test", shuffle=False)
    weights = _pos_weight(source, len(source.class_names), device) if config["training"].get("pos_weight", "auto_train_only") == "auto_train_only" else None
    criterion = _criterion(config["training"], pos_weight=weights)
    optimizer = torch.optim.AdamW(
        (parameter for parameter in model.parameters() if parameter.requires_grad),
        lr=float(config["training"]["learning_rate"]),
        weight_decay=float(config["training"]["weight_decay"]),
    )
    train_started = time.perf_counter()
    history: list[dict[str, Any]] = []
    for epoch in range(int(config["training"]["epochs"])):
        model.train()
        losses = []
        for batch in train_loader:
            optimizer.zero_grad(set_to_none=True)
            logits = model.heads(batch["embedding"].to(device)) if use_cache else model(batch["image"].to(device))
            loss = criterion(logits, batch["target"].to(device))
            loss.backward()
            optimizer.step()
            losses.append(float(loss.detach().cpu()))
        history.append({"epoch": epoch + 1, "mean_train_loss": float(np.mean(losses)) if losses else None})
    training_seconds = time.perf_counter() - train_started

    val_logits, val_truth = _predict(model, val_loader, device, cached=use_cache)
    val_scores = np.exp(-np.logaddexp(0.0, -val_logits))
    val_raw_calibration = calibration_metrics(val_truth, val_scores, source.class_names)
    calibration_params = None
    if calibration.get("kind", "none") == "platt":
        from .calibration import apply_platt, fit_platt_validation
        calibration_params = fit_platt_validation(val_logits, val_truth, source.class_names,
                                                  split="val", l2=float(calibration.get("l2", 0.01)))
        val_scores = apply_platt(val_logits, source.class_names, calibration_params)
        write_json(output / "calibration.json", {"parameters": calibration_params,
                   "validation_before": val_raw_calibration,
                   "validation_after": calibration_metrics(val_truth, val_scores, source.class_names),
                   "warning": "Tilpasning og terskelvalg på samme valsett kan gi betydelig overtilpasning."})
    thresholds = {
        label: choose_threshold(val_truth[:, index], val_scores[:, index])["threshold"]
        for index, label in enumerate(source.class_names)
    }
    threshold_record = {
        "selection_split": "validation_only",
        "thresholds": thresholds,
        "per_class_selection": {
            label: choose_threshold(val_truth[:, index], val_scores[:, index])
            for index, label in enumerate(source.class_names)
        },
    }
    val_metrics = evaluate_multilabel(val_truth, val_scores, source.class_names, thresholds)
    val_metrics["calibration_raw"] = val_raw_calibration
    test_logits, test_truth = _predict(model, test_loader, device, cached=use_cache)
    test_scores = np.exp(-np.logaddexp(0.0, -test_logits))
    test_raw_calibration = calibration_metrics(test_truth, test_scores, source.class_names)
    if calibration_params is not None:
        test_scores = apply_platt(test_logits, source.class_names, calibration_params)
    test_metrics = evaluate_multilabel(test_truth, test_scores, source.class_names, thresholds)
    test_metrics["calibration_raw"] = test_raw_calibration
    if calibration_params is not None:
        test_metrics["calibration"] = calibration_metrics(test_truth, test_scores, source.class_names)
    speed = _inference_speed(
        model,
        _loader(source, config, "test", shuffle=False) if use_cache else test_loader,
        device,
        warmup_batches=int(config["evaluation"].get("inference_warmup_batches", 1)),
        timed_batches=int(config["evaluation"].get("inference_timed_batches", 3)),
    )
    gpu_memory = int(torch.cuda.max_memory_allocated()) if device == "cuda" else None
    torch.save({"state_dict": model.state_dict(), "class_names": source.class_names}, output / "model.pt")
    write_json(output / "thresholds.json", threshold_record)
    write_json(output / "metrics_val.json", val_metrics)
    write_json(output / "metrics_test.json", test_metrics)
    result = {
        "device": device,
        "gpu_max_memory_bytes": gpu_memory,
        "training_seconds": training_seconds,
        "training_timing_scope": "head_training_from_cached_embeddings" if use_cache else "full_training_loop",
        "embedding_cache_used": use_cache,
        "embedding_cache_key": identity["cache_key"] if use_cache else None,
        "inference_timing_scope": "full_model_on_preprocessed_images",
        "inference": speed,
        "threshold_selection": "validation_only",
        "calibration": calibration.get("kind", "none"),
        "train_history": history,
        "loss": config["training"].get("loss", {"kind": "bce"}),
        "pos_weight_policy": config["training"].get("pos_weight", "auto_train_only"),
        "test_evaluated_after_threshold_freeze": True,
    }
    write_json(output / "run_metadata.json", result)
    return result


def _canonical_sha256(value: dict[str, Any]) -> str:
    encoded = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _cache_experiment_id(config: dict[str, Any]) -> str:
    namespace = config.get("training", {}).get("embedding_cache_experiment_id", config["experiment"]["id"])
    if not isinstance(namespace, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", namespace):
        raise ValueError("Ugyldig embedding_cache_experiment_id")
    return namespace


def dino_cache_identity(
    config: dict[str, Any], source: SourceRead, assets: dict[str, Any]
) -> dict[str, Any]:
    """Build a cache namespace that changes with data, semantics, code or weights."""
    ordered_class_ids = [
        [label, int(config["source"]["class_ids"][label])] for label in source.class_names
    ]
    semantic_config = {
        "schema": "ml002-dino-cache-semantics-v2",
        "experiment_id": _cache_experiment_id(config),
        "model": config["model"],
        "ordered_class_names": list(source.class_names),
        "ordered_class_ids": ordered_class_ids,
    }
    preprocessing = preprocessing_identity(config["preprocessing"])
    preprocessing_hash = preprocessing["fingerprint"]
    semantic_config_hash = _canonical_sha256(semantic_config)
    cache_key_payload = {
        "schema": "ml002-dino-cache-key-v3",
        "source_fingerprint": source.source_fingerprint,
        "preprocessing_hash": preprocessing_hash,
        "preprocessing_identity": preprocessing,
        "semantic_config_hash": semantic_config_hash,
        "assets": assets,
    }
    return {
        "cache_key": _canonical_sha256(cache_key_payload),
        "source_fingerprint": source.source_fingerprint,
        "preprocessing_hash": preprocessing_hash,
        "preprocessing_identity": preprocessing,
        "semantic_config_hash": semantic_config_hash,
        "ordered_class_names": list(source.class_names),
        "ordered_class_ids": ordered_class_ids,
        "assets": assets,
    }


def _cache_root(config: dict[str, Any], identity: dict[str, Any]) -> Path:
    return EXPERIMENT_ROOT / "embedding_cache" / _cache_experiment_id(config) / identity["cache_key"]


def load_dino_cache(config: dict[str, Any], source: SourceRead, identity: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Validate a complete local cache against source, split, identity and file hashes."""
    np, _ = _runtime()
    base = _cache_root(config, identity)
    try:
        completion = json.loads((base / "complete.json").read_text(encoding="utf-8"))
        if completion.get("schema_version") != 1 or completion.get("identity") != identity:
            raise ValueError("cacheidentiteten stemmer ikke")
        files = completion["files"]
        expected_files = {f"{split}.{ext}" for split in ("train", "val", "test") for ext in ("npz", "metadata.json")}
        if set(files) != expected_files:
            raise ValueError("cachemanifestet mangler filer")
        group_splits: dict[str, str] = {}
        for row in source.samples:
            if row.group in group_splits and group_splits[row.group] != row.split:
                raise ValueError("gruppe finnes i flere splitter")
            group_splits[row.group] = row.split
        result: dict[str, dict[str, Any]] = {}
        for split in ("train", "val", "test"):
            data_name, metadata_name = f"{split}.npz", f"{split}.metadata.json"
            data_bytes = (base / data_name).read_bytes()
            metadata_bytes = (base / metadata_name).read_bytes()
            for name, content in ((data_name, data_bytes), (metadata_name, metadata_bytes)):
                if hashlib.sha256(content).hexdigest() != files[name]:
                    raise ValueError(f"feil SHA-256 for {name}")
            metadata = json.loads(metadata_bytes)
            expected_metadata = {
                "schema_version": 3, "split": split, "cache_key": identity["cache_key"],
                "source_fingerprint": identity["source_fingerprint"],
                "preprocessing_hash": identity["preprocessing_hash"],
                "preprocessing_identity": identity["preprocessing_identity"],
                "semantic_config_sha256": identity["semantic_config_hash"],
                "ordered_class_names": identity["ordered_class_names"],
                "ordered_class_ids": identity["ordered_class_ids"], "model_assets": identity["assets"],
                "backbone": "dinov2_vits14_frozen", "pretraining_on_project_data": False,
                "purpose": "frozen_inference_cache_only", "model": _cache_experiment_id(config),
            }
            if any(metadata.get(key) != value for key, value in expected_metadata.items()):
                raise ValueError(f"ugyldige cachemetadata for {split}")
            with np.load(io.BytesIO(data_bytes), allow_pickle=False) as archive:
                if set(archive.files) != {"embeddings", "labels", "image_rel", "group"}:
                    raise ValueError(f"ugyldige cachefelter for {split}")
                arrays = {key: archive[key].copy() for key in archive.files}
            rows = [row for row in source.samples if row.split == split]
            if not rows:
                raise ValueError(f"tom split {split}")
            features, targets = arrays["embeddings"], arrays["labels"]
            if features.shape != (len(rows), int(config["model"]["embedding_dim"])) or features.dtype.kind != "f" or not np.isfinite(features).all():
                raise ValueError(f"ugyldige embeddings for {split}")
            if targets.shape != (len(rows), len(source.class_names)) or not np.array_equal(targets, np.asarray([row.labels for row in rows])):
                raise ValueError(f"etiketter samsvarer ikke for {split}")
            if arrays["image_rel"].tolist() != [row.image_rel for row in rows] or arrays["group"].tolist() != [row.group for row in rows]:
                raise ValueError(f"bilderekkefølge eller grupper samsvarer ikke for {split}")
            result[split] = arrays
        return result
    except (OSError, KeyError, TypeError, ValueError, EOFError) as exc:
        raise ValueError(f"DINO-cache mangler, er ufullstendig eller ugyldig ({base}): {exc}") from exc


class EmbeddingDataset:
    """Map-style datasett over cachede embeddings.

    På modulnivå slik at det kan pickles av DataLoader-workere (`num_workers > 0`
    på Windows). Holder bare NumPy-arrayene; torch importeres per element.
    """

    def __init__(self, embeddings, labels) -> None:
        if len(embeddings) != len(labels):
            raise ValueError("embeddings og labels må ha like mange rader")
        self.embeddings = embeddings
        self.labels = labels

    def __len__(self) -> int:
        return len(self.labels)

    def __getitem__(self, index: int):
        _, torch = _runtime()
        return {"embedding": torch.as_tensor(self.embeddings[index], dtype=torch.float32),
                "target": torch.as_tensor(self.labels[index], dtype=torch.float32)}


def _embedding_loader(arrays: dict[str, Any], config: dict[str, Any], *, shuffle: bool):
    _, torch = _runtime()
    return torch.utils.data.DataLoader(EmbeddingDataset(arrays["embeddings"], arrays["labels"]),
                                       batch_size=int(config["training"]["batch_size"]),
                                       shuffle=shuffle, num_workers=int(config["training"].get("num_workers", 0)))


def cache_dino_embeddings(config: dict[str, Any], source: SourceRead, *, allow_download: bool) -> dict[str, Any]:
    """Lagre separate, fryste DINO features per splitt for gjenbruk."""
    if config["model"]["kind"] != "dinov2_vits14":
        raise ValueError("Embedding-cache er for DINOv2-konfigurasjonen, ikke ResNet-50.")
    np, torch = _runtime()
    # Do this before model construction: a cache needs an exact local asset
    # identity even when --allow-download was passed for a different workflow.
    assets = dinov2_local_asset_identity(config["model"])
    identity = dino_cache_identity(config, source, assets)
    # Cache identity describes these exact local assets, never a fresh Hub fetch.
    model = build_model(config["model"], source.class_names, allow_download=False)
    if not model.backbone_frozen:
        raise RuntimeError("DINOv2-cache krever frosset backbone")
    device = device_for_run()
    model.to(device).eval()
    base = _cache_root(config, identity)
    try:
        base.mkdir(parents=True, exist_ok=False)
    except FileExistsError as exc:
        raise FileExistsError(f"Cache finnes allerede eller en tidligere skriving ble avbrutt: {base}. Den blir ikke overskrevet.") from exc
    records: dict[str, Any] = {}
    extraction_started = time.perf_counter()
    for split in ("train", "val", "test"):
        loader = _loader(source, config, split, shuffle=False)
        features, labels, image_ids, groups = [], [], [], []
        with torch.no_grad():
            for batch in loader:
                embeddings = model.extract_features(batch["image"].to(device)).cpu().numpy()
                features.append(embeddings)
                labels.append(batch["target"].numpy())
                image_ids.extend(batch["image_rel"])
                groups.extend(batch["group"])
        output_path = base / f"{split}.npz"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            output_path,
            embeddings=np.concatenate(features),
            labels=np.concatenate(labels),
            image_rel=np.asarray(image_ids),
            group=np.asarray(groups),
        )
        metadata = {
            "schema_version": 3,
            "split": split,
            "cache_key": identity["cache_key"],
            "source_fingerprint": identity["source_fingerprint"],
            "model": _cache_experiment_id(config),
            "backbone": "dinov2_vits14_frozen",
            "preprocessing_hash": identity["preprocessing_hash"],
            "preprocessing_identity": identity["preprocessing_identity"],
            "semantic_config_sha256": identity["semantic_config_hash"],
            "ordered_class_names": identity["ordered_class_names"],
            "ordered_class_ids": identity["ordered_class_ids"],
            "model_assets": identity["assets"],
            "pretraining_on_project_data": False,
            "purpose": "frozen_inference_cache_only",
            "path": str(output_path),
        }
        write_json(base / f"{split}.metadata.json", metadata)
        records[split] = metadata
    if device == "cuda":
        torch.cuda.synchronize()
    extraction_seconds = time.perf_counter() - extraction_started
    files = {f"{split}.{ext}": file_sha256(base / f"{split}.{ext}")
             for split in ("train", "val", "test") for ext in ("npz", "metadata.json")}
    # Consumers only accept a complete, atomically published marker.
    pending = base / "complete.pending"
    with pending.open("x", encoding="utf-8") as handle:
        json.dump({"schema_version": 1, "identity": identity, "files": files,
                   "extraction_seconds": extraction_seconds}, handle, ensure_ascii=False, sort_keys=True)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(pending, base / "complete.json")
    return {"cache_root": str(base), "splits": records, "extraction_seconds": extraction_seconds}
