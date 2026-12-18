"""Conservative, signed DVR OCR for operator-reviewed live VLM findings.

Independent of the ML-009.2 report matcher. No speed/time fallback.
OCR variants must agree; a value is still only a proposal for the operator.
"""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
from datetime import date
from pathlib import Path

from PIL import Image, ImageOps

METER = re.compile(r"(?<![\w.,+\-])([+-]?\s*\d{1,4})\s*[.,]\s*(\d{1,2})\s*m\b", re.I)
DATE = re.compile(r"(?<!\d)(\d{4}-\d{2}-\d{2}|\d{2}-\d{2}-\d{4})(?!\d)")


def _values(text):
    text = text.replace("−", "-").replace("–", "-")
    meters = {float(''.join(m[1].split()) + '.' + m[2]) for m in METER.finditer(text)}
    dates = set()
    for match in DATE.finditer(text):
        parts = match[0].split("-")
        if len(parts[0]) == 2:
            parts.reverse()
            # DD-MM-YYYY -> YYYY-MM-DD
        try:
            dates.add(date(*map(int, parts)).isoformat())
        except ValueError:
            continue
    return meters, dates


def _consensus(groups):
    joined = set().union(*groups)
    if len(joined) != 1:
        return None
    value = next(iter(joined))
    return value if sum(value in group for group in groups) >= 2 else None


def interpret_readings(texts):
    values = [_values(text) for text in texts]
    meters = [v[0] for v in values]
    dates = [v[1] for v in values]
    meter = _consensus(meters)
    status = "read" if meter is not None else (
        "conflict" if len(set().union(*meters)) > 1 else "unreadable"
    )
    return {"ocrMeter": meter, "ocrDate": _consensus(dates), "ocrStatus": status,
            "distanceSource": "dvr_ocr" if meter is not None and meter >= 0 else "manual_required",
            "avstand": meter if meter is not None and meter >= 0 else None}


def _executable():
    explicit = os.environ.get("RI_TESSERACT")
    if explicit:
        return explicit
    found = shutil.which("tesseract")
    if found:
        return found
    for variable in ("ProgramFiles", "ProgramFiles(x86)"):
        root = os.environ.get(variable)
        if root:
            candidate = Path(root) / "Tesseract-OCR" / "tesseract.exe"
            if candidate.is_file():
                return str(candidate)
    return None


def read_overlay(image):
    exe = _executable()
    if not exe:
        return {**interpret_readings([]), "ocrStatus": "unavailable"}
    # Top band used by the existing DVR layouts; original image is retained.
    top = image.crop((0, 0, image.width, max(1, round(image.height * .14))))
    gray = ImageOps.grayscale(top)
    scale = max(1, 120 / gray.height)
    gray = gray.resize((round(gray.width * scale), round(gray.height * scale)), Image.Resampling.BICUBIC)
    contrast = ImageOps.autocontrast(gray)
    variants = (gray, contrast, contrast.point(lambda p: 255 if p > 165 else 0))
    readings = []
    for variant in variants:
        buffer = io.BytesIO()
        variant.save(buffer, format="PNG")
        try:
            result = subprocess.run([exe, "stdin", "stdout", "--psm", "7"],
                                    input=buffer.getvalue(), capture_output=True,
                                    timeout=4, check=True)
            readings.append(result.stdout.decode("utf-8", errors="replace"))
        except (OSError, subprocess.SubprocessError):
            continue
    if not readings:
        return {**interpret_readings([]), "ocrStatus": "unavailable"}
    return interpret_readings(readings)
