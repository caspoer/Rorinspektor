from __future__ import annotations

import csv
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


DATASET = Path(r"D:\YOLO_reannotation_broad_boxes_v1")
REVIEW = Path(r"D:\rorinspektor\.codex_review")
DECISIONS = REVIEW / "unchanged_review_decisions.csv"
OUT = REVIEW / "remaining_contact_sheets_20260819"
INDEX = REVIEW / "remaining_review_index.csv"

COLS = 3
ROWS = 3
THUMB_W = 480
THUMB_H = 360
CAPTION_H = 58
MARGIN = 12


def read_text_normalized(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace").strip()


def load_classes() -> list[str]:
    project = json.loads((DATASET / "project.json").read_text(encoding="utf-8"))
    classes = list(project["classes"])
    # ID 11 is already used by the reviewed working labels.
    if len(classes) == 11:
        classes.append("BMF")
    return classes


def load_boxes(label_path: Path) -> list[tuple[int, float, float, float, float]]:
    boxes = []
    for raw in label_path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = raw.split()
        if len(parts) != 5:
            continue
        try:
            boxes.append((int(parts[0]), *(float(v) for v in parts[1:])))
        except ValueError:
            continue
    return boxes


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    classes = load_classes()

    with DECISIONS.open("r", encoding="utf-8-sig", newline="") as handle:
        decided = {row["image"] for row in csv.DictReader(handle)}

    with (DATASET / "reannotation_manifest.csv").open(
        "r", encoding="utf-8-sig", newline=""
    ) as handle:
        manifest = list(csv.DictReader(handle))

    remaining = []
    for row in manifest:
        image_name = row["image"]
        if image_name in decided:
            continue
        work_label = DATASET / "labels" / f"{Path(image_name).stem}.txt"
        source_label = Path(row["source_label"])
        if not work_label.exists() or not source_label.exists():
            continue
        if read_text_normalized(work_label) != read_text_normalized(source_label):
            continue
        remaining.append(row)

    remaining.sort(key=lambda row: float(row["largest_box_area"]), reverse=True)

    with INDEX.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["review_number", "sheet", "slot", *manifest[0].keys()],
        )
        writer.writeheader()
        for pos, row in enumerate(remaining):
            writer.writerow(
                {
                    "review_number": 30 + pos,
                    "sheet": pos // (COLS * ROWS) + 1,
                    "slot": pos % (COLS * ROWS) + 1,
                    **row,
                }
            )

    font = ImageFont.load_default(size=18)
    small_font = ImageFont.load_default(size=15)
    per_page = COLS * ROWS
    for page_start in range(0, len(remaining), per_page):
        page_rows = remaining[page_start : page_start + per_page]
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
            grid_x = slot % COLS
            grid_y = slot // COLS
            x0 = MARGIN + grid_x * (THUMB_W + MARGIN)
            y0 = MARGIN + grid_y * (THUMB_H + CAPTION_H + MARGIN)

            image_path = DATASET / "images" / row["image"]
            with Image.open(image_path).convert("RGB") as source:
                source.thumbnail((THUMB_W, THUMB_H), Image.Resampling.LANCZOS)
                scale = min(THUMB_W / source.width, THUMB_H / source.height)
                shown_w = round(source.width * scale)
                shown_h = round(source.height * scale)
                shown = source.resize((shown_w, shown_h), Image.Resampling.LANCZOS)
                px = x0 + (THUMB_W - shown_w) // 2
                py = y0 + (THUMB_H - shown_h) // 2
                canvas.paste(shown, (px, py))

                label_path = DATASET / "labels" / f"{Path(row['image']).stem}.txt"
                for class_id, cx, cy, bw, bh in load_boxes(label_path):
                    left = px + int((cx - bw / 2) * shown_w)
                    top = py + int((cy - bh / 2) * shown_h)
                    right = px + int((cx + bw / 2) * shown_w)
                    bottom = py + int((cy + bh / 2) * shown_h)
                    draw.rectangle((left, top, right, bottom), outline="#ff3030", width=4)
                    name = classes[class_id] if class_id < len(classes) else f"ID {class_id}"
                    draw.text((left + 3, max(py, top - 20)), name, fill="#ff3030", font=small_font)

            number = 30 + page_start + slot
            draw.text(
                (x0, y0 + THUMB_H + 3),
                f"#{number}  {row['suggested_classes']}  area={row['largest_box_area']}",
                fill="white",
                font=font,
            )
            draw.text(
                (x0, y0 + THUMB_H + 29),
                row["image"],
                fill="#d7d7d7",
                font=small_font,
            )

        page_number = page_start // per_page + 1
        canvas.save(OUT / f"sheet_{page_number:02d}.jpg", quality=92)

    print(f"remaining={len(remaining)}")
    print(f"sheets={(len(remaining) + per_page - 1) // per_page}")
    print(f"index={INDEX}")
    print(f"output={OUT}")


if __name__ == "__main__":
    main()
