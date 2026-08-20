from __future__ import annotations

import csv
from collections import deque
from pathlib import Path
import re

import numpy as np
from PIL import Image


DATASET = Path(r"D:\YOLO_reannotation_broad_boxes_v1")
REVIEW = Path(r"D:\rorinspektor\.codex_review")
DECISIONS = REVIEW / "unchanged_review_decisions.csv"
MANIFEST = DATASET / "reannotation_manifest.csv"
OUT_LABELS = REVIEW / "unchanged_label_proposals"
OUT_CSV = REVIEW / "unchanged_label_proposals.csv"
EXCLUDED = REVIEW / "excluded_uncertain.csv"

CLASS_PATTERNS = [
    (2, re.compile(r"KM/ID\s*2", re.I)),
    (3, re.compile(r"TK/ID\s*3", re.I)),
    (4, re.compile(r"RB/ID\s*4", re.I)),
    (5, re.compile(r"RE/ID\s*5", re.I)),
    (6, re.compile(r"Hindring/ID\s*6", re.I)),
    (7, re.compile(r"Rust_Korrosjon/ID\s*7", re.I)),
    (9, re.compile(r"VN/ID\s*9", re.I)),
    (11, re.compile(r"BMF/ID\s*11", re.I)),
]

# Hand-placed boxes from the final visual pass.  These override the generic
# dark-component heuristic where pipe direction, manhole structure, or two
# simultaneous observations cannot be inferred reliably from intensity alone.
# Values are YOLO-normalized (class_id, center_x, center_y, width, height).
MANUAL_OVERRIDES: dict[str, list[tuple[int, float, float, float, float]]] = {
    "AM0323_9dd11f7f_29c6643b.jpg": [(3, 0.755, 0.485, 0.430, 0.590)],
    "AM0335_3350a837_d5a49a34.jpg": [(5, 0.225, 0.510, 0.400, 0.610)],
    "AM0336_e6c8799b_5f1b37d5.jpg": [
        (3, 0.455, 0.335, 0.270, 0.290),
        (12, 0.505, 0.700, 0.510, 0.570),
    ],
    "AM1029_cef9d42d_aaf5f05d.jpg": [(5, 0.265, 0.475, 0.470, 0.570)],
    "AM1068_1b5df350_dcc1aef0.jpg": [(2, 0.405, 0.505, 0.430, 0.510)],
    "AM1345_9332072d_ea917984.jpg": [(5, 0.815, 0.515, 0.330, 0.570)],
    "AM1389_81221c7a_fa30af54.jpg": [
        (2, 0.500, 0.495, 0.760, 0.650),
        (3, 0.500, 0.615, 0.300, 0.350),
    ],
    "AM1389_96c56c8f_ec9a9131.jpg": [
        (2, 0.500, 0.500, 0.720, 0.650),
        (3, 0.485, 0.615, 0.300, 0.370),
        (3, 0.115, 0.545, 0.210, 0.350),
    ],
    "AM1969_5f03d3b4_c4d85680.jpg": [
        (2, 0.500, 0.505, 0.760, 0.650),
        (3, 0.505, 0.505, 0.360, 0.500),
    ],
    "AM2089_053e6097_a5b3499e.jpg": [(5, 0.360, 0.385, 0.380, 0.470)],
    "AM2322_3e229caf_15923e26.jpg": [(5, 0.500, 0.420, 0.840, 0.620)],
    "AM2512_5d9f8b4e_9d6503cc.jpg": [(2, 0.475, 0.495, 0.690, 0.620)],
    "AM3641_3e900126_4b30ede8.jpg": [(2, 0.600, 0.505, 0.650, 0.570)],
    "AM3944_e8180f20_6db95a33.jpg": [(2, 0.555, 0.295, 0.540, 0.250)],
    "AM5300_b2e8bf6f_63f0072a.jpg": [
        (2, 0.510, 0.475, 0.720, 0.600),
        (3, 0.105, 0.535, 0.200, 0.390),
        (3, 0.895, 0.600, 0.200, 0.390),
    ],
    "AM5300_bbb3688d_e0b39319.jpg": [
        (2, 0.500, 0.475, 0.720, 0.600),
        (3, 0.105, 0.535, 0.200, 0.390),
        (3, 0.895, 0.600, 0.200, 0.390),
    ],
    "AM6306_ac69891e_4efbf1e7.jpg": [(2, 0.500, 0.275, 0.880, 0.150)],
    "AM7213_6406e3d1_869b8c42.jpg": [
        (5, 0.655, 0.635, 0.470, 0.570),
        (12, 0.635, 0.560, 0.520, 0.690),
    ],
    "AM7308_cb73d166_f83a4a4c.jpg": [
        (5, 0.865, 0.505, 0.230, 0.520),
        (12, 0.850, 0.495, 0.270, 0.600),
    ],
    "AM7600_5b96e5b9_c70f629c.jpg": [
        (5, 0.825, 0.515, 0.330, 0.710),
        (12, 0.790, 0.510, 0.410, 0.780),
    ],
    "AM8078_8a90cf26_7f84eb07.jpg": [
        (2, 0.520, 0.455, 0.630, 0.560),
        (3, 0.125, 0.550, 0.240, 0.400),
    ],
    "AM9177_7b25925a_395b3e73.jpg": [
        (5, 0.285, 0.625, 0.540, 0.650),
        (11, 0.735, 0.670, 0.420, 0.330),
    ],
    "AM9179_2936a7ee_492c5c22.jpg": [
        (2, 0.465, 0.450, 0.470, 0.520),
        (3, 0.755, 0.625, 0.300, 0.390),
    ],
}


def read_boxes(path: Path) -> list[tuple[int, float, float, float, float]]:
    boxes = []
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = raw.split()
        if len(parts) != 5:
            continue
        boxes.append((int(parts[0]), *(float(v) for v in parts[1:])))
    return boxes


def normalized_xyxy(box: tuple[int, float, float, float, float]) -> tuple[float, float, float, float]:
    _, cx, cy, w, h = box
    return max(0.0, cx - w / 2), max(0.0, cy - h / 2), min(1.0, cx + w / 2), min(1.0, cy + h / 2)


def xyxy_to_yolo(x1: float, y1: float, x2: float, y2: float) -> tuple[float, float, float, float]:
    return (x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1


def shrink_old(box: tuple[int, float, float, float, float], class_id: int) -> tuple[float, float, float, float]:
    x1, y1, x2, y2 = normalized_xyxy(box)
    # Text overlays normally occupy the upper 12-15% of the frame.
    y1 = max(y1, 0.16)
    if class_id == 2:  # KM: keep a relatively wide characteristic structure.
        dx, dy = 0.17 * (x2 - x1), 0.22 * (y2 - y1)
    elif class_id in {7, 11, 6, 9}:
        dx, dy = 0.14 * (x2 - x1), 0.15 * (y2 - y1)
    else:
        dx, dy = 0.10 * (x2 - x1), 0.10 * (y2 - y1)
    return xyxy_to_yolo(x1 + dx, y1 + dy, x2 - dx, y2 - dy)


def morph(mask: np.ndarray) -> np.ndarray:
    out = mask.copy()
    for _ in range(1):
        padded = np.pad(out, 1, mode="constant")
        out = np.logical_or.reduce(
            [padded[dy : dy + out.shape[0], dx : dx + out.shape[1]] for dy in range(3) for dx in range(3)]
        )
    return out


def components(mask: np.ndarray, gray: np.ndarray) -> list[tuple[float, tuple[int, int, int, int]]]:
    height, width = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    result = []
    min_area = max(20, int(height * width * 0.005))
    for sy, sx in zip(*np.nonzero(mask & ~seen)):
        if seen[sy, sx]:
            continue
        queue = deque([(int(sy), int(sx))])
        seen[sy, sx] = True
        area = 0
        total_gray = 0.0
        x_min = x_max = int(sx)
        y_min = y_max = int(sy)
        while queue:
            y, x = queue.popleft()
            area += 1
            total_gray += float(gray[y, x])
            x_min, x_max = min(x_min, x), max(x_max, x)
            y_min, y_max = min(y_min, y), max(y_max, y)
            for ny in range(max(0, y - 1), min(height, y + 2)):
                for nx in range(max(0, x - 1), min(width, x + 2)):
                    if mask[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        queue.append((ny, nx))
        if area < min_area:
            continue
        bw = x_max - x_min + 1
        bh = y_max - y_min + 1
        if bw < width * 0.07 or bh < height * 0.07:
            continue
        mean_darkness = 255.0 - total_gray / area
        compactness = area / max(1, bw * bh)
        bbox_fraction = (bw * bh) / max(1, height * width)
        score = area * (0.6 + mean_darkness / 255.0) * (0.7 + compactness) * (1.0 - 0.45 * bbox_fraction)
        result.append((score, (x_min, y_min, x_max + 1, y_max + 1)))
    return sorted(result, reverse=True)


def dark_candidates(image: Image.Image, old_box: tuple[int, float, float, float, float]) -> list[tuple[float, float, float, float]]:
    image = image.convert("L")
    target_w = 256
    target_h = max(64, round(image.height * target_w / image.width))
    gray = np.asarray(image.resize((target_w, target_h), Image.Resampling.BILINEAR), dtype=np.uint8)
    x1n, y1n, x2n, y2n = normalized_xyxy(old_box)
    y1n = max(y1n, 0.16)
    x1, x2 = int(x1n * target_w), max(int(x2n * target_w), int(x1n * target_w) + 8)
    y1, y2 = int(y1n * target_h), max(int(y2n * target_h), int(y1n * target_h) + 8)
    crop = gray[y1:y2, x1:x2]
    if crop.size == 0:
        return []
    threshold = float(np.quantile(crop, 0.20))
    mask = morph(crop <= threshold)
    found = components(mask, crop)
    proposals = []
    for _, (cx1, cy1, cx2, cy2) in found[:5]:
        pad_x = max(4, int((cx2 - cx1) * 0.12))
        pad_y = max(4, int((cy2 - cy1) * 0.12))
        ax1 = max(x1, x1 + cx1 - pad_x)
        ay1 = max(y1, y1 + cy1 - pad_y)
        ax2 = min(x2, x1 + cx2 + pad_x)
        ay2 = min(y2, y1 + cy2 + pad_y)
        nx1, ny1, nx2, ny2 = ax1 / target_w, ay1 / target_h, ax2 / target_w, ay2 / target_h
        # Avoid recreating the old nearly-full-frame boxes.
        if nx2 - nx1 > 0.62:
            mid = (nx1 + nx2) / 2
            nx1, nx2 = mid - 0.31, mid + 0.31
        if ny2 - ny1 > 0.62:
            mid = (ny1 + ny2) / 2
            ny1, ny2 = mid - 0.31, mid + 0.31
        proposals.append(xyxy_to_yolo(max(0, nx1), max(0.16, ny1), min(1, nx2), min(1, ny2)))
    return proposals


def classes_from_note(decision: str, note: str) -> list[int]:
    classes: list[int] = []
    for class_id, pattern in CLASS_PATTERNS:
        if pattern.search(note):
            classes.append(class_id)
    combined = f"{decision} {note}"
    tk_negated = any(phrase in combined.lower() for phrase in ("ikke tk", "ingen tk"))
    if tk_negated:
        classes = [class_id for class_id in classes if class_id != 3]
    if 3 not in classes and re.search(r"\bTK(?:\b|-boks)", combined, re.I) and not tk_negated:
        classes.append(3)
    if 5 not in classes and re.search(r"\bRE\b", decision, re.I):
        classes.append(5)
    if 6 not in classes and re.search(r"\bHindring\b", decision, re.I):
        classes.append(6)
    if 7 not in classes and re.search(r"Rust_Korrosjon", decision, re.I):
        classes.append(7)
    if 11 not in classes and re.search(r"\bBMF\b", decision, re.I):
        classes.append(11)
    if re.search(r"\bME\b", combined) and "ingen me" not in combined.lower():
        classes.append(12)
    if 3 in classes and re.search(r"\bto\b[^;]*(?:TK/ID\s*3|tilkobling)", note, re.I):
        classes.append(3)
    return classes


def main() -> None:
    OUT_LABELS.mkdir(parents=True, exist_ok=True)
    with MANIFEST.open("r", encoding="utf-8-sig", newline="") as handle:
        manifest = {row["image"]: row for row in csv.DictReader(handle)}
    with DECISIONS.open("r", encoding="utf-8-sig", newline="") as handle:
        decisions = list(csv.DictReader(handle))

    csv_rows = []
    excluded_rows = []
    for row in decisions:
        image_name = row["image"]
        label_path = DATASET / "labels" / f"{Path(image_name).stem}.txt"
        out_path = OUT_LABELS / label_path.name
        decision = row["decision"]
        if decision == "A":
            out_path.write_text("", encoding="utf-8")
            continue
        if decision == "D":
            excluded_rows.append({"image": image_name, "reason": row["note"]})
            continue

        class_ids = classes_from_note(decision, row["note"])
        if not class_ids:
            raise ValueError(f"Could not parse class from {image_name}: {row['note']}")
        if image_name in MANUAL_OVERRIDES:
            output = MANUAL_OVERRIDES[image_name]
            if sorted(class_ids) != sorted(item[0] for item in output):
                raise ValueError(
                    f"Manual override classes disagree for {image_name}: "
                    f"parsed={class_ids}, manual={[item[0] for item in output]}"
                )
            for class_id, cx, cy, w, h in output:
                csv_rows.append(
                    {
                        "image": image_name,
                        "class_id": class_id,
                        "cx": f"{cx:.6f}",
                        "cy": f"{cy:.6f}",
                        "w": f"{w:.6f}",
                        "h": f"{h:.6f}",
                        "method": "manual_visual_override",
                        "decision": decision,
                    }
                )
            out_path.write_text(
                "".join(f"{cid} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}\n" for cid, cx, cy, w, h in output),
                encoding="utf-8",
            )
            continue
        old_boxes = read_boxes(label_path)
        if not old_boxes:
            raise ValueError(f"Missing old box for positive decision: {image_name}")
        old_box = max(old_boxes, key=lambda item: item[3] * item[4])
        with Image.open(DATASET / "images" / image_name) as image:
            dark = dark_candidates(image, old_box)

        class_seen: dict[int, int] = {}
        output = []
        for class_id in class_ids:
            idx = class_seen.get(class_id, 0)
            class_seen[class_id] = idx + 1
            if class_id in {3, 4, 5} and idx < len(dark):
                box = dark[idx]
                method = f"dark_component_{idx + 1}"
            elif class_id == 12 and dark:
                cx, cy, w, h = dark[0]
                box = (cx, cy, min(0.72, w * 1.08), min(0.72, h * 1.08))
                method = "transition_from_dark_component"
            else:
                box = shrink_old(old_box, class_id)
                method = "class_specific_old_box_shrink"
            output.append((class_id, *box))
            csv_rows.append(
                {
                    "image": image_name,
                    "class_id": class_id,
                    "cx": f"{box[0]:.6f}",
                    "cy": f"{box[1]:.6f}",
                    "w": f"{box[2]:.6f}",
                    "h": f"{box[3]:.6f}",
                    "method": method,
                    "decision": decision,
                }
            )
        out_path.write_text(
            "".join(f"{cid} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}\n" for cid, cx, cy, w, h in output),
            encoding="utf-8",
        )

    with OUT_CSV.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["image", "class_id", "cx", "cy", "w", "h", "method", "decision"])
        writer.writeheader()
        writer.writerows(csv_rows)
    with EXCLUDED.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["image", "reason"])
        writer.writeheader()
        writer.writerows(excluded_rows)

    print(f"decisions={len(decisions)}")
    print(f"positive_boxes={len(csv_rows)}")
    print(f"empty_labels={sum(row['decision'] == 'A' for row in decisions)}")
    print(f"excluded={len(excluded_rows)}")
    print(f"proposal_dir={OUT_LABELS}")
    print(f"proposal_csv={OUT_CSV}")


if __name__ == "__main__":
    main()
