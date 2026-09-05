"""Render one full+zoom overlay JPG per row of tk_boxes.csv for manual review.

Standalone (does not depend on the Zapit review-queue CSV schema or the
manifest builder) since this drives a full-inventory review, not a proposal
preview. Draws the candidate TK box in green on the full frame and on a
padded, upscaled zoom crop so a reviewer can judge whether it sits on a
visible pipe connection.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import cv2
import numpy as np

COLOR = (62, 220, 80)
PANEL_BG = (24, 24, 24)


def read_image(path: Path):
    try:
        raw = np.frombuffer(path.read_bytes(), dtype=np.uint8)
    except OSError:
        return None
    return cv2.imdecode(raw, cv2.IMREAD_COLOR)


def write_image(path: Path, image) -> None:
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise RuntimeError(f"encode failed: {path}")
    path.write_bytes(encoded.tobytes())


def to_pixels(cx, cy, w, h, width, height):
    x1 = int(round((cx - w / 2) * width))
    y1 = int(round((cy - h / 2) * height))
    x2 = int(round((cx + w / 2) * width))
    y2 = int(round((cy + h / 2) * height))
    return x1, y1, x2, y2


def crop_panel(image, cx, cy, w, h, size, pad=0.9):
    height, width = image.shape[:2]
    x1, y1, x2, y2 = to_pixels(cx, cy, w, h, width, height)
    box_w, box_h = max(1, x2 - x1), max(1, y2 - y1)
    margin = int(round(max(box_w, box_h) * pad))
    cx1, cy1 = max(0, x1 - margin), max(0, y1 - margin)
    cx2, cy2 = min(width, x2 + margin), min(height, y2 + margin)
    crop = image[cy1:cy2, cx1:cx2].copy()
    if crop.size == 0:
        crop = image.copy()
    scale = size / max(crop.shape[0], crop.shape[1])
    zoom = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    bx1, by1 = int((x1 - cx1) * scale), int((y1 - cy1) * scale)
    bx2, by2 = int((x2 - cx1) * scale), int((y2 - cy1) * scale)
    cv2.rectangle(zoom, (bx1, by1), (bx2, by2), COLOR, 2, cv2.LINE_AA)
    return zoom


def compose(full, zoom, header):
    head_h = 24 * len(header) + 16
    body_h = max(full.shape[0], zoom.shape[0])
    canvas = np.full((head_h + body_h + 10, full.shape[1] + zoom.shape[1] + 16, 3), PANEL_BG, np.uint8)
    for i, line in enumerate(header):
        color = (235, 235, 235) if i == 0 else (150, 205, 250)
        cv2.putText(canvas, line, (8, 22 + i * 24), cv2.FONT_HERSHEY_SIMPLEX, 0.56, color, 1, cv2.LINE_AA)
    canvas[head_h:head_h + full.shape[0], 6:6 + full.shape[1]] = full
    x0 = full.shape[1] + 10
    canvas[head_h:head_h + zoom.shape[0], x0:x0 + zoom.shape[1]] = zoom
    return canvas


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--zoom-size", type=int, default=560)
    ap.add_argument("--max-full-side", type=int, default=900)
    ap.add_argument("--label", default="TK", help="Kort klassenavn i overlegget, f.eks. TK eller RE")
    args = ap.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    with args.csv.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))

    rendered, problems = 0, []
    manifest_rows = []
    for row in rows:
        review_id = row["review_id"]
        path = Path(row["source_path"])
        cx, cy, w, h = (float(row[k]) for k in ("cx", "cy", "w", "h"))
        image = read_image(path)
        if image is None:
            problems.append(f"{review_id}: kunne ikke lese {path}")
            continue

        full = image.copy()
        height, width = full.shape[:2]
        x1, y1, x2, y2 = to_pixels(cx, cy, w, h, width, height)
        cv2.rectangle(full, (x1, y1), (x2, y2), COLOR, 3, cv2.LINE_AA)
        cv2.putText(full, f"FORSLAG: {args.label}", (max(4, x1), max(24, y1 - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, COLOR, 2, cv2.LINE_AA)
        scale = min(1.0, args.max_full_side / max(width, height))
        if scale < 1.0:
            full = cv2.resize(full, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)

        zoom = crop_panel(image, cx, cy, w, h, args.zoom_size)
        header = [
            f"{review_id}  |  gruppe {row['inspection_group']}  |  kilde: {row['origin']}",
            f"boks: cx={cx:.3f} cy={cy:.3f} w={w:.3f} h={h:.3f}  areal={float(row['area']):.4f}",
            str(path),
        ]
        panel = compose(full, zoom, header)
        safe_id = review_id.replace("#", "_").replace(":", "_")
        out_path = args.out / f"{safe_id}.jpg"
        write_image(out_path, panel)
        manifest_rows.append((review_id, row["inspection_group"], row["origin"], str(out_path)))
        rendered += 1

    with (args.out / "_manifest.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["review_id", "inspection_group", "origin", "render_path"])
        writer.writerows(manifest_rows)

    print(f"Rendret {rendered} av {len(rows)} til {args.out}")
    for p in problems:
        print(f"  ADVARSEL: {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
