"""Create a diverse, read-only-copy annotation queue for the weak YOLO types.

The source folders provide category hints only; no labels are generated. Every
selected image must receive a human-drawn box before it can enter training.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import random
import shutil
from collections import defaultdict
from pathlib import Path


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}

# Folder label, target sample count. The list prioritizes types that are either
# common in the held-out split or presently underrepresented in training.
PRIORITIES = {
    "Forskjøvet_skjøt": 150,
    "Hindring": 150,
    "Rust_Korrosjon": 150,
    "TK": 150,
    "RE": 150,
    "VN": 100,
    "Deformasjon": 95,
    "RØ": 72,
    "RB": 46,
}


def group_key(path: Path) -> str:
    return path.stem.split("_", 1)[0]


def select_diverse(paths: list[Path], count: int, seed: int) -> list[Path]:
    """Round-robin one image per inspection before taking a second."""
    by_group: dict[str, list[Path]] = defaultdict(list)
    for path in paths:
        by_group[group_key(path)].append(path)
    rng = random.Random(seed)
    for group_paths in by_group.values():
        rng.shuffle(group_paths)
    groups = list(by_group)
    rng.shuffle(groups)
    selected: list[Path] = []
    while groups and len(selected) < count:
        next_groups: list[str] = []
        for group in groups:
            if len(selected) >= count:
                break
            if by_group[group]:
                selected.append(by_group[group].pop())
            if by_group[group]:
                next_groups.append(group)
        groups = next_groups
    return selected


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    source = args.source.resolve()
    output = args.out.resolve()
    if output.exists() and any(output.iterdir()):
        raise ValueError(f"Utmappe finnes allerede og er ikke tom: {output}")
    output.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, str]] = []
    for folder_name, target_count in PRIORITIES.items():
        folder = source / folder_name
        if not folder.is_dir():
            raise FileNotFoundError(folder)
        candidates = sorted(path for path in folder.rglob("*") if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES)
        selected = select_diverse(candidates, min(target_count, len(candidates)), args.seed + int(hashlib.sha256(folder_name.encode()).hexdigest()[:8], 16))
        destination = output / folder_name
        destination.mkdir()
        for ordinal, image in enumerate(selected, start=1):
            # Original file names can collide across category folders. Prefixing
            # preserves provenance and stays compatible with YOLO Trainer labels.
            target = destination / f"{folder_name}__{ordinal:04d}__{image.name}"
            shutil.copy2(image, target)
            rows.append({
                "source_folder": folder_name,
                "source_image": str(image),
                "annotation_image": str(target),
                "inspection_group": group_key(image),
                "status": "DRAW_ONE_TIGHT_BOX_IF_OBSERVATION_IS_VISIBLE",
            })

    with (output / "annotation_manifest.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=["source_folder", "source_image", "annotation_image", "inspection_group", "status"])
        writer.writeheader()
        writer.writerows(rows)
    (output / "README.txt").write_text(
        "ANNOTASJONSPRØVE FOR YOLO RØROBERVASJON\n\n"
        "Dette er kopier av råbilder. Kildene er ikke endret.\n"
        "Bruk én tett boks rundt hvert synlig avvik/observasjon. Ikke boks dato, klokke eller metertekst.\n"
        "Er bildet normalt: lagre uten boks. Er bildet utydelig: hopp over det.\n"
        "Alle eksisterende kategorier kan remappes til énklasse 'observasjon' i datasettbyggeren.\n",
        encoding="utf-8",
    )
    print(f"selected={len(rows)} output={output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
