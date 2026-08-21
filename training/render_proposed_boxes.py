"""Render proposed TK/RE ground-truth boxes for visual approval.

``render_zapit_review_packets.py`` draws only the historic ``KILDE:``
annotations.  This tool draws a *candidate* final box next to them so a
reviewer can approve the exact geometry before it is written into the
queue CSV.

Candidate geometry can come from the CSV column ``final_boxes_yolo`` or
from ``--propose`` overrides, which lets a proposal be previewed without
touching the authoritative CSV.  Every candidate is validated with the
manifest builder's own ``normalize_bbox`` and ``validate_decision_boxes``
so this preview can never accept geometry the importer would reject.

Nothing is written back to the CSV; the only outputs are JPG overlays.
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np


REPO_ROOT = Path(__file__).resolve().parent.parent
BUILDER_PATH = REPO_ROOT / "scripts" / "build_review_queue_manifest.py"

SOURCE_COLOR = (150, 150, 150)
PROPOSED_COLOR = (62, 220, 80)
REJECTED_COLOR = (60, 60, 235)
PANEL_BG = (24, 24, 24)


def load_builder() -> Any:
    """Import the manifest builder so validation rules cannot drift."""
    spec = importlib.util.spec_from_file_location("_rq_builder", BUILDER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Kunne ikke laste byggeren: {BUILDER_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_image(path: Path) -> np.ndarray | None:
    """Read a Windows Unicode path safely with OpenCV."""
    try:
        raw = np.frombuffer(path.read_bytes(), dtype=np.uint8)
    except OSError:
        return None
    return cv2.imdecode(raw, cv2.IMREAD_COLOR)


def write_image(path: Path, image: np.ndarray) -> None:
    ok, encoded = cv2.imencode(path.suffix or ".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 92])
    if not ok:
        raise RuntimeError(f"Kunne ikke kode bilde: {path}")
    path.write_bytes(encoded.tobytes())


def to_pixels(bbox: dict[str, float], width: int, height: int) -> tuple[int, int, int, int]:
    x1 = int(round((bbox["cx"] - bbox["w"] / 2) * width))
    y1 = int(round((bbox["cy"] - bbox["h"] / 2) * height))
    x2 = int(round((bbox["cx"] + bbox["w"] / 2) * width))
    y2 = int(round((bbox["cy"] + bbox["h"] / 2) * height))
    return x1, y1, x2, y2


def draw_box(image: np.ndarray, bbox: dict[str, float], color, label: str, thickness: int) -> None:
    height, width = image.shape[:2]
    x1, y1, x2, y2 = to_pixels(bbox, width, height)
    cv2.rectangle(image, (x1, y1), (x2, y2), color, thickness, cv2.LINE_AA)
    if label:
        cv2.putText(image, label, (max(4, x1), max(20, y1 - 7)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2, cv2.LINE_AA)


def crop_panel(image: np.ndarray, bbox: dict[str, float], size: int, pad: float = 0.9) -> np.ndarray:
    """Zoomed crop centred on the candidate box, padded for context."""
    height, width = image.shape[:2]
    x1, y1, x2, y2 = to_pixels(bbox, width, height)
    box_w, box_h = max(1, x2 - x1), max(1, y2 - y1)
    margin = int(round(max(box_w, box_h) * pad))
    cx1 = max(0, x1 - margin)
    cy1 = max(0, y1 - margin)
    cx2 = min(width, x2 + margin)
    cy2 = min(height, y2 + margin)
    crop = image[cy1:cy2, cx1:cx2].copy()
    if crop.size == 0:
        crop = image.copy()
    scale = size / max(crop.shape[0], crop.shape[1])
    return cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)


def compose(full: np.ndarray, zoom: np.ndarray, header: list[str]) -> np.ndarray:
    head_h = 26 * len(header) + 18
    body_h = max(full.shape[0], zoom.shape[0])
    canvas = np.full((head_h + body_h + 12, full.shape[1] + zoom.shape[1] + 18, 3), PANEL_BG, np.uint8)
    for index, line in enumerate(header):
        color = (235, 235, 235) if index == 0 else (150, 205, 250)
        cv2.putText(canvas, line, (10, 26 + index * 26),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.62, color, 1, cv2.LINE_AA)
    canvas[head_h:head_h + full.shape[0], 6:6 + full.shape[1]] = full
    x0 = full.shape[1] + 12
    canvas[head_h:head_h + zoom.shape[0], x0:x0 + zoom.shape[1]] = zoom
    return canvas


def parse_overrides(values: list[str]) -> dict[str, str]:
    overrides: dict[str, str] = {}
    for raw in values:
        if "=" not in raw:
            raise SystemExit(f"--propose forventer REVIEW_ID=BOKS, fikk {raw!r}")
        review_id, boxes = raw.split("=", 1)
        overrides[review_id.strip()] = boxes.strip()
    return overrides


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue", type=Path, required=True, help="zapit_tk_re_review_queue.csv")
    parser.add_argument("--image-root", type=Path, required=True, help="Root of the source images")
    parser.add_argument("--out", type=Path, required=True, help="Output directory for overlays")
    parser.add_argument("--review-id", action="append", default=[], help="Render only this ID (repeatable)")
    parser.add_argument("--propose", action="append", default=[],
                        help='Candidate geometry, e.g. "ZAP-0014=TK@(0.72,0.13,0.21,0.26)"')
    parser.add_argument("--zoom-size", type=int, default=560)
    args = parser.parse_args()

    builder = load_builder()
    overrides = parse_overrides(args.propose)
    selected = set(args.review_id) | set(overrides)

    with args.queue.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))

    args.out.mkdir(parents=True, exist_ok=True)
    image_root = args.image_root.expanduser().resolve()
    rendered = 0
    problems: list[str] = []

    for row in rows:
        review_id = row["review_id"].strip()
        if selected and review_id not in selected:
            continue

        raw_boxes = overrides.get(review_id, row.get("final_boxes_yolo", "")).strip()
        decision = row.get("final_decision", "").strip()
        if not raw_boxes:
            continue

        source_path = Path(row["source_path"].strip()).expanduser().resolve()
        if not source_path.is_file():
            problems.append(f"{review_id}: kildebildet finnes ikke")
            continue
        try:
            source_path.relative_to(image_root)
        except ValueError:
            problems.append(f"{review_id}: kildebildet ligger utenfor --image-root")
            continue

        image = read_image(source_path)
        if image is None:
            problems.append(f"{review_id}: kunne ikke dekode bildet")
            continue

        status = "GODKJENT GEOMETRI"
        color = PROPOSED_COLOR
        try:
            annotations = builder.parse_annotations(raw_boxes, review_id)
            if decision in builder.FINAL_DECISIONS:
                builder.validate_decision_boxes(decision, annotations, review_id)
        except builder.ManifestBuildError as error:
            problems.append(str(error))
            status = f"AVVIST: {error}"
            color = REJECTED_COLOR
            annotations = []
            for index, chunk in enumerate(raw_boxes.split(";"), start=1):
                match = builder.BOX_PATTERN.fullmatch(chunk.strip())
                if match:
                    structure, *nums = match.groups()
                    cx, cy, w, h = (float(value) for value in nums)
                    annotations.append({"className": structure,
                                        "bbox": {"cx": cx, "cy": cy, "w": w, "h": h}})
        if not annotations:
            continue

        full = image.copy()
        for chunk in row.get("source_boxes", "").split(";"):
            match = builder.SOURCE_BOX_PATTERN.fullmatch(chunk.strip())
            if not match:
                continue
            source_class, *nums = match.groups()
            cx, cy, w, h = (float(value) for value in nums)
            draw_box(full, {"cx": cx, "cy": cy, "w": w, "h": h},
                     SOURCE_COLOR, f"KILDE: {source_class}", 1)

        short = {"stikkledning": "TK", "retningsendring": "RE"}
        for annotation in annotations:
            name = short.get(annotation["className"], annotation["className"])
            draw_box(full, annotation["bbox"], color, f"FORSLAG: {name}", 3)

        primary = annotations[0]["bbox"]
        zoom = crop_panel(image.copy(), primary, args.zoom_size)
        zoom_h, zoom_w = zoom.shape[:2]
        px1, py1, px2, py2 = to_pixels(primary, image.shape[1], image.shape[0])
        box_w, box_h = max(1, px2 - px1), max(1, py2 - py1)
        margin = int(round(max(box_w, box_h) * 0.9))
        ox1, oy1 = max(0, px1 - margin), max(0, py1 - margin)
        scale = zoom_w / max(1, min(image.shape[1], px2 + margin) - ox1)
        for annotation in annotations:
            bx1, by1, bx2, by2 = to_pixels(annotation["bbox"], image.shape[1], image.shape[0])
            cv2.rectangle(zoom,
                          (int((bx1 - ox1) * scale), int((by1 - oy1) * scale)),
                          (int((bx2 - ox1) * scale), int((by2 - oy1) * scale)),
                          color, 2, cv2.LINE_AA)

        area = primary["w"] * primary["h"]
        header = [
            f"{review_id}  |  {row.get('inspection_group', '').strip()}  |  beslutning: {decision or 'PENDING'}",
            f"forslag: {raw_boxes}",
            f"areal: {area:.4f} (maks 0.45)   bredde: {primary['w']:.4f}   hoyde: {primary['h']:.4f} (maks 0.90)",
            status,
        ]
        panel = compose(full, zoom, header)
        write_image(args.out / f"{review_id}.jpg", panel)
        rendered += 1

    print(f"Rendret {rendered} forslag til {args.out}")
    for problem in problems:
        print(f"  ADVARSEL: {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
