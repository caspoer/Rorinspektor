"""Bygg frosset YOLO-datasett fra et merket YOLO Trainer-prosjekt.

Hovedregler:

* Splitten skjer per inspeksjon, aldri per bilde eller per videofil. Gruppen
  leses fra ``annotations/inspection_groups.csv`` (se ``inspection_groups``).
  Grupper som deler video, slås sammen. Mangler en video gruppe, nektes
  byggingen, eller fryseporten feiler når ``allow_video_split`` er satt.
* Validering og test skrives én gang per datasett-ID og låses med SHA-256.
* Fryseporten fra taksonomien evalueres og lagres i ``gate_report.json``.
* Umerkede bilder holdes utenfor. Bare eksplisitt markering i
  ``annotations/confirmed_negatives.txt`` gir et negativt bilde. En tom
  label-fil uten markering telles som ``emptyLabelUnconfirmed`` og holdes
  utenfor: den skiller ikke et vurdert bilde fra et som er lagret uten bokser.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
import shutil
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from yolo_trainer.config import (
    LABEL_DECIMALS,
    TrainerError,
    atomic_write_json,
    class_names,
    datasets_root,
    freeze_policy,
    manifest_for_dataset,
    now_iso,
    read_json,
    sha256_file,
)
from yolo_trainer.project import (
    CONFIRMED_NEGATIVES_FILE,
    confirmed_negatives,
    project_dir,
    project_manifest,
)
from yolo_trainer.inspection_groups import GROUPS_FILE, read_group_rows, resolve_split_groups
from yolo_trainer.video_ingest import all_frame_entries, DUPLICATE, EXCLUDED_BLUR

DATASET_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
SPLITS = ("train", "val", "test")
EMPTY_LABEL_LIST = "empty_label_unconfirmed.txt"


class LabelError(ValueError):
    pass


def _validate_dataset_id(dataset_id: str) -> str:
    if not DATASET_ID_PATTERN.fullmatch(dataset_id):
        raise TrainerError(400, f"Ugyldig datasett-ID: {dataset_id!r}")
    return dataset_id


def dataset_dir(dataset_id: str) -> Path:
    return datasets_root() / _validate_dataset_id(dataset_id)


def default_dataset_id(taxonomy_version: str, seed: int) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", taxonomy_version).strip("-").lower()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"ds-{slug}-s{seed}-{stamp}"


def parse_label_file(path: Path, classes: dict[int, str]) -> list[tuple[int, float, float, float, float]]:
    rows: list[tuple[int, float, float, float, float]] = []
    text = path.read_text(encoding="utf-8")
    for number, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        fields = line.split()
        if len(fields) != 5:
            raise LabelError(f"{path.name}:{number}: forventet 5 felt, fikk {len(fields)}")
        try:
            class_id = int(fields[0])
            cx, cy, width, height = (float(value) for value in fields[1:])
        except ValueError as exc:
            raise LabelError(f"{path.name}:{number}: ikke-numeriske verdier") from exc
        if class_id not in classes:
            raise LabelError(
                f"{path.name}:{number}: klasse {class_id} finnes ikke i taksonomien "
                f"({', '.join(f'{key}={value}' for key, value in classes.items())})"
            )
        if not all(0.0 <= value <= 1.0 for value in (cx, cy, width, height)):
            raise LabelError(f"{path.name}:{number}: koordinater utenfor 0–1")
        if width <= 0.0 or height <= 0.0:
            raise LabelError(f"{path.name}:{number}: bredde/høyde må være positiv")
        epsilon = 1e-6
        if (
            cx - width / 2 < -epsilon
            or cx + width / 2 > 1 + epsilon
            or cy - height / 2 < -epsilon
            or cy + height / 2 > 1 + epsilon
        ):
            raise LabelError(f"{path.name}:{number}: boksen stikker utenfor bildet")
        rows.append((class_id, cx, cy, width, height))
    return rows


def _split_groups(
    groups: list[str],
    seed: int,
    train_fraction: float,
    val_fraction: float,
    test_fraction: float,
) -> dict[str, str]:
    total = train_fraction + val_fraction + test_fraction
    if abs(total - 1.0) > 1e-6:
        raise TrainerError(400, "train_fraction + val_fraction + test_fraction må være 1.0")
    ordered = sorted(set(groups))
    count = len(ordered)
    if count < 3:
        raise TrainerError(
            409,
            "Trenger minst 3 videoer/grupper for å lage train/val/test uten lekkasje.",
        )
    random.Random(seed).shuffle(ordered)
    test_count = min(max(1, round(count * test_fraction)), count - 2)
    val_count = min(max(1, round(count * val_fraction)), count - test_count - 1)
    train_count = count - test_count - val_count
    assignment: dict[str, str] = {}
    for group in ordered[:test_count]:
        assignment[group] = "test"
    for group in ordered[test_count : test_count + val_count]:
        assignment[group] = "val"
    for group in ordered[test_count + val_count :]:
        assignment[group] = "train"
    if len(assignment) != count or train_count < 1:
        raise TrainerError(500, "Intern feil i gruppesplitten")
    return assignment


def evaluate_gate(
    per_split: dict[str, dict[str, Any]],
    classes: list[str],
    policy: dict[str, Any],
) -> dict[str, Any]:
    """Ren fryseport-evaluering. Returnerer tellinger, forholdstall og feil."""
    minimum_boxes = int(policy["minBoxesPerClass"])
    maximum_ratio = float(policy["maxClassRatio"])
    minimum_negatives = int(policy["minConfirmedNegatives"])
    require_every_split = bool(policy.get("requireEveryClassInEverySplit"))
    require_negatives_every_split = bool(policy.get("requireNegativesInEverySplit"))

    totals = {
        "images": sum(split["images"] for split in per_split.values()),
        "boxes": sum(split["boxes"] for split in per_split.values()),
        "negatives": sum(split["negatives"] for split in per_split.values()),
        "perClass": {
            name: sum(split["perClass"].get(name, 0) for split in per_split.values())
            for name in classes
        },
    }
    non_zero = [value for value in totals["perClass"].values() if value > 0]
    if len(non_zero) == len(classes) and min(non_zero) > 0:
        ratio = round(max(non_zero) / min(non_zero), 4)
    else:
        ratio = None

    failures: list[str] = []
    for name in classes:
        value = totals["perClass"][name]
        if value < minimum_boxes:
            failures.append(
                f"Klasse '{name}' har {value} bokser, krever minst {minimum_boxes}."
            )
    if ratio is None:
        failures.append("Minst én klasse mangler bokser, så klasseforholdet kan ikke beregnes.")
    elif ratio > maximum_ratio:
        failures.append(
            f"Klasseforholdet er {ratio}, men maks er {maximum_ratio}."
        )
    if totals["negatives"] < minimum_negatives:
        failures.append(
            f"Bekreftede negative bilder: {totals['negatives']}, krever minst {minimum_negatives}."
        )
    if require_every_split:
        for split, counts in per_split.items():
            for name in classes:
                if counts["perClass"].get(name, 0) < 1:
                    failures.append(f"Klasse '{name}' mangler i {split}-settet.")
    if require_negatives_every_split:
        for split, counts in per_split.items():
            if counts["negatives"] < 1:
                failures.append(f"Ingen bekreftede negative bilder i {split}-settet.")

    return {
        "passed": not failures,
        "taxonomyVersion": None,
        "evaluatedAt": now_iso(),
        "policy": policy,
        "counts": {
            split: {key: value for key, value in counts.items() if key != "files"}
            for split, counts in per_split.items()
        },
        "totals": totals,
        "classRatio": ratio,
        "failures": failures,
    }


def _find_cross_group_duplicates(
    selected: list[dict[str, Any]],
) -> list[tuple[str, list[str]]]:
    """Finn identiske bildefiler som opptrer i flere splittgrupper.

    Samme fysiske opptak lastet opp to ganger skal ikke havne på hver sin side
    av splitten; det ville gitt lekkasje mellom train/val/test. Innen samme
    splittgruppe havner kopiene uansett i samme splitt.
    """
    groups_by_digest: dict[str, set[str]] = {}
    for item in selected:
        digest = sha256_file(item["image"])
        groups_by_digest.setdefault(digest, set()).add(item["group"])
    return [
        (digest, sorted(groups))
        for digest, groups in groups_by_digest.items()
        if len(groups) > 1
    ]


def _collect_exclusions(video_ids: set[str]) -> dict[str, int]:
    excluded_blur = 0
    duplicates = 0
    for entry in all_frame_entries():
        if entry.get("video_id") not in video_ids:
            continue
        if entry.get("status") == EXCLUDED_BLUR:
            excluded_blur += 1
        elif entry.get("status") == DUPLICATE:
            duplicates += 1
    return {"excluded_blur": excluded_blur, "duplicates": duplicates}


def build_dataset(
    project_name: str,
    dataset_id: str | None = None,
    taxonomy_version: str | None = None,
    seed: int = 42,
    train_fraction: float = 0.70,
    val_fraction: float = 0.15,
    test_fraction: float = 0.15,
    allow_video_split: bool = False,
) -> dict[str, Any]:
    import yolo_trainer.config as config

    taxonomy = config.load_taxonomy(taxonomy_version)
    classes = class_names(taxonomy)
    class_by_index = {int(key): value for key, value in taxonomy["classMap"].items()}
    resolved_id = _validate_dataset_id(
        dataset_id or default_dataset_id(taxonomy["version"], seed)
    )
    target = datasets_root() / resolved_id
    if target.exists() and any(target.iterdir()):
        raise TrainerError(409, f"Datasettmappen finnes allerede og er ikke tom: {target}")

    source = project_dir(project_name)
    if not source.is_dir():
        raise TrainerError(404, f"Fant ikke prosjektet: {project_name}")

    manifest = project_manifest(project_name)
    negatives = confirmed_negatives(project_name)
    labels_dir = source / "labels"
    images_dir = source / "images"

    unlabeled = 0
    empty_unconfirmed: list[str] = []
    selected: list[dict[str, Any]] = []

    for row in manifest:
        stem = row["stem"]
        image_path = images_dir / row["image"]
        label_path = labels_dir / f"{stem}.txt"
        if not image_path.is_file():
            raise TrainerError(409, f"Prosjektbildet mangler: {image_path}")
        has_label_file = label_path.is_file()
        boxes: list[tuple[int, float, float, float, float]] = []
        if has_label_file:
            try:
                boxes = parse_label_file(label_path, class_by_index)
            except LabelError as exc:
                raise TrainerError(409, f"Ugyldig label: {exc}") from exc
        marked_negative = stem in negatives
        if boxes and marked_negative:
            raise TrainerError(
                409,
                f"{stem} er både merket som bekreftet negativ og har bokser. Rett opp før bygging.",
            )
        if not has_label_file and not marked_negative:
            unlabeled += 1
            continue
        if not boxes and not marked_negative:
            # Tom label-fil uten markering: ikke vurdert som negativ.
            empty_unconfirmed.append(stem)
            continue
        selected.append(
            {
                "stem": stem,
                "image": image_path,
                "boxes": boxes,
                "negative": marked_negative and not boxes,
                "video_id": row["video_id"],
            }
        )

    if not selected:
        raise TrainerError(
            409,
            "Ingen merkede bilder i prosjektet. Merk minst én boks eller bekreft et negativt bilde.",
        )

    video_ids = {item["video_id"] for item in selected}
    groups_path = source / "annotations" / GROUPS_FILE
    resolution = resolve_split_groups(
        video_ids,
        read_group_rows(groups_path) if groups_path.is_file() else [],
        allow_video_fallback=allow_video_split,
        path=groups_path,
    )
    for item in selected:
        item["group"] = resolution.split_group[item["video_id"]]

    duplicates = _find_cross_group_duplicates(selected)
    if duplicates:
        summary = "; ".join(
            f"{digest[:12]} i {', '.join(groups)}" for digest, groups in duplicates[:3]
        )
        raise TrainerError(
            409,
            "Identiske bilder finnes i flere splittgrupper, så splitten ville lekke: "
            + summary
            + ". Fjern dupliserte videoer eller merk dem som ekskludert før bygging.",
        )

    assignment = _split_groups(
        sorted(set(resolution.split_group.values())),
        seed,
        train_fraction,
        val_fraction,
        test_fraction,
    )

    dataset_files: list[dict[str, Any]] = []
    per_split: dict[str, dict[str, Any]] = {
        split: {
            "images": 0,
            "boxes": 0,
            "negatives": 0,
            "perClass": Counter(),
            "files": {},
        }
        for split in SPLITS
    }

    for split in SPLITS:
        (target / "images" / split).mkdir(parents=True, exist_ok=True)
        (target / "labels" / split).mkdir(parents=True, exist_ok=True)

    for item in selected:
        split = assignment[item["group"]]
        image_target = target / "images" / split / item["image"].name
        label_target = target / "labels" / split / f"{item['stem']}.txt"
        shutil.copy2(item["image"], image_target)
        label_text = "".join(
            f"{class_id} {cx:.{LABEL_DECIMALS}f} {cy:.{LABEL_DECIMALS}f} "
            f"{width:.{LABEL_DECIMALS}f} {height:.{LABEL_DECIMALS}f}\n"
            for class_id, cx, cy, width, height in item["boxes"]
        )
        label_target.write_text(label_text, encoding="utf-8", newline="\n")

        image_relative = f"images/{split}/{image_target.name}"
        label_relative = f"labels/{split}/{label_target.name}"
        image_hash = sha256_file(image_target)
        label_hash = sha256_file(label_target)
        counts = per_split[split]
        counts["images"] += 1
        counts["boxes"] += len(item["boxes"])
        counts["negatives"] += 1 if item["negative"] else 0
        for class_id, *_ in item["boxes"]:
            counts["perClass"][class_by_index[class_id]] += 1
        counts["files"][image_relative] = image_hash
        counts["files"][label_relative] = label_hash
        dataset_files.append(
            {
                "split": split,
                "video_id": item["video_id"],
                "group": item["group"],
                "image": image_relative,
                "label": label_relative,
                "imageSha256": image_hash,
                "labelSha256": label_hash,
            }
        )

    split_payload: dict[str, dict[str, Any]] = {}
    for split in SPLITS:
        counts = per_split[split]
        split_payload[split] = {
            "images": counts["images"],
            "boxes": counts["boxes"],
            "negatives": counts["negatives"],
            "perClass": {name: counts["perClass"].get(name, 0) for name in classes},
            "files": counts["files"],
        }

    gate = evaluate_gate(split_payload, classes, freeze_policy(taxonomy))
    gate["taxonomyVersion"] = taxonomy["version"]
    gate["datasetID"] = resolved_id
    gate["loadedTestCount"] = split_payload["test"]["images"]
    gate["splitGrouping"] = resolution.summary()
    if resolution.missing:
        gate["failures"].append(
            f"{len(resolution.missing)} av {len(video_ids)} videoer mangler inspeksjonsgruppe i "
            f"annotations/{GROUPS_FILE}; splitten er da per videofil, ikke per inspeksjon."
        )
        gate["passed"] = False

    excluded = _collect_exclusions(video_ids)
    gate["totals"]["unlabeled"] = unlabeled
    gate["totals"]["emptyLabelUnconfirmed"] = len(empty_unconfirmed)
    gate["totals"].update(excluded)

    fingerprint_payload = {
        "taxonomyVersion": taxonomy["version"],
        "classMap": class_by_index,
        "seed": seed,
        "fractions": {
            "train": train_fraction,
            "val": val_fraction,
            "test": test_fraction,
        },
        "groups": assignment,
        "videoGroups": resolution.split_group,
        "files": [
            {
                "image": item["image"],
                "label": item["label"],
                "imageSha256": item["imageSha256"],
                "labelSha256": item["labelSha256"],
            }
            for item in sorted(dataset_files, key=lambda value: value["image"])
        ],
    }
    fingerprint = (
        "SHA256:"
        + hashlib.sha256(
            json.dumps(fingerprint_payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
    )

    manifest_payload = {
        "datasetID": resolved_id,
        **manifest_for_dataset(taxonomy),
        "trainingSeed": seed,
        "splitSeed": seed,
        "fractions": {
            "train": train_fraction,
            "val": val_fraction,
            "test": test_fraction,
        },
        "groups": assignment,
        "videoGroups": resolution.split_group,
        "groupAliases": resolution.aliases,
        "splitGrouping": resolution.summary(),
        "splits": split_payload,
        "fingerprint": fingerprint,
    }

    (target / "data.yaml").write_text(
        "# Generert av yolo_trainer. Val/test er låst per datasett-ID.\n"
        f"# Taksonomi: {taxonomy['version']}\n"
        f"path: {target.as_posix()}\n"
        "train: images/train\n"
        "val: images/val\n"
        "test: images/test\n"
        "names:\n"
        + "".join(f"  {index}: {name}\n" for index, name in enumerate(classes)),
        encoding="utf-8",
        newline="\n",
    )
    (target / "dataset_fingerprint.txt").write_text(fingerprint + "\n", encoding="utf-8", newline="\n")
    gate["fingerprint"] = fingerprint
    atomic_write_json(target / "split_manifest.json", manifest_payload)
    atomic_write_json(target / "gate_report.json", gate)
    atomic_write_json(
        target / "dataset_stats.json",
        {
            "datasetID": resolved_id,
            "taxonomyVersion": taxonomy["version"],
            "classes": classes,
            "groups": {
                "train": sorted(group for group, split in assignment.items() if split == "train"),
                "val": sorted(group for group, split in assignment.items() if split == "val"),
                "test": sorted(group for group, split in assignment.items() if split == "test"),
            },
            "totals": gate["totals"],
            "classRatio": gate["classRatio"],
            "emptyLabelUnconfirmed": len(empty_unconfirmed),
            "splitGrouping": resolution.summary(),
            "builtAt": now_iso(),
        },
    )
    if empty_unconfirmed:
        (target / EMPTY_LABEL_LIST).write_text(
            f"# Tom label-fil uten oppføring i annotations/{CONFIRMED_NEGATIVES_FILE}.\n"
            f"# Ikke brukt som negativ. Vurder bildet og før stemet i {CONFIRMED_NEGATIVES_FILE}\n"
            "# hvis det er et bekreftet negativt bilde; ellers EXCLUDE eller merk funn.\n"
            + "".join(f"{stem}\n" for stem in sorted(empty_unconfirmed)),
            encoding="utf-8",
            newline="\n",
        )

    return {
        "datasetID": resolved_id,
        "path": str(target),
        "fingerprint": fingerprint,
        "gate": gate,
        "manifest": manifest_payload,
    }


def load_dataset(dataset_id: str) -> dict[str, Any]:
    target = dataset_dir(dataset_id)
    if not target.is_dir():
        raise TrainerError(404, f"Fant ikke datasettet: {dataset_id}")
    gate_path = target / "gate_report.json"
    manifest_path = target / "split_manifest.json"
    fingerprint_path = target / "dataset_fingerprint.txt"
    for path in (gate_path, manifest_path, fingerprint_path):
        if not path.is_file():
            raise TrainerError(409, f"Datasettet mangler {path.name}; bygg det på nytt.")
    return {
        "path": target,
        "gate": read_json(gate_path),
        "manifest": read_json(manifest_path),
        "fingerprint": fingerprint_path.read_text(encoding="utf-8").strip(),
        "data_yaml": target / "data.yaml",
    }


def verify_locked_files(dataset: dict[str, Any]) -> list[str]:
    """Returner avvik mellom split-manifestet og filene på disk."""
    target: Path = dataset["path"]
    problems: list[str] = []
    for split, payload in dataset["manifest"]["splits"].items():
        for relative, expected in payload.get("files", {}).items():
            path = target / relative
            if not path.is_file():
                problems.append(f"Mangler fil: {relative}")
                continue
            if sha256_file(path) != expected:
                problems.append(f"Endret fil: {relative}")
    return problems


def verify_fingerprint(dataset: dict[str, Any]) -> None:
    problems = verify_locked_files(dataset)
    if problems:
        raise TrainerError(
            409,
            "Datasettet er endret etter frysing: " + "; ".join(problems[:5]),
        )
    gate = dataset["gate"]
    if gate.get("fingerprint") and gate["fingerprint"] != dataset["fingerprint"]:
        raise TrainerError(409, "Fryseporten og fingeravtrykket er fra ulike bygg.")
    if not gate.get("passed"):
        raise TrainerError(
            409,
            "Fryseporten er ikke bestått. Mangler: " + "; ".join(gate.get("failures") or []),
        )
