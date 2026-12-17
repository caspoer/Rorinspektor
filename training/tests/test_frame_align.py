"""Enhetstester for frame_align.py — bildeforankringen som erstatter
konstant-fart-gjetningen i match_videos.py.

Kjør:  python tests/test_frame_align.py     (krever cv2 og numpy)

Testene lager en syntetisk video på disk med kjente frames, og sjekker at
forankringen finner igjen riktig frame selv når det lineære estimatet bommer
grovt — som det gjør i praksis når operatøren stopper opp ved skadene.
"""
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from frame_align import (  # noqa: E402
    align_findings_in_video, imread_unicode, imwrite_unicode, signature, similarity,
)

FPS = 25


def _distinct_frame(i, w=320, h=240):
    """Frame med et mønster som er entydig for indeksen i, men som likner litt
    på naboframene — som ekte video."""
    rng = np.random.default_rng(seed=1000 + i // 5)     # naboer deler grunnmønster
    base = rng.integers(0, 255, size=(h // 8, w // 8, 3), dtype=np.uint8)
    img = cv2.resize(base, (w, h), interpolation=cv2.INTER_NEAREST)
    cv2.rectangle(img, (i % 200, 20), (i % 200 + 60, 90), (255, 255, 255), -1)
    cv2.putText(img, str(i), (10, h - 20), cv2.FONT_HERSHEY_SIMPLEX, 2, (0, 0, 255), 4)
    return img


def _make_video(path, n_frames):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (320, 240))
    assert writer.isOpened(), "klarte ikke åpne VideoWriter"
    for i in range(n_frames):
        writer.write(_distinct_frame(i))
    writer.release()


def test_signature_og_similarity():
    a = _distinct_frame(10)
    assert similarity(signature(a), signature(a)) > 0.999, "identiske bilder skal gi ~1.0"

    # Lysstyrke og kontrast skal ikke telle — signaturen normaliserer bort begge.
    brighter = np.clip(a.astype(np.int16) + 40, 0, 255).astype(np.uint8)
    assert similarity(signature(a), signature(brighter)) > 0.97

    # Nedskalering + JPEG (slik PDF-fotoet er) skal fortsatt matche godt.
    small = cv2.resize(a, (96, 72), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", small, [int(cv2.IMWRITE_JPEG_QUALITY), 40])
    assert ok
    degraded = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    assert similarity(signature(a), signature(degraded)) > 0.85

    # Helt forskjellige steder skal score klart lavere enn samme sted.
    assert similarity(signature(a), signature(_distinct_frame(140))) < 0.8

    # Flatt bilde har ingen signatur, og skal aldri vinne et søk.
    flat = np.full((240, 320, 3), 128, dtype=np.uint8)
    assert signature(flat) is None
    assert similarity(signature(a), signature(flat)) == 0.0
    assert similarity(None, None) == 0.0


def test_unicode_filsti_rundtur():
    """Den stille feilen: cv2.imwrite skriver ikke til stier med æ/ø/å på
    Windows og returnerer False. Runde turen må virke og bekreftes."""
    tmp = Path(tempfile.mkdtemp())
    try:
        img = _distinct_frame(7)
        for name in ["Prøveveien_70.jpg", "Testbåtåsen_12.jpg", "Testøya_19a.jpg", "Ærtestveien_3.jpg"]:
            p = tmp / name
            assert imwrite_unicode(p, img) is True, f"skrev ikke {name}"
            assert p.exists() and p.stat().st_size > 0
            back = imread_unicode(p)
            assert back is not None, f"kunne ikke lese {name}"
            assert back.shape == img.shape
            assert similarity(signature(img), signature(back)) > 0.99
    finally:
        shutil.rmtree(tmp)


def test_forankring_finner_riktig_frame_tross_feil_estimat():
    tmp = Path(tempfile.mkdtemp())
    try:
        video = tmp / "Prøveveien 70.mp4"
        n = 500                              # 20 s
        _make_video(video, n)

        sant = 300                           # ekte frame for funnet, t = 12.0 s
        # Rapportfotoet: nedskalert og JPEG-komprimert, slik PDF-en lagrer det.
        thumb = cv2.resize(_distinct_frame(sant), (160, 120), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", thumb, [int(cv2.IMWRITE_JPEG_QUALITY), 50])
        assert ok
        thumb = cv2.imdecode(buf, cv2.IMREAD_COLOR)

        # Det lineære estimatet bommer med 5 sekunder — akkurat den typen feil
        # konstant-fart-antakelsen gir når operatøren har stoppet opp underveis.
        est = sant / FPS - 5.0
        targets = [{"est_time_s": est, "signature": signature(thumb)}]
        res = align_findings_in_video(video, targets, window_s=8.0, stride_frames=1)

        assert res[0] is not None, "fant ingen frame i vinduet"
        funnet = round(res[0]["time_s"] * FPS)
        assert abs(funnet - sant) <= 2, f"forankret til frame {funnet}, forventet ~{sant}"
        assert res[0]["score"] > 0.8
        # Poenget med hele øvelsen: vi havnet nærmere sannheten enn estimatet.
        assert abs(res[0]["time_s"] - sant / FPS) < abs(est - sant / FPS)
    finally:
        shutil.rmtree(tmp)


def test_uten_fasitfoto_brukes_estimatet():
    tmp = Path(tempfile.mkdtemp())
    try:
        video = tmp / "uten_foto.mp4"
        _make_video(video, 300)
        targets = [{"est_time_s": 4.0, "signature": None}]
        res = align_findings_in_video(video, targets, window_s=8.0, stride_frames=5)
        assert res[0] is not None
        assert res[0]["score"] is None, "skal markeres som uforankret"
        assert abs(res[0]["time_s"] - 4.0) < 1.5 / FPS
    finally:
        shutil.rmtree(tmp)


def test_flere_funn_i_samme_video():
    tmp = Path(tempfile.mkdtemp())
    try:
        video = tmp / "flere.mp4"
        _make_video(video, 600)
        sanne = [100, 300, 500]
        targets = []
        for s in sanne:
            targets.append({"est_time_s": s / FPS + 3.0,     # alle bommer med +3 s
                            "signature": signature(_distinct_frame(s))})
        res = align_findings_in_video(video, targets, window_s=6.0, stride_frames=1)
        assert len(res) == len(targets)
        for r, s in zip(res, sanne):
            assert r is not None
            assert abs(round(r["time_s"] * FPS) - s) <= 2, \
                f"forankret til {round(r['time_s'] * FPS)}, forventet ~{s}"
    finally:
        shutil.rmtree(tmp)


def test_ingen_targets():
    """Tom targets-liste skal returnere tom liste, ikke krasje på max() av
    ingenting eller lese gjennom hele videoen til ingen nytte."""
    tmp = Path(tempfile.mkdtemp())
    try:
        video = tmp / "tom.mp4"
        _make_video(video, 100)
        assert align_findings_in_video(video, [], 5.0, 5) == []
    finally:
        shutil.rmtree(tmp)


def test_estimat_utenfor_videoen():
    """Et grovt feil fartsestimat kan gi et tidspunkt etter videoens slutt.
    Da skal funnet returnere None (og falle tilbake til rapportfotoet), ikke
    plukke en tilfeldig frame."""
    tmp = Path(tempfile.mkdtemp())
    try:
        video = tmp / "kort.mp4"
        _make_video(video, 100)                       # 4 s
        targets = [{"est_time_s": 300.0, "signature": signature(_distinct_frame(50))}]
        assert align_findings_in_video(video, targets, window_s=5.0, stride_frames=1) == [None]
    finally:
        shutil.rmtree(tmp)


def test_video_som_ikke_kan_apnes():
    res = align_findings_in_video(Path("finnes-ikke.mp4"),
                                  [{"est_time_s": 1.0, "signature": None}], 5.0, 5)
    assert res == [None], "skal returnere None per funn, ikke kaste"


def test_uten_estimat_sokes_hele_videoen():
    """Adresser med flere rørstrekk har ikke noe gyldig tidsestimat. Da skal
    funn med rapportfoto søkes i hele videoen, og funn uten foto få None."""
    tmp = Path(tempfile.mkdtemp())
    try:
        video = tmp / "flere_strekk.mp4"
        _make_video(video, 500)
        sant = 450                                    # langt fra t = 0
        targets = [{"est_time_s": None, "signature": signature(_distinct_frame(sant))},
                   {"est_time_s": None, "signature": None}]
        res = align_findings_in_video(video, targets, window_s=5.0, stride_frames=1)
        assert res[0] is not None and abs(round(res[0]["time_s"] * FPS) - sant) <= 2
        assert res[1] is None, "uten foto og uten estimat skal det ikke velges en tilfeldig frame"
    finally:
        shutil.rmtree(tmp)


def _make_repeating_video(path, n_frames, repeats):
    """Video der frame `kilde` gjentas ved `mål` — som samme meterstand og
    likt rørbilde i to ulike strekk."""
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (320, 240))
    assert writer.isOpened()
    for i in range(n_frames):
        writer.write(_distinct_frame(repeats.get(i, i)))
    writer.release()


def test_flere_adskilte_kandidater():
    tmp = Path(tempfile.mkdtemp())
    try:
        video = tmp / "gjentatt.mp4"
        # Frame 100-104 vises igjen som 400-404 (12 s senere).
        _make_repeating_video(video, 500, {400 + k: 100 + k for k in range(5)})
        targets = [{"est_time_s": None, "signature": signature(_distinct_frame(102))}]
        res = align_findings_in_video(video, targets, window_s=5.0, stride_frames=1,
                                      top_k=3, min_separation_s=5.0)
        cands = res[0]["candidates"]
        assert 2 <= len(cands) <= 3
        frames = sorted(round(c["time_s"] * FPS) for c in cands[:2])
        assert abs(frames[0] - 102) <= 2 and abs(frames[1] - 402) <= 2, frames
        for a in cands:
            for b in cands:
                if a is not b:
                    assert abs(a["time_s"] - b["time_s"]) >= 5.0
        assert [c["score"] for c in cands] == sorted((c["score"] for c in cands), reverse=True)
        assert res[0]["score"] == cands[0]["score"] and res[0]["time_s"] == cands[0]["time_s"]
    finally:
        shutil.rmtree(tmp)


def test_top_k_maa_vaere_positiv():
    import pytest
    with pytest.raises(ValueError):
        align_findings_in_video(Path("finnes-ikke.mp4"), [], 5.0, 5, top_k=0)


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  OK  {t.__name__}")
    print(f"\n{len(tests)} forankringstester OK")
