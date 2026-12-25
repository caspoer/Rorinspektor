"""Tester for training/ml009_2_lokal_validering.py. Alle data er syntetiske.

Kjør fra repo-roten:  python -m pytest training/tests/test_ml009_2_lokal_validering.py -q

PDF-lesing (PyMuPDF), videoavspilling og tesseract finnes ikke i testmiljøet.
Stegene parse_reports og match_videos er derfor erstattet av ferdige filer, og
build_report_tk_candidates kjøres i prosessen med en falsk OCR. Verifisering,
manifest, lekkasjekontroll og stikkprøver kjører den ekte koden.

Oppsett: 16 rapporter med 6 funn hver. Per rapport: funn 0 uleselig OCR
(manuell kontroll), funn 1 feil meterstand (avvist), funn 2–4 godkjent,
funn 5 er ikke TK/RE. Alle funn har en strekkoverskrift.

ML-009 Final Validation: registeret over de 15 ugyldige kandidatene lages fra
en syntetisk gammel kø (egne bilder, ingen er like dagens videoframer), og en
forrige stikkprøve med to funn gis med --forrige-stikkprove.
"""
import contextlib
import csv
import hashlib
import io
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training"))

import ml009_2_lokal_validering as lv  # noqa: E402
import ml009_ugyldige_kandidater as uk  # noqa: E402
from build_report_tk_candidates import build  # noqa: E402
from kildelekkasje import split_for_group  # noqa: E402
from ml009_stikkprove import main as stikkprove_main  # noqa: E402
from video_identity import INVENTAR_KOLONNER, MAPPING_KOLONNER  # noqa: E402
from video_identity import main as video_identity_main  # noqa: E402

RAPPORTER, PER = 16, 6
SPLIT_FRO = 42
OCR: dict[str, float | None] = {}


def _ps_csv(path: Path, header, rows):
    lines = [",".join(f'"{h}"' for h in header)] + [",".join(f'"{r[h]}"' for h in header) for r in rows]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(("\ufeff" + "\r\n".join(lines) + "\r\n").encode("utf-8"))
    return path


def _bilde(path: Path, seed: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    img = cv2.resize(rng.integers(0, 255, size=(30, 40, 3), dtype=np.uint8), (320, 240),
                     interpolation=cv2.INTER_NEAREST)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    path.write_bytes(buf.tobytes())


def _adresse(a: int) -> str:
    return f"Prøvegata {a:02d}"


def _kode(a: int) -> str:
    return f"ZZ{9100 + a}"


GAMMEL_KO_FELTER = ["review_id", "inspection_group", "observation_bundle", "source_image", "source_path",
                    "report_code", "report_position_m", "reference_photo", "final_decision"]


def lag_gammel_ko(mappe: Path, antall: int = 15, bilde_seed=lambda i: 70000 + i, kode: str = "TK") -> Path:
    """Gammel TK-kø i formatet fra 17.12.2026 (RTK-xxxx, uten report_class)."""
    rader = []
    for i in range(antall):
        rid = f"RTK-{i + 1:04d}"
        navn = f"RPT-{i % 4 + 1:04d}__{rid}.jpg"
        _bilde(mappe / "images" / navn, bilde_seed(i))
        rader.append({"review_id": rid, "inspection_group": f"RPT-{i % 4 + 1:04d}",
                      "observation_bundle": f"RPT-{i % 4 + 1:04d}::{i}.00m", "source_image": navn,
                      "source_path": "", "report_code": kode, "report_position_m": f"{i}.00",
                      "reference_photo": "", "final_decision": "TKx1"})
    with (mappe / "report_tk_review_queue.csv").open("w", encoding="utf-8-sig", newline="") as h:
        w = csv.DictWriter(h, fieldnames=GAMMEL_KO_FELTER)
        w.writeheader()
        w.writerows(rader)
    return mappe


@pytest.fixture
def miljo(tmp_path, monkeypatch):
    OCR.clear()
    videoer = []
    for a in range(RAPPORTER):
        innhold = f"syntetisk video {a}".encode()
        vid = f"V-{a + 1:016X}"
        sti = tmp_path / "videoer" / f"{vid}.mp4"
        sti.parent.mkdir(parents=True, exist_ok=True)
        sti.write_bytes(innhold)
        navn = f"#{_kode(a)}_{_adresse(a)}.mp4"
        videoer.append({"VideoID": vid, "SHA256": hashlib.sha256(innhold).hexdigest().upper(),
                        "OriginalName": navn, "OriginalPath": str(tmp_path / "onedrive" / navn),
                        "PseudonymizedPath": str(sti), "Bytes": len(innhold)})
    mapping = _ps_csv(tmp_path / "data" / "video_mapping.local.csv", MAPPING_KOLONNER, videoer)
    inventar_rader = []
    for v in videoer:
        inventar_rader.append({"Name": Path(v["PseudonymizedPath"]).name, "Path": v["PseudonymizedPath"],
                               "Bytes": v["Bytes"], "SHA256": v["SHA256"]})
        inventar_rader.append({"Name": v["OriginalName"], "Path": v["OriginalPath"], "Bytes": v["Bytes"],
                               "SHA256": v["SHA256"]})
    inventar = _ps_csv(tmp_path / "data" / "video_inventory_sha256.csv", INVENTAR_KOLONNER, inventar_rader)
    unikt = _ps_csv(tmp_path / "data" / "video_inventory_unique.csv", INVENTAR_KOLONNER, inventar_rader[::2])
    rapporter = tmp_path / "pdf"
    rapporter.mkdir()
    for a in range(RAPPORTER):
        (rapporter / f"{_adresse(a)}.pdf").write_bytes(b"%PDF-1.4 syntetisk\n")
    kjente = tmp_path / "kjente_bilder"
    _bilde(kjente / "kjent.jpg", 99999)

    # Ferdige resultater for parse_reports og match_videos.
    funn = []
    for a in range(RAPPORTER):
        for k in range(PER):
            pos = 1.0 + k
            frame, foto = f"video_frames/{a}_{k}.jpg", f"images/{a}/p{a}_{k}.jpg"
            OCR[f"{a}_{k}.jpg"] = None if k == 0 else (pos + 3 if k == 1 else pos)
            v = videoer[a]
            funn.append({
                "address": _adresse(a), "kode": "DF" if k == 5 else "TK-PG", "posisjon_m": pos,
                "observasjon": "syntetisk", "image": foto, "video_frame": frame, "match_score": 0.8,
                "video_frame_time_s": 2.0 * k, "tidsestimat_metode": "lineaert_en_if", "if_markorer": 1,
                "video_valg": "eneste_video", "video_id": v["VideoID"], "video_sha256": v["SHA256"].lower(),
                "video_kobling_status": "entydig", "video_kobling_merknader": [],
                "video_frame_kandidater": [{"video_frame": frame, "score": 0.8, "time_s": 2.0 * k,
                                            "video_id": v["VideoID"], "video_sha256": v["SHA256"].lower()}],
                "strekk_overskrift": "Foto fra K1 til K2",
            })
    oppsummering = {"identitetskilde": "koblingstabell", "funn": len(funn), "rapporter": RAPPORTER,
                    "rapporter_uten_video": 0, "unike_videoer_i_koblingstabell": RAPPORTER,
                    "unike_videoer_koblet_til_rapport": RAPPORTER, "videoer_utilgjengelige": 0,
                    "funn_med_videoframe": len(funn), "videokobling": {"entydig": len(funn)},
                    "tvetydighetsarsaker": {}, "behandlingstid_s": 1.5}
    kall: list[str] = []
    hooks: dict = {}

    def falsk_kommando(argv, logg):
        skript = "pytest" if argv[0] == "-m" else Path(argv[0]).name
        kall.append(skript)
        if skript in hooks:
            return hooks[skript](argv, logg)
        ut = io.StringIO()
        with contextlib.redirect_stdout(ut):
            if skript == "video_identity.py":
                kode = video_identity_main(argv[1:])
            elif skript == "parse_reports.py":
                out = Path(argv[argv.index("--out") + 1])
                for i, f in enumerate(funn):
                    _bilde(out / f["image"], 500 + i)
                (out / "findings.json").write_text(json.dumps(
                    [{k: f[k] for k in ("address", "kode", "posisjon_m", "image")} for f in funn],
                    ensure_ascii=False), encoding="utf-8")
                kode = 0
            elif skript == "match_videos.py":
                out = Path(argv[argv.index("--out") + 1])
                for i, f in enumerate(funn):
                    _bilde(out / f["video_frame"], i)
                (out / "findings_with_video.json").write_text(json.dumps(funn, ensure_ascii=False),
                                                              encoding="utf-8")
                (out / "match_videos_oppsummering.json").write_text(json.dumps(hooks.get(
                    "oppsummering", oppsummering), ensure_ascii=False), encoding="utf-8")
                kode = 0
            elif skript == "build_report_tk_candidates.py":
                verdi = {argv[i]: argv[i + 1] for i in range(1, len(argv) - 1) if argv[i].startswith("--")}
                kjente_mapper = [Path(argv[i + 1]) for i in range(len(argv)) if argv[i] == "--known-images"]
                register = verdi.get("--ugyldige-kandidater") if not hooks.get("ignorer_register") else None
                build(Path(verdi["--parsed-dir"]), Path(verdi["--out"]), Path(verdi["--pseudonym-map"]),
                      kjente_mapper, None, 6, ocr_reader=lambda p: OCR.get(Path(p).name),
                      date_reader=hooks.get("date_reader", lambda p: "2026-01-01"),
                      require_video_identity="--krev-videoidentitet" in argv,
                      invalid_register=Path(register) if register else None)
                kode = 0
            elif skript == "ml009_stikkprove.py":
                kode = stikkprove_main(argv[1:])
            else:
                print("31 passed in 1.00s")
                kode = 0
        logg.write_text(ut.getvalue(), encoding="utf-8")
        return kode, ut.getvalue()

    monkeypatch.setattr(lv, "kjor_kommando", falsk_kommando)
    monkeypatch.setattr(lv, "finnes_modul", lambda navn: True)
    monkeypatch.setattr(lv, "tesseract_versjon", lambda: "5.3.0")
    frosset = _ps_csv(tmp_path / "frosset.csv", ["group", "split"],
                      [{"group": _kode(0), "split": split_for_group("RPT-0001", SPLIT_FRO)}])
    uk.registrer(lag_gammel_ko(tmp_path / "gammel_ko"), tmp_path / "arkiv_ugyldige")
    register = tmp_path / "arkiv_ugyldige" / uk.REGISTERFIL
    forrige = tmp_path / "forrige_stikkprove.csv"
    with forrige.open("w", encoding="utf-8-sig", newline="") as h:
        w = csv.DictWriter(h, fieldnames=["sample_id", "inspection_group", "report_code", "report_position_m",
                                          "riktig_sted"])
        w.writeheader()
        w.writerows([{"sample_id": "ML009-001", "inspection_group": "RPT-0001", "report_code": "TK-PG",
                      "report_position_m": "3.00", "riktig_sted": "ja"},
                     {"sample_id": "ML009-002", "inspection_group": "RPT-0002", "report_code": "TK-PG",
                      "report_position_m": "4.00", "riktig_sted": "nei"}])
    argv = ["kjor", "--koblingstabell", str(mapping), "--inventar", str(inventar), "--unikt-inventar", str(unikt),
            "--rapporter", str(rapporter), "--pseudonym-map", str(tmp_path / "data" / "rapporter.local.json"),
            "--known-images", str(kjente), "--forvent-unike", str(RAPPORTER), "--kilde", f"frosset={frosset}",
            "--split-fro", str(SPLIT_FRO), "--ugyldige-kandidater", str(register),
            "--forrige-stikkprove", str(forrige), "--kjor-tester", "--ut", str(tmp_path / "ut")]
    yield {"argv": argv, "ut": tmp_path / "ut", "kall": kall, "hooks": hooks, "rapporter": rapporter,
           "oppsummering": oppsummering, "tmp": tmp_path, "register": register, "forrige": forrige,
           "funn": funn}
    OCR.clear()


def _rapport(ut: Path, navn: str = lv.RAPPORT_JSON) -> dict:
    return json.loads((ut / navn).read_text(encoding="utf-8"))


def _fyll(sti: Path, svar) -> None:
    with sti.open(encoding="utf-8-sig", newline="") as h:
        rader = list(csv.DictReader(h))
    for i, r in enumerate(rader):
        r["riktig_sted"] = svar(i, r)
    with sti.open("w", encoding="utf-8-sig", newline="") as h:
        w = csv.DictWriter(h, fieldnames=list(rader[0]))
        w.writeheader()
        w.writerows(rader)


def test_kjor_gir_delbar_rapport_og_bestatte_porter(miljo, capsys):
    assert lv.main(miljo["argv"]) == 0, capsys.readouterr()
    ut = miljo["ut"]
    rapport = _rapport(ut)
    porter = {k: v["status"] for k, v in rapport["porter"].items()}
    venter = {"stikkprove_minst_24_vurdert", "minst_95_prosent_riktig_blant_godkjente"}
    assert {k for k, v in porter.items() if v == lv.VENTER} == venter
    assert all(v == lv.BESTATT for k, v in porter.items() if k not in venter), porter
    assert [s["steg"] for s in rapport["steg"]] == [
        "verifiser", "parse_reports", "match_videos", "rapporter_uten_video", "ko", "manifest", "kildelekkasje",
        "stikkprove_for", "alle_godkjente", "gjenbruk_ugyldige", "sporbarhet", "uavhengig_stikkprove", "tester"]
    assert all(s["status"] == "ok" for s in rapport["steg"])

    res = rapport["resultater"]
    tk = RAPPORTER * 5
    assert (res["tk_re_funn"], res["ocr_godkjente_kandidater"], res["avviste_meterstander"],
            res["uleselige_meterstander_til_manuell_kontroll"], res["datoavvik"]) == (
        tk, RAPPORTER * 3, RAPPORTER, RAPPORTER, 0)
    assert res["kandidater"]["TK"] == RAPPORTER * 3 and res["kandidater"]["uavklart_pending"] == RAPPORTER * 4
    assert res["per_inspeksjonsgruppe_i_koen"] == {"grupper": RAPPORTER, "rader_min": 3, "rader_median": 3,
                                                   "rader_maks": 3}
    assert res["rapportkoder_per_familie"] == {"TK": tk, "RE": 0, "RB": 0, "FS": 0}
    assert rapport["manifest"]["beslutninger"] == {"PENDING": RAPPORTER * 3}
    # Hver RPT-gruppe står både i køen og i manuell OCR-kontroll; bare RPT-0001 er koblet til den frosne gruppen.
    assert rapport["kildelekkasje"]["ok"] and rapport["kildelekkasje"]["komponenter_med_flere_grupper"] == 1
    assert rapport["kildelekkasje"]["komponenter_med_grupper_fra_flere_kilder"] == RAPPORTER
    assert rapport["verifisering"]["inventar"]["unike_videoer"] == RAPPORTER
    assert rapport["originaldata"]["ok"] and rapport["originaldata"]["filer"] > RAPPORTER * 2
    assert rapport["stikkprover"]["for_ocr"]["utvalg"] == 24
    uten = rapport["rapporter_uten_video"]
    assert (uten["rapporter"], uten["rapporter_uten_video"], uten["samsvar_med_match_videos"]) == (RAPPORTER, 0, True)
    alle = rapport["stikkprover"]["alle_ocr_godkjente"]
    assert alle["utvalgstype"] == "alle_ocr_godkjente" and alle["utvalg"] == alle["rader_i_koen"] == RAPPORTER * 3
    assert "for 48 av 48 rader" in rapport["porter"]["datokontroll"]["grunnlag"].replace("sammenlignet ", "")

    # ML-009 Final Validation
    assert res["per_klasse_og_inspeksjonsgruppe"]["RPT-0001"] == {"TK": 3, "RE": 0, "manuell_ocr": 1}
    assert len(res["per_klasse_og_inspeksjonsgruppe"]) == RAPPORTER
    assert res["ugyldige_ml009_kandidater"]["register_given"] is True
    assert res["ugyldige_ml009_kandidater"]["candidate_frames_blocked"] == 0
    gjenbruk = rapport["gjenbruk"]
    assert gjenbruk["kandidater_i_register"] == 15 and gjenbruk["arkiv"]["ok"]
    assert all(m["treff"] == 0 for m in gjenbruk["mapper"].values())
    sp = rapport["sporbarhet"]
    assert sp["rader_i_koen"] == sp["fullt_sporbare"] == RAPPORTER * 3
    assert sp["manuell_ocr_rader_utenfor_kontrollen"] == RAPPORTER
    spor = _les_rader(ut / lv.MAPPER["sporbarhet"] / "sporbarhet.csv")
    assert len(spor) == RAPPORTER * 3 and all(r["sporbar"] == "ja" and len(r["source_image_sha256"]) == 64
                                              for r in spor)
    assert {r["report_segment"] for r in spor} == {"S1"}
    u = rapport["uavhengighet"]
    assert (u["tidligere_funn"], u["tidligere_funn_gjenfunnet"], u["overlapp_med_ny_stikkprove"]) == (2, 2, 0)
    assert rapport["stikkprover"]["for_ocr"]["utelatt_fra_tidligere_stikkprover"] == 2
    for navn in ("ugyldige_kandidater_registrert", "ingen_gjenbruk_av_ugyldige_kandidater",
                 "kontroll_mot_treningsbilder", "ny_uavhengig_stikkprove", "full_sporbarhet"):
        assert porter[navn] == lv.BESTATT, navn
    assert rapport["parametre"]["testmapper"] == list(lv.TESTMAPPER)

    # Delbar: ingen adresser, inspeksjonskoder, originalnavn eller stier.
    for navn in (lv.RAPPORT_JSON, lv.RAPPORT_MD):
        tekst = (ut / navn).read_text(encoding="utf-8")
        for forbudt in ("Prøvegata", "ZZ91", str(miljo["tmp"])):
            assert forbudt not in tekst, (navn, forbudt)
    assert not list(ut.glob("valideringsrapport*.local.*"))
    assert all(p.name.endswith(".local.log") for p in (ut / "logger").iterdir())


def _les_rader(sti: Path) -> list[dict]:
    with sti.open(encoding="utf-8-sig", newline="") as h:
        return list(csv.DictReader(h))


def _vurder(ut: Path, feil_i_alle: int = 0) -> None:
    """Fyll ut begge filene konsekvent: feil_i_alle rader i køen er feil, i begge filene."""
    alle_csv = ut / lv.MAPPER["alle_godkjente"] / "stikkprove.csv"
    feil = {(r["report_group"], r["report_finding_index"]) for r in _les_rader(alle_csv)[:feil_i_alle]}
    svar = {"godkjent": "ja", "avvist": "nei", "manuell_ocr": "uklart", "ikke_tk_re": "ja"}
    _fyll(ut / lv.MAPPER["stikkprove_for"] / "stikkprove.csv",
          lambda i, r: "nei" if (r["inspection_group"], r["report_finding_index"]) in feil
          else svar[r["ocr_utfall"].split(":")[0]])
    _fyll(alle_csv, lambda i, r: "nei" if (r["report_group"], r["report_finding_index"]) in feil else "ja")


def _evaluer(ut: Path, *ekstra: str) -> tuple[int, dict]:
    for p in ut.glob("valideringsrapport_endelig*"):
        p.unlink()
    kode = lv.main(["evaluer", "--ut", str(ut), *ekstra])
    return kode, _rapport(ut, "valideringsrapport_endelig.json")


def test_evaluer_avgjor_stikkprovekravene(miljo, capsys):
    assert lv.main(miljo["argv"]) == 0
    ut = miljo["ut"]
    _vurder(ut)
    kode, endelig = _evaluer(ut, "--tidligere-treffprosent", "58.3")
    assert kode == 0, capsys.readouterr()
    assert endelig["porter"]["stikkprove_minst_24_vurdert"]["status"] == lv.BESTATT
    port = endelig["porter"]["minst_95_prosent_riktig_blant_godkjente"]
    assert port["status"] == lv.BESTATT and "48 av 48" in port["grunnlag"] and "73" in port["grunnlag"]
    ev = endelig["evaluering"]
    assert ev["dekning_av_koen"]["ok"] and ev["samsvar_mellom_utvalgene"]["ulike_svar"] == 0
    assert ev["samsvar_mellom_utvalgene"]["sammenlignet"] > 0
    assert ev["alle_ocr_godkjente"]["statistisk_dokumentert_95_prosent"] is False
    assert ev["nye_vurderte_funn"]["for_ocr"] == 24
    tp = ev["treffprosent"]
    assert tp["etter_ocr"] == 1.0 and tp["tidligere_oppgitt"] == pytest.approx(0.583)
    assert tp["for_ocr_tk_re"] < 1.0
    sml = ev["sammenligning_med_tidligere"]
    assert sml["tidligere_prosent"] == 58.3 and sml["etter_ocr_prosent"] == 100.0
    assert sml["endring_etter_ocr_prosentpoeng"] == pytest.approx(41.7)
    assert sml["endring_for_ocr_prosentpoeng"] == pytest.approx(round(tp["for_ocr_alle"] * 100 - 58.3, 1))
    assert "Prøvegata" not in (ut / "valideringsrapport_endelig.md").read_text(encoding="utf-8")

    # 48 rader tåler 2 feil; 3 gir under 95 %.
    _vurder(ut, feil_i_alle=2)
    assert _evaluer(ut)[1]["porter"]["minst_95_prosent_riktig_blant_godkjente"]["status"] == lv.BESTATT
    _vurder(ut, feil_i_alle=3)
    kode, endelig = _evaluer(ut)
    assert kode == 1
    assert endelig["porter"]["minst_95_prosent_riktig_blant_godkjente"]["status"] == lv.IKKE_BESTATT
    capsys.readouterr()


def test_ulikt_svar_for_samme_funn_konkluderer_ikke(miljo, capsys):
    assert lv.main(miljo["argv"]) == 0
    ut = miljo["ut"]
    _vurder(ut)
    for_csv = ut / lv.MAPPER["stikkprove_for"] / "stikkprove.csv"
    forste = next(r["sample_id"] for r in _les_rader(for_csv) if r["ocr_utfall"] == "godkjent")
    _fyll(for_csv, lambda i, r: "uklart" if r["sample_id"] == forste else r["riktig_sted"])
    kode, endelig = _evaluer(ut)
    port = endelig["porter"]["minst_95_prosent_riktig_blant_godkjente"]
    assert kode == 1 and port["status"] == lv.IKKE_KONKLUDERT and forste in port["grunnlag"]
    capsys.readouterr()


def test_gjennomgang_som_ikke_dekker_koen_bestaar_ikke(miljo, capsys):
    assert lv.main(miljo["argv"]) == 0
    ut = miljo["ut"]
    _vurder(ut)
    alle_csv = ut / lv.MAPPER["alle_godkjente"] / "stikkprove.csv"
    rader = _les_rader(alle_csv)[1:]
    for r in rader:
        r["rader_i_koen"] = str(len(rader))  # også telleren endret: køen avslører det likevel
    with alle_csv.open("w", encoding="utf-8-sig", newline="") as h:
        w = csv.DictWriter(h, fieldnames=list(rader[0]))
        w.writeheader()
        w.writerows(rader)
    kode, endelig = _evaluer(ut)
    port = endelig["porter"]["minst_95_prosent_riktig_blant_godkjente"]
    assert kode == 1 and port["status"] == lv.IKKE_BESTATT and "1 rader mangler" in port["grunnlag"]
    capsys.readouterr()


def test_godkjente_lager_gjennomgangen_for_en_eldre_kjoring(miljo, capsys):
    assert lv.main(miljo["argv"]) == 0
    ut = miljo["ut"]
    mappe = ut / lv.MAPPER["alle_godkjente"]
    for p in sorted(mappe.rglob("*"), reverse=True):  # syntetiske testdata: etterlign en eldre kjøring
        p.rmdir() if p.is_dir() else p.unlink()
    mappe.rmdir()
    assert lv.main(["evaluer", "--ut", str(ut)]) == 2
    assert "godkjente --ut" in capsys.readouterr().err
    forrige = ut / lv.MAPPER["stikkprove_for"] / "stikkprove.csv"
    assert lv.main(["godkjente", "--ut", str(ut), "--forrige-stikkprove", str(forrige)]) == 0
    rader = _les_rader(mappe / "stikkprove.csv")
    assert len(rader) == RAPPORTER * 3
    godkjent_for = sum(1 for r in _les_rader(forrige) if r["ocr_utfall"] == "godkjent")
    assert sum(r["var_i_tidligere_stikkprove"] == "ja" for r in rader) == godkjent_for
    # Nekter å overskrive en gjennomgang som allerede finnes.
    assert lv.main(["godkjente", "--ut", str(ut)]) == 2
    capsys.readouterr()


@pytest.mark.parametrize(("ocr_port", "status"), [
    ({"date_check": False}, lv.IKKE_BESTATT),
    ({"date_check": True}, lv.IKKE_KONKLUDERT),
    ({"date_check": True, "date_compared_in_queue": {"sammenlignet": 9, "mangler_rapportfoto": 2,
                                                       "mangler_videoframe": 1, "av": 0}}, lv.IKKE_KONKLUDERT),
    ({"date_check": True, "date_compared_in_queue": {"sammenlignet": 12, "mangler_rapportfoto": 0,
                                                       "mangler_videoframe": 0, "av": 0}}, lv.BESTATT),
])
def test_datoporten_krever_at_datoen_faktisk_ble_sammenlignet(ocr_port, status):
    assert lv._datoport(ocr_port)[0] == status


def test_uleselig_dato_i_videoframen_gir_ikke_konkludert_datoport(miljo, capsys):
    miljo["hooks"]["date_reader"] = lambda p: None if "video_frames" in str(p) else "2026-01-01"
    assert lv.main(miljo["argv"]) == 1
    port = _rapport(miljo["ut"])["porter"]["datokontroll"]
    assert port["status"] == lv.IKKE_KONKLUDERT
    assert "sammenlignet for 0 av 48" in port["grunnlag"] and "i videoframe 48" in port["grunnlag"]
    capsys.readouterr()


def test_forhandssjekk_uten_tesseract_kjorer_ingenting(miljo, monkeypatch, capsys):
    monkeypatch.setattr(lv, "tesseract_versjon", lambda: "FEIL: tesseract mangler")
    assert lv.main(miljo["argv"]) == 2
    assert miljo["kall"] == [] and not miljo["ut"].exists()
    assert "tesseract" in capsys.readouterr().out


def test_ut_i_arbeidstreet_nektes(miljo, capsys):
    argv = list(miljo["argv"])
    ut = ROOT / "ml009_2_test_ut_skal_ikke_lages"
    argv[argv.index("--ut") + 1] = str(ut)
    assert lv.main(argv) == 2
    assert not ut.exists() and miljo["kall"] == []
    assert "git-arbeidstreet" in capsys.readouterr().out


def test_lekkasje_mot_frosset_split_gir_ikke_bestatt(miljo, capsys):
    argv = list(miljo["argv"])
    annen = next(s for s in ("train", "val", "test") if s != split_for_group("RPT-0001", SPLIT_FRO))
    frosset = _ps_csv(miljo["tmp"] / "frosset_annen.csv", ["group", "split"], [{"group": _kode(0), "split": annen}])
    argv[argv.index(next(a for a in argv if a.startswith("frosset=")))] = f"frosset={frosset}"
    assert lv.main(argv) == 1
    rapport = _rapport(miljo["ut"])
    assert rapport["porter"]["ingen_lekkasje_mellom_splitter"]["status"] == lv.IKKE_BESTATT
    assert rapport["kildelekkasje"]["lekkasje"]["komponenter"] == 1
    lekk = (miljo["ut"] / lv.MAPPER["kildelekkasje"] / "lekkasjer.local.csv").read_text(encoding="utf-8-sig")
    assert _kode(0) in lekk and "RPT-0001" in lekk
    capsys.readouterr()


def test_uten_split_fro_konkluderer_ikke_lekkasjeporten(miljo, capsys):
    argv = list(miljo["argv"])
    i = argv.index("--split-fro")
    del argv[i:i + 2]
    assert lv.main(argv) == 1
    port = _rapport(miljo["ut"])["porter"]["ingen_lekkasje_mellom_splitter"]
    assert port["status"] == lv.IKKE_KONKLUDERT and "--split-fro" in port["grunnlag"]
    capsys.readouterr()


def test_krevd_kilde_som_ikke_er_gitt_stopper_for_kjoring(miljo, capsys):
    argv = [*miljo["argv"], "--krev-kilde", "zapit"]
    assert lv.main(argv) == 2
    assert miljo["kall"] == [] and not miljo["ut"].exists()
    assert "--krev-kilde zapit er ikke gitt som --kilde" in capsys.readouterr().out


def test_krevd_kilde_uten_grupper_gir_ikke_bestatt_lekkasjeport(miljo, capsys):
    tom = _ps_csv(miljo["tmp"] / "zapit_tom.csv", ["review_id", "inspection_group"], [])
    argv = [*miljo["argv"], "--kilde", f"zapit={tom}", "--krev-kilde", "zapit", "--krev-kilde", "frosset"]
    assert lv.main(argv) == 1
    rapport = _rapport(miljo["ut"])
    port = rapport["porter"]["ingen_lekkasje_mellom_splitter"]
    assert port["status"] == lv.IKKE_BESTATT and "zapit" in port["grunnlag"]
    assert rapport["kildelekkasje"]["krevde_kilder"]["uten_grupper"] == ["zapit"]
    assert rapport["parametre"]["krevde_kilder"] == ["frosset", "zapit"]
    capsys.readouterr()


def test_ukjent_videoid_i_ekstra_kilde_gir_ikke_bestatt_lekkasjeport(miljo, capsys):
    """En VideoID som ikke står i koblingstabellen, kan ikke kobles til samme video i
    andre kilder. Porten skal ikke bestå, selv om ingen lekkasje er funnet."""
    batch = _ps_csv(miljo["tmp"] / "videobatch_ukjent.csv", ["media_id", "group_id"],
                    [{"media_id": "V-00000000000000FF", "group_id": "G-00000000000000FF"}])
    argv = [*miljo["argv"], "--kilde", f"videobatch={batch}"]
    assert lv.main(argv) == 1
    rapport = _rapport(miljo["ut"])
    port = rapport["porter"]["ingen_lekkasje_mellom_splitter"]
    assert port["status"] == lv.IKKE_BESTATT and "VideoID" in port["grunnlag"]
    assert rapport["kildelekkasje"]["videoid_ukjent_i_koblingstabell"] == 1
    assert rapport["kildelekkasje"]["lekkasje"]["komponenter"] == 0
    capsys.readouterr()


def test_endret_originaldata_oppdages(miljo, capsys):
    pdf = next(miljo["rapporter"].glob("*.pdf"))
    original = lv.kjor_kommando

    def endre_og_kjor(argv, logg):
        miljo["hooks"].pop("parse_reports.py")
        with pdf.open("ab") as h:
            h.write(b"% endret\n")
        return original(argv, logg)

    miljo["hooks"]["parse_reports.py"] = endre_og_kjor
    assert lv.main(miljo["argv"]) == 1
    rapport = _rapport(miljo["ut"])
    assert rapport["porter"]["originaldata_uendret"]["status"] == lv.IKKE_BESTATT
    assert rapport["originaldata"]["endret"] == 1
    capsys.readouterr()


def test_adresse_i_rapporten_gjor_den_lokal(miljo, capsys):
    lekk = dict(miljo["oppsummering"], tvetydighetsarsaker={_adresse(3): 1})
    miljo["hooks"]["oppsummering"] = lekk
    assert lv.main(miljo["argv"]) == 1
    ut = miljo["ut"]
    assert not (ut / lv.RAPPORT_JSON).exists() and not (ut / lv.RAPPORT_MD).exists()
    rapport = _rapport(ut, "valideringsrapport.local.json")
    assert rapport["porter"]["ingen_kundeopplysninger_i_rapporten"]["status"] == lv.IKKE_BESTATT
    capsys.readouterr()


def test_feilende_steg_hopper_over_avhengige_steg(miljo, capsys):
    miljo["hooks"]["parse_reports.py"] = lambda argv, logg: (logg.write_text("feil", encoding="utf-8"), (2, ""))[1]
    assert lv.main(miljo["argv"]) == 1
    status = {s["steg"]: s["status"] for s in _rapport(miljo["ut"])["steg"]}
    assert status["parse_reports"] == "feil"
    for steg in ("match_videos", "rapporter_uten_video", "ko", "manifest", "kildelekkasje", "stikkprove_for",
                 "alle_godkjente"):
        assert status[steg] == "hoppet_over"
    assert "build_report_tk_candidates.py" not in miljo["kall"]
    capsys.readouterr()


def test_diagnosen_varsler_naar_den_ikke_stemmer_med_match_videos(miljo, capsys):
    miljo["hooks"]["oppsummering"] = dict(miljo["oppsummering"], rapporter_uten_video=1)
    lv.main(miljo["argv"])
    uten = _rapport(miljo["ut"])["rapporter_uten_video"]
    assert uten["rapporter_uten_video"] == 0 and uten["samsvar_med_match_videos"] is False
    capsys.readouterr()


# --- ML-009 Final Validation: ugyldige kandidater, sporbarhet, uavhengighet, treningsbilder ---------

def _bytt_arg(argv: list[str], flagg: str, verdi: str | None) -> list[str]:
    """Bytt verdien til flagg, eller fjern flagget (verdi None)."""
    argv = list(argv)
    i = argv.index(flagg)
    if verdi is None:
        del argv[i:i + 2]
    else:
        argv[i + 1] = verdi
    return argv


def _register_med_dagens_ramme(miljo, funnindeks: int) -> Path:
    """Register der RTK-0001 er byte-lik videoframen til funn nr. funnindeks (som OCR godkjenner)."""
    tmp = miljo["tmp"]
    gammel = lag_gammel_ko(tmp / "gammel_ko_treff", bilde_seed=lambda i: funnindeks if i == 0 else 80000 + i)
    uk.registrer(gammel, tmp / "arkiv_treff")
    return tmp / "arkiv_treff" / uk.REGISTERFIL


def test_ugyldig_kandidat_blokkeres_og_porten_bestaar(miljo, capsys):
    # Funn 2 i rapport 2 (indeks 14) er OCR-godkjent; den gamle køen har samme bilde.
    argv = _bytt_arg(miljo["argv"], "--ugyldige-kandidater", str(_register_med_dagens_ramme(miljo, 2 * PER + 2)))
    assert lv.main(argv) == 0, capsys.readouterr()
    rapport = _rapport(miljo["ut"])
    res = rapport["resultater"]
    assert res["ocr_godkjente_kandidater"] == RAPPORTER * 3 - 1
    assert res["alle_utelatte_per_arsak"]["hoppet_over_ugyldig_ml009_kandidat"] == 1
    assert res["ugyldige_ml009_kandidater"]["candidate_frames_blocked"] == 1
    assert rapport["porter"]["ingen_gjenbruk_av_ugyldige_kandidater"]["status"] == lv.BESTATT
    assert rapport["porter"]["avstemming_ko"]["status"] == lv.BESTATT
    assert "blokkerte 1 kandidatbilder (1 funn utelatt)" in \
        rapport["porter"]["ingen_gjenbruk_av_ugyldige_kandidater"]["grunnlag"]
    capsys.readouterr()


def test_gjenbruk_i_koen_gir_ikke_bestatt(miljo, capsys):
    """Bygges køen uten sperren, finner gjenbrukskontrollen bildet likevel."""
    argv = _bytt_arg(miljo["argv"], "--ugyldige-kandidater", str(_register_med_dagens_ramme(miljo, 2 * PER + 2)))
    miljo["hooks"]["ignorer_register"] = True
    assert lv.main(argv) == 1
    rapport = _rapport(miljo["ut"])
    porter = rapport["porter"]
    assert porter["ingen_gjenbruk_av_ugyldige_kandidater"]["status"] == lv.IKKE_BESTATT
    assert porter["ugyldige_kandidater_registrert"]["status"] == lv.IKKE_BESTATT
    assert "samme register: False" in porter["ugyldige_kandidater_registrert"]["grunnlag"]
    m = rapport["gjenbruk"]["mapper"]
    assert m["ko"]["treff"] == 1 and m["alle_godkjente"]["treff"] == 1
    assert m["ko"]["treff_detaljer"][0]["ugyldig_review_id"] == "RTK-0001"
    capsys.readouterr()


def test_uten_register_konkluderer_ikke(miljo, capsys):
    assert lv.main(_bytt_arg(miljo["argv"], "--ugyldige-kandidater", None)) == 1
    rapport = _rapport(miljo["ut"])
    for navn in ("ugyldige_kandidater_registrert", "ingen_gjenbruk_av_ugyldige_kandidater"):
        assert rapport["porter"][navn]["status"] == lv.IKKE_KONKLUDERT, navn
    assert "gjenbruk_ugyldige" not in [s["steg"] for s in rapport["steg"]]
    capsys.readouterr()


def test_endret_arkiv_stopper_forhandssjekken(miljo, capsys):
    with next((miljo["register"].parent / "ko" / "images").iterdir()).open("ab") as h:
        h.write(b"x")
    assert lv.main(miljo["argv"]) == 2
    assert miljo["kall"] == [] and not miljo["ut"].exists()
    assert "--ugyldige-kandidater" in capsys.readouterr().out


def test_manglende_strekk_gir_ikke_full_sporbarhet(miljo, capsys):
    for f in miljo["funn"]:
        if f["address"] == _adresse(3):
            f["strekk_overskrift"] = None
    assert lv.main(miljo["argv"]) == 1
    rapport = _rapport(miljo["ut"])
    port = rapport["porter"]["full_sporbarhet"]
    assert port["status"] == lv.IKKE_BESTATT and f"{RAPPORTER * 3 - 3} av {RAPPORTER * 3}" in port["grunnlag"]
    assert rapport["sporbarhet"]["mangler_per_felt"] == {"report_segment": 3}
    capsys.readouterr()


def test_forrige_stikkprove_som_ikke_gjenfinnes_konkluderer_ikke(miljo, capsys):
    ukjent = miljo["tmp"] / "forrige_ukjent.csv"
    tekst = miljo["forrige"].read_text(encoding="utf-8-sig").replace("RPT-0002", "RPT-0999")
    ukjent.write_text(tekst, encoding="utf-8-sig")
    assert lv.main(_bytt_arg(miljo["argv"], "--forrige-stikkprove", str(ukjent))) == 1
    rapport = _rapport(miljo["ut"])
    port = rapport["porter"]["ny_uavhengig_stikkprove"]
    assert port["status"] == lv.IKKE_KONKLUDERT and "1 av 2" in port["grunnlag"]
    capsys.readouterr()


def test_uten_forrige_stikkprove_eller_kjente_bilder_konkluderer_ikke(miljo, capsys):
    argv = _bytt_arg(_bytt_arg(miljo["argv"], "--forrige-stikkprove", None), "--known-images", None)
    assert lv.main(argv) == 1
    porter = _rapport(miljo["ut"])["porter"]
    assert porter["ny_uavhengig_stikkprove"]["status"] == lv.IKKE_KONKLUDERT
    assert porter["kontroll_mot_treningsbilder"]["status"] == lv.IKKE_KONKLUDERT
    capsys.readouterr()


def _korad(**endre) -> dict:
    rad = {"review_id": "RTK-0001", "report_class": "TK", "inspection_group": "RPT-0001", "report_group": "RPT-0001",
           "report_finding_index": "0", "report_segment": "S1", "report_code": "TK-PG", "report_position_m": "3.00",
           "video_id": "V-0000000000000001", "video_sha256": "ab" * 32, "video_link_status": "entydig",
           "video_time_s": "4.0", "ocr_video_position_m": "3.20", "ocr_date_check": "sammenlignet",
           "source_image": "b.jpg", "reference_photo": ""}
    rad.update(endre)
    return rad


@pytest.mark.parametrize(("endre", "mangler", "avvik"), [
    ({}, "", ""),
    ({"report_code": "TK2-PG"}, "", "kode_avviker_fra_rapportfunnet"),
    ({"report_position_m": "3.50", "ocr_video_position_m": "3.50"}, "", "posisjon_avviker_fra_rapportfunnet"),
    ({"report_finding_index": "7"}, "", "funnindeks_finnes_ikke"),
    ({"video_sha256": "cd" * 32}, "", "video_sha256_avviker_fra_koblingstabellen"),
    ({"video_id": "V-0000000000000009"}, "",
     "video_ikke_blant_funnets_kandidater;video_id_ukjent_i_koblingstabellen"),
    ({"ocr_video_position_m": "3.60"}, "", "meterstand_utenfor_toleranse"),
    ({"report_segment": ""}, "report_segment", "strekk_avviker_fra_rapportfunnet"),
    ({"video_time_s": "", "source_image": "finnes_ikke.jpg"}, "video_time_s;bildefil", ""),
])
def test_sporbarhet_for_rad(tmp_path, endre, mangler, avvik):
    _bilde(tmp_path / "b.jpg", 1)
    funn = [{"kode": "TK-PG", "posisjon_m": 3.0, "strekk_overskrift": "Foto fra K1 til K2",
             "video_id": "V-0000000000000001",
             "video_frame_kandidater": [{"video_id": "V-0000000000000001"}]}]
    ut = lv.sporbarhet_for_rad(_korad(**endre), funn, {"V-0000000000000001": ("ab" * 32).upper()}, tmp_path, 0.5)
    assert (ut["mangler"], ut["avvik"]) == (mangler, avvik)
    assert ut["sporbar"] == ("ja" if not mangler and not avvik else "nei")
    if not mangler:
        assert ut["source_image_sha256"] == hashlib.sha256((tmp_path / "b.jpg").read_bytes()).hexdigest().upper()
