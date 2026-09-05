"""Attach up to N neighbour-frame paths to each row of a *_boxes.csv.

Filenames in the raw sources are content-hash based
(``AM0113_<hash1>_<hash2>.jpg``), not sequence-numbered, so there is no way to
find the temporally-adjacent frame. This uses the best available proxy:
other frames from the SAME inspection group (AM/ML-prefix) in the SAME
source project as the candidate box's image. This is an explicit, documented
approximation, not guaranteed temporal adjacency.
"""

from __future__ import annotations

import argparse
import csv
import random
from pathlib import Path

IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".bmp", ".webp")


def group_for_stem(stem: str) -> str:
    return stem.split("_", 1)[0]


def build_group_index(root: Path) -> dict[str, list[Path]]:
    images_dir = root / "images"
    index: dict[str, list[Path]] = {}
    if not images_dir.is_dir():
        return index
    for path in images_dir.iterdir():
        if path.suffix.lower() in IMAGE_SUFFIXES:
            index.setdefault(group_for_stem(path.stem), []).append(path)
    return index


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--in-csv", type=Path, required=True)
    ap.add_argument("--out-csv", type=Path, required=True)
    ap.add_argument("--source-root", type=Path, action="append", required=True,
                     help="Root(s) with an images/ subfolder; matched to a row by its origin name")
    ap.add_argument("--max-neighbors", type=int, default=4)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    rng = random.Random(args.seed)
    indices = {root.name: build_group_index(root) for root in args.source_root}

    with args.in_csv.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))

    fieldnames = list(rows[0].keys()) + ["neighbor_paths"]
    for row in rows:
        origin = row["origin"]
        group = row["inspection_group"]
        self_path = Path(row["source_path"])
        candidates = [p for p in indices.get(origin, {}).get(group, []) if p != self_path]
        rng.shuffle(candidates)
        chosen = candidates[: args.max_neighbors]
        row["neighbor_paths"] = ";".join(str(p) for p in chosen)

    args.out_csv.parent.mkdir(parents=True, exist_ok=True)
    with args.out_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    with_neighbors = sum(1 for r in rows if r["neighbor_paths"])
    print(f"{len(rows)} rader, {with_neighbors} har minst 1 naboframe tilgjengelig -> {args.out_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
