import csv, os, sys
from PIL import Image, ImageDraw

BASE = "C:/Users/Casperer/Rorinspektor/.codex_review"
OUT = os.path.join(BASE, "casper_review_package_20260906", "bbox_check_20260913")

# Venstre panel i renderen (x0, x1, y0, y1), målt visuelt. Verifisert for AM1012.
PANELS = {
    "AM1012": (6, 906, 92, 762),
    "AM1182": (6, 906, 88, 594),
    "AM1214": (6, 906, 90, 762),
    "AM1403": (16, 843, 88, 696),
    "AM2322": (6, 906, 90, 762),
}

rows = list(csv.DictReader(open(os.path.join(BASE, "casper_review_package_20260906", "vurdering_claude_tk_20260913.csv"), encoding="utf-8")))
rows = [r for r in rows if r["claude_ny_bbox_cx_cy_w_h"]]

def to_px(box, panel):
    x0, x1, y0, y1 = panel
    cx, cy, w, h = box
    pw, ph = x1 - x0, y1 - y0
    return (x0 + (cx - w / 2) * pw, y0 + (cy - h / 2) * ph,
            x0 + (cx + w / 2) * pw, y0 + (cy + h / 2) * ph)

for r in rows:
    gruppe = r["group"]
    stem = r["review_id"].replace("#", "_")
    src = os.path.join(BASE, "tk_full_review_20260903", "renders", stem + ".jpg")
    img = Image.open(src).convert("RGB")
    d = ImageDraw.Draw(img)
    # Original boks ligger i kommentarfeltet i samme renderfil; vi har ikke den her, så vi tegner den ikke.
    new = [float(v) for v in r["claude_ny_bbox_cx_cy_w_h"].split(";")]
    px = to_px(new, PANELS[gruppe])
    d.rectangle(px, outline=(255, 0, 255), width=4)
    d.text((px[0] + 4, px[1] + 4), "NY FORSLAG", fill=(255, 0, 255))
    out = os.path.join(OUT, stem + "_ny_boks.jpg")
    img.save(out, quality=92)
    print(out, [round(v) for v in px])
