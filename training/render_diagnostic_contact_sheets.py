"""Render top diagnostic TK and RE candidates as contact sheets."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import cv2
import numpy as np


def render(rows: list[dict[str, str]], root: Path, field: str, output: Path, top: int) -> Path:
    data = sorted(rows, key=lambda row: float(row[field]), reverse=True)[:top]
    columns, tile_width, tile_height, bar = 4, 384, 216, 34
    page_rows = (len(data) + columns - 1) // columns
    canvas = np.zeros((page_rows * (tile_height + bar), columns * tile_width, 3), dtype=np.uint8)
    for index, row in enumerate(data):
        image = cv2.imread(str(root / "review_overlays" / row["frame"]))
        if image is None:
            continue
        image = cv2.resize(image, (tile_width, tile_height), interpolation=cv2.INTER_AREA)
        grid_row, grid_column = divmod(index, columns)
        y, x = grid_row * (tile_height + bar), grid_column * tile_width
        canvas[y:y + tile_height, x:x + tile_width] = image
        score_name = "TK" if field == "max_tk_confidence" else "RE"
        caption = f"{row['group']} t={row['seconds']} {score_name}={float(row[field]):.3f}"
        cv2.putText(canvas, caption, (x + 5, y + tile_height + 23), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (255, 255, 255), 1, cv2.LINE_AA)
    destination = output / ("top_tk.jpg" if field == "max_tk_confidence" else "top_re.jpg")
    cv2.imwrite(str(destination), canvas, [cv2.IMWRITE_JPEG_QUALITY, 92])
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--diagnostic", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--top", type=int, default=24)
    args = parser.parse_args()
    diagnostic, output = args.diagnostic.resolve(), args.out.resolve()
    if output.exists() and any(output.iterdir()):
        raise SystemExit(f"Nekter å overskrive ikke-tom målmappe: {output}")
    output.mkdir(parents=True, exist_ok=True)
    with (diagnostic / "frame_diagnostic_summary.csv").open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    paths = [render(rows, diagnostic, "max_tk_confidence", output, args.top), render(rows, diagnostic, "max_re_confidence", output, args.top)]
    print("\n".join(str(path) for path in paths))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
