"""Re-derive a TK/RE box's ORIGINAL geometry at full source precision.

dump_tk_boxes_for_review.py wrote boxes into an intermediate CSV rounded to
6 decimals with f"{v:.6f}". The raw YOLO label files store more digits
(observed 8 decimals in this project), so a box sitting exactly on a gate
boundary (cx - w/2 == 0.0) can round to a hair past the boundary and fail
the gate purely from that round-trip - not from the box itself. The
geometry gate must run on the source's own precision, not the CSV's.

This module re-parses the ORIGINAL source (a YOLO labels/*.txt file, or the
Zapit review-queue import manifest) directly, using the same box-index
convention as dump_tk_boxes_for_review.py (the Nth matching-class line in
file order for #B<N>; the Nth annotation of a manifest item for #M<N>).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

REVIEW_ID_PATTERN = re.compile(r"^(?P<stem>.+)#(?P<kind>[BM])(?P<index>\d+)$")

YOLO_SOURCE_ROOTS = {
    "Ny mappe": Path(r"D:\Ny mappe"),
    "YOLO_reannotation_broad_boxes_v1": Path(r"D:\YOLO_reannotation_broad_boxes_v1"),
}
CLASS_ID_BY_RUN = {"TK": 3, "RE": 5}

_manifest_cache: dict[str, dict] = {}


def _load_manifest(path: Path) -> dict:
    key = str(path)
    if key not in _manifest_cache:
        data = json.loads(path.read_text(encoding="utf-8"))
        _manifest_cache[key] = {item["reviewId"]: item for item in data["items"]}
    return _manifest_cache[key]


def get_full_precision_bbox(review_id: str, origin: str, run: str,
                             repo_root: Path) -> dict[str, float] | None:
    """Return {"cx","cy","w","h"} at source precision, or None if not resolvable."""
    match = REVIEW_ID_PATTERN.match(review_id)
    if not match:
        return None
    stem, kind, index = match["stem"], match["kind"], int(match["index"])

    if kind == "B" and origin in YOLO_SOURCE_ROOTS:
        label_path = YOLO_SOURCE_ROOTS[origin] / "labels" / f"{stem}.txt"
        if not label_path.is_file():
            return None
        class_id = CLASS_ID_BY_RUN[run]
        matches = []
        for line in label_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            parts = line.split()
            if not parts:
                continue
            if int(parts[0]) == class_id and len(parts) == 5:
                matches.append(tuple(float(v) for v in parts[1:]))
        if index < 1 or index > len(matches):
            return None
        cx, cy, w, h = matches[index - 1]
        return {"cx": cx, "cy": cy, "w": w, "h": h}

    if kind == "M":
        manifest_path = repo_root / ".codex_review" / origin if not Path(origin).is_absolute() else Path(origin)
        if not manifest_path.is_file():
            manifest_path = repo_root / ".codex_review" / "zapit_tk_re_import_manifest_20260821.json"
        if not manifest_path.is_file():
            return None
        entries = _load_manifest(manifest_path)
        entry = entries.get(stem)
        if entry is None:
            return None
        annotations = entry.get("annotations", [])
        if index < 1 or index > len(annotations):
            return None
        return dict(annotations[index - 1]["bbox"])

    return None
