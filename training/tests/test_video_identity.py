"""Tester for training/video_identity.py (ML-009.2). Alle data er syntetiske.

Kjør fra repo-roten:  python -m pytest training/tests/test_video_identity.py -q

Navn, adresser og inspeksjonskoder her er oppdiktet. Strukturen i
inventartesten følger de verifiserte tallene fra 17.12.2026: 1 544 filer,
768 unike videoer, 776 kopier, der 8 videoer har to OneDrive-kopier.
"""
import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training"))

from video_identity import (  # noqa: E402
    INVENTAR_KOLONNER, MAPPING_KOLONNER, VideoIdentitetFeil, aliaser_fra_rader, finn_splittlekkasje,
    kanoniske_videonokler, les_koblingstabell, main, normaliser_navn, splittgrupper, splittgrupper_fra_rader,
    verifiser, videoaliaser, videonokkel,
)


def ps_csv(path: Path, header, rows, sep=","):
    """Skriv CSV slik PowerShell Export-Csv -Encoding UTF8 gjør: BOM, anførselstegn, CRLF."""
    lines = [sep.join(f'"{h}"' for h in header)]
    lines += [sep.join(f'"{r[h]}"' for h in header) for r in rows]
    path.write_bytes(("\ufeff" + "\r\n".join(lines) + "\r\n").encode("utf-8"))
    return path


def vid(i: int) -> str:
    return f"V-{i:016X}"


def sha(i: int) -> str:
    return hashlib.sha256(f"syntetisk-video-{i}".encode()).hexdigest().upper()  # PowerShell skriver store


def rad(i, navn, original_sti=None, pseudo=None, antall_bytes=None):
    return {
        "VideoID": vid(i), "SHA256": sha(i), "OriginalName": navn,
        "OriginalPath": original_sti or f"C:\\Users\\test\\OneDrive\\Zapit_Videoer\\{navn}",
        "PseudonymizedPath": pseudo or f"D:\\zapit_videoer\\{vid(i)}.mp4",
        "Bytes": antall_bytes if antall_bytes is not None else 1000 + i,
    }


def ekte_struktur(tmp_path: Path):
    """768 unike videoer; 760 med én og 8 med to OneDrive-kopier, pluss én
    pseudonymisert kopi hver. Gir 1 544 filer og 776 koblinger."""
    inventar, unikt, mapping = [], [], []
    for i in range(1, 769):
        pseudo = f"D:\\zapit_videoer\\{vid(i)}.mp4"
        d_rad = {"Name": f"{vid(i)}.mp4", "Path": pseudo, "Bytes": 1000 + i, "SHA256": sha(i)}
        inventar.append(d_rad)
        unikt.append(d_rad)
        navn = f"#AM{i:04d}_Testveien {i}, Prøveby_Strekk.mp4"
        kopier = [f"C:\\Users\\test\\OneDrive\\Zapit_Videoer\\{navn}"]
        if i <= 8:  # samme navn også i en undermappe, som i det ekte materialet
            kopier.append(f"C:\\Users\\test\\OneDrive\\Zapit_Videoer\\AM{i:04d}_mappe\\{navn}")
        for sti in kopier:
            inventar.append({"Name": navn, "Path": sti, "Bytes": 1000 + i, "SHA256": sha(i)})
            mapping.append(rad(i, navn, sti, pseudo))
    return (ps_csv(tmp_path / "video_inventory_sha256.csv", INVENTAR_KOLONNER, inventar),
            ps_csv(tmp_path / "video_inventory_unique.csv", INVENTAR_KOLONNER, unikt),
            ps_csv(tmp_path / "video_mapping.local.csv", MAPPING_KOLONNER, mapping))


def test_normaliser_navn_er_uendret_fra_match_videos():
    from match_videos import normalize
    assert normalize is normaliser_navn
    # Ø har ingen NFKD-dekomponering og faller bort, som før flyttingen.
    assert normaliser_navn("Kåre Øvreveien 12A (3)") == "karevreveien12a"


def test_ekte_struktur_gir_768_unike_og_776_kopier(tmp_path):
    inventar, unikt, mapping = ekte_struktur(tmp_path)
    r = verifiser(mapping, inventar, unikt, forvent_unike=768)
    assert r["ok"], r["feil"]
    assert r["inventar"] == {"filer": 1544, "lesefeil": 0, "unike_videoer": 768,
                             "duplikatgrupper": 768, "overflodige_kopier": 776}
    k = r["koblingstabell"]
    assert (k["rader"], k["unike_videoid"], k["unike_sha256"]) == (776, 768, 768)
    assert k["videoer_med_flere_originalnavn"] == 0, "samme navn i to mapper er ett originalnavn"
    assert k["originalnavn_med_ulikt_innhold"] == [] and k["innhold_i_flere_inspeksjoner"] == []
    assert r["kryss_inventar_koblingstabell"] == {"sha256_i_inventar_uten_videoid": 0, "videoid_uten_inventar": []}
    # Rapporten kan deles: ingen originalnavn, adresser eller OneDrive-stier.
    tekst = json.dumps(r, ensure_ascii=False)
    assert "Testveien" not in tekst and "OneDrive" not in tekst and "#AM" not in tekst


def test_feil_antall_unike_feiler(tmp_path):
    inventar, unikt, mapping = ekte_struktur(tmp_path)
    r = verifiser(mapping, inventar, unikt, forvent_unike=769)
    assert not r["ok"] and any("forventet 769" in f for f in r["feil"])


def test_lesefeil_og_manglende_videoid_oppdages(tmp_path):
    rader = [{"Name": "a.mp4", "Path": "D:\\a.mp4", "Bytes": 1, "SHA256": sha(1)},
             {"Name": "b.mp4", "Path": "D:\\b.mp4", "Bytes": 2, "SHA256": ""},          # lesefeil
             {"Name": "c.mp4", "Path": "D:\\c.mp4", "Bytes": 3, "SHA256": sha(3)}]      # mangler i tabellen
    inventar = ps_csv(tmp_path / "inv.csv", INVENTAR_KOLONNER, rader)
    mapping = ps_csv(tmp_path / "m.local.csv", MAPPING_KOLONNER, [rad(1, "#AM0001_X.mp4", antall_bytes=1)])
    r = verifiser(mapping, inventar)
    assert not r["ok"]
    assert r["inventar"]["lesefeil"] == 1
    assert r["kryss_inventar_koblingstabell"]["sha256_i_inventar_uten_videoid"] == 1


def test_koblingstabell_slaar_sammen_kopier_og_finner_adresse(tmp_path):
    rader = [
        rad(1, "#AM0001_Testveien 1, Prøveby_Strekk A.mp4"),
        rad(1, "#AM0001_Testveien 1, Prøveby_Strekk A.mp4",
            "C:\\Users\\test\\OneDrive\\Zapit_Videoer\\undermappe\\#AM0001_Testveien 1, Prøveby_Strekk A.mp4"),
        rad(2, "#AM0002_Testveien 1, Prøveby_Strekk B.mp4"),
        rad(3, "#AM0003_Testveien 12_Strekk.mp4"),
    ]
    tabell = les_koblingstabell(ps_csv(tmp_path / "video_mapping.local.csv", MAPPING_KOLONNER, rader))
    assert tabell.rader == 4 and len(tabell.videoer) == 3
    treff = tabell.finn_for_adresse("Testveien 1, Prøveby")
    assert [v.video_id for v in treff] == [vid(1), vid(2)], "samme innhold skal telle én gang"
    v1 = treff[0]
    assert v1.sha256 == sha(1).lower() and v1.inspeksjoner == ("AM0001",) and v1.filnavn == f"{vid(1)}.mp4"
    # Delstreng uten sted, men husnummer 1 er ikke husnummer 12.
    assert {v.video_id for v in tabell.finn_for_adresse("Testveien 1")} == {vid(1), vid(2)}
    assert [v.video_id for v in tabell.finn_for_adresse("Testveien 12")] == [vid(3)]
    assert tabell.finn_for_adresse("Vei") == [], "korte adresser matches bare eksakt"
    assert tabell.finn_for_adresse("") == []


def test_semikolon_fra_excel_leses(tmp_path):
    tabell = les_koblingstabell(ps_csv(tmp_path / "m.local.csv", MAPPING_KOLONNER,
                                       [rad(1, "#AM0001_Testveien 1.mp4")], sep=";"))
    assert len(tabell.videoer) == 1


def test_samme_originalnavn_med_ulikt_innhold_registreres(tmp_path):
    navn = "#AM0001_Testveien 1_Strekk.mp4"
    rader = [rad(1, navn), rad(2, navn, "C:\\Users\\test\\OneDrive\\annen\\" + navn)]
    tabell = les_koblingstabell(ps_csv(tmp_path / "m.local.csv", MAPPING_KOLONNER, rader))
    assert tabell.tvetydige_originalnavn == {navn: (vid(1), vid(2))}


def test_samme_innhold_i_flere_inspeksjoner_registreres(tmp_path):
    rader = [rad(1, "#AM0001_Testveien 1.mp4"), rad(1, "#AM0002_Eksempelgata 2.mp4")]
    tabell = les_koblingstabell(ps_csv(tmp_path / "m.local.csv", MAPPING_KOLONNER, rader))
    assert tabell.videoer[sha(1).lower()].inspeksjoner == ("AM0001", "AM0002")
    r = verifiser(tmp_path / "m.local.csv")
    assert r["koblingstabell"]["innhold_i_flere_inspeksjoner"] == [vid(1)]


@pytest.mark.parametrize("endring, melding", [
    (lambda rs: rs.append(rad(1, "#AM0009_X.mp4") | {"SHA256": sha(9)}), "ulike SHA-256"),
    (lambda rs: rs.append(rad(2, "#AM0009_X.mp4") | {"SHA256": sha(1)}), "flere VideoID"),
    (lambda rs: rs[0].update(VideoID="Testveien 1"), "formatet V-"),
    (lambda rs: rs[0].update(SHA256="abc"), "64 heks"),
    (lambda rs: rs[0].update(Bytes="mange"), "heltall"),
    (lambda rs: rs.append(rad(1, "#AM0001_Testveien 1.mp4", antall_bytes=5)), "filstørrelser"),
])
def test_ugyldig_koblingstabell_avvises(tmp_path, endring, melding):
    rader = [rad(1, "#AM0001_Testveien 1.mp4")]
    endring(rader)
    with pytest.raises(VideoIdentitetFeil, match=melding):
        les_koblingstabell(ps_csv(tmp_path / "m.local.csv", MAPPING_KOLONNER, rader))


def test_originalsti_i_feil_kolonne_avvises_uten_aa_lekke_adressen(tmp_path):
    navn = "#AM0001_Testveien 1, Prøveby.mp4"
    rader = [rad(1, navn, pseudo=f"C:\\Users\\test\\OneDrive\\{navn}")]
    with pytest.raises(VideoIdentitetFeil) as exc:
        les_koblingstabell(ps_csv(tmp_path / "m.local.csv", MAPPING_KOLONNER, rader))
    assert "PseudonymizedPath" in str(exc.value) and "Testveien" not in str(exc.value)


def test_koblingstabell_maa_hete_local(tmp_path):
    with pytest.raises(VideoIdentitetFeil, match=r"\.local\.csv"):
        les_koblingstabell(ps_csv(tmp_path / "video_mapping.csv", MAPPING_KOLONNER, [rad(1, "#AM0001_X.mp4")]))


def test_manglende_kolonne_avvises(tmp_path):
    with pytest.raises(VideoIdentitetFeil, match="mangler kolonnene"):
        les_koblingstabell(ps_csv(tmp_path / "m.local.csv", ["VideoID", "SHA256"], [{"VideoID": vid(1),
                                                                                      "SHA256": sha(1)}]))


def test_disk_og_rehash(tmp_path):
    d = tmp_path / "zapit_videoer"
    d.mkdir()
    rader = []
    for i in (1, 2, 3):
        innhold = f"videobytes-{i}".encode() * 100
        fil = d / f"{vid(i)}.mp4"
        fil.write_bytes(innhold)
        rader.append(rad(i, f"#AM000{i}_Testveien {i}.mp4", pseudo=str(fil), antall_bytes=len(innhold))
                     | {"SHA256": hashlib.sha256(innhold).hexdigest().upper()})
    mapping = ps_csv(tmp_path / "m.local.csv", MAPPING_KOLONNER, rader)
    r = verifiser(mapping, sjekk_disk=True, rehash_antall=3)
    assert r["ok"], r["feil"]
    assert r["disk"]["pseudonymisert_fil_mangler"] == [] and r["rehash"]["kontrollert"] == 3

    (d / f"{vid(2)}.mp4").write_bytes(b"endret innhold")
    (d / f"{vid(3)}.mp4").unlink()
    r = verifiser(mapping, sjekk_disk=True, rehash_antall=3)
    assert not r["ok"]
    assert r["disk"]["pseudonymisert_fil_mangler"] == [vid(3)]
    assert r["rehash"]["avvik"] == [vid(2)] and r["rehash"]["ikke_lest"] == [vid(3)]


def test_splittgrupper_slaar_sammen_grupper_som_deler_video():
    a, b, c, d = sha(1), sha(2), sha(3), sha(4)
    par = [("RPT-0003", a), ("RPT-0001", b), ("RPT-0002", a), ("RPT-0002", c),
           ("RPT-0004", c), ("RPT-0005", None), ("RPT-0006", d)]
    g = splittgrupper(par)
    # 3-2 deler a, 2-4 deler c: samme komponent, minste navn er roten.
    assert g["RPT-0002"] == g["RPT-0003"] == g["RPT-0004"] == "RPT-0002"
    assert g["RPT-0001"] == "RPT-0001" and g["RPT-0005"] == "RPT-0005" and g["RPT-0006"] == "RPT-0006"
    # Rekkefølgen på radene endrer ikke resultatet.
    assert splittgrupper(reversed(par)) == g
    # SHA-256 sammenliknes uten hensyn til store/små bokstaver.
    assert splittgrupper([("A", sha(1)), ("B", sha(1).lower())])["B"] == "A"
    with pytest.raises(VideoIdentitetFeil, match="mangler gruppe"):
        splittgrupper([("", sha(1))])


def test_splittlekkasje_oppdages():
    rader = [{"split": "train", "video_sha256": sha(1)}, {"split": "val", "video_sha256": sha(1).lower()},
             {"split": "train", "video_sha256": sha(2)}, {"split": "val", "video_sha256": ""}]
    r = finn_splittlekkasje(rader)
    assert not r["ok"] and r["lekkasjer"] == [{"video": sha(1).lower(), "splitter": ["train", "val"]}]
    assert r["rader_uten_videoidentitet"] == 1
    assert finn_splittlekkasje(rader[2:])["ok"]


def test_cli_kontroller_splitt(tmp_path, capsys):
    felter = ["split", "video_id"]
    ok = ps_csv(tmp_path / "ok.csv", felter, [{"split": "train", "video_id": vid(1)},
                                              {"split": "val", "video_id": vid(2)}])
    lekk = ps_csv(tmp_path / "lekk.csv", felter, [{"split": "val", "video_id": vid(1)}])
    hull = ps_csv(tmp_path / "hull.csv", felter, [{"split": "val", "video_id": ""}])
    args = ["kontroller-splitt", "--video-kolonne", "video_id"]
    assert main(args + ["--csv", str(ok)]) == 0
    assert main(args + ["--csv", str(ok), "--csv", str(lekk)]) == 1, "samme video i train og val på tvers av filer"
    assert main(args + ["--csv", str(hull)]) == 0
    assert main(args + ["--csv", str(hull), "--krev-videoidentitet"]) == 1
    assert main(["kontroller-splitt", "--csv", str(ok)]) == 2, "standardkolonnen video_sha256 mangler"
    capsys.readouterr()


def test_cli_verifiser(tmp_path, capsys):
    inventar, unikt, mapping = ekte_struktur(tmp_path)
    assert main(["verifiser", "--koblingstabell", str(mapping), "--inventar", str(inventar),
                 "--unikt-inventar", str(unikt), "--forvent-unike", "768"]) == 0
    ut = json.loads(capsys.readouterr().out)
    assert ut["inventar"]["unike_videoer"] == 768 and ut["ok"]
    assert main(["verifiser", "--koblingstabell", str(mapping), "--forvent-unike", "767"]) == 1
    assert main(["verifiser", "--koblingstabell", str(tmp_path / "finnes_ikke.local.csv")]) == 2
    capsys.readouterr()


# --- Nøkkelblanding: VideoID og SHA-256 sammenliknes via koblingstabellen ----------------------

VEKTORER = json.loads((Path(__file__).parent / "fixtures" / "videoidentitet_vektorer.json")
                      .read_text(encoding="utf-8"))
FEILTEKST = {
    "format": "verken SHA-256",
    "ikke_1_1": "ikke 1:1",
    "blandet": "blander SHA-256 og VideoID",
    "ukjent": "finnes ikke i koblingstabellen",
    "mangler_gruppe": "mangler gruppe",
}


def _kjor_vektor(tilfelle, rader):
    tabell = {vid_: sha_ for vid_, sha_ in tilfelle.get("koblingstabell", [])} if "koblingstabell" in tilfelle \
        else None
    return splittgrupper_fra_rader(rader, gruppe_felt="gruppe", aliaser=tabell)


@pytest.mark.parametrize("tilfelle", VEKTORER["tilfeller"], ids=lambda t: t["navn"])
def test_delte_vektorer(tilfelle):
    assert set(VEKTORER["feilkategorier"]) == set(FEILTEKST)
    if "feil" in tilfelle:
        with pytest.raises(VideoIdentitetFeil, match=FEILTEKST[tilfelle["feil"]]):
            _kjor_vektor(tilfelle, tilfelle["rader"])
        with pytest.raises(VideoIdentitetFeil, match=FEILTEKST[tilfelle["feil"]]):
            _kjor_vektor(tilfelle, list(reversed(tilfelle["rader"])))
        return
    assert _kjor_vektor(tilfelle, tilfelle["rader"]) == tilfelle["forventet"]
    # Rekkefølgen på radene skal ikke endre resultatet.
    assert _kjor_vektor(tilfelle, list(reversed(tilfelle["rader"]))) == tilfelle["forventet"]


def test_videonokkel_normaliserer_og_nekter_ugyldig_format():
    assert videonokkel(f"  {sha(1)} ") == sha(1).lower()
    assert videonokkel(vid(1).lower()) == vid(1)
    for ugyldig in ("", "abc", sha(1)[:63], sha(1) + "0", "V-123", "V-" + "G" * 16, "#AM0001_Testveien 1.mp4"):
        with pytest.raises(VideoIdentitetFeil, match="verken SHA-256") as feil:
            videonokkel(ugyldig)
        # Verdien kan være et originalnavn med adresse og skal ikke stå i meldingen.
        assert "Testveien" not in str(feil.value)


def test_kanoniske_videonokler_oversetter_og_teller_ukjente():
    aliaser = {vid(1): sha(1).lower()}
    nokler, ukjente = kanoniske_videonokler([vid(1), None, "", sha(1)], aliaser)
    assert nokler == [sha(1).lower(), None, None, sha(1).lower()] and ukjente == 0
    nokler, ukjente = kanoniske_videonokler([vid(2), vid(3)], aliaser)
    assert nokler == [vid(2), vid(3)] and ukjente == 2
    with pytest.raises(VideoIdentitetFeil, match="blander"):
        kanoniske_videonokler([vid(1), vid(2)], aliaser)  # vid(1) blir SHA-256, vid(2) forblir VideoID
    with pytest.raises(VideoIdentitetFeil, match="blander"):
        kanoniske_videonokler([vid(1), sha(1)])
    with pytest.raises(VideoIdentitetFeil, match="ikke et SHA-256"):
        kanoniske_videonokler([vid(1)], {vid(1): vid(2)})


def test_splittgrupper_nekter_blandet_nokkeltype_uten_koblingstabell():
    # Før rettelsen ble dette to ulike videoer, og A og B kunne havne i hver sin split.
    with pytest.raises(VideoIdentitetFeil, match="blander"):
        splittgrupper([("A", sha(1)), ("B", vid(1))])


def test_splittgrupper_kobler_sha_og_videoid_transitivt_med_koblingstabell():
    aliaser = {vid(1): sha(1).lower(), vid(2): sha(2).lower()}
    par = [("C", vid(2)), ("A", sha(1)), ("B", vid(1)), ("B", sha(2)), ("D", sha(3))]
    g = splittgrupper(par, aliaser)
    assert g == {"A": "A", "B": "A", "C": "A", "D": "D"}
    assert splittgrupper(list(reversed(par)), aliaser) == g
    with pytest.raises(VideoIdentitetFeil, match="finnes ikke i koblingstabellen"):
        splittgrupper([("A", vid(9))], aliaser)


def test_aliaser_fra_rader_krever_1_1():
    tabell = {vid(1): sha(1).lower()}
    rader = [{"video_id": vid(2), "video_sha256": sha(2)}, {"video_id": vid(3)}, {"video_sha256": sha(4)}]
    assert aliaser_fra_rader(rader, aliaser=tabell) == {vid(1): sha(1).lower(), vid(2): sha(2).lower()}
    with pytest.raises(VideoIdentitetFeil, match="ikke 1:1"):
        aliaser_fra_rader([{"video_id": vid(1), "video_sha256": sha(2)}], aliaser=tabell)
    with pytest.raises(VideoIdentitetFeil, match="ikke 1:1"):
        aliaser_fra_rader([{"video_id": vid(2), "video_sha256": sha(1)}], aliaser=tabell)
    with pytest.raises(VideoIdentitetFeil, match="må være VideoID"):
        aliaser_fra_rader([{"video_id": sha(1), "video_sha256": sha(1)}])


def test_videoaliaser_fra_koblingstabell_har_ingen_originalnavn(tmp_path):
    mapping = ps_csv(tmp_path / "video_mapping.local.csv", MAPPING_KOLONNER,
                     [rad(1, "#AM0001_Testveien 1, Prøveby.mp4"), rad(2, "#AM0002_Testveien 2, Prøveby.mp4")])
    aliaser = videoaliaser(les_koblingstabell(mapping))
    assert aliaser == {vid(1): sha(1).lower(), vid(2): sha(2).lower()}
    assert "Testveien" not in json.dumps(aliaser)


def test_splittlekkasje_paa_tvers_av_nokkeltyper():
    rader = [{"split": "train", "video": sha(1)}, {"split": "val", "video": vid(1)},
             {"split": "test", "video": vid(2)}]
    with pytest.raises(VideoIdentitetFeil, match="blander"):
        finn_splittlekkasje(rader, video_felt="video")
    aliaser = {vid(1): sha(1).lower(), vid(2): sha(2).lower()}
    r = finn_splittlekkasje(rader, video_felt="video", aliaser=aliaser)
    assert not r["ok"] and r["lekkasjer"] == [{"video": sha(1).lower(), "splitter": ["train", "val"]}]
    assert r["nokkeltype"] == "sha256" and r["koblingstabell_brukt"] and r["unike_videoer"] == 2


def test_splittlekkasje_ukjent_videoid_med_koblingstabell_er_ikke_ok():
    r = finn_splittlekkasje([{"split": "train", "video": vid(7)}], video_felt="video",
                            aliaser={vid(1): sha(1).lower()})
    assert r["videoid_ukjent_i_koblingstabell"] == 1 and not r["lekkasjer"] and not r["ok"]
    r = finn_splittlekkasje([{"split": "train", "video": vid(7)}], video_felt="video")
    assert r["ok"] and r["nokkeltype"] == "videoid" and not r["koblingstabell_brukt"]


def test_cli_kontroller_splitt_med_koblingstabell(tmp_path, capsys):
    mapping = ps_csv(tmp_path / "video_mapping.local.csv", MAPPING_KOLONNER,
                     [rad(1, "#AM0001_Testveien 1, Prøveby.mp4"), rad(2, "#AM0002_Testveien 2, Prøveby.mp4")])
    felter = ["split", "video"]
    med_sha = ps_csv(tmp_path / "rapportko.csv", felter, [{"split": "train", "video": sha(1)}])
    med_id = ps_csv(tmp_path / "videobatch.csv", felter, [{"split": "val", "video": vid(1)},
                                                         {"split": "test", "video": vid(2)}])
    args = ["kontroller-splitt", "--video-kolonne", "video", "--csv", str(med_sha), "--csv", str(med_id)]
    assert main(args) == 2, "blandet nøkkeltype uten koblingstabell skal nektes"
    assert "blander" in capsys.readouterr().err
    assert main(args + ["--koblingstabell", str(mapping)]) == 1, "samme video i train og val"
    ut = json.loads(capsys.readouterr().out)
    assert ut["lekkasjer"] == [{"video": sha(1).lower(), "splitter": ["train", "val"]}]
    assert "Testveien" not in json.dumps(ut)
    trygg = ps_csv(tmp_path / "trygg.csv", felter, [{"split": "val", "video": vid(2)}])
    assert main(["kontroller-splitt", "--video-kolonne", "video", "--csv", str(med_sha), "--csv", str(trygg),
                 "--koblingstabell", str(mapping)]) == 0
    capsys.readouterr()


@pytest.mark.parametrize(("adresse", "navn", "treff"), [
    ("Testveien 1", "#AM0001_Testveien 1, Prøveby_Strekk", True),
    ("Testveien 1", "#AM0001_Testveien 1, 1234 Prøveby_Strekk", True),
    ("Testveien 1", "#AM0001_Testveien 1 (2)", True),
    ("Testveien 1", "#AM0001_Testveien 12, Prøveby", False),
    ("Testveien 1", "#AM0001_Testveien 12 mot Testveien 1", True),
    ("Testveien 12-14", "#AM0001_Testveien 12 14, Prøveby", True),
    ("Testveien 1, Prøveby", "#AM0001_Testveien 1, Prøveby_Strekk A", True),
    ("Vei 1", "#AM0001_Vei 1, Prøveby", False),  # for kort til delstrengtreff
])
def test_husnummer_maa_slutte_der_adressen_slutter(tmp_path, adresse, navn, treff):
    from match_videos import find_videos_for_address
    from video_identity import adresse_i_navn
    assert adresse_i_navn(adresse, navn) is treff
    (tmp_path / f"{navn}.mp4").write_bytes(b"x")
    assert bool(find_videos_for_address(adresse, [tmp_path])) is treff
