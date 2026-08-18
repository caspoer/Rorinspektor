"""Rene metrikk-funksjoner for Task A (avvik-deteksjon).

Egen modul uten torch/transformers, slik at tellingen kan enhetstestes uten GPU
eller modellvekter — det er her det er lettest a gjore en stille feil som gir
tall som ser plausible ut. Brukes av eval_taskA.py.
"""
import json
import re
from collections import Counter, defaultdict


def prf(tp, fp, fn):
    """Precision, recall, F1. Udefinert (ingen prediksjoner / ingen fasit)
    rapporteres som 0.0 heller enn å kaste — men support vises alltid ved siden
    av, så et 0-tall uten grunnlag er synlig som nettopp det."""
    p = tp / (tp + fp) if (tp + fp) else 0.0
    r = tp / (tp + fn) if (tp + fn) else 0.0
    f = 2 * p * r / (p + r) if (p + r) else 0.0
    return p, r, f


def parse_prediction(raw):
    """Trekker ut kodene fra modellens råsvar. Returnerer (kodesett, ok) der ok
    er False hvis svaret ikke lot seg parse som JSON i det hele tatt — det er et
    eget feilmodus enn 'fant ingen avvik', og må telles for seg."""
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    if not m:
        return set(), False
    try:
        parsed = json.loads(m.group(0))
    except json.JSONDecodeError:
        return set(), False
    obs = parsed.get("observasjoner")
    if not isinstance(obs, list):
        return set(), False
    return {o.get("kode") for o in obs if isinstance(o, dict) and o.get("kode")}, True


def score(results):
    """Regner ut alle metrikkene fra en liste av (gt_kodesett, pred_kodesett,
    parsed_ok). Ren funksjon uten modell- eller filavhengigheter, slik at
    tellingen kan enhetstestes — det er her det er lettest å gjøre en stille
    feil som gir tall som ser plausible ut."""
    correct = 0
    total = 0
    parse_failures = 0
    det = Counter()
    cls = defaultdict(Counter)
    support = Counter()
    confusions = Counter()
    detected_right_code = 0
    detected_total = 0
    labels = []

    for gt_kodes, pred_kodes, parsed_ok in results:
        total += 1
        if not parsed_ok:
            parse_failures += 1
        for k in gt_kodes:
            support[k] += 1

        gt_pos, pred_pos = bool(gt_kodes), bool(pred_kodes)
        if gt_pos and pred_pos:
            det["tp"] += 1
            detected_total += 1
            if gt_kodes & pred_kodes:
                detected_right_code += 1
        elif gt_pos and not pred_pos:
            det["fn"] += 1
        elif not gt_pos and pred_pos:
            det["fp"] += 1
        else:
            det["tn"] += 1

        for k in gt_kodes & pred_kodes:
            cls[k]["tp"] += 1
        for k in pred_kodes - gt_kodes:
            cls[k]["fp"] += 1
        for k in gt_kodes - pred_kodes:
            cls[k]["fn"] += 1

        if not gt_kodes:
            if not pred_kodes:
                correct += 1
                labels.append("OK (normal)")
            else:
                confusions[f"normal->{sorted(pred_kodes)[0]}"] += 1
                labels.append(f"FEIL (sa {sorted(pred_kodes)} men skulle vært tom)")
        else:
            gt_one = sorted(gt_kodes)[0]
            if gt_kodes & pred_kodes:
                correct += 1
                labels.append("OK")
            elif not pred_kodes:
                confusions[f"{gt_one}->(ingenting)"] += 1
                labels.append("FEIL (fant ingenting)")
            else:
                confusions[f"{gt_one}->{sorted(pred_kodes)[0]}"] += 1
                labels.append(f"FEIL (sa {sorted(pred_kodes)})")

    det_p, det_r, det_f = prf(det["tp"], det["fp"], det["fn"])

    per_class = {}
    f1s = []
    micro = Counter()
    for k in sorted(set(cls) | set(support), key=lambda x: (-support.get(x, 0), x)):
        tp, fp, fn = cls[k]["tp"], cls[k]["fp"], cls[k]["fn"]
        p, r, f = prf(tp, fp, fn)
        per_class[k] = {"support": support.get(k, 0), "tp": tp, "fp": fp, "fn": fn,
                        "precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4)}
        micro["tp"] += tp
        micro["fp"] += fp
        micro["fn"] += fn
        # Makro-snittet tar bare med klasser som faktisk har fasit i
        # valideringssettet. Uten dette filteret ville hver klasse modellen
        # hallusinerer (support 0, F1 0) dratt makro-F1 nedover og gjort tallet
        # avhengig av hvor kreativ modellen er, ikke hvor god den er.
        if support.get(k, 0) > 0:
            f1s.append(f)

    macro_f1 = sum(f1s) / len(f1s) if f1s else 0.0
    _, _, mic_f = prf(micro["tp"], micro["fp"], micro["fn"])

    return {
        "n_evaluert": total,
        "deteksjon": {"precision": round(det_p, 4), "recall": round(det_r, 4), "f1": round(det_f, 4),
                      "tp": det["tp"], "fp": det["fp"], "fn": det["fn"], "tn": det["tn"]},
        "kode_gitt_deteksjon": (round(detected_right_code / detected_total, 4) if detected_total else None),
        "detected_right_code": detected_right_code,
        "detected_total": detected_total,
        "makro_f1": round(macro_f1, 4),
        "makro_f1_klasser": len(f1s),
        "mikro_f1": round(mic_f, 4),
        "treffsikkerhet": round(correct / total, 4) if total else 0.0,
        "korrekte": correct,
        "parse_failures": parse_failures,
        "per_klasse": per_class,
        "confusions": confusions,
        "_labels": labels,
    }


def print_report(m):
    d = m["deteksjon"]
    total = m["n_evaluert"]
    print(f"\n{'=' * 68}")
    print("1) DETEKSJON — fant modellen at det var et avvik i det hele tatt?")
    print(f"   Recall    {d['recall']:.3f}   ({d['tp']}/{d['tp'] + d['fn']} avvik oppdaget"
          f" — {d['fn']} funn ville aldri nådd rapporten)")
    print(f"   Precision {d['precision']:.3f}   ({d['tp']}/{d['tp'] + d['fp']} meldinger var ekte"
          f" — {d['fp']} falske funn operatøren må luke bort)")
    print(f"   F1        {d['f1']:.3f}")
    print(f"   Sanne negative (korrekt taus på normal): {d['tn']}")
    if m["detected_total"]:
        print(f"   Av de {m['detected_total']} den oppdaget noe på, traff den riktig kode "
              f"{m['detected_right_code']} ganger ({100 * m['kode_gitt_deteksjon']:.0f}%)")

    print("\n2) KLASSIFISERING per WRc-kode")
    print(f"   {'kode':8s} {'støtte':>6s} {'TP':>4s} {'FP':>4s} {'FN':>4s} {'prec':>6s} {'recall':>7s} {'F1':>6s}")
    for k, c in m["per_klasse"].items():
        print(f"   {k:8s} {c['support']:6d} {c['tp']:4d} {c['fp']:4d} {c['fn']:4d} "
              f"{c['precision']:6.3f} {c['recall']:7.3f} {c['f1']:6.3f}")
    print(f"\n   Makro-F1 (alle klasser med fasit vektet likt): {m['makro_f1']:.3f}  "
          f"[{m['makro_f1_klasser']} klasser]")
    print(f"   Mikro-F1 (vektet per eksempel):                {m['mikro_f1']:.3f}")

    print(f"\n3) TREFFSIKKERHET (gammelt samlemål): {m['korrekte']}/{total} = {100 * m['treffsikkerhet']:.1f}%")
    if m["parse_failures"]:
        print(f"\n   ADVARSEL: {m['parse_failures']}/{total} svar lot seg ikke parse som JSON "
              f"({100 * m['parse_failures'] / total:.1f}%) — de telles som 'ingen funn'.")
    if m["confusions"]:
        print("\nVanligste feil:")
        for k, v in m["confusions"].most_common(10):
            print(f"   {k:32s} {v}")
