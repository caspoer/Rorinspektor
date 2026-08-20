"""Create four-packet overview pages from Zapit visual review packets.

This is a navigation aid only.  Final TK/RE decisions are always made from
the full observation packet, where all contextual frames and the original
source box are visible.
"""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np


def read_image(path: Path) -> np.ndarray | None:
    try:
        raw = np.frombuffer(path.read_bytes(), dtype=np.uint8)
    except OSError:
        return None
    return cv2.imdecode(raw, cv2.IMREAD_COLOR)


def write_image(path: Path, image: np.ndarray) -> None:
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 92])
    if not ok:
        raise RuntimeError(f"Kunne ikke kode bilde: {path}")
    path.write_bytes(encoded.tobytes())


def category(task: str) -> str:
    if "REVIEW_TK_VS_RE" in task:
        return "TK_VS_RE"
    if "REVIEW_FALSE_POSITIVE_FOR_RE" in task:
        return "POSSIBLE_RE"
    return "EXCLUDE"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packets", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    packets, output = args.packets.resolve(), args.out.resolve()
    if output.exists() and any(output.iterdir()):
        raise SystemExit(f"Nekter å overskrive ikke-tom målmappe: {output}")
    output.mkdir(parents=True, exist_ok=True)
    with (packets / "packet_index.csv").open(encoding="utf-8-sig", newline="") as handle:
        index = list(csv.DictReader(handle))

    groups: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in index:
        groups[category(row["review_task"])].append(row)

    card_width, card_height, pad, title_height = 960, 530, 20, 74
    page_index: list[dict[str, str]] = []
    for group, rows in sorted(groups.items()):
        for page_number, offset in enumerate(range(0, len(rows), 4), start=1):
            page_rows = rows[offset:offset + 4]
            canvas = np.full((title_height + 2 * card_height + 3 * pad, 2 * card_width + 3 * pad, 3), 24, dtype=np.uint8)
            cv2.putText(canvas, f"Zapit review overview: {group}  |  page {page_number}", (pad, 47), cv2.FONT_HERSHEY_SIMPLEX, 0.88, (245, 245, 245), 2, cv2.LINE_AA)
            for position, row in enumerate(page_rows):
                card = read_image(packets / row["packet_file"])
                if card is None:
                    card = np.full((card_height, card_width, 3), 45, dtype=np.uint8)
                else:
                    scale = min(card_width / card.shape[1], card_height / card.shape[0])
                    resized = cv2.resize(card, (round(card.shape[1] * scale), round(card.shape[0] * scale)), interpolation=cv2.INTER_AREA)
                    card_canvas = np.full((card_height, card_width, 3), 10, dtype=np.uint8)
                    y = (card_height - resized.shape[0]) // 2
                    x = (card_width - resized.shape[1]) // 2
                    card_canvas[y:y + resized.shape[0], x:x + resized.shape[1]] = resized
                    card = card_canvas
                grid_y, grid_x = divmod(position, 2)
                x = pad + grid_x * (card_width + pad)
                y = title_height + pad + grid_y * (card_height + pad)
                canvas[y:y + card_height, x:x + card_width] = card
            filename = f"{group.lower()}_{page_number:02d}.jpg"
            write_image(output / filename, canvas)
            page_index.append({
                "category": group,
                "page": str(page_number),
                "file": filename,
                "packets": "; ".join(row["packet_file"] for row in page_rows),
                "observation_bundles": "; ".join(row["observation_bundle"] for row in page_rows),
            })
    with (output / "overview_index.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["category", "page", "file", "packets", "observation_bundles"])
        writer.writeheader()
        writer.writerows(page_index)
    print(f"Rendered {len(page_index)} overview pages to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
