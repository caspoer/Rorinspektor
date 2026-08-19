"""Turn a prepared annotation queue into an isolated YOLO Trainer project."""

from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path


FOLDERS = ["images", "labels", "annotations", "exports", "weights", "runs", "trained_form_models", "logs", "sam2", "crops"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--queue", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    queue = args.queue.resolve()
    output = args.out.resolve()
    manifest = queue / "annotation_manifest.csv"
    if not manifest.is_file():
        raise FileNotFoundError(manifest)
    if output.exists() and any(output.iterdir()):
        raise ValueError(f"Utmappe finnes allerede og er ikke tom: {output}")

    output.mkdir(parents=True, exist_ok=True)
    for folder in FOLDERS:
        (output / folder).mkdir()
    (output / "project.json").write_text(
        json.dumps({"classes": ["observasjon"], "created_by": "YOLO Trainer", "folders": FOLDERS}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    rows = list(csv.DictReader(manifest.open(encoding="utf-8-sig", newline="")))
    for row in rows:
        source = Path(row["annotation_image"])
        destination = output / "images" / source.name
        # A hard link is safe on this NTFS volume: deleting a project image
        # cannot delete the source copy while the annotation queue remains.
        os.link(source, destination)

    (output / "README.txt").write_text(
        "YOLO TRAINER-PROSJEKT – PRIORITERT ANNOTERING\n\n"
        "Åpne denne mappen som prosjekt i YOLO Trainer.\n"
        "Klasse: observasjon. Tegn én tett boks rundt hvert synlige avvik.\n"
        "Ikke boks dato, klokke eller metertekst. Normale bilder lagres uten boks.\n"
        "Usikre/utydelige bilder hoppes over. Kildekategori står i filnavnet og manifestet.\n",
        encoding="utf-8",
    )
    print(f"project={output} images={len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
