"""Visuelt QA-ark for merkekvaliteten på rapportfunnene.

Lager én selvstendig HTML-fil der hvert funn vises som rapportfotoet (fasit)
ved siden av videoframen vi valgte, med kode, posisjon, likhetsscore og
tidsavvik fra det lineære estimatet.

Poenget: likhetsscoren alene beviser ingenting. Rørvegger likner på hverandre,
så to helt forskjellige steder i samme rør kan gi høy korrelasjon. Det eneste
som avgjør om merkingen er riktig, er å se på bildene. Dette arket gjør det
mulig å gjøre det på et par minutter i stedet for å åpne hundrevis av filer.

Sorterer dårligste treff først, siden det er der feilene sitter.

Bruk:
    python qa_sheet.py --parsed-dir C:\\rorinspektor-training\\reports_parsed \
        --out qa_rapportfunn.html --n 60
"""
import argparse
import base64
import json
from pathlib import Path

import cv2

from frame_align import imread_unicode

THUMB_W = 320


def data_uri(path, width=THUMB_W):
    """Leser, skalerer og base64-koder et bilde. Returnerer None hvis fila ikke
    kan leses — da vises et tydelig hull i arket i stedet for et ødelagt bilde."""
    try:
        img = imread_unicode(path)
    except Exception:
        return None
    if img is None:
        return None
    h, w = img.shape[:2]
    if w > width:
        img = cv2.resize(img, (width, max(1, int(h * width / w))), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
    if not ok:
        return None
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode()


CSS = """
body { font-family: system-ui, sans-serif; margin: 24px; background: #fafafa; color: #1a1a1a; }
h1 { font-size: 20px; margin-bottom: 4px; }
.intro { color: #555; max-width: 780px; line-height: 1.5; margin-bottom: 24px; font-size: 14px; }
.card { background: #fff; border: 1px solid #e0e0e0; border-radius: 8px; padding: 14px;
        margin-bottom: 14px; display: flex; gap: 16px; align-items: flex-start; }
.card.bad { border-color: #d33; border-width: 2px; }
.card.nomatch { border-color: #e8a33d; border-width: 2px; }
.imgs { display: flex; gap: 10px; }
.imgs figure { margin: 0; }
.imgs img { display: block; border-radius: 4px; background: #000; }
.imgs figcaption { font-size: 11px; color: #666; margin-top: 4px; text-align: center; }
.missing { width: 320px; height: 180px; background: #f0f0f0; border: 1px dashed #bbb;
           display: flex; align-items: center; justify-content: center; color: #888;
           font-size: 12px; border-radius: 4px; }
.meta { font-size: 13px; line-height: 1.7; min-width: 240px; }
.kode { font-weight: 600; font-size: 15px; }
.score { font-variant-numeric: tabular-nums; }
.score.low { color: #d33; font-weight: 600; }
.tag { display: inline-block; padding: 1px 7px; border-radius: 10px; font-size: 11px;
       background: #eee; color: #444; margin-left: 6px; }
.obs { color: #555; font-size: 12px; margin-top: 6px; max-width: 320px; }
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--parsed-dir", required=True)
    ap.add_argument("--findings", default="findings_with_video.json")
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=60, help="Antall funn i arket. 0 = alle.")
    ap.add_argument("--order", choices=["worst", "position", "random"], default="worst",
                    help="worst = laveste likhetsscore først (der feilene sitter).")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    parsed_dir = Path(args.parsed_dir)
    findings = json.loads((parsed_dir / args.findings).read_text(encoding="utf-8"))

    if args.order == "worst":
        # None-score (ingen forankring gjort) regnes som dårligst — de er
        # nettopp de vi ikke har noen kontroll på.
        findings.sort(key=lambda f: (f.get("match_score") is not None, f.get("match_score") or -1))
    elif args.order == "position":
        findings.sort(key=lambda f: (f.get("address", ""), f.get("posisjon_m", 0)))
    else:
        import random
        random.Random(args.seed).shuffle(findings)

    if args.n:
        findings = findings[:args.n]

    rows = []
    for f in findings:
        score = f.get("match_score")
        vf = f.get("video_frame")
        cls = "card"
        if score is None:
            cls += " nomatch"
        elif score < 0.5:
            cls += " bad"

        thumb = data_uri(parsed_dir / f["image"]) if f.get("image") else None
        frame = data_uri(parsed_dir / vf) if vf else None

        def fig(uri, caption):
            if uri:
                return f'<figure><img src="{uri}"><figcaption>{caption}</figcaption></figure>'
            return f'<figure><div class="missing">mangler</div><figcaption>{caption}</figcaption></figure>'

        est = f.get("video_frame_est_time_s")
        act = f.get("video_frame_time_s")
        drift = f"{act - est:+.1f}s fra estimatet" if (est is not None and act is not None) else "—"
        score_txt = "ingen forankring" if score is None else f"{score:.3f}"
        score_cls = "score low" if (score is not None and score < 0.5) else "score"
        brukt = "videoframe" if frame else ("rapportfoto" if thumb else "INGENTING — funnet går tapt")

        rows.append(f"""
<div class="{cls}">
  <div class="imgs">
    {fig(thumb, "rapportfoto (fasit)")}
    {fig(frame, "valgt videoframe")}
  </div>
  <div class="meta">
    <div class="kode">{f.get('kode', '?')} <span class="tag">{f.get('posisjon_m', '?')} m</span></div>
    <div>{f.get('address', '')}</div>
    <div>Likhet: <span class="{score_cls}">{score_txt}</span></div>
    <div>Tidsavvik: {drift}</div>
    <div>Gradering: {f.get('gradering') if f.get('gradering') is not None else '—'} &nbsp;
         Klokke: {f.get('klokke_fra') if f.get('klokke_fra') is not None else '—'}</div>
    <div>Brukes i trening: <b>{brukt}</b></div>
    <div class="obs">{f.get('observasjon', '')}</div>
  </div>
</div>""")

    n_bad = sum(1 for f in findings if (f.get("match_score") or 1) < 0.5)
    n_none = sum(1 for f in findings if f.get("match_score") is None)

    html = f"""<!doctype html>
<html lang="no"><head><meta charset="utf-8">
<title>QA — rapportfunn</title><style>{CSS}</style></head><body>
<h1>QA-ark: stemmer merkingen?</h1>
<div class="intro">
Venstre bilde er rapportens eget foto — det er fasit for hvilken frame funnet
gjelder. Høyre bilde er videoframen vi valgte ut. <b>Viser de samme sted i røret?</b>
Hvis ikke, er eksempelet feilmerket og trekker modellen i feil retning.
Likhetsscoren er bare en pekepinn: rørvegger likner på hverandre, så en høy score
kan skjule et feiltreff. Bildene avgjør, ikke tallet.
<br><br>
{len(findings)} funn vist, sortert «{args.order}».
Rød ramme = lav score. Oransje ramme = ingen forankring (ingen rapportfoto å matche mot,
frame tatt på det lineære estimatet — samme usikkerhet som før).
<br>
Lav score: <b>{n_bad}</b> &nbsp;&middot;&nbsp; uten forankring: <b>{n_none}</b>
</div>
{''.join(rows)}
</body></html>"""

    out = Path(args.out)
    out.write_text(html, encoding="utf-8")
    size_mb = out.stat().st_size / 1024 / 1024
    print(f"Skrev {out} ({size_mb:.1f} MB, {len(findings)} funn)")
    print(f"  lav score (<0.5): {n_bad}")
    print(f"  uten forankring:  {n_none}")
    print("\nÅpne fila i nettleser og se gjennom. Finner du feilpar, juster --min-score "
          "i match_videos.py og kjør den på nytt.")


if __name__ == "__main__":
    main()
