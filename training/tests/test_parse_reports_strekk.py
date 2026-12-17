"""Tester for strekk-registreringen i training/parse_reports.py.

PDF-en er syntetisk og etterlikner bare det parseren leser: en
"Foto fra <strekk>"-overskrift, bildetekster i formatet KODE POSISJONm TEKST
og et bilde under hver bildetekst. Oppsettet i ekte rapporter er ikke
kontrollert mot dette.

Krever PyMuPDF (import fitz) og cv2.
"""
import sys
from pathlib import Path

import pytest

fitz = pytest.importorskip("fitz")
import cv2  # noqa: E402
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training"))

from parse_reports import extract_report, segment_for  # noqa: E402


def _png(seed):
    img = np.random.default_rng(seed).integers(0, 255, size=(60, 80, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def _page(doc, heading, captions, seed):
    page = doc.new_page(width=595, height=842)
    y = 60
    if heading:
        page.insert_text((50, y), heading, fontsize=12)
        y += 30
    for i, caption in enumerate(captions):
        page.insert_text((50, y), caption, fontsize=10)
        if not caption.startswith(("IF ", "SI ")):
            page.insert_image(fitz.Rect(50, y + 8, 210, y + 128), stream=_png(seed + i))
        y += 160


def test_funn_og_markorer_faar_strekk_og_rekkefolge(tmp_path):
    pdf = tmp_path / "Testveien 1.pdf"
    doc = fitz.open()
    _page(doc, "Foto fra Kum 1 - Kum 2", ["TK-PG 6,30m Tilkopling, Kl 2-3", "IF 9,00m Inspeksjon fullført"], 1)
    _page(doc, None, ["DF 2,10m Deformasjon, Gradering 2"], 10)          # fortsatt strekk 1
    _page(doc, "Foto fra Kum 2 - Kum 3", ["TK 6,30m Tilkopling, Kl 9", "IF 14,50m Inspeksjon fullført"], 20)
    doc.save(pdf)

    address, findings, markers = extract_report(pdf, tmp_path / "out")
    assert address == "Testveien 1"
    assert [(f["kode"], f["posisjon_m"], f["strekk_overskrift"]) for f in findings] == [
        ("TK-PG", 6.3, "Kum 1 - Kum 2"),
        ("DF", 2.1, "Kum 1 - Kum 2"),
        ("TK", 6.3, "Kum 2 - Kum 3"),
    ]
    assert [(m["kode"], m["posisjon_m"], m["strekk_overskrift"]) for m in markers] == [
        ("IF", 9.0, "Kum 1 - Kum 2"),
        ("IF", 14.5, "Kum 2 - Kum 3"),
    ]
    orders = sorted([f["rekkefolge"] for f in findings] + [m["rekkefolge"] for m in markers])
    assert orders == list(range(1, 6))
    assert all(f["image"] for f in findings)
    assert len({f["image"] for f in findings}) == 3


def test_segment_for_bruker_naermeste_overskrift_over():
    headings = [(100.0, "A"), (400.0, "B")]
    assert segment_for(50.0, headings, "forrige") == "forrige"
    assert segment_for(150.0, headings, None) == "A"
    assert segment_for(500.0, headings, None) == "B"
