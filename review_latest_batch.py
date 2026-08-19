from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from hashlib import sha256
import csv

ROOT = Path(r"D:\YOLO_reannotation_broad_boxes_v1")
OUT = Path(r"D:\rorinspektor\.codex_review\changed_current")
OUT.mkdir(parents=True, exist_ok=True)
font = ImageFont.load_default()

with (ROOT / "reannotation_manifest.csv").open(encoding="utf-8-sig", newline="") as fh:
    manifest = list(csv.DictReader(fh))

def digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()

label_paths = []
for row in manifest:
    label = ROOT / "labels" / (Path(row["image"]).stem + ".txt")
    source = Path(row["source_label"])
    if label.exists() and source.exists() and digest(label) != digest(source):
        label_paths.append(label)
label_paths.sort(key=lambda p: p.name)

tiles = []
for label_path in label_paths:
    candidates = list((ROOT / "images").glob(label_path.stem + ".*"))
    if not candidates:
        continue
    image = Image.open(candidates[0]).convert("RGB")
    draw = ImageDraw.Draw(image)
    details = []
    for line in label_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        cls, cx, cy, bw, bh = line.split()
        cx, cy, bw, bh = map(float, (cx, cy, bw, bh))
        w, h = image.size
        box = ((cx-bw/2)*w, (cy-bh/2)*h, (cx+bw/2)*w, (cy+bh/2)*h)
        width = max(3, round(min(w, h) / 180))
        draw.rectangle(box, outline=(255, 0, 0), width=width)
        draw.text((box[0]+3, box[1]+3), f"ID{cls}", fill=(255,255,0), font=font,
                  stroke_width=2, stroke_fill=(0,0,0))
        details.append(f"{cls}:{bw*bh:.2f}")
    image.thumbnail((470, 330))
    tile = Image.new("RGB", (490, 380), "white")
    tile.paste(image, ((490-image.width)//2, 28))
    td = ImageDraw.Draw(tile)
    td.text((8, 7), label_path.stem, fill="black", font=font)
    td.text((8, 360), " | ".join(details), fill="black", font=font)
    tiles.append(tile)

for page, start in enumerate(range(0, len(tiles), 12), 1):
    sheet = Image.new("RGB", (1470, 1520), (215,215,215))
    for j, tile in enumerate(tiles[start:start+12]):
        sheet.paste(tile, ((j%3)*490, (j//3)*380))
    sheet.save(OUT / f"latest_{page:02d}.jpg", quality=92)

print(f"labels={len(label_paths)} pages={(len(tiles)+11)//12}")
for p in sorted(OUT.glob("latest_*.jpg")):
    print(p)
