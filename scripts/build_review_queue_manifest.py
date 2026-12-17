"""Build a strict review-queue import manifest from the human-reviewed CSV.

The source CSV remains authoritative until a controlled server cutover. This
builder never edits the CSV and never talks to the server.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Any


VALID_DECISIONS = {"PENDING", "TKx1", "TKx2", "REx1", "NEGATIVE", "EXCLUDE"}
FINAL_DECISIONS = VALID_DECISIONS - {"PENDING"}
BOX_PATTERN = re.compile(
    r"^(TK|RE)@\(\s*([-+0-9.eE]+)\s*,\s*([-+0-9.eE]+)\s*,\s*([-+0-9.eE]+)\s*,\s*([-+0-9.eE]+)\s*\)$"
)
SOURCE_BOX_PATTERN = re.compile(
    r"^([A-Za-z_][A-Za-z0-9_]*)@\(\s*([-+0-9.eE]+)\s*,\s*([-+0-9.eE]+)\s*,\s*([-+0-9.eE]+)\s*,\s*([-+0-9.eE]+)\s*\)$"
)
REQUIRED_COLUMNS = {
    "review_id",
    "inspection_group",
    "observation_bundle",
    "source_path",
    "allowed_final_decisions",
    "box_rule",
    "final_decision",
    "final_boxes_yolo",
    "box_action",
    "source_boxes",
    "reviewer_note",
}


class ManifestBuildError(ValueError):
    """Raised when the CSV cannot be converted without guessing."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def normalize_allowed(value: str, review_id: str) -> list[str]:
    decisions: list[str] = []
    for raw in value.split("|"):
        decision = raw.strip()
        if not decision:
            continue
        if decision == "RE":
            decision = "REx1"
        if decision not in FINAL_DECISIONS:
            raise ManifestBuildError(f"{review_id}: ugyldig tillatt beslutning {decision!r}")
        if decision not in decisions:
            decisions.append(decision)
    if not decisions:
        raise ManifestBuildError(f"{review_id}: allowed_final_decisions er tom")
    return decisions


def normalize_bbox(values: tuple[str, str, str, str], review_id: str, index: int) -> dict[str, float]:
    try:
        cx, cy, width, height = (float(value) for value in values)
    except ValueError as exc:
        raise ManifestBuildError(f"{review_id}: boks {index} har ugyldige tall") from exc
    if (
        width <= 0
        or height <= 0
        or width > 0.9
        or height > 0.9
        or width * height > 0.45
        or cx - width / 2 < 0
        or cx + width / 2 > 1
        or cy - height / 2 < 0
        or cy + height / 2 > 1
    ):
        raise ManifestBuildError(f"{review_id}: boks {index} er utenfor bildet eller urimelig stor")
    return {"cx": cx, "cy": cy, "w": width, "h": height}


def parse_annotations(value: str, review_id: str) -> list[dict[str, Any]]:
    text = value.strip()
    if not text:
        return []
    annotations: list[dict[str, Any]] = []
    for index, raw_box in enumerate(text.split(";"), start=1):
        match = BOX_PATTERN.fullmatch(raw_box.strip())
        if not match:
            raise ManifestBuildError(f"{review_id}: kan ikke tolke boks {index}: {raw_box.strip()!r}")
        structure, *values = match.groups()
        annotations.append(
            {
                "className": "stikkledning" if structure == "TK" else "retningsendring",
                "bbox": normalize_bbox(tuple(values), review_id, index),
            }
        )
    return annotations


def annotations_from_kept_source_boxes(value: str, decision: str, review_id: str) -> list[dict[str, Any]]:
    raw_boxes = [raw_box.strip() for raw_box in value.split(";") if raw_box.strip()]
    reusable_boxes: list[dict[str, float]] = []
    for index, raw_box in enumerate(raw_boxes, start=1):
        match = SOURCE_BOX_PATTERN.fullmatch(raw_box)
        if not match:
            raise ManifestBuildError(f"{review_id}: kan ikke tolke kildeboks {index}: {raw_box!r}")
        source_class, *values = match.groups()
        if source_class in {"TK", "RE"}:
            reusable_boxes.append(normalize_bbox(tuple(values), review_id, index))

    expected_count = 2 if decision == "TKx2" else 1
    if len(reusable_boxes) != expected_count:
        raise ManifestBuildError(
            f"{review_id}: KEEP for {decision} krever {expected_count} gjenbrukbar TK/RE-kildeboks, "
            f"fant {len(reusable_boxes)}"
        )
    target_class = "retningsendring" if decision == "REx1" else "stikkledning"
    return [{"className": target_class, "bbox": bbox} for bbox in reusable_boxes]


def validate_decision_boxes(decision: str, annotations: list[dict[str, Any]], review_id: str) -> None:
    tk_count = sum(item["className"] == "stikkledning" for item in annotations)
    re_count = sum(item["className"] == "retningsendring" for item in annotations)
    if decision == "TKx1" and (tk_count, re_count) != (1, 0):
        raise ManifestBuildError(f"{review_id}: TKx1 krever nøyaktig én TK-boks")
    if decision == "TKx2" and (tk_count, re_count) != (2, 0):
        raise ManifestBuildError(f"{review_id}: TKx2 krever nøyaktig to TK-bokser")
    if decision == "REx1" and (tk_count, re_count) != (0, 1):
        raise ManifestBuildError(f"{review_id}: REx1 krever nøyaktig én RE-boks")
    if decision in {"PENDING", "NEGATIVE", "EXCLUDE"} and annotations:
        raise ManifestBuildError(f"{review_id}: {decision} kan ikke ha fasitbokser")


def resolve_under_root(path_value: str, image_root: Path, review_id: str) -> Path:
    source_path = Path(path_value).expanduser().resolve()
    try:
        source_path.relative_to(image_root)
    except ValueError as exc:
        raise ManifestBuildError(f"{review_id}: kildebildet ligger utenfor imageRoot") from exc
    if not source_path.is_file():
        raise ManifestBuildError(f"{review_id}: kildebildet finnes ikke: {source_path}")
    return source_path


def video_identity_fields(row: dict, review_id: str, decision: str) -> dict:
    video_id = (row.get("video_id") or "").strip().upper()
    media_id = (row.get("media_id") or "").strip().upper()
    if not video_id and re.fullmatch(r"V-[A-F0-9]{16}", media_id):
        video_id = media_id
    sha = (row.get("video_sha256") or "").strip().lower()
    status = (row.get("video_link_status") or "").strip()
    report = (row.get("report_group") or "").strip()
    notes = (row.get("video_link_notes") or "").strip()
    if video_id and not re.fullmatch(r"V-[A-F0-9]{16}", video_id):
        raise ManifestBuildError(f"{review_id}: ugyldig VideoID")
    if sha and not re.fullmatch(r"[a-f0-9]{64}", sha):
        raise ManifestBuildError(f"{review_id}: ugyldig video-SHA-256")
    if status and status not in ("entydig", "tvetydig", "ukjent", "mangler"):
        raise ManifestBuildError(f"{review_id}: ugyldig videokobling")
    if report and not re.fullmatch(r"RPT-[A-Z0-9-]+", report, re.I):
        raise ManifestBuildError(f"{review_id}: ugyldig rapportgruppe")
    if report and not status:
        raise ManifestBuildError(f"{review_id}: rapportpost mangler full videoidentitet")
    # Eldre køer kan mangle mapping. Bevar status og rapportgruppe, men
    # tillat aldri en endelig etikett uten avklart kilde og begge ID-ene.
    unresolved = bool(status) and (status in ("ukjent", "mangler") or not (video_id and sha))
    if unresolved and decision not in ("PENDING", "EXCLUDE"):
        raise ManifestBuildError(f"{review_id}: uavklart videoidentitet; kun PENDING/EXCLUDE")
    if status == "tvetydig" and decision not in ("PENDING", "EXCLUDE"):
        raise ManifestBuildError(f"{review_id}: tvetydig video må vurderes i appen")
    return {k: v for k, v in {
        "videoId": video_id, "videoSha256": sha, "videoLinkStatus": status,
        "videoLinkNotes": notes, "reportGroup": report,
    }.items() if v}


def build_manifest(csv_path: Path, image_root: Path, queue_version: str) -> dict[str, Any]:
    csv_path = csv_path.expanduser().resolve()
    image_root = image_root.expanduser().resolve()
    if not csv_path.is_file():
        raise ManifestBuildError(f"Kilde-CSV finnes ikke: {csv_path}")
    if not image_root.is_dir():
        raise ManifestBuildError(f"Bilderoten finnes ikke: {image_root}")
    if not queue_version.strip():
        raise ManifestBuildError("queueVersion mangler")

    items: list[dict[str, Any]] = []
    review_ids: set[str] = set()
    image_hashes: set[str] = set()
    with csv_path.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        missing_columns = REQUIRED_COLUMNS - set(reader.fieldnames or [])
        if missing_columns:
            raise ManifestBuildError(f"CSV mangler kolonner: {', '.join(sorted(missing_columns))}")
        for row_number, row in enumerate(reader, start=2):
            review_id = (row.get("review_id") or "").strip()
            if not review_id:
                raise ManifestBuildError(f"CSV-rad {row_number}: review_id mangler")
            if review_id in review_ids:
                raise ManifestBuildError(f"{review_id}: review-ID finnes flere ganger")
            review_ids.add(review_id)

            source_path = resolve_under_root(row.get("source_path") or "", image_root, review_id)
            source_image_sha256 = sha256_file(source_path)
            if source_image_sha256 in image_hashes:
                raise ManifestBuildError(f"{review_id}: bildefingeravtrykket finnes flere ganger")
            image_hashes.add(source_image_sha256)

            allowed_decisions = normalize_allowed(row.get("allowed_final_decisions") or "", review_id)
            source_decision = (row.get("final_decision") or "PENDING").strip() or "PENDING"
            if source_decision not in VALID_DECISIONS:
                raise ManifestBuildError(f"{review_id}: ugyldig final_decision {source_decision!r}")
            source_annotations = parse_annotations(row.get("final_boxes_yolo") or "", review_id)
            box_action = (row.get("box_action") or "").strip().upper()

            suggested_decision = ""
            if source_decision in {"TKx1", "TKx2", "REx1"} and not source_annotations and box_action == "KEEP":
                decision = source_decision
                annotations = annotations_from_kept_source_boxes(
                    row.get("source_boxes") or "", source_decision, review_id
                )
            elif source_decision in {"TKx1", "TKx2", "REx1"} and not source_annotations:
                decision = "PENDING"
                suggested_decision = source_decision
                annotations: list[dict[str, Any]] = []
            elif source_decision in {"PENDING", "NEGATIVE", "EXCLUDE"}:
                decision = source_decision
                annotations = []
                if source_annotations:
                    raise ManifestBuildError(f"{review_id}: {decision} kan ikke ha final_boxes_yolo")
            else:
                decision = source_decision
                annotations = source_annotations

            if decision != "PENDING" and decision not in allowed_decisions:
                raise ManifestBuildError(f"{review_id}: beslutningen {decision} er ikke tillatt")
            if suggested_decision and suggested_decision not in allowed_decisions:
                raise ManifestBuildError(f"{review_id}: foreslått beslutning {suggested_decision} er ikke tillatt")
            validate_decision_boxes(decision, annotations, review_id)

            items.append(
                {
                    "reviewId": review_id,
                    **video_identity_fields(row, review_id, decision),
                    "inspectionGroup": (row.get("inspection_group") or "").strip(),
                    "observationBundle": (row.get("observation_bundle") or "").strip(),
                    "sourceImagePath": str(source_path),
                    "sourceImageSha256": source_image_sha256,
                    "allowedDecisions": allowed_decisions,
                    "boxRule": (row.get("box_rule") or "").strip(),
                    "decision": decision,
                    "suggestedDecision": suggested_decision,
                    "annotations": annotations,
                    "reviewerNote": (row.get("reviewer_note") or "").strip(),
                }
            )

    if not items:
        raise ManifestBuildError("CSV inneholder ingen vurderingsposter")
    for item in items:
        if not item["inspectionGroup"]:
            raise ManifestBuildError(f"{item['reviewId']}: inspection_group mangler")

    return {
        "schemaVersion": 1,
        "queueVersion": queue_version.strip(),
        "sourceCsvPath": str(csv_path),
        "sourceCsvSha256": sha256_file(csv_path),
        "imageRoot": str(image_root),
        "items": items,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", required=True, type=Path, dest="csv_path")
    parser.add_argument("--image-root", required=True, type=Path)
    parser.add_argument("--queue-version", required=True)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    manifest = build_manifest(args.csv_path, args.image_root, args.queue_version)
    output_path = args.output.expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="\n") as target:
        target.write(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    pending_count = sum(item["decision"] == "PENDING" for item in manifest["items"])
    suggested_count = sum(bool(item["suggestedDecision"]) for item in manifest["items"])
    print(
        f"Skrev {output_path}: {len(manifest['items'])} poster, "
        f"{pending_count} PENDING, {suggested_count} med suggestedDecision."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
