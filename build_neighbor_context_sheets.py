from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


SOURCE = Path(r"D:\Ny mappe\images")
OUT = Path(r"D:\rorinspektor\.codex_review\neighbor_context_sheets_20260819")
PREFIXES = ["AM7059", "AM8515", "AM1029", "AM2153", "AM3184", "AM6427", "AM6630", "AM6983", "AM7709"]

COLS = 3
ROWS = 3
W = 480
H = 360
CAPTION = 42
MARGIN = 12


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    files: list[Path] = []
    for prefix in PREFIXES:
        files.extend(sorted(SOURCE.glob(f"{prefix}*.jpg")))

    font = ImageFont.load_default(size=16)
    per_page = COLS * ROWS
    for start in range(0, len(files), per_page):
        canvas = Image.new(
            "RGB",
            (MARGIN + COLS * (W + MARGIN), MARGIN + ROWS * (H + CAPTION + MARGIN)),
            "#202124",
        )
        draw = ImageDraw.Draw(canvas)
        for slot, path in enumerate(files[start : start + per_page]):
            gx = slot % COLS
            gy = slot // COLS
            x = MARGIN + gx * (W + MARGIN)
            y = MARGIN + gy * (H + CAPTION + MARGIN)
            with Image.open(path).convert("RGB") as image:
                image.thumbnail((W, H), Image.Resampling.LANCZOS)
                px = x + (W - image.width) // 2
                py = y + (H - image.height) // 2
                canvas.paste(image, (px, py))
            draw.text((x, y + H + 5), path.name, fill="white", font=font)
        page = start // per_page + 1
        canvas.save(OUT / f"neighbors_{page:02d}.jpg", quality=94)

    print(f"images={len(files)}")
    print(f"sheets={(len(files) + per_page - 1) // per_page}")
    print(f"output={OUT}")


if __name__ == "__main__":
    main()
