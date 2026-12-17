"""Tester for training/rapporter_uten_video.py. Alle navn og adresser er syntetiske.

Kjør fra repo-roten:  python -m pytest training/tests/test_rapporter_uten_video.py -q

Oppsett: sju rapporter. Én finner match_videos.py video til; de seks andre
treffer hver sitt nivå i diagnosen (to på translitterering, én i hver retning).
"""
import csv
import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training"))

from rapporter_uten_video import (  # noqa: E402
    DETALJER, NIVAAER, OPPSUMMERING, gate_og_nummer, lag_diagnose, main,
)
from video_identity import MAPPING_KOLONNER, les_koblingstabell  # noqa: E402

VIDEOER = [
    "#ZZ9001_Bjørnveien 3, Teststed_Strekk A.mp4",   # rapporten skriver «Bjornveien»
    "#ZZ9003_Løvstien 4, Teststed.mp4",               # rapporten skriver «Lovstien»
    "#ZZ9004_Helt annet navn.mp4",                    # bare inspeksjonskoden er felles
    "#ZZ9005_Testgata 12, Teststed_S1.mp4",           # rapporten har postnummer i tillegg
    "#ZZ9006_Testgata 120, Teststed.mp4",             # annet husnummer: skal ikke treffe 12
    "#ZZ9007_Nabogata 9, Teststed.mp4",               # samme gate, annet nummer
    "#ZZ9008_Finnesveien 5, Teststed.mp4",            # match_videos finner denne
]
RAPPORTER = {
    "Bjornveien 3, Teststed": "translitterert",
    "Lovstien 4, Teststed": "translitterert",
    "ZZ9004 Rapport": "inspeksjonskode",
    "Testgata 12, 0000 Teststed": "gate_og_nummer",
    "Nabogata 7, Teststed": "bare_gatenavn",
    "Ukjentveien 1, Teststed": "ingen_kandidat",
}
MED_VIDEO = "Finnesveien 5, Teststed"


@pytest.fixture
def oppsett(tmp_path):
    rader = []
    for i, navn in enumerate(VIDEOER, 1):
        innhold = f"syntetisk {i}".encode()
        rader.append({"VideoID": f"V-{i:016X}", "SHA256": hashlib.sha256(innhold).hexdigest().upper(),
                      "OriginalName": navn, "OriginalPath": str(tmp_path / "kilde" / navn),
                      "PseudonymizedPath": str(tmp_path / "v" / f"V-{i:016X}.mp4"), "Bytes": len(innhold)})
    tabell = tmp_path / "video_mapping.local.csv"
    linjer = [",".join(f'"{k}"' for k in MAPPING_KOLONNER)]
    linjer += [",".join(f'"{r[k]}"' for k in MAPPING_KOLONNER) for r in rader]
    tabell.write_bytes(("\ufeff" + "\r\n".join(linjer) + "\r\n").encode("utf-8"))
    parsed = tmp_path / "01_rapporter"
    parsed.mkdir()
    funn = [{"address": a, "kode": "TK-PG", "posisjon_m": float(k)}
            for a in [*RAPPORTER, MED_VIDEO] for k in range(2)]
    (parsed / "findings.json").write_text(json.dumps(funn, ensure_ascii=False), encoding="utf-8")
    return parsed, tabell


def test_hver_rapport_faar_forste_nivaa_som_finner_video(oppsett):
    parsed, tabell = oppsett
    oppsummering, detaljer = lag_diagnose(parsed, les_koblingstabell(tabell))
    assert {d["rapport"]: d["nivaa"] for d in detaljer} == RAPPORTER
    assert (oppsummering["rapporter"], oppsummering["rapporter_med_video"],
            oppsummering["rapporter_uten_video"], oppsummering["funn_i_rapporter_uten_video"]) == (7, 1, 6, 12)
    assert list(oppsummering["per_nivaa"]) == list(NIVAAER)
    assert {n: v["rapporter"] for n, v in oppsummering["per_nivaa"].items()} == {
        "translitterert": 2, "inspeksjonskode": 1, "gate_og_nummer": 1, "bare_gatenavn": 1, "ingen_kandidat": 1}
    per = {d["rapport"]: d for d in detaljer}
    # Husnummeret 12 skal ikke treffe 120.
    assert per["Testgata 12, 0000 Teststed"]["kandidatvideoer"] == 1
    assert per["Testgata 12, 0000 Teststed"]["video_ids"] == "V-0000000000000004"
    assert per["Ukjentveien 1, Teststed"]["kandidatvideoer"] == 0


@pytest.mark.parametrize(("adresse", "forventet"), [
    ("Eksempelveien 12A, Sted", ("Eksempelveien", "Eksempelveien 12A")),
    ("Storgata 5 Bergen", ("Storgata", "Storgata 5")),
    ("#AB1234_Kirkeveien 3", ("Kirkeveien", "Kirkeveien 3")),
    ("Kirkeveien, Sted", ("Kirkeveien", None)),
    ("12345", None),
])
def test_gate_og_nummer(adresse, forventet):
    assert gate_og_nummer(adresse) == forventet


def test_cli_skriver_oppsummering_uten_adresser(oppsett, tmp_path, capsys):
    parsed, tabell = oppsett
    ut = tmp_path / "03_rapporter_uten_video"
    assert main(["--parsed-dir", str(parsed), "--koblingstabell", str(tabell), "--ut", str(ut)]) == 0
    tekst = (ut / OPPSUMMERING).read_text(encoding="utf-8") + capsys.readouterr().out
    for forbudt in ("Teststed", "veien", "gata", "ZZ90", "V-0"):
        assert forbudt not in tekst, forbudt
    with (ut / DETALJER).open(encoding="utf-8-sig", newline="") as h:
        assert len(list(csv.DictReader(h))) == 6
    # Ikke-tom mappe og mappe i arbeidstreet nektes.
    assert main(["--parsed-dir", str(parsed), "--koblingstabell", str(tabell), "--ut", str(ut)]) == 2
    i_repo = ROOT / "rapporter_uten_video_test_skal_ikke_lages"
    assert main(["--parsed-dir", str(parsed), "--koblingstabell", str(tabell), "--ut", str(i_repo)]) == 2
    assert not i_repo.exists()
    capsys.readouterr()


def test_mangler_funnfil_gir_feil(oppsett, tmp_path, capsys):
    _, tabell = oppsett
    tom = tmp_path / "tom"
    tom.mkdir()
    assert main(["--parsed-dir", str(tom), "--koblingstabell", str(tabell), "--ut", str(tmp_path / "u")]) == 2
    assert "findings" in capsys.readouterr().err
