"""Tester for datolesingen i overlegg.py. OCR er falsk; ingen Tesseract kreves."""
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("pytesseract")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import overlegg  # noqa: E402
from build_report_tk_candidates import normaliser_dato  # noqa: E402


def _les(monkeypatch, *tekster):
    """les_overlegg med gitte OCR-tekster i rekkefølge. Returnerer (resultat, antall kall)."""
    kall = []

    def falsk(_bilde, _config):
        kall.append(1)
        return tekster[len(kall) - 1] if len(kall) <= len(tekster) else ""

    monkeypatch.setattr(overlegg, "_ocr", falsk)
    return overlegg.les_overlegg(np.zeros((100, 200, 3), dtype=np.uint8)), len(kall)


@pytest.mark.parametrize(("tekst", "forventet"), [
    ("10-06-2026 6,40 M", "2026-06-10"),
    ("2026-07-08 6,40 M", "2026-07-08"),
    ("08.06.26 13:17", "2026-06-08"),
    ("24/03/2025 6,40 M", "2025-03-24"),
    ("10-06-202613:17:00", "2026-06-10"),
    ("31-02-2026", None),
    ("110-06-2026", None),
    ("10-06/2026", None),
    ("10-06-2026 11-06-2026", None),
    ("6,40 M 15:13:07", None),
])
def test_datoformater(monkeypatch, tekst, forventet):
    o, _ = _les(monkeypatch, tekst)
    assert normaliser_dato(o.dato) == forventet


def test_gul_dato_leses_fra_annen_forbehandling(monkeypatch):
    o, _ = _les(monkeypatch, "", "", "10-06-2026 6,40 M")
    assert o.posisjon_m == 6.4 and o.dato == "10-06-2026"


def test_datoen_leses_ogsaa_etter_at_meter_og_rotasjon_er_funnet(monkeypatch):
    o, kall = _les(monkeypatch, "6,40 M 326°r", "", "10-06-2026", "")
    assert o.dato == "10-06-2026" and kall == 4


def test_uenige_forbehandlinger_er_uleselig(monkeypatch):
    o, _ = _les(monkeypatch, "", "10-06-2026", "16-06-2026")
    assert o.dato is None


def test_graatonebildet_avgjor_og_gir_ingen_ekstra_ocr(monkeypatch):
    o, kall = _les(monkeypatch, "10-06-2026 6,40 M 326°r 15:13:07", "11-06-2026")
    assert o.dato == "10-06-2026" and o.tid == "15:13:07" and kall == 1
