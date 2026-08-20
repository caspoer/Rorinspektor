"""Render YOLO ground-truth boxes on a source image for visual review."""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--label", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--class-name", default="TK")
    parser.add_argument("--class-id", type=int)
    parser.add_argument("--color", default="#00ff66")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    image = Image.open(args.image).convert("RGB")
    width, height = image.size
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=max(14, round(min(width, height) / 30)))
    line_width = max(3, round(min(width, height) / 150))

    lines = [line.strip() for line in args.label.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not lines:
        raise SystemExit(f"No boxes in {args.label}")

    rendered = 0
    for line in lines:
        parts = line.split()
        if len(parts) != 5:
            raise ValueError(f"Invalid YOLO row: {line!r}")
        class_id = int(parts[0])
        if args.class_id is not None and class_id != args.class_id:
            continue
        cx, cy, box_width, box_height = map(float, parts[1:])
        x1 = (cx - box_width / 2) * width
        y1 = (cy - box_height / 2) * height
        x2 = (cx + box_width / 2) * width
        y2 = (cy + box_height / 2) * height
        draw.rectangle((x1, y1, x2, y2), outline=args.color, width=line_width)
        rendered_index = rendered + 1
        caption = (
            f"FASIT {args.class_name} #{rendered_index} (klasse {class_id})  "
            f"x={cx:.6f} y={cy:.6f} w={box_width:.6f} h={box_height:.6f}"
        )
        text_box = draw.textbbox((0, 0), caption, font=font, stroke_width=1)
        text_height = text_box[3] - text_box[1]
        label_y = max(0, y1 - text_height - 10)
        draw.rectangle(
            (x1, label_y, min(width - 1, x1 + text_box[2] + 12), label_y + text_height + 8),
            fill=(0, 0, 0),
        )
        draw.text(
            (x1 + 6, label_y + 3),
            caption,
            fill=args.color,
            font=font,
            stroke_width=1,
            stroke_fill=(0, 0, 0),
        )
        rendered += 1

    if rendered == 0:
        raise SystemExit(f"No matching boxes in {args.label}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    image.save(args.out, quality=95)
    print(f"Rendered {rendered} box(es) to {args.out} ({width}x{height})")


if __name__ == "__main__":
    main()
