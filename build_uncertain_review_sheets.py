from __future__ import annotations

import csv
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


DATASET = Path(r"D:\YOLO_reannotation_broad_boxes_v1")
REVIEW = Path(r"D:\rorinspektor\.codex_review")
INDEX = REVIEW / "remaining_review_index.csv"
OUT = REVIEW / "uncertain_contact_sheets_20260819"

REVIEW_NUMBERS = [
    56, 58, 59, 60, 65, 70, 73, 74, 80, 81, 83, 96, 98, 100,
    112, 120, 128, 132, 133, 135, 137, 139, 143, 144, 145, 146,
    154, 159, 164, 165, 167, 168, 171, 174, 176, 183, 186, 188,
    189, 196, 197,
]

COLS = 2
ROWS = 2
THUMB_W = 720
THUMB_H = 540
CAPTION_H = 66
MARGIN = 14


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with INDEX.open("r", encoding="utf-8-sig", newline="") as handle:
        by_number = {int(row["review_number"]): row for row in csv.DictReader(handle)}

    rows = [by_number[number] for number in REVIEW_NUMBERS]
    font = ImageFont.load_default(size=21)
    small = ImageFont.load_default(size=17)
    per_page = COLS * ROWS

    for start in range(0, len(rows), per_page):
        page_rows = rows[start : start + per_page]
        canvas = Image.new(
            "RGB",
            (
                MARGIN + COLS * (THUMB_W + MARGIN),
                MARGIN + ROWS * (THUMB_H + CAPTION_H + MARGIN),
            ),
            "#202124",
        )
        draw = ImageDraw.Draw(canvas)
        for slot, row in enumerate(page_rows):
            gx = slot % COLS
            gy = slot // COLS
            x0 = MARGIN + gx * (THUMB_W + MARGIN)
            y0 = MARGIN + gy * (THUMB_H + CAPTION_H + MARGIN)
            with Image.open(DATASET / "images" / row["image"]).convert("RGB") as source:
                source.thumbnail((THUMB_W, THUMB_H), Image.Resampling.LANCZOS)
                px = x0 + (THUMB_W - source.width) // 2
                py = y0 + (THUMB_H - source.height) // 2
                canvas.paste(source, (px, py))
            draw.text(
                (x0, y0 + THUMB_H + 3),
                f"#{row['review_number']}  existing={row['suggested_classes']}  area={row['largest_box_area']}",
                fill="white",
                font=font,
            )
            draw.text(
                (x0, y0 + THUMB_H + 35), row["image"], fill="#d7d7d7", font=small
            )
        page = start // per_page + 1
        canvas.save(OUT / f"uncertain_{page:02d}.jpg", quality=95)

    print(f"candidates={len(rows)}")
    print(f"sheets={(len(rows) + per_page - 1) // per_page}")
    print(f"output={OUT}")


if __name__ == "__main__":
    main()
