"""Enhetstester for taskA_metrics.score() — tellingen bak evalueringstallene.

Kjør:  python tests/test_metrics.py     (ingen avhengigheter utover stdlib)

Hvorfor disse finnes: en feil i TP/FP/FN-tellingen gir tall som ser helt
plausible ut, og som man da styrer treningen etter i feil retning. Fasiten her
er regnet ut for hånd, ikke hentet fra koden.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from taskA_metrics import parse_prediction, prf, score  # noqa: E402


def test_prf():
    assert prf(0, 0, 0) == (0.0, 0.0, 0.0)
    assert prf(5, 5, 5) == (0.5, 0.5, 0.5)
    p, r, f = prf(3, 1, 1)
    assert abs(p - 0.75) < 1e-9 and abs(r - 0.75) < 1e-9 and abs(f - 0.75) < 1e-9
    # kun falske positive -> precision 0, recall udefinert (0)
    assert prf(0, 4, 0) == (0.0, 0.0, 0.0)


def test_parse_prediction():
    assert parse_prediction('{"observasjoner": []}') == (set(), True)
    assert parse_prediction('bla {"observasjoner": [{"kode":"CRL"}]} bla') == ({"CRL"}, True)
    assert parse_prediction("ikke json i det hele tatt") == (set(), False)
    assert parse_prediction('{"observasjoner": {broken') == (set(), False)
    # gyldig JSON, men feil form — skal telles som parsefeil, ikke som "ingen funn"
    assert parse_prediction('{"noe_annet": 1}') == (set(), False)
    # observasjon uten kode: parsing gikk fint, men ingen kode å hente
    assert parse_prediction('{"observasjoner":[{"grad":3}]}') == (set(), True)
    # flere funn
    assert parse_prediction('{"observasjoner":[{"kode":"CRL"},{"kode":"DEB"}]}') == ({"CRL", "DEB"}, True)


def test_score_handregnet():
    # 10 eksempler med kjent fasit — alle tall under er regnet ut for hånd.
    results = [
        ({"CRL"}, {"CRL"}, True),    # 1  riktig
        ({"CRL"}, {"CRL"}, True),    # 2  riktig
        ({"CRL"}, {"DEB"}, True),    # 3  oppdaget, feil kode
        ({"CRL"}, set(), True),      # 4  oversett
        ({"DEB"}, {"DEB"}, True),    # 5  riktig
        ({"DEB"}, set(), True),      # 6  oversett
        (set(), set(), True),        # 7  riktig taus
        (set(), set(), True),        # 8  riktig taus
        (set(), {"CRL"}, True),      # 9  falsk positiv
        (set(), set(), False),       # 10 uparsebart -> teller som ingen funn
    ]
    m = score(results)
    d = m["deteksjon"]

    # Deteksjon: 6 eksempler har fasit; modellen meldte noe på 1,2,3,5 -> tp=4, fn=2.
    # 4 eksempler er normale; modellen meldte noe på 9 -> fp=1, tn=3.
    assert (d["tp"], d["fn"], d["fp"], d["tn"]) == (4, 2, 1, 3)
    assert abs(d["recall"] - 4 / 6) < 1e-4
    assert abs(d["precision"] - 4 / 5) < 1e-4

    # Av de 4 den oppdaget noe på traff den riktig kode i 1, 2 og 5.
    assert m["detected_right_code"] == 3 and m["detected_total"] == 4

    # CRL: fasit i 1-4 (support 4). tp i 1,2. fn i 3,4. fp i 9.
    # precision = 2/3, recall = 2/4 = 0.5, F1 = 2*(2/3)*0.5 / (2/3 + 0.5) = 0.5714
    assert m["per_klasse"]["CRL"] == dict(
        support=4, tp=2, fp=1, fn=2, precision=0.6667, recall=0.5, f1=0.5714), m["per_klasse"]["CRL"]
    # DEB: fasit i 5,6 (support 2). tp i 5. fn i 6. fp i 3.
    c = m["per_klasse"]["DEB"]
    assert (c["support"], c["tp"], c["fp"], c["fn"]) == (2, 1, 1, 1)

    # Treffsikkerhet: riktige er 1,2,5,7,8,10 = 6/10
    assert m["korrekte"] == 6 and abs(m["treffsikkerhet"] - 0.6) < 1e-9
    assert m["parse_failures"] == 1
    assert m["n_evaluert"] == 10
    assert m["makro_f1_klasser"] == 2


def test_hallusinert_klasse_teller_ikke_i_makro():
    # XXX finnes ikke i fasiten. Hadde den telt med (F1 0) ville makro-F1 blitt
    # avhengig av hvor kreativ modellen er, ikke hvor god den er.
    results = [({"CRL"}, {"CRL"}, True), ({"CRL"}, {"XXX"}, True),
               (set(), set(), True), (set(), set(), True)]
    m = score(results)
    assert m["makro_f1_klasser"] == 1
    assert m["per_klasse"]["XXX"]["support"] == 0
    assert m["per_klasse"]["XXX"]["fp"] == 1


def test_bare_normale():
    m = score([(set(), set(), True)] * 3)
    assert m["deteksjon"]["recall"] == 0.0      # ingen avvik å finne
    assert m["treffsikkerhet"] == 1.0           # men alt var riktig
    assert m["kode_gitt_deteksjon"] is None
    assert m["makro_f1_klasser"] == 0


def test_flere_funn_per_bilde():
    # Fase 3 legger opp til flere observasjoner per bilde — tellingen skal
    # allerede være riktig for det.
    m = score([({"CRL", "DEB"}, {"CRL"}, True)])
    assert m["per_klasse"]["CRL"]["tp"] == 1
    assert m["per_klasse"]["DEB"]["fn"] == 1
    assert m["deteksjon"]["tp"] == 1            # oppdaget noe, det er nok på deteksjonsnivå
    assert m["korrekte"] == 1                   # delvis treff teller som treff (som før)


def test_alle_bommer():
    m = score([({"CRL"}, {"DEB"}, True)] * 5)
    assert m["deteksjon"]["recall"] == 1.0      # den fant at det var noe
    assert m["per_klasse"]["CRL"]["recall"] == 0.0   # men aldri riktig kode
    assert m["treffsikkerhet"] == 0.0
    assert m["kode_gitt_deteksjon"] == 0.0


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  OK  {t.__name__}")
    print(f"\n{len(tests)} metrikk-tester OK")
