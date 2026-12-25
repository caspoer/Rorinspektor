"""Tester for training/kildelekkasje.py (ML-009.2). Alle data er syntetiske.

Kjør fra repo-roten:  python -m pytest training/tests/test_kildelekkasje.py -q

Inspeksjonskodene (ZZ9001 …), G- og RPT-gruppene og VideoID-ene er oppdiktet.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kildelekkasje import KildeFeil, kontroller_kilder, main, split_for_group  # noqa: E402
from test_video_identity import ps_csv, rad, sha, vid  # noqa: E402
from video_identity import MAPPING_KOLONNER, les_koblingstabell  # noqa: E402


def koblingstabell(tmp_path: Path):
    rader = [
        rad(1, "#ZZ9001_Diktveien 1, Teststed_Strekk A.mp4"),
        rad(2, "#ZZ9001_Diktveien 1, Teststed_Strekk B.mp4"),
        rad(3, "#ZZ9002_Annenvei 2, Teststed.mp4"),
        rad(4, "#ZZ9003_Tredjevei 3, Teststed.mp4"),
    ]
    return les_koblingstabell(ps_csv(tmp_path / "video_mapping.local.csv", MAPPING_KOLONNER, rader))


def frosset(tmp_path: Path, rader):
    return ps_csv(tmp_path / "frosset.csv", ["group", "split", "tk_boxes"],
                  [{"group": g, "split": s, "tk_boxes": 1} for g, s in rader])


def rapportko(tmp_path: Path, rader, navn="report_tk_review_queue.csv"):
    """Rader: (inspection_group, video_id, video_sha256)."""
    felt = ["review_id", "inspection_group", "report_group", "video_id", "video_sha256"]
    return ps_csv(tmp_path / navn, felt, [
        {"review_id": f"RTK-{i:04d}", "inspection_group": g, "report_group": g, "video_id": v, "video_sha256": s}
        for i, (g, v, s) in enumerate(rader, 1)])


def fro_der(gruppe: str, ikke: str) -> int:
    """Første frø der gruppen ikke får splitten `ikke` (deterministisk)."""
    return next(f for f in range(1000) if split_for_group(gruppe, f) != ikke)


def test_split_formel_er_lik_serverens():
    pytest.importorskip("PIL")
    sys.path.insert(0, str(ROOT / "server"))
    from dataset_preparation import split_for_group as server_split
    for seed in (0, 42, 20261217):
        for i in range(300):
            for gruppe in (f"ZZ{i:04d}", f"RPT-{i:04d}", f"G-{i:016X}"):
                assert split_for_group(gruppe, seed) == server_split(gruppe, seed)


def test_samme_inspeksjon_i_to_kilder_med_ulik_split_er_lekkasje(tmp_path):
    """Eldre datasett bruker inspeksjonskoden som gruppe; rapportkøen bruker RPT.
    Rapportens video har koden i originalnavnet, så de er samme inspeksjon."""
    tabell = koblingstabell(tmp_path)
    fro = fro_der("RPT-0001", ikke="train")
    a = frosset(tmp_path, [("ZZ9001", "train")])
    b = rapportko(tmp_path, [("RPT-0001", vid(2), "")])
    opp, detaljer = kontroller_kilder([("frosset", a), ("rapportko", b)], tabell, fro)
    assert not opp["ok"]
    assert opp["lekkasje"]["komponenter"] == 1
    assert opp["lekkasje"]["grupper"] == 2
    assert opp["lekkasje"]["rader_per_kilde"] == {"frosset": 1, "rapportko": 1}
    assert opp["komponenter_med_grupper_fra_flere_kilder"] == 1
    komp = {r["gruppe"]: r for r in detaljer}
    assert komp["ZZ9001"]["komponent"] == komp["RPT-0001"]["komponent"]
    assert komp["ZZ9001"]["splitkilde"] == "faktisk" and komp["RPT-0001"]["splitkilde"] == "forventet"
    assert {komp["ZZ9001"]["lekkasje"], komp["RPT-0001"]["lekkasje"]} == {"ja"}
    # Oppsummeringen kan deles: ingen gruppenavn, koder eller VideoID-er.
    tekst = json.dumps(opp, ensure_ascii=False)
    for navn in ("ZZ9001", "RPT-0001", vid(2), "Diktveien"):
        assert navn not in tekst


def test_uten_koblingstabell_finnes_ikke_koblingen_via_originalnavn(tmp_path):
    fro = fro_der("RPT-0001", ikke="train")
    a = frosset(tmp_path, [("ZZ9001", "train")])
    b = rapportko(tmp_path, [("RPT-0001", vid(2), "")])
    opp, _ = kontroller_kilder([("frosset", a), ("rapportko", b)], None, fro)
    assert opp["lekkasje"]["komponenter"] == 0
    assert opp["koblingstabell"] == {"brukt": False, "videoer": 0}


def test_g_gruppe_og_rpt_som_deler_video_slaas_sammen(tmp_path):
    """review_inventory.csv fra pseudonymize_zapit_media.py: media_id = VideoID."""
    tabell = koblingstabell(tmp_path)
    inventar = ps_csv(tmp_path / "review_inventory.csv", ["media_id", "group_id", "path", "bytes", "status"],
                      [{"media_id": vid(3), "group_id": "G-00000000000000AA", "path": f"{vid(3)}.mp4",
                        "bytes": 1, "status": "UNREVIEWED"}])
    ko = rapportko(tmp_path, [("RPT-0007", "", sha(3).lower())])
    opp, detaljer = kontroller_kilder([("videobatch", inventar), ("rapportko", ko)], tabell, fro=42)
    komp = {r["gruppe"]: r["komponent"] for r in detaljer}
    assert komp["G-00000000000000AA"] == komp["RPT-0007"]
    assert opp["komponenter_sammenkoblet_via"]["video"] == 1
    if split_for_group("G-00000000000000AA", 42) != split_for_group("RPT-0007", 42):
        assert not opp["ok"]


def test_ingen_lekkasje_naar_komponenten_har_en_split(tmp_path):
    tabell = koblingstabell(tmp_path)
    a = frosset(tmp_path, [("ZZ9001", "val"), ("ZZ9002", "train")])
    b = ps_csv(tmp_path / "split_manifest.csv", ["image", "sha256", "group", "split"], [
        {"image": "images/val/a.jpg", "sha256": "a" * 64, "group": "RPT-0001", "split": "val"},
    ])
    c = rapportko(tmp_path, [("RPT-0001", vid(1), sha(1))])
    opp, _ = kontroller_kilder([("frosset", a), ("datasett", b), ("rapportko", c)], tabell)
    assert opp["ok"], opp
    assert opp["grupper_uten_split"] == 0
    assert opp["grupper_med_faktisk_split"] == 3


def test_uten_fro_og_uten_split_konkluderer_ikke(tmp_path):
    ko = rapportko(tmp_path, [("RPT-0001", vid(1), ""), ("RPT-0002", vid(4), "")])
    opp, _ = kontroller_kilder([("rapportko", ko)], koblingstabell(tmp_path), None)
    assert not opp["ok"]
    assert opp["grupper_uten_split"] == 2
    assert opp["lekkasje"]["komponenter"] == 0


def test_samme_gruppe_i_to_faktiske_splitter(tmp_path):
    a = frosset(tmp_path, [("ZZ9002", "train"), ("ZZ9002", "test")])
    opp, _ = kontroller_kilder([("frosset", a)])
    assert not opp["ok"]
    assert opp["grupper_i_flere_faktiske_splitter"] == 1
    assert opp["lekkasje"]["splittkombinasjoner"] == {"train+test": 1}


def test_samme_bilde_i_to_grupper_kobler_dem(tmp_path):
    bilde = "b" * 64
    a = ps_csv(tmp_path / "split_a.csv", ["image", "sha256", "group", "split"],
               [{"image": "x.jpg", "sha256": bilde, "group": "G-1", "split": "train"}])
    b = ps_csv(tmp_path / "split_b.csv", ["image", "sha256", "group", "split"],
               [{"image": "y.jpg", "sha256": bilde.upper(), "group": "RPT-0009", "split": "test"}])
    opp, _ = kontroller_kilder([("a", a), ("b", b)])
    assert opp["lekkasje"]["komponenter"] == 1
    assert opp["komponenter_sammenkoblet_via"] == {"bilde": 1}


def test_semikolon_csv_fra_excel_og_flere_kandidatvideoer(tmp_path):
    tabell = koblingstabell(tmp_path)
    manuell = ps_csv(tmp_path / "manual_ocr_check.csv", ["review_id", "inspection_group", "candidate_video_ids"],
                     [{"review_id": "MOCR-0001", "inspection_group": "RPT-0003",
                       "candidate_video_ids": f"{vid(3)};{vid(4)}"}], sep=";")
    a = frosset(tmp_path, [("ZZ9002", "train"), ("ZZ9003", "test")])
    opp, detaljer = kontroller_kilder([("manuell", manuell), ("frosset", a)], tabell, fro=1)
    komp = {r["gruppe"]: r["komponent"] for r in detaljer}
    assert komp["RPT-0003"] == komp["ZZ9002"] == komp["ZZ9003"]
    assert opp["lekkasje"]["komponenter"] == 1


def test_ukjent_videoid_med_koblingstabell_gir_ikke_ok(tmp_path):
    """En VideoID som ikke står i koblingstabellen, er ikke verifisert og kan ikke
    møte samme video som SHA-256 eller inspeksjonskoden. Før ble den bare talt."""
    ukjent = "V-00000000000000FF"
    ko = rapportko(tmp_path, [("RPT-0001", ukjent, ""), ("RPT-0002", ukjent, "")])
    fro = next(f for f in range(1000) if split_for_group("RPT-0001", f) == split_for_group("RPT-0002", f))
    opp, detaljer = kontroller_kilder([("rapportko", ko)], koblingstabell(tmp_path), fro=fro)
    assert opp["videoid_ukjent_i_koblingstabell"] == 2
    assert opp["kilder"]["rapportko"]["videoid_uten_oppslag"] == 2
    assert len({r["komponent"] for r in detaljer}) == 1, "kobler fortsatt innen kildene"
    assert opp["lekkasje"]["komponenter"] == 0 and not opp["ok"]


def test_tom_kilde_med_bare_overskrift(tmp_path):
    tom = rapportko(tmp_path, [])
    opp, detaljer = kontroller_kilder([("rapportko", tom)], None, fro=1)
    assert opp["grupper"] == 0 and detaljer == [] and opp["ok"]


@pytest.mark.parametrize("felt,rader,melding", [
    (["image", "split"], [{"image": "a.jpg", "split": "train"}], "gruppekolonne"),
    (["group", "split"], [{"group": "G-1", "split": "valid"}], "train, val eller test"),
    (["group", "video_id"], [{"group": "G-1", "video_id": "Diktveien 1.mp4"}], "verken VideoID"),
    (["group", "sha256"], [{"group": "G-1", "sha256": "ikke-heks"}], "ikke en SHA-256"),
])
def test_ugyldig_inndata_nektes_uten_aa_vise_verdien(tmp_path, felt, rader, melding):
    sti = ps_csv(tmp_path / "kilde.csv", felt, rader)
    with pytest.raises(KildeFeil, match=melding) as info:
        kontroller_kilder([("k", sti)], None, fro=1)
    assert "Diktveien" not in str(info.value)


def test_like_kildenavn_nektes(tmp_path):
    a = frosset(tmp_path, [("ZZ9001", "train")])
    with pytest.raises(KildeFeil, match="eget navn"):
        kontroller_kilder([("x", a), ("x", a)])


def test_cli_exit_koder_og_lokale_filer(tmp_path, capsys):
    mapping = tmp_path / "video_mapping.local.csv"
    koblingstabell(tmp_path)  # skriver filen
    fro = fro_der("RPT-0001", ikke="train")
    a = frosset(tmp_path, [("ZZ9001", "train")])
    b = rapportko(tmp_path, [("RPT-0001", vid(1), "")])
    ut = tmp_path / "ut"
    kode = main(["--koblingstabell", str(mapping), "--kilde", f"frosset={a}", "--kilde", f"rapportko={b}",
                 "--fro", str(fro), "--ut", str(ut)])
    assert kode == 1
    assert sorted(p.name for p in ut.iterdir()) == [
        "kildelekkasje_oppsummering.json", "komponenter.local.csv", "lekkasjer.local.csv"]
    assert "ZZ9001" not in (ut / "kildelekkasje_oppsummering.json").read_text(encoding="utf-8")
    assert "ZZ9001" in (ut / "lekkasjer.local.csv").read_text(encoding="utf-8-sig")
    # Samme frø der begge havner i train: ok.
    fro_ok = next(f for f in range(1000) if split_for_group("RPT-0001", f) == "train")
    assert main(["--koblingstabell", str(mapping), "--kilde", f"frosset={a}", "--kilde", f"rapportko={b}",
                 "--fro", str(fro_ok)]) == 0
    # Ikke-tom utmappe og ugyldig kildenavn er inndatafeil.
    assert main(["--kilde", f"frosset={a}", "--fro", "1", "--ut", str(ut)]) == 2
    with pytest.raises(SystemExit):
        main(["--kilde", f"ugyldig navn={a}"])
    capsys.readouterr()


def zapitko(tmp_path: Path, rader):
    """Zapit-køen: inspection_group er første del av bildenavnet, med # foran."""
    return ps_csv(tmp_path / "zapit_tk_re_review_queue.csv", ["review_id", "inspection_group", "split"],
                  [{"review_id": f"ZAP-{i:04d}", "inspection_group": g, "split": s}
                   for i, (g, s) in enumerate(rader, 1)])


@pytest.mark.parametrize("zapitgruppe", ["#ZZ9001", "#zz9001", "ZZ9001"])
def test_zapit_gruppe_med_hash_kobles_til_samme_inspeksjon(tmp_path, zapitgruppe):
    a = frosset(tmp_path, [("ZZ9001", "train")])
    z = zapitko(tmp_path, [(zapitgruppe, "test")])
    opp, detaljer = kontroller_kilder([("frosset", a), ("zapit", z)])
    assert opp["lekkasje"]["komponenter"] == 1
    assert not opp["ok"]
    assert len({r["komponent"] for r in detaljer}) == 1


def test_zapit_gruppe_som_ikke_er_kode_kobles_ikke(tmp_path):
    a = frosset(tmp_path, [("ZZ9001", "train")])
    z = zapitko(tmp_path, [("#ZZ90011", "test"), ("#Z9001", "test")])
    opp, _ = kontroller_kilder([("frosset", a), ("zapit", z)])
    assert opp["lekkasje"]["komponenter"] == 0
    assert opp["komponenter"] == 3


def test_kodekolonne_med_hash_godtas(tmp_path):
    a = frosset(tmp_path, [("ZZ9001", "train")])
    b = ps_csv(tmp_path / "b.csv", ["group", "inspeksjonskode", "split"],
               [{"group": "G-0000000000000001", "inspeksjonskode": "#ZZ9001", "split": "val"}])
    opp, _ = kontroller_kilder([("frosset", a), ("b", b)])
    assert opp["lekkasje"]["komponenter"] == 1


def test_split_manifest_fra_serveren_med_videoidentitet(tmp_path):
    """Kolonnene server/dataset_preparation.py skriver når videoidentitet er med (PR #20)."""
    felt = ["image", "sha256", "group", "inspection_group", "video_id", "video_sha256", "split",
            "box_count", "classes", "confirmed_negative"]
    server = ps_csv(tmp_path / "split_manifest.csv", felt, [
        {"image": "images/train/a.jpg", "sha256": "a" * 64, "group": "G-0000000000000001",
         "inspection_group": "G-0000000000000001", "video_id": vid(3), "video_sha256": sha(3),
         "split": "train", "box_count": 1, "classes": "stikkledning", "confirmed_negative": "False"},
    ])
    ko = rapportko(tmp_path, [("RPT-0001", vid(3), "")])
    fro = fro_der("RPT-0001", ikke="train")
    opp, _ = kontroller_kilder([("server", server), ("rapportko", ko)], koblingstabell(tmp_path), fro=fro)
    assert opp["kilder"]["server"]["kolonner"]["video"] == ["video_sha256", "video_id"]
    assert opp["lekkasje"]["komponenter"] == 1


def test_krevd_kilde_som_mangler_eller_er_tom_gir_ikke_ok(tmp_path):
    a = frosset(tmp_path, [("ZZ9001", "train")])
    tom = zapitko(tmp_path, [])
    opp, _ = kontroller_kilder([("frosset", a), ("zapit", tom)], krevde=["frosset", "zapit", "server"])
    assert opp["krevde_kilder"] == {"krevd": ["frosset", "server", "zapit"], "mangler": ["server"],
                                    "uten_grupper": ["zapit"]}
    assert opp["lekkasje"]["komponenter"] == 0
    assert not opp["ok"]
    opp, _ = kontroller_kilder([("frosset", a)], krevde=["frosset"])
    assert opp["ok"] and opp["krevde_kilder"]["mangler"] == []
    with pytest.raises(KildeFeil, match="krevd kildenavn"):
        kontroller_kilder([("frosset", a)], krevde=["ugyldig navn"])


def test_cli_krev_kilde(tmp_path, capsys):
    a = frosset(tmp_path, [("ZZ9001", "train")])
    assert main(["--kilde", f"frosset={a}", "--krev-kilde", "frosset"]) == 0
    assert main(["--kilde", f"frosset={a}", "--krev-kilde", "frosset", "--krev-kilde", "zapit"]) == 1
    assert "krevd kilde" in capsys.readouterr().err


# --- VideoID som ikke kan kobles til SHA-256 ----------------------------------------------------

def videokilde(tmp_path: Path, navn: str, kolonne: str, rader):
    """Rader: (gruppe, split, verdi) med verdien i `kolonne`."""
    return ps_csv(tmp_path / navn, ["group", "split", kolonne],
                  [{"group": g, "split": s, kolonne: v} for g, s, v in rader])


def test_uten_tabell_gir_videoid_og_sha256_uten_bro_ikke_ok(tmp_path):
    """Samme video som VideoID i én kilde og SHA-256 i en annen kobles ikke uten tabell.
    Lekkasjen ses ikke, så resultatet kan ikke være ok."""
    a = videokilde(tmp_path, "batch.csv", "media_id", [("G-0001", "train", vid(1))])
    b = videokilde(tmp_path, "server.csv", "video_sha256", [("RPT-0001", "test", sha(1))])
    opp, _ = kontroller_kilder([("videobatch", a), ("server", b)])
    assert opp["lekkasje"]["komponenter"] == 0, "lekkasjen er usynlig uten kobling"
    assert opp["blandet_videonokkel"] and opp["videoid_uten_kobling_til_sha256"] == 1
    assert opp["videoid_ukjent_i_koblingstabell"] == 0, "telles bare når tabellen er gitt"
    assert opp["kilder"]["videobatch"]["videoid_uten_oppslag"] == 1
    assert opp["kilder"]["server"]["videoid_uten_oppslag"] == 0
    assert not opp["ok"]


def test_uten_tabell_bygger_rad_med_begge_bro_og_finner_lekkasjen(tmp_path):
    a = videokilde(tmp_path, "batch.csv", "media_id", [("G-0001", "train", vid(1))])
    b = videokilde(tmp_path, "server.csv", "video_sha256", [("RPT-0001", "test", sha(1))])
    c = ps_csv(tmp_path / "ko.csv", ["group", "split", "video_id", "video_sha256"],
               [{"group": "RPT-0002", "split": "test", "video_id": vid(1), "video_sha256": sha(1)}])
    opp, detaljer = kontroller_kilder([("videobatch", a), ("server", b), ("rapportko", c)])
    komp = {r["gruppe"]: r["komponent"] for r in detaljer}
    assert komp["G-0001"] == komp["RPT-0001"] == komp["RPT-0002"]
    assert not opp["blandet_videonokkel"] and opp["videoid_uten_kobling_til_sha256"] == 0
    assert opp["lekkasje"]["komponenter"] == 1 and not opp["ok"]


def test_uten_tabell_er_bare_videoid_trygt(tmp_path):
    a = videokilde(tmp_path, "batch.csv", "media_id", [("G-0001", "val", vid(1))])
    b = videokilde(tmp_path, "ko.csv", "video_id", [("RPT-0001", "val", vid(1)), ("RPT-0002", "train", vid(2))])
    opp, detaljer = kontroller_kilder([("videobatch", a), ("rapportko", b)])
    komp = {r["gruppe"]: r["komponent"] for r in detaljer}
    assert komp["G-0001"] == komp["RPT-0001"] != komp["RPT-0002"]
    assert not opp["blandet_videonokkel"] and opp["videoid_uten_kobling_til_sha256"] == 0
    assert opp["ok"], opp


def test_par_som_motsier_koblingstabellen_er_inndatafeil(tmp_path):
    for i, (v, s) in enumerate([(vid(1), sha(2)), ("V-00000000000000FF", sha(1))]):
        ko = rapportko(tmp_path, [("RPT-0001", v, s)], navn=f"ko{i}.csv")
        with pytest.raises(KildeFeil, match="stemmer ikke med koblingstabellen") as feil:
            kontroller_kilder([("rapportko", ko)], koblingstabell(tmp_path), fro=1)
        assert v not in str(feil.value) and s.lower() not in str(feil.value).lower()


def test_par_som_ikke_er_1_1_uten_tabell_er_inndatafeil(tmp_path):
    for i, rader in enumerate([[("RPT-0001", vid(1), sha(1)), ("RPT-0002", vid(1), sha(2))],
                               [("RPT-0001", vid(1), sha(1)), ("RPT-0002", vid(2), sha(1))]]):
        ko = rapportko(tmp_path, rader, navn=f"ko{i}.csv")
        with pytest.raises(KildeFeil, match="ikke 1:1"):
            kontroller_kilder([("rapportko", ko)], None, fro=1)


def test_cli_ukjent_videoid_gir_exit_1(tmp_path, capsys):
    mapping = tmp_path / "video_mapping.local.csv"
    koblingstabell(tmp_path)  # skriver filen
    ko = rapportko(tmp_path, [("RPT-0001", "V-00000000000000FF", "")])
    fro = 1
    assert main(["--koblingstabell", str(mapping), "--kilde", f"rapportko={ko}", "--fro", str(fro)]) == 1
    ut = capsys.readouterr()
    assert json.loads(ut.out)["videoid_ukjent_i_koblingstabell"] == 1
    assert "VideoID" in ut.err
