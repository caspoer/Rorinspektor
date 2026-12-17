"""Tester for strekk-registreringen i training/parse_reports.py.

PDF-en er syntetisk og etterlikner oppsettet i ekte rapporter slik det er
sett på skjermbilder 17.12.2026: en "Foto fra <strekk>"-overskrift, én
kolonne, bildet øverst i hver ramme og bildeteksten (KODE POSISJONm TEKST)
rett under. Også IF- og SI-markører har bilde.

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


def _ensfarget(verdi):
    img = np.full((60, 80, 3), verdi, dtype=np.uint8)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def _page(doc, heading, captions, seed, farger=None):
    """Bilde først, bildetekst rett under, som i ekte rapporter."""
    page = doc.new_page(width=595, height=842)
    y = 60
    if heading:
        page.insert_text((50, y), heading, fontsize=12)
        y += 30
    for i, caption in enumerate(captions):
        stream = _ensfarget(farger[i]) if farger else _png(seed + i)
        page.insert_image(fitz.Rect(50, y, 210, y + 120), stream=stream)
        page.insert_text((60, y + 134), caption, fontsize=10)
        y += 170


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


def test_hvert_funn_faar_bildet_over_sin_egen_bildetekst(tmp_path):
    """Regresjon: før 17.12.2026 fikk funnene bildet under teksten (naboens).

    Bildene er ensfargede, så det lagrede bildet viser hvilket funn det tilhører.
    Markøren SI har også bilde, og det skal ikke gis videre til et funn.
    """
    pdf = tmp_path / "Testveien 2.pdf"
    doc = fitz.open()
    _page(doc, "Foto fra Kum 1 - Kum 2",
          ["SI 0,00m Fra kum", "ME 0,16m Materialendring", "UB 1,28m Sedimenter", "TK 3,57m Tilkopling"],
          0, farger=[20, 80, 140, 200])
    doc.save(pdf)

    out = tmp_path / "out"
    _, findings, markers = extract_report(pdf, out)
    assert [m["kode"] for m in markers] == ["SI"]
    farge = {}
    for f in findings:
        img = cv2.imread(str(out / f["image"]))
        assert img is not None
        farge[f["kode"]] = int(round(float(img.mean())))
    assert abs(farge["ME"] - 80) <= 3
    assert abs(farge["UB"] - 140) <= 3
    assert abs(farge["TK"] - 200) <= 3


def test_bildetekst_uten_bilde_over_faar_ikke_bildet_under(tmp_path):
    pdf = tmp_path / "Testveien 3.pdf"
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((60, 80), "TK 2,00m Tilkopling", fontsize=10)
    page.insert_image(fitz.Rect(50, 100, 210, 220), stream=_png(5))
    doc.save(pdf)

    _, findings, _ = extract_report(pdf, tmp_path / "out")
    assert len(findings) == 1
    assert findings[0]["image"] is None
