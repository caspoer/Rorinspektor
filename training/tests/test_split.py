"""Enhetstester for den gruppebaserte train/val-splitten i prepare_dataset.py.

Kjør:  python tests/test_split.py     (ingen avhengigheter utover stdlib)

Hvorfor disse finnes: en splitt som lekker naboframes fra samme inspeksjon over
i valideringssettet gir systematisk for høye evalueringstall — og det er ikke
noe som synes på tallene, bare på oppførselen ute i felt.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # prepare_dataset.py ligger i rotmappen

from collections import Counter  # noqa: E402
from prepare_dataset import (  # noqa: E402
    choose_val_groups, inspection_group, sharegpt_record, split_by_groups, split_val, strip_group,
)


def _recs(spec):
    """spec: {gruppenøkkel: antall bilder}"""
    out = []
    for g, n in spec.items():
        for i in range(n):
            out.append(sharegpt_record(f"images/{g}_{i}.jpg", [], group=g))
    return out


def _no_overlap(train, val):
    return not ({r["_group"] for r in train} & {r["_group"] for r in val})


def test_ingen_gruppelekkasje():
    # 20 inspeksjoner à 5 frames — en tilfeldig bildesplitt ville delt dem
    recs = _recs({f"zapit:ML{i}": 5 for i in range(20)})
    train, val = split_val(recs, 0.15, seed=1)
    assert _no_overlap(train, val), "grupper finnes på begge sider — splitten lekker"
    assert len(train) + len(val) == len(recs)
    assert abs(len(val) / len(recs) - 0.15) < 0.06


def test_en_dominerende_gruppe_sluker_ikke_val():
    # Uten vernet mot overskyting ville "big" (100 bilder) havnet i val og
    # etterlatt 3 bilder til trening.
    recs = _recs({"big": 100, "s0": 1, "s1": 1, "s2": 1})
    train, val = split_val(recs, 0.15, seed=1)
    assert len(train) == 100 and len(val) == 3, (len(train), len(val))
    assert _no_overlap(train, val)


def test_bare_store_grupper():
    # Ingen gruppe passer under grensen -> ta den minste, ikke ingenting.
    recs = _recs({f"g{i}": 25 for i in range(4)})
    train, val = split_val(recs, 0.15, seed=1)
    assert len(val) == 25 and len(train) == 75
    assert _no_overlap(train, val)


def test_for_fa_grupper_gir_ingen_val():
    # Med under 4 uavhengige grupper er en holdout meningsløs.
    recs = _recs({f"g{i}": 10 for i in range(3)})
    train, val = split_val(recs, 0.15, seed=1)
    assert val == [] and len(train) == 30


def test_aldri_alle_grupper_i_val():
    recs = _recs({f"g{i}": 1 for i in range(5)})
    train, val = split_val(recs, 0.9, seed=1)   # urimelig høy frac
    assert len(train) > 0, "hele kilden havnet i val — ingenting igjen å trene på"
    assert _no_overlap(train, val)


def test_deterministisk():
    recs = _recs({f"g{i}": 4 for i in range(30)})
    a = split_val(recs, 0.15, seed=7)
    b = split_val(recs, 0.15, seed=7)
    assert a == b
    c = split_val(recs, 0.15, seed=8)
    assert c[1] != a[1], "ulik seed ga identisk splitt"


def test_blandede_gruppestorrelser():
    import random
    rng = random.Random(9)
    recs = _recs({f"h{g}": rng.randint(1, 12) for g in range(50)})
    train, val = split_val(recs, 0.15, seed=3)
    assert _no_overlap(train, val)
    assert len(train) + len(val) == len(recs)
    assert 0 < len(val) < len(recs)


def test_frac_null_og_tom_input():
    recs = _recs({f"g{i}": 2 for i in range(10)})
    assert split_val(recs, 0, seed=1) == (recs, [])
    assert split_val([], 0.15, seed=1) == ([], [])


def test_strip_group():
    r = sharegpt_record("images/x.jpg", [{"kode": "CRL"}], group="g1")
    assert r["_group"] == "g1"
    s = strip_group(r)
    assert "_group" not in s
    assert set(s) == {"messages", "images"}
    assert r["_group"] == "g1", "strip_group skal ikke mutere originalen"


def test_samme_inspeksjon_paa_samme_side_tvers_kilder():
    # Zapit og videonormal fra samme inspeksjon må ikke splittes ulikt.
    zapit = _recs({f"AM{i:04d}": 3 for i in range(10)})
    video = [sharegpt_record(f"images/v{i}_{j}.jpg", [], group=f"AM{i:04d}") for i in range(10) for j in range(2)]
    sizes = Counter(r["_group"] for r in zapit + video)
    val_keys = choose_val_groups(sizes, 0.15, seed=1)
    key = lambda r: r["_group"]
    zt, zv = split_by_groups(zapit, val_keys, key)
    vt, vv = split_by_groups(video, val_keys, key)
    assert len(zt) + len(zv) == len(zapit) and len(vt) + len(vv) == len(video)
    assert not ({r["_group"] for r in zt + vt} & {r["_group"] for r in zv + vv})


def test_inspeksjonsnokkel_ignorerer_hash():
    from pathlib import Path
    assert inspection_group(Path("#AM0022_Gate 1, Oslo_x (2)__abc__midt.jpg")) == "AM0022"
    assert inspection_group(Path("AM0022_x.jpg")) == "AM0022"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  OK  {t.__name__}")
    print(f"\n{len(tests)} splitt-tester OK")
