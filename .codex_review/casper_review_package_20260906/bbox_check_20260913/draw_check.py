import csv, os
from PIL import Image, ImageDraw

# .codex_review i denne arbeidskopien (tre nivåer opp fra denne fila).
BASE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PKG = os.path.join(BASE, "casper_review_package_20260906")
OUT = os.path.join(PKG, "bbox_check_20260913")

# Venstre panel i renderen (x0, x1, y0, y1) i piksler. Målt visuelt fra renderne.
# Bare AM1012 er kontrollert mot den grønne originalboksen; de andre er anslått.
PANELS = {
    "AM1012": (6, 906, 92, 762),
    "AM1182": (6, 906, 88, 594),
    "AM1214": (6, 906, 90, 762),
    "AM1403": (16, 843, 88, 696),
    "AM2322": (6, 906, 90, 762),
}

with open(os.path.join(PKG, "vurdering_claude_tk_20260913.csv"), encoding="utf-8") as f:
    rows = [r for r in csv.DictReader(f) if r["claude_ny_bbox_cx_cy_w_h"]]

def to_px(box, panel):
    x0, x1, y0, y1 = panel
    cx, cy, w, h = box
    pw, ph = x1 - x0, y1 - y0
    return (x0 + (cx - w / 2) * pw, y0 + (cy - h / 2) * ph,
            x0 + (cx + w / 2) * pw, y0 + (cy + h / 2) * ph)

for r in rows:
    stem = r["review_id"].replace("#", "_")
    img = Image.open(os.path.join(BASE, "tk_full_review_20260903", "renders", stem + ".jpg")).convert("RGB")
    d = ImageDraw.Draw(img)
    new = [float(v) for v in r["claude_ny_bbox_cx_cy_w_h"].split(";")]
    px = to_px(new, PANELS[r["group"]])
    d.rectangle(px, outline=(255, 0, 255), width=4)
    d.text((px[0] + 4, px[1] + 4), "NY FORSLAG", fill=(255, 0, 255))
    out = os.path.join(OUT, stem + "_ny_boks.jpg")
    img.save(out, quality=92)
    print(out, [round(v) for v in px])
