"""Enhetstester for adressegruppering og duplikatvern i prepare_dataset_v3.py.

Kjør:  python tests/test_adressegruppe.py     (kun stdlib)

Bakgrunn — den feilen disse testene låser fast:
Gruppenøkkelen var den rå adressestrengen. Fire rapporter er lastet ned to
ganger og ligger som "<adresse>" og "<adresse> (1)". Med rå
streng ble det to grupper, og samme fysiske inspeksjon havnet på hver sin side
av splitten — 3 av 4 par, deriblant én adresse med 5 funn i test og
(1)-varianten i train. Bildene er byte-identiske (sha256-verifisert), så det var
ikke «liknende» data på begge sider, det var de samme filene.

Selvkontrollen i skriptet sammenliknet gruppenavn og filnavn. Begge var
forskjellige, så den sa OK. Derfor sjekkes nå også bildeinnhold.
"""
import hashlib
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from prepare_dataset_v3 import (  # noqa: E402
    adressegruppe, bygg_normal, fil_hash, normaliser, tildel_split,
)

# Oppdiktede adresser med samme form som de fire parene som fantes i dataene
# 17.08.2026: bokstavsuffiks, å, ø og tresifret husnummer.
DUPLIKATPAR = [
    ("Testmanns gate 12A", "Testmanns gate 12A (1)"),
    ("Testsjåveien 9", "Testsjåveien 9 (1)"),
    ("Prøvedalen 2", "Prøvedalen 2 (1)"),
    ("Eksempelveien 115", "Eksempelveien 115 (1)"),
]

# Oppdiktede testadresser. Ingen av dem er med i parene over.
TESTADRESSER = ["Testvegen 6", "Fiktivveien 7", "Demoveien 43"]


def test_duplikatvarianter_far_samme_gruppe():
    for a, b in DUPLIKATPAR:
        assert adressegruppe(a) == adressegruppe(b), f"{a!r} og {b!r} ble ulike grupper"


def test_ulike_adresser_slas_ikke_sammen():
    # Nummer og bokstav må fortsatt skille. Dette er den farlige retningen:
    # en for aggressiv normalisering ville slått sammen ekte naboadresser og
    # stjålet treningsdata fra testsettet uten at noe så galt ut.
    ulike = [
        ("Testmanns gate 12A", "Testmanns gate 12"),
        ("Testmanns gate 12A", "Testmanns gate 12B"),
        ("Eksempelveien 115", "Eksempelveien 11"),
        ("Testvegen 6", "Testvegen 60"),
        ("Fiktivveien 7", "Fiktivveien 17"),
    ]
    for a, b in ulike:
        assert adressegruppe(a) != adressegruppe(b), f"{a!r} og {b!r} kolliderte"


def test_norsk_skrivemate_normaliseres_likt():
    # Samme adresse skrevet med og uten æ/ø/å skal være samme gruppe — det er
    # samme rør uansett hvordan filsystemet har lagret tegnet.
    assert adressegruppe("Testsjåveien 9") == adressegruppe("Testsjaveien 9")
    assert adressegruppe("Prøvedalen 2") == adressegruppe("Prvedalen 2")
    assert normaliser("Testmanns gate 12A (3)") == normaliser("testmanns  gate 12a")


def test_split_holder_duplikatpar_samlet():
    """Selve poenget: etter fiksen skal begge variantene av en adresse ende på
    samme side av splitten."""
    rader = []
    for i, (a, b) in enumerate(DUPLIKATPAR):
        for adresse in (a, b):
            rader.append({"_gruppe": adressegruppe(adresse),
                          "images": [f"images/x{i}_{adresse}.jpg"], "_adr": adresse})
    # litt fyll, så splitten har noe å fordele
    for i in range(30):
        rader.append({"_gruppe": f"zapitjobb:JOB{i}", "images": [f"images/z{i}.jpg"], "_adr": None})

    splits, _ = tildel_split(rader, TESTADRESSER)
    side_for = {}
    for navn, rs in splits.items():
        for r in rs:
            if r["_adr"]:
                side_for.setdefault(r["_adr"], set()).add(navn)

    for a, b in DUPLIKATPAR:
        assert side_for[a] == side_for[b], \
            f"{a} havnet i {side_for[a]}, {b} i {side_for[b]} — lekkasje"


def test_testadresse_matcher_uansett_variant():
    """En utpekt testadresse skal fange BEGGE variantene, ellers lekker
    duplikatet inn i trening."""
    rader = [{"_gruppe": adressegruppe("Fiktivveien 7"), "images": ["a.jpg"]},
             {"_gruppe": adressegruppe("Fiktivveien 7 (1)"), "images": ["b.jpg"]}]
    rader += [{"_gruppe": f"zapitjobb:J{i}", "images": [f"z{i}.jpg"]} for i in range(20)]
    splits, tildeling = tildel_split(rader, ["Fiktivveien 7"])
    assert tildeling[adressegruppe("Fiktivveien 7")] == "test"
    assert tildeling[adressegruppe("Fiktivveien 7 (1)")] == "test"
    assert len(splits["test"]) >= 2


def test_fil_hash_ser_innhold_ikke_navn():
    tmp = Path(tempfile.mkdtemp())
    try:
        data = b"\xff\xd8\xff" + bytes(range(256)) * 40
        a, b, c = tmp / "0001.jpg", tmp / "kopi_annet_navn.jpg", tmp / "annen.jpg"
        a.write_bytes(data)
        b.write_bytes(data)                    # samme innhold, annet navn
        c.write_bytes(data + b"x")             # nesten likt, men ikke likt
        assert fil_hash(a) == fil_hash(b), "identisk innhold ga ulik hash"
        assert fil_hash(a) != fil_hash(c), "ulikt innhold ga lik hash"
        assert fil_hash(a) == hashlib.sha256(data).hexdigest()
    finally:
        import shutil
        shutil.rmtree(tmp)


def test_bygg_normal_fjerner_identisk_innhold_for_split():
    """Et gammelt train/val-par med samme bytes må bare bli én rad."""
    tmp = Path(tempfile.mkdtemp())
    try:
        (tmp / "images" / "train").mkdir(parents=True)
        (tmp / "images" / "val").mkdir(parents=True)
        out = tmp / "out"
        out.mkdir()
        data = b"samme-normalbilde"
        (tmp / "images" / "train" / "bg_00001.jpg").write_bytes(data)
        (tmp / "images" / "val" / "bg_00002.jpg").write_bytes(data)
        (tmp / "images" / "val" / "bg_00003.jpg").write_bytes(b"et-annet-bilde")

        rader = bygg_normal(tmp, out)
        assert len(rader) == 2
        assert len({r["_gruppe"] for r in rader}) == 2
        assert len(list(out.glob("normal_*.jpg"))) == 2
    finally:
        import shutil
        shutil.rmtree(tmp)


def test_dedup_nokkel_skiller_pa_fasit():
    """Samme bilde med ULIK fasit skal IKKE dedupliseres — da er det to
    forskjellige treningseksempler. Bare eksakt samme bilde OG samme fasit er
    en ekte duplikat."""
    import json
    from prepare_dataset_v3 import observasjon
    h = "abc123"
    n1 = (h, json.dumps([observasjon("CRL", 3, "12")], ensure_ascii=False, sort_keys=True))
    n2 = (h, json.dumps([observasjon("CRL", 3, "12")], ensure_ascii=False, sort_keys=True))
    n3 = (h, json.dumps([observasjon("BAB", 3, "12")], ensure_ascii=False, sort_keys=True))
    n4 = (h, json.dumps([observasjon("CRL", 4, "12")], ensure_ascii=False, sort_keys=True))
    assert n1 == n2
    assert n1 != n3 and n1 != n4


if __name__ == "__main__":
    tester = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tester:
        t()
        print(f"  OK  {t.__name__}")
    print(f"\n{len(tester)} adressegruppe-tester OK")
