"""Tester for strekk-grupperingen i training/reparer_kobling.py.

OCR er erstattet med faste verdier; tesseract kjøres ikke.
"""
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("pytesseract")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training"))

import reparer_kobling  # noqa: E402


def _kjor(tmp_path, monkeypatch, funn, ocr):
    findings = tmp_path / "findings_with_video.json"
    findings.write_text(json.dumps(funn, ensure_ascii=False), encoding="utf-8")
    ut = tmp_path / "reparert.json"
    monkeypatch.setattr(reparer_kobling, "sjekk_tesseract", lambda: "test")
    monkeypatch.setattr(reparer_kobling, "les_alle_bilder", lambda rot, stier: {s: ocr.get(s) for s in stier})
    monkeypatch.setattr(sys, "argv", ["reparer_kobling.py", "--findings", str(findings), "--ut", str(ut)])
    assert reparer_kobling.main() == 0
    return json.loads(ut.read_text(encoding="utf-8")), ut


def test_bilde_fra_annet_strekk_brukes_ikke(tmp_path, monkeypatch):
    # Strekk 1 har et funn på 1,9 m med feil bilde (viser 5,0). Strekk 2 har et
    # bilde som viser 1,9. Før ble det bildet tatt, fordi grupperingen var per adresse.
    funn = [
        {"address": "A", "strekk_overskrift": "S1", "posisjon_m": 1.9, "image": "a.jpg"},
        {"address": "A", "strekk_overskrift": "S2", "posisjon_m": 7.0, "image": "b.jpg"},
    ]
    res, _ = _kjor(tmp_path, monkeypatch, funn, {"a.jpg": 5.0, "b.jpg": 1.9})
    assert res[0]["bilde_verifisert"] is None
    assert res[1]["bilde_verifisert"] is None


def test_innenfor_samme_strekk_og_halv_meter(tmp_path, monkeypatch):
    funn = [
        {"address": "A", "strekk_overskrift": "S1", "posisjon_m": 1.9, "image": "a.jpg"},
        {"address": "A", "strekk_overskrift": "S1", "posisjon_m": 5.8, "image": "b.jpg"},
    ]
    res, _ = _kjor(tmp_path, monkeypatch, funn, {"a.jpg": 5.4, "b.jpg": 2.3})   # ombyttet, 0,4 m avvik
    assert res[0]["bilde_verifisert"] == "b.jpg" and res[1]["bilde_verifisert"] == "a.jpg"


def test_eksisterende_utfil_skrives_ikke_over(tmp_path, monkeypatch):
    funn = [{"address": "A", "posisjon_m": 1.0, "image": "a.jpg"}]
    _, ut = _kjor(tmp_path, monkeypatch, funn, {"a.jpg": 1.0})
    before = ut.read_bytes()
    with pytest.raises(SystemExit):
        reparer_kobling.main()
    assert ut.read_bytes() == before
