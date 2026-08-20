"""Render non-destructive visual review packets for the Zapit TK/RE queue.

Each packet represents one source observation and includes every available
``midt`` / ``minus30s`` / ``pluss30s`` image sharing its observation token.
The source annotations are drawn only as historical context; they are *not*
new ground truth.  This makes it possible to distinguish a real independent
connection (TK) from a local main-pipe route change (RE) using the nearby
frames.
"""

from __future__ import annotations

import argparse
import csv
import re
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np


SOURCE_COLORS = {
    "TK": (62, 220, 80),
    "false_positive": (70, 185, 255),
    "object": (35, 215, 255),
    "unknown": (180, 180, 180),
}


def read_image(path: Path) -> np.ndarray | None:
    """Read a Windows Unicode path safely with OpenCV."""
    try:
        raw = np.frombuffer(path.read_bytes(), dtype=np.uint8)
    except OSError:
        return None
    return cv2.imdecode(raw, cv2.IMREAD_COLOR)


def write_image(path: Path, image: np.ndarray) -> None:
    suffix = path.suffix or ".jpg"
    ok, encoded = cv2.imencode(suffix, image, [cv2.IMWRITE_JPEG_QUALITY, 92])
    if not ok:
        raise RuntimeError(f"Kunne ikke kode bilde: {path}")
    path.write_bytes(encoded.tobytes())


def observation_token(name: str) -> str | None:
    match = re.search(r"__([0-9a-fA-F]{10})__midt(?:_(?:minus|pluss)30s)?$", Path(name).stem)
    return match.group(1).lower() if match else None


def context_sort_key(path: Path) -> tuple[int, str]:
    stem = path.stem
    if stem.endswith("__midt_minus30s"):
        return 0, path.name.lower()
    if stem.endswith("__midt"):
        return 1, path.name.lower()
    if stem.endswith("__midt_pluss30s"):
        return 2, path.name.lower()
    return 3, path.name.lower()


def parse_boxes(label_path: Path, class_names: list[str]) -> list[tuple[str, float, float, float, float]]:
    if not label_path.exists():
        return []
    boxes: list[tuple[str, float, float, float, float]] = []
    for line in label_path.read_text(encoding="utf-8").splitlines():
        fields = line.split()
        if len(fields) != 5:
            continue
        try:
            class_id = int(fields[0])
            cx, cy, width, height = (float(value) for value in fields[1:])
        except ValueError:
            continue
        name = class_names[class_id] if 0 <= class_id < len(class_names) else "unknown"
        boxes.append((name, cx, cy, width, height))
    return boxes


def render_tile(path: Path, labels_dir: Path, class_names: list[str], tile_width: int, tile_height: int) -> np.ndarray:
    image = read_image(path)
    if image is None:
        return np.full((tile_height, tile_width, 3), 35, dtype=np.uint8)
    height, width = image.shape[:2]
    for class_name, cx, cy, bw, bh in parse_boxes(labels_dir / f"{path.stem}.txt", class_names):
        x1 = int(round((cx - bw / 2) * width))
        y1 = int(round((cy - bh / 2) * height))
        x2 = int(round((cx + bw / 2) * width))
        y2 = int(round((cy + bh / 2) * height))
        color = SOURCE_COLORS.get(class_name, SOURCE_COLORS["unknown"])
        cv2.rectangle(image, (x1, y1), (x2, y2), color, 3)
        cv2.putText(image, f"KILDE: {class_name}", (max(5, x1), max(24, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.65, color, 2, cv2.LINE_AA)
    scale = min(tile_width / width, tile_height / height)
    resized = cv2.resize(image, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA)
    canvas = np.full((tile_height, tile_width, 3), 20, dtype=np.uint8)
    y = (tile_height - resized.shape[0]) // 2
    x = (tile_width - resized.shape[1]) // 2
    canvas[y:y + resized.shape[0], x:x + resized.shape[1]] = resized
    role = "midt_minus30s" if path.stem.endswith("__midt_minus30s") else "midt_pluss30s" if path.stem.endswith("__midt_pluss30s") else "midt" if path.stem.endswith("__midt") else "annen kontekst"
    cv2.rectangle(canvas, (0, 0), (tile_width, 36), (20, 20, 20), -1)
    cv2.putText(canvas, role, (12, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (245, 245, 245), 2, cv2.LINE_AA)
    return canvas


def packet_name(bundle: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", bundle).strip("_")
    return safe + ".jpg"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Zapit YOLO project")
    parser.add_argument("--queue", type=Path, required=True, help="zapit_tk_re_review_queue.csv")
    parser.add_argument("--out", type=Path, required=True, help="New, empty review packet directory")
    parser.add_argument("--tile-width", type=int, default=640)
    parser.add_argument("--tile-height", type=int, default=480)
    args = parser.parse_args()

    source, queue_path, output = args.source.resolve(), args.queue.resolve(), args.out.resolve()
    if output.exists() and any(output.iterdir()):
        raise SystemExit(f"Nekter å overskrive ikke-tom målmappe: {output}")
    output.mkdir(parents=True, exist_ok=True)
    classes = __import__("json").loads((source / "project.json").read_text(encoding="utf-8"))["classes"]
    with queue_path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))

    images_dir, labels_dir = source / "images", source / "labels"
    context_by_token: dict[str, list[Path]] = defaultdict(list)
    for image_path in images_dir.iterdir():
        if image_path.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
            continue
        token = observation_token(image_path.name)
        if token:
            context_by_token[token].append(image_path)
    for paths in context_by_token.values():
        paths.sort(key=context_sort_key)

    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        grouped[row["observation_bundle"]].append(row)

    index_rows: list[dict[str, str]] = []
    for bundle, bundle_rows in sorted(grouped.items()):
        token = bundle.rsplit("::", 1)[-1]
        image_paths = context_by_token.get(token, [])
        if not image_paths:
            image_paths = [Path(row["source_path"]) for row in bundle_rows]
        tiles = [render_tile(path, labels_dir, classes, args.tile_width, args.tile_height) for path in image_paths]
        columns = min(3, max(1, len(tiles)))
        rows_needed = (len(tiles) + columns - 1) // columns
        header_height, footer_height, gutter = 110, 125, 12
        canvas = np.full((header_height + rows_needed * args.tile_height + (rows_needed - 1) * gutter + footer_height,
                          columns * args.tile_width + (columns - 1) * gutter, 3), 20, dtype=np.uint8)
        task = "; ".join(sorted({row["review_task"] for row in bundle_rows}))
        cv2.putText(canvas, bundle, (16, 37), cv2.FONT_HERSHEY_SIMPLEX, 0.82, (245, 245, 245), 2, cv2.LINE_AA)
        cv2.putText(canvas, task, (16, 73), cv2.FONT_HERSHEY_SIMPLEX, 0.68, (120, 215, 255), 2, cv2.LINE_AA)
        for tile_index, tile in enumerate(tiles):
            row_index, column_index = divmod(tile_index, columns)
            y = header_height + row_index * (args.tile_height + gutter)
            x = column_index * (args.tile_width + gutter)
            canvas[y:y + args.tile_height, x:x + args.tile_width] = tile
        footer_y = canvas.shape[0] - footer_height + 28
        rules = bundle_rows[0]["box_rule"]
        decisions = bundle_rows[0]["allowed_final_decisions"]
        cv2.putText(canvas, f"Velg: {decisions}", (16, footer_y), cv2.FONT_HERSHEY_SIMPLEX, 0.70, (245, 245, 245), 2, cv2.LINE_AA)
        for line_index, line in enumerate([rules[i:i + 118] for i in range(0, len(rules), 118)]):
            cv2.putText(canvas, line, (16, footer_y + 33 + line_index * 24), cv2.FONT_HERSHEY_SIMPLEX, 0.50, (205, 205, 205), 1, cv2.LINE_AA)
        filename = packet_name(bundle)
        write_image(output / filename, canvas)
        index_rows.append({
            "observation_bundle": bundle,
            "packet_file": filename,
            "inspection_group": bundle_rows[0]["inspection_group"],
            "review_ids": "; ".join(row["review_id"] for row in bundle_rows),
            "review_task": task,
            "source_classes": "; ".join(sorted({row["source_classes"] for row in bundle_rows})),
            "context_frames": str(len(image_paths)),
        })

    with (output / "packet_index.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(index_rows[0]) if index_rows else ["observation_bundle"])
        writer.writeheader()
        writer.writerows(index_rows)
    (output / "README.md").write_text(
        "# Zapit visual review packets\n\n"
        "Each JPG is one observation with its nearby frames. Boxes labelled `KILDE:` are historic source annotations only, not new ground truth. "
        "Use the queue CSV to record the final decision and the exact final box action.\n",
        encoding="utf-8",
    )
    print(f"Rendered {len(index_rows)} observation packets to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
