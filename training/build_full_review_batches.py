"""Join a *_boxes_with_neighbors.csv with its renders/_manifest.csv and split
into fixed-size batch CSVs for the workflow review agents.
"""

from __future__ import annotations

import argparse
import csv
import math
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--boxes-csv", type=Path, required=True)
    ap.add_argument("--render-manifest", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--batch-size", type=int, default=12)
    args = ap.parse_args()

    with args.boxes_csv.open(encoding="utf-8-sig", newline="") as handle:
        boxes = {row["review_id"]: row for row in csv.DictReader(handle)}
    with args.render_manifest.open(encoding="utf-8-sig", newline="") as handle:
        renders = {row["review_id"]: row for row in csv.DictReader(handle)}

    root = Path(".").resolve()
    rows = []
    missing = []
    for review_id, box in boxes.items():
        render = renders.get(review_id)
        if render is None:
            missing.append(review_id)
            continue
        rows.append({
            "review_id": review_id,
            "group": box["inspection_group"],
            "origin": box["origin"],
            "path": str((root / render["render_path"]).resolve()),
            "cx": box["cx"], "cy": box["cy"], "w": box["w"], "h": box["h"],
            "neighbor_paths": box.get("neighbor_paths", ""),
        })

    args.out_dir.mkdir(parents=True, exist_ok=True)
    batch_size = args.batch_size
    n_batches = math.ceil(len(rows) / batch_size)
    fieldnames = ["review_id", "group", "origin", "path", "cx", "cy", "w", "h", "neighbor_paths"]
    for i in range(n_batches):
        chunk = rows[i * batch_size:(i + 1) * batch_size]
        with (args.out_dir / f"batch_{i:02d}.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(chunk)

    print(f"{len(rows)} rader -> {n_batches} batcher i {args.out_dir}")
    if missing:
        print(f"  ADVARSEL: {len(missing)} review_id uten render: {missing[:10]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
