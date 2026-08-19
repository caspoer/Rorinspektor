from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(r"D:\YOLO_reannotation_broad_boxes_v1")
OUT = Path(r"D:\rorinspektor\.codex_review")
NAMES = [
    "AM3014_e6bad290_3e67c0b1.jpg",
    "AM0790_5d03991b_1563e32c.jpg",
    "AM3236_07bb191d_0244e889.jpg",
    "AM0336_ea1a1eca_9b62f516.jpg",
    "AM2963_0245e1b1_c680e1b7.jpg",
    "AM0336_f680e40f_f14fea5c.jpg",
    "AM0852_8985d3dc_805a5f6d.jpg",
    "AM0532_05ee7831_86ebc5df.jpg",
]

OUT.mkdir(parents=True, exist_ok=True)
font = ImageFont.load_default()
tiles = []

for name in NAMES:
    image_path = ROOT / "images" / name
    label_path = ROOT / "labels" / f"{Path(name).stem}.txt"
    image = Image.open(image_path).convert("RGB")
    draw = ImageDraw.Draw(image)
    for line in label_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        class_id, cx, cy, bw, bh = line.split()
        cx, cy, bw, bh = map(float, (cx, cy, bw, bh))
        w, h = image.size
        x1, y1 = (cx - bw / 2) * w, (cy - bh / 2) * h
        x2, y2 = (cx + bw / 2) * w, (cy + bh / 2) * h
        width = max(3, round(min(w, h) / 180))
        draw.rectangle((x1, y1, x2, y2), outline=(255, 0, 0), width=width)
        draw.text((x1 + 4, y1 + 4), f"ID {class_id} area {bw * bh:.2f}", fill=(255, 255, 0), font=font,
                  stroke_width=2, stroke_fill=(0, 0, 0))
    image.thumbnail((720, 520))
    tile = Image.new("RGB", (740, 570), "white")
    tile.paste(image, ((740 - image.width) // 2, 30))
    td = ImageDraw.Draw(tile)
    td.text((10, 8), name, fill="black", font=font)
    tiles.append(tile)

sheet = Image.new("RGB", (1480, 2280), (220, 220, 220))
for i, tile in enumerate(tiles):
    sheet.paste(tile, ((i % 2) * 740, (i // 2) * 570))
sheet.save(OUT / "flagged_8_contact_sheet.jpg", quality=92)
print(OUT / "flagged_8_contact_sheet.jpg")
