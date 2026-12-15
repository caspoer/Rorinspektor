#!/usr/bin/env python
"""CLI for den isolerte ML-002 transfer-learning-benchmarken."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml002.audit import run_audit
from ml002.core import EXPERIMENT_ROOT, copy_config_snapshot, load_config, read_source, safe_output_path, write_json, write_manifest
from ml002.gates import ReadinessBlocked, assess_readiness, require_full_readiness
from ml002.metrics import validate_threshold_selection
from ml002.models import OfflineWeightsUnavailable
from ml002.runner import cache_dino_embeddings, dry_run_backbone, synthetic_smoke, train_and_evaluate


def parser() -> argparse.ArgumentParser:
    command_parser = argparse.ArgumentParser(description="ML-002 – lokal, isolert transfer-learning-benchmark")
    command_parser.add_argument("command", choices=("audit", "dry-run", "train", "cache-embeddings"))
    command_parser.add_argument("--config", required=True, help="Versjonert YAML-konfigurasjon")
    command_parser.add_argument("--output", help="Ny outputmappe under experiments/ml002_transfer_learning")
    command_parser.add_argument("--allow-download", action="store_true", help="Tillat eksplisitt henting av pretrained vekter (aldri standard)")
    command_parser.add_argument("--check-backbone", action="store_true", help="Last én lokalt cached backbone og kjør ett forward-pass")
    command_parser.add_argument("--smoke", action="store_true", help="Kjør kun én syntetisk hode-oppdatering, ikke bilde-/modelltrening")
    command_parser.add_argument("--confirm-full-training", action="store_true", help="Påkrevd ekstra bekreftelse for train")
    command_parser.add_argument("--allow-insufficient-data", action="store_true", help="Overstyr bare statistiske readiness-krav")
    command_parser.add_argument("--overlay-attestation", help="Manuell JSON-attestasjon for topperlegg")
    command_parser.add_argument("--mask-box-attestation", help="Manuell JSON-attestasjon for visuell gjennomgang av alle maskerte boks-kandidater")
    command_parser.add_argument("--group-attestation", help="Manuell JSON-attestasjon for fysisk rør/inspeksjonsgruppe")
    command_parser.add_argument("--source-hash-attestation", help="Manuell JSON-attestasjon for manifest-/filhash-semantikk")
    return command_parser


def _output_for(args: argparse.Namespace, config: dict) -> Path:
    if args.output:
        requested = Path(args.output)
        if not requested.is_absolute():
            requested = EXPERIMENT_ROOT / requested
        output = safe_output_path(requested)
    else:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        output = safe_output_path(EXPERIMENT_ROOT / "runs" / f"{args.command}_{config['experiment']['id']}_{stamp}")
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(f"Nekter å overskrive eksisterende ML-002-output: {output}")
    output.mkdir(parents=True, exist_ok=True)
    return output


def _environment() -> dict:
    try:
        import torch

        return {
            "torch": torch.__version__,
            "cuda_available": torch.cuda.is_available(),
            "cuda_version": torch.version.cuda,
            "device_count": torch.cuda.device_count() if torch.cuda.is_available() else 0,
        }
    except ImportError:
        return {"torch": None, "cuda_available": False, "note": "PyTorch ikke importert i valgt miljø"}


def _prepare(args: argparse.Namespace):
    config = load_config(args.config)
    # Stopp tidlig (før audit/output) hvis config og kode beskriver ulik terskelregel.
    validate_threshold_selection(config)
    source = read_source(config)
    audit = run_audit(config, source)
    readiness = assess_readiness(
        config,
        audit,
        overlay_attestation=args.overlay_attestation,
        mask_box_attestation=args.mask_box_attestation,
        group_attestation=args.group_attestation,
        source_hash_attestation=args.source_hash_attestation,
        allow_insufficient_data=args.allow_insufficient_data,
    )
    output = _output_for(args, config)
    copy_config_snapshot(config, output)
    write_manifest(output / "manifest.jsonl", source)
    write_json(output / "audit.json", audit)
    write_json(output / "readiness.json", readiness)
    write_json(output / "environment.json", _environment())
    return config, source, audit, readiness, output


def main() -> int:
    args = parser().parse_args()
    config, source, audit, readiness, output = _prepare(args)
    result: dict = {
        "command": args.command,
        "output": str(output),
        "source_fingerprint": source.source_fingerprint,
        "dry_run_allowed": audit["integrity"]["dry_run_allowed"],
        "integrity_passed_without_human_attestations": audit["integrity"]["passed_without_human_attestations"],
        "ready_for_full_training": readiness["ready_for_full_training"],
    }
    if args.command == "audit":
        result["note"] = "Audit er read-only mot kilde; en readiness-feil gir ikke automatisk feil exit-kode."
    elif args.command == "dry-run":
        if args.smoke:
            result["synthetic_smoke"] = synthetic_smoke(config)
            write_json(output / "synthetic_smoke.json", result["synthetic_smoke"])
        if args.check_backbone:
            result["backbone_check"] = dry_run_backbone(config, source, allow_download=args.allow_download)
            write_json(output / "backbone_check.json", result["backbone_check"])
        result["note"] = "Dry-run trener ikke på kildebildene; --smoke er kun én syntetisk hode-oppdatering."
    elif args.command == "cache-embeddings":
        result["embedding_cache"] = cache_dino_embeddings(config, source, allow_download=args.allow_download)
        write_json(output / "embedding_cache.json", result["embedding_cache"])
    elif args.command == "train":
        if not args.confirm_full_training:
            raise ReadinessBlocked("`train` krever --confirm-full-training i tillegg til readiness-gaten.")
        require_full_readiness(readiness)
        result["training"] = train_and_evaluate(config, source, output, allow_download=args.allow_download)
    write_json(output / "command_result.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ReadinessBlocked, OfflineWeightsUnavailable, FileExistsError, ValueError, RuntimeError) as error:
        print(f"ML-002 stoppet trygt: {error}", file=sys.stderr)
        raise SystemExit(2)
