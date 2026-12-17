"""Opprett YOLO Trainer-prosjekter fra uttrukne kandidatframes.

Prosjektet er merkemappen operatøren åpner i YOLO Trainer. Serveren eier
ikke merkingen; den importerer bare label-filene tilbake ved datasettbygging.

Konvensjoner:

* ``images/<video_id>__frame_000000123.jpg`` — hardlenke til kandidatframen.
* ``labels/<samme stem>.txt`` — YOLO-format, én linje per boks.
* Stem i ``annotations/confirmed_negatives.txt`` = bekreftet negativt bilde.
  Dette er den eneste måten å bekrefte et negativt bilde på.
* Tom label-fil uten markering er *ikke* negativ. Den skiller ikke et vurdert
  bilde fra et som bare er lagret uten bokser, og holdes utenfor datasettet.
* Mangler både label-fil og markering, er bildet *umerket* og holdes utenfor
  datasettet. Umerket bilde er aldri automatisk negativt.
* ``annotations/inspection_groups.csv`` knytter hver video_id til en
  inspeksjonsgruppe. Splitten går per inspeksjon (se ``inspection_groups``).
"""
from __future__ import annotations

import csv
import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

from yolo_trainer.config import (
    TrainerError,
    atomic_write_json,
    class_names,
    datasets_root,
    load_taxonomy,
    now_iso,
    projects_root,
)
from yolo_trainer.inspection_groups import GROUPS_FILE, KEY_COLUMN, REQUIRED_COLUMNS
from yolo_trainer.video_ingest import CANDIDATE, all_frame_entries

FOLDERS = [
    "images",
    "labels",
    "annotations",
    "exports",
    "weights",
    "runs",
    "trained_form_models",
    "logs",
    "sam2",
    "crops",
]
CONFIRMED_NEGATIVES_FILE = "confirmed_negatives.txt"
MANIFEST_NAME = "manifest.csv"
PROJECT_FILE = "project.json"
PROJECT_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
NEGATIVES_HEADER = (
    "# Ett bildestem per linje = bekreftet negativt bilde (ingen funn).\n"
    "# Bare stem oppført her er negative. En tom label-fil alene er ikke nok.\n"
    "# Bilder uten label-fil og uten oppføring her er umerkede og holdes utenfor datasettet.\n"
)
GROUPS_HEADER = ",".join((*REQUIRED_COLUMNS, KEY_COLUMN)) + "\n"


def _write_annotation_templates(target: Path) -> None:
    """Lag tomme maler for negative og inspeksjonsgrupper. Overskriver aldri."""
    negatives = target / "annotations" / CONFIRMED_NEGATIVES_FILE
    if not negatives.is_file():
        negatives.write_text(NEGATIVES_HEADER, encoding="utf-8", newline="\n")
    groups = target / "annotations" / GROUPS_FILE
    if not groups.is_file():
        groups.write_text(GROUPS_HEADER, encoding="utf-8", newline="\n")


def project_dir(name: str) -> Path:
    if not PROJECT_NAME_PATTERN.fullmatch(name):
        raise TrainerError(400, f"Ugyldig prosjektnavn: {name!r}")
    return projects_root() / name


def list_projects() -> list[dict[str, Any]]:
    projects: list[dict[str, Any]] = []
    for path in sorted(projects_root().iterdir()):
        if not path.is_dir():
            continue
        info = path / PROJECT_FILE
        if not info.is_file():
            continue
        try:
            payload = json.loads(info.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        images = list((path / "images").glob("*")) if (path / "images").is_dir() else []
        labels = list((path / "labels").glob("*.txt")) if (path / "labels").is_dir() else []
        projects.append(
            {
                "name": path.name,
                "taxonomyVersion": payload.get("taxonomyVersion"),
                "classes": payload.get("classes", []),
                "createdAt": payload.get("createdAt"),
                "images": len(images),
                "labelFiles": len(labels),
            }
        )
    return projects


def _stem(video_id: str, frame_name: str) -> str:
    source_stem = Path(frame_name).stem
    return f"{video_id}__{source_stem}"


def create_project(
    name: str,
    video_ids: list[str] | None = None,
    taxonomy_version: str | None = None,
) -> dict[str, Any]:
    taxonomy = load_taxonomy(taxonomy_version)
    classes = class_names(taxonomy)
    target = project_dir(name)
    manifest_path = target / MANIFEST_NAME
    if target.exists():
        if any(target.iterdir()):
            raise TrainerError(409, f"Prosjektet finnes allerede: {target}")
        target.rmdir()

    entries = [
        entry
        for entry in all_frame_entries()
        if entry.get("status") == CANDIDATE and entry.get("file")
    ]
    if video_ids:
        allowed = set(video_ids)
        entries = [entry for entry in entries if entry.get("video_id") in allowed]
    if not entries:
        raise TrainerError(
            409,
            "Fant ingen kandidatframes. Kjør frame-uttrekk først, eller sjekk video_ids.",
        )

    for folder in FOLDERS:
        (target / folder).mkdir(parents=True)

    rows: list[dict[str, Any]] = []
    copied = linked = 0
    for entry in entries:
        source = Path(entry["file"])
        if not source.is_file():
            raise TrainerError(409, f"Kandidatfilen mangler på disk: {source}")
        stem = _stem(entry["video_id"], entry["name"])
        destination = target / "images" / f"{stem}{source.suffix.lower()}"
        if destination.exists():
            raise TrainerError(409, f"Duplikat filnavn i prosjektet: {destination.name}")
        try:
            os.link(source, destination)
            linked += 1
        except OSError:
            shutil.copy2(source, destination)
            copied += 1
        rows.append(
            {
                "image": destination.name,
                "stem": stem,
                "video_id": entry["video_id"],
                "video": entry["video"],
                "source_frame": entry["source_frame"],
                "timestamp_s": entry["timestamp_s"],
            }
        )

    with manifest_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=["image", "stem", "video_id", "video", "source_frame", "timestamp_s"],
        )
        writer.writeheader()
        writer.writerows(rows)

    _write_annotation_templates(target)

    atomic_write_json(
        target / PROJECT_FILE,
        {
            "classes": classes,
            "taxonomyVersion": taxonomy["version"],
            "classMap": {str(key): value for key, value in taxonomy["classMap"].items()},
            "createdBy": "yolo_trainer",
            "createdAt": now_iso(),
            "folders": FOLDERS,
        },
    )

    (target / "README.txt").write_text(
        "YOLO TRAINER-PROSJEKT — RØRINSPEKSJON\n\n"
        f"Taksonomi: {taxonomy['version']}\n"
        f"Klasser: {', '.join(f'{index}={value}' for index, value in enumerate(classes))}\n\n"
        "Regler:\n"
        "- Tegn én tett boks rundt hvert synlige funn, med riktig klasse.\n"
        "- TK-boksen dekker bare tilkoblingspunktet.\n"
        "- RE-boksen dekker bare den lokale retningsendringen.\n"
        "- Ikke boks dato, klokke eller metertekst.\n"
        "- Uklare bilder skal EXCLUDE — hopp over dem, ikke merk som negative.\n"
        "- Bekreftet negativt bilde: før stemet i\n"
        f"  annotations/{CONFIRMED_NEGATIVES_FILE}. En tom label-fil alene er ikke nok.\n"
        "- Umerket bilde er aldri automatisk negativt.\n"
        f"- Før hver video_id inn i annotations/{GROUPS_FILE} med inspeksjonsgruppe\n"
        "  (og helst video_key = SHA-256 eller VideoID). Splitten går per inspeksjon.\n",
        encoding="utf-8",
        newline="\n",
    )

    return {
        "name": name,
        "path": str(target),
        "taxonomyVersion": taxonomy["version"],
        "classes": classes,
        "images": len(rows),
        "hardLinks": linked,
        "copied": copied,
    }


def _candidate_entries(video_ids: list[str] | None) -> list[dict[str, Any]]:
    entries = [
        entry
        for entry in all_frame_entries()
        if entry.get("status") == CANDIDATE and entry.get("file")
    ]
    if video_ids:
        allowed = set(video_ids)
        entries = [entry for entry in entries if entry.get("video_id") in allowed]
    return entries


def _link_or_copy(source: Path, destination: Path) -> bool:
    try:
        os.link(source, destination)
        return True
    except OSError:
        shutil.copy2(source, destination)
        return False


def _write_manifest(manifest_path: Path, rows: list[dict[str, Any]]) -> None:
    with manifest_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=["image", "stem", "video_id", "video", "source_frame", "timestamp_s"],
        )
        writer.writeheader()
        writer.writerows(rows)


def add_frames_to_project(
    name: str,
    video_ids: list[str] | None = None,
    taxonomy_version: str | None = None,
) -> dict[str, Any]:
    """Legg nye kandidatframes til et eksisterende prosjekt (idempotent)."""
    target = project_dir(name)
    info_path = target / PROJECT_FILE
    if not info_path.is_file():
        raise TrainerError(404, f"Fant ikke prosjektet: {name}")
    info = json.loads(info_path.read_text(encoding="utf-8"))
    if taxonomy_version and taxonomy_version != info.get("taxonomyVersion"):
        raise TrainerError(
            409,
            f"Prosjektet bruker taksonomien {info.get('taxonomyVersion')}, ikke {taxonomy_version}.",
        )

    for folder in FOLDERS:
        (target / folder).mkdir(parents=True, exist_ok=True)

    manifest_path = target / MANIFEST_NAME
    rows = project_manifest(name) if manifest_path.is_file() else []
    known = {row["stem"] for row in rows}
    entries = _candidate_entries(video_ids)
    added = linked = copied = 0
    for entry in entries:
        source = Path(entry["file"])
        stem = _stem(entry["video_id"], entry["name"])
        if stem in known:
            continue
        if not source.is_file():
            raise TrainerError(409, f"Kandidatfilen mangler på disk: {source}")
        destination = target / "images" / f"{stem}{source.suffix.lower()}"
        if destination.exists():
            raise TrainerError(409, f"Duplikat filnavn i prosjektet: {destination.name}")
        if _link_or_copy(source, destination):
            linked += 1
        else:
            copied += 1
        rows.append(
            {
                "image": destination.name,
                "stem": stem,
                "video_id": entry["video_id"],
                "video": entry["video"],
                "source_frame": entry["source_frame"],
                "timestamp_s": entry["timestamp_s"],
            }
        )
        known.add(stem)
        added += 1

    _write_manifest(manifest_path, rows)
    _write_annotation_templates(target)
    info.update(
        {
            "updatedAt": now_iso(),
            "images": len(rows),
            "hardLinks": linked,
            "copied": copied,
        }
    )
    atomic_write_json(info_path, info)
    return {
        "name": name,
        "path": str(target),
        "taxonomyVersion": info.get("taxonomyVersion"),
        "classes": info.get("classes", []),
        "added": added,
        "images": len(rows),
        "hardLinks": linked,
        "copied": copied,
    }


def project_manifest(name: str) -> list[dict[str, str]]:
    manifest = project_dir(name) / MANIFEST_NAME
    if not manifest.is_file():
        raise TrainerError(404, f"Fant ikke prosjektmanifestet: {manifest}")
    with manifest.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def confirmed_negatives(name: str) -> set[str]:
    path = project_dir(name) / "annotations" / CONFIRMED_NEGATIVES_FILE
    if not path.is_file():
        return set()
    stems: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            stems.add(line)
    return stems


def dataset_target(dataset_id: str) -> Path:
    return datasets_root() / dataset_id
