from __future__ import annotations

import csv
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


DATASET = Path(r"D:\YOLO_reannotation_broad_boxes_v1")
REVIEW = Path(r"D:\rorinspektor\.codex_review")
DECISIONS = REVIEW / "unchanged_review_decisions.csv"
PROPOSALS = REVIEW / "unchanged_label_proposals"
OUT = REVIEW / "unchanged_proposal_sheets_20260819"

NAMES = {
    2: "KM",
    3: "TK",
    4: "RB",
    5: "RE",
    6: "Hindring",
    7: "Rust",
    9: "VN",
    11: "BMF",
    12: "ME",
}
COLORS = {
    2: "#00e5ff",
    3: "#00ff66",
    4: "#ff3030",
    5: "#ffea00",
    6: "#ff8c00",
    7: "#ff40ff",
    9: "#33aaff",
    11: "#ffffff",
    12: "#7c4dff",
}

COLS = 3
ROWS = 3
W = 480
H = 360
CAPTION = 62
MARGIN = 12


def read_boxes(path: Path) -> list[tuple[int, float, float, float, float]]:
    if not path.exists():
        return []
    result = []
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = raw.split()
        if len(parts) == 5:
            result.append((int(parts[0]), *(float(v) for v in parts[1:])))
    return result


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with DECISIONS.open("r", encoding="utf-8-sig", newline="") as handle:
        decisions = list(csv.DictReader(handle))
    decisions.sort(key=lambda row: row["image"])

    font = ImageFont.load_default(size=17)
    small = ImageFont.load_default(size=14)
    per_page = COLS * ROWS
    for start in range(0, len(decisions), per_page):
        page_rows = decisions[start : start + per_page]
        canvas = Image.new(
            "RGB",
            (MARGIN + COLS * (W + MARGIN), MARGIN + ROWS * (H + CAPTION + MARGIN)),
            "#202124",
        )
        draw = ImageDraw.Draw(canvas)
        for slot, row in enumerate(page_rows):
            gx, gy = slot % COLS, slot // COLS
            x0 = MARGIN + gx * (W + MARGIN)
            y0 = MARGIN + gy * (H + CAPTION + MARGIN)
            image_path = DATASET / "images" / row["image"]
            with Image.open(image_path).convert("RGB") as source:
                source.thumbnail((W, H), Image.Resampling.LANCZOS)
                px = x0 + (W - source.width) // 2
                py = y0 + (H - source.height) // 2
                canvas.paste(source, (px, py))
                boxes = read_boxes(PROPOSALS / f"{Path(row['image']).stem}.txt")
                for class_id, cx, cy, bw, bh in boxes:
                    left = px + int((cx - bw / 2) * source.width)
                    top = py + int((cy - bh / 2) * source.height)
                    right = px + int((cx + bw / 2) * source.width)
                    bottom = py + int((cy + bh / 2) * source.height)
                    color = COLORS.get(class_id, "#ff3030")
                    draw.rectangle((left, top, right, bottom), outline=color, width=4)
                    draw.text((left + 3, max(py, top - 20)), NAMES.get(class_id, str(class_id)), fill=color, font=font)
            classes = "+".join(NAMES.get(box[0], str(box[0])) for box in boxes) or "EMPTY/EXCLUDED"
            draw.text((x0, y0 + H + 3), f"{row['decision']} -> {classes}", fill="white", font=font)
            draw.text((x0, y0 + H + 31), row["image"], fill="#d7d7d7", font=small)

        page = start // per_page + 1
        canvas.save(OUT / f"proposal_{page:02d}.jpg", quality=94)

    print(f"images={len(decisions)}")
    print(f"sheets={(len(decisions) + per_page - 1) // per_page}")
    print(f"output={OUT}")


if __name__ == "__main__":
    main()
