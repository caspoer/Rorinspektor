from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import csv

ROOT = Path(r"D:\YOLO_reannotation_broad_boxes_v1")
PROPOSALS = Path(r"D:\rorinspektor\.codex_review\proposed_labels.csv")
OUT = Path(r"D:\rorinspektor\.codex_review\proposed_overlays")
OUT.mkdir(parents=True, exist_ok=True)
font = ImageFont.load_default()

with PROPOSALS.open(encoding="utf-8-sig", newline="") as fh:
    rows = list(csv.DictReader(fh))

grouped = {}
for row in rows:
    grouped.setdefault(row["image"], []).append(row)

tiles = []
for name, boxes in grouped.items():
    image = Image.open(ROOT / "images" / name).convert("RGB")
    draw = ImageDraw.Draw(image)
    for row in boxes:
        cls = row["class_id"]
        cx, cy, bw, bh = map(float, (row["cx"], row["cy"], row["w"], row["h"]))
        w, h = image.size
        xy = ((cx-bw/2)*w, (cy-bh/2)*h, (cx+bw/2)*w, (cy+bh/2)*h)
        width = max(3, round(min(w, h)/180))
        draw.rectangle(xy, outline=(255,0,0), width=width)
        draw.text((xy[0]+4, xy[1]+4), f"ID {cls}", fill=(255,255,0), font=font,
                  stroke_width=2, stroke_fill=(0,0,0))
    image.thumbnail((620, 440))
    tile = Image.new("RGB", (640, 490), "white")
    tile.paste(image, ((640-image.width)//2, 30))
    td = ImageDraw.Draw(tile)
    td.text((8, 8), name, fill="black", font=font)
    td.text((8, 468), " | ".join(f"ID {b['class_id']}: {b['note']}" for b in boxes), fill="black", font=font)
    tiles.append(tile)

for page, start in enumerate(range(0, len(tiles), 6), 1):
    sheet = Image.new("RGB", (1280, 1470), (215,215,215))
    for j, tile in enumerate(tiles[start:start+6]):
        sheet.paste(tile, ((j%2)*640, (j//2)*490))
    sheet.save(OUT / f"proposals_{page:02d}.jpg", quality=94)

print(f"images={len(grouped)} boxes={len(rows)} pages={(len(tiles)+5)//6}")
for p in sorted(OUT.glob("proposals_*.jpg")):
    print(p)
