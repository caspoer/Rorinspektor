"""Tester for tidsestimeringen i training/match_videos.py.

Bakgrunn: en rapport kan dekke flere rørstrekk, med meterstand fra 0 i hvert.
Tidligere ble bare siste IF-markør per adresse brukt til å regne ut én fart
for hele videoen. For adresser med flere strekk er det meningsløst.

Kjør fra repo-roten:  python -m pytest training/tests/test_match_videos_segmenter.py -q
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training"))

import pytest  # noqa: E402

from match_videos import (  # noqa: E402
    TIDSESTIMAT_FLERE_IF, TIDSESTIMAT_INGEN_IF, TIDSESTIMAT_LINEAERT,
    frame_filnavn, if_per_strekk, tidsestimat_per_adresse, velg_video,
)


def _m(address, kode, pos):
    return {"address": address, "kode": kode, "posisjon_m": pos, "text": ""}


def test_en_if_gir_lineaert_estimat():
    est = tidsestimat_per_adresse([_m("A", "SI", 0.0), _m("A", "IF", 23.4)])
    assert est["A"] == {"if_posisjoner": [23.4], "metode": TIDSESTIMAT_LINEAERT}


def test_flere_if_gir_ikke_lineaert_estimat():
    # Slik Dronning Eufemias gate 45 så ut i august: mange strekk, mange IF.
    markers = [_m("B", "IF", 3.9), _m("B", "SI", 0.0), _m("B", "IF", 41.0), _m("B", "IF", 12.5)]
    est = tidsestimat_per_adresse(markers)
    assert est["B"]["metode"] == TIDSESTIMAT_FLERE_IF
    assert est["B"]["if_posisjoner"] == [3.9, 41.0, 12.5], "alle IF-markører skal beholdes, ikke bare siste"


def test_if_paa_null_meter_er_ikke_gyldig_fart():
    assert tidsestimat_per_adresse([_m("C", "IF", 0.0)])["C"]["metode"] == TIDSESTIMAT_INGEN_IF


def test_adresse_uten_if_er_ikke_med():
    est = tidsestimat_per_adresse([_m("D", "SI", 0.0), _m("E", "IF", 7.0)])
    assert "D" not in est and est["E"]["metode"] == TIDSESTIMAT_LINEAERT


def test_adresser_blandes_ikke():
    est = tidsestimat_per_adresse([_m("F", "IF", 10.0), _m("G", "IF", 20.0)])
    assert est["F"]["if_posisjoner"] == [10.0] and est["G"]["if_posisjoner"] == [20.0]


def test_filnavn_er_unike_for_samme_meter_i_ulike_strekk():
    a = frame_filnavn("Sørliveien 70", 3, 6.3, 1)
    b = frame_filnavn("Sørliveien 70", 17, 6.3, 1)
    c = frame_filnavn("Sørliveien 70", 3, 6.3, 2)
    assert len({a, b, c}) == 3
    assert " " not in a and "," not in frame_filnavn("Vei 1, Oslo", 0, 1.0, 1)


def test_ende_til_ende_flere_strekk(tmp_path, monkeypatch):
    """To funn på SAMME meter i hvert sitt strekk, adresse med to IF-markører.

    Før rettelsen fikk begge samme filnavn (den ene overskrev den andre), og
    tidspunktet kom fra siste IF delt på hele videoen.
    """
    import json

    import cv2
    import numpy as np

    import match_videos
    from frame_align import imwrite_unicode

    fps = 25

    def frame(i):
        rng = np.random.default_rng(1000 + i // 5)
        base = rng.integers(0, 255, size=(30, 40, 3), dtype=np.uint8)
        img = cv2.resize(base, (320, 240), interpolation=cv2.INTER_NEAREST)
        cv2.putText(img, str(i), (10, 220), cv2.FONT_HERSHEY_SIMPLEX, 2, (0, 0, 255), 4)
        return img

    videos = tmp_path / "videoer"
    videos.mkdir()
    writer = cv2.VideoWriter(str(videos / "#AM0001_Sørliveien 70.mp4"), cv2.VideoWriter_fourcc(*"mp4v"),
                             fps, (320, 240))
    assert writer.isOpened()
    for i in range(600):
        writer.write(frame(i))
    writer.release()

    parsed = tmp_path / "parsed"
    (parsed / "images/Sørliveien_70").mkdir(parents=True)
    findings = []
    for n, sant in enumerate((120, 480)):
        thumb = cv2.resize(frame(sant), (160, 120), interpolation=cv2.INTER_AREA)
        rel = f"images/Sørliveien_70/{n + 1:04d}.jpg"
        assert imwrite_unicode(parsed / rel, thumb)
        findings.append({"address": "Sørliveien 70", "page": 4 + n, "posisjon_m": 6.3, "kode": "TK-PG",
                         "observasjon": "Tilkopling", "gradering": None, "klokke_fra": 2, "klokke_til": 3,
                         "image": rel})
    markers = [{"address": "Sørliveien 70", "kode": "IF", "posisjon_m": 9.0, "text": ""},
               {"address": "Sørliveien 70", "kode": "IF", "posisjon_m": 14.5, "text": ""}]
    (parsed / "findings.json").write_text(json.dumps(findings, ensure_ascii=False), encoding="utf-8")
    (parsed / "markers.json").write_text(json.dumps(markers, ensure_ascii=False), encoding="utf-8")

    monkeypatch.setattr(sys, "argv", ["match_videos.py", "--videos-dir", str(videos), "--parsed-dir", str(parsed),
                                      "--out", str(parsed), "--stride", "1", "--min-score", "0.5"])
    match_videos.main()

    result = json.loads((parsed / "findings_with_video.json").read_text(encoding="utf-8"))
    assert [f["tidsestimat_metode"] for f in result] == [TIDSESTIMAT_FLERE_IF] * 2
    assert all(f["if_markorer"] == 2 and f["video_frame_est_time_s"] is None for f in result)
    assert result[0]["video_frame"] != result[1]["video_frame"]
    for f, sant in zip(result, (120, 480)):
        assert (parsed / f["video_frame"]).is_file()
        assert abs(round(f["video_frame_time_s"] * fps) - sant) <= 2
        assert f["video_frame_kandidater"][0]["video_frame"] == f["video_frame"]
        assert all((parsed / k["video_frame"]).is_file() for k in f["video_frame_kandidater"])


def test_if_per_strekk():
    markers = [dict(_m("A", "IF", 9.0), strekk_overskrift="Kum 1 - Kum 2"),
               dict(_m("A", "IF", 14.5), strekk_overskrift="Kum 2 - Kum 3"),
               _m("B", "IF", 7.0)]
    assert if_per_strekk(markers) == {("A", "Kum 1 - Kum 2"): [9.0], ("A", "Kum 2 - Kum 3"): [14.5],
                                      ("B", None): [7.0]}


def test_velg_video(tmp_path):
    a = tmp_path / "#AM0001_Testveien 1_Kum 1 - Kum 2.mp4"
    b = tmp_path / "#AM0001_Testveien 1_Kum 2 - Kum 3.mp4"
    a.write_bytes(b"x" * 10)
    b.write_bytes(b"x" * 20)
    assert velg_video([], "Kum 1 - Kum 2") == (None, "ingen_video")
    assert velg_video([a], None) == (a, "eneste_video")
    assert velg_video([a, b], "Kum 1 - Kum 2") == (a, "strekknavn_i_filnavn")
    assert velg_video([a, b], None) == (b, "storste_av_flere_usikker")
    assert velg_video([a, b], "Kum") == (b, "storste_av_flere_usikker"), "for kort navn til å skille"


def _make_case(tmp_path, markers_extra=()):
    import json

    import cv2
    import numpy as np

    from frame_align import imwrite_unicode

    def frame(i):
        rng = np.random.default_rng(1000 + i // 5)
        base = rng.integers(0, 255, size=(30, 40, 3), dtype=np.uint8)
        img = cv2.resize(base, (320, 240), interpolation=cv2.INTER_NEAREST)
        cv2.putText(img, str(i), (10, 220), cv2.FONT_HERSHEY_SIMPLEX, 2, (0, 0, 255), 4)
        return img

    videos = tmp_path / "videoer"
    videos.mkdir()
    writer = cv2.VideoWriter(str(videos / "#AM0001_Sørliveien 70.mp4"), cv2.VideoWriter_fourcc(*"mp4v"),
                             25, (320, 240))
    assert writer.isOpened()
    for i in range(600):
        writer.write(frame(i))
    writer.release()

    parsed = tmp_path / "parsed"
    (parsed / "images/Sørliveien_70").mkdir(parents=True)
    findings = []
    for n, (sant, strekk, pos) in enumerate(((120, "Kum 1 - Kum 2", 6.3), (480, "Kum 2 - Kum 3", 6.3),
                                             (300, "Kum 1 - Kum 2", 12.0))):
        thumb = cv2.resize(frame(sant), (160, 120), interpolation=cv2.INTER_AREA)
        rel = f"images/Sørliveien_70/{n + 1:04d}.jpg"
        assert imwrite_unicode(parsed / rel, thumb)
        findings.append({"address": "Sørliveien 70", "page": 4 + n, "posisjon_m": pos, "kode": "TK-PG",
                         "observasjon": "Tilkopling", "gradering": None, "klokke_fra": 2, "klokke_til": 3,
                         "image": rel, "strekk_overskrift": strekk})
    markers = [{"address": "Sørliveien 70", "kode": "IF", "posisjon_m": 9.0, "text": "",
                "strekk_overskrift": "Kum 1 - Kum 2"},
               {"address": "Sørliveien 70", "kode": "IF", "posisjon_m": 14.5, "text": "",
                "strekk_overskrift": "Kum 2 - Kum 3"}, *markers_extra]
    (parsed / "findings.json").write_text(json.dumps(findings, ensure_ascii=False), encoding="utf-8")
    (parsed / "markers.json").write_text(json.dumps(markers, ensure_ascii=False), encoding="utf-8")
    return videos, parsed


def test_posisjon_utenfor_strekk_og_overskrivingsvern(tmp_path, monkeypatch):
    import json

    import match_videos

    videos, parsed = _make_case(tmp_path)
    argv = ["match_videos.py", "--videos-dir", str(videos), "--parsed-dir", str(parsed),
            "--out", str(parsed), "--stride", "1", "--min-score", "0.5"]
    monkeypatch.setattr(sys, "argv", argv)
    match_videos.main()
    result = json.loads((parsed / "findings_with_video.json").read_text(encoding="utf-8"))
    # 12,0 m i et strekk som er 9,0 m langt: koblingen kan ikke stemme.
    assert [f["posisjon_utenfor_strekk"] for f in result] == [False, False, True]
    assert [f["strekk_lengde_m"] for f in result] == [9.0, 14.5, 9.0]
    assert all(f["video_valg"] == "eneste_video" and f["video_fil"] for f in result)

    before = (parsed / "findings_with_video.json").read_bytes()
    with pytest.raises(SystemExit):
        match_videos.main()
    assert (parsed / "findings_with_video.json").read_bytes() == before, "eksisterende fil skal ikke røres"


def test_uklart_videovalg_soker_alle_videoene(tmp_path):
    from match_videos import videoer_for_funn
    a = tmp_path / "#AM0001_Testveien 1.mp4"
    b = tmp_path / "#AM0001_Testveien 1 (2).mp4"
    a.write_bytes(b"x" * 10)
    b.write_bytes(b"x" * 20)
    assert videoer_for_funn([], None) == ([], "ingen_video")
    assert videoer_for_funn([a], None) == ([a], "eneste_video")
    videoer, valg = videoer_for_funn([b, a], None)
    assert valg == "alle_videoer_sokt" and set(videoer) == {a, b}


def test_funn_hentes_fra_riktig_av_flere_videoer(tmp_path, monkeypatch):
    """Regresjon ML-009: den største videoen var feil kjøring. Alle søkes nå."""
    import json

    import cv2
    import numpy as np

    import match_videos

    videos, parsed = _make_case(tmp_path)
    # Større lokkevideo for samme adresse med helt annet innhold.
    writer = cv2.VideoWriter(str(videos / "#AM0001_Sørliveien 70 (2).mp4"), cv2.VideoWriter_fourcc(*"mp4v"),
                             25, (320, 240))
    assert writer.isOpened()
    for i in range(900):
        rng = np.random.default_rng(50000 + i // 5)
        writer.write(cv2.resize(rng.integers(0, 255, size=(30, 40, 3), dtype=np.uint8), (320, 240),
                                interpolation=cv2.INTER_NEAREST))
    writer.release()
    findings = json.loads((parsed / "findings.json").read_text(encoding="utf-8"))
    for f in findings:
        f["strekk_overskrift"] = None
    (parsed / "findings.json").write_text(json.dumps(findings, ensure_ascii=False), encoding="utf-8")

    argv = ["match_videos.py", "--videos-dir", str(videos), "--parsed-dir", str(parsed),
            "--out", str(parsed), "--stride", "1", "--min-score", "0.5"]
    monkeypatch.setattr(sys, "argv", argv)
    match_videos.main()
    result = json.loads((parsed / "findings_with_video.json").read_text(encoding="utf-8"))
    assert all(f["video_valg"] == "alle_videoer_sokt" for f in result)
    assert [f["video_fil"] for f in result] == ["#AM0001_Sørliveien 70.mp4"] * 3
    for f, sant in zip(result, (120, 480, 300)):
        assert abs(f["video_frame_time_s"] - sant / 25) < 0.3
        assert all(k["video_fil"] for k in f["video_frame_kandidater"])
