"""Extract structured findings + embedded photos from real Wastewater AS /
Zapit PDF inspection reports.

Each report has: a summary table (Posisjon/Kode/Observasjon/Gradering) and,
later in the document, per-finding "Foto fra <segment>" pages where each
embedded photo is preceded by a one-line caption in the same
CODE POSITION OBSERVATION format. We parse the caption pages (they're
1:1 with real photos, unlike the summary table which has no images).

Usage:
    python parse_reports.py --reports-dir "C:\\Users\\caspe\\Downloads\\rapp" --out C:\\rorinspektor-training\\reports_parsed
"""
import argparse
import json
import re
from pathlib import Path

import fitz  # pymupdf

# Matches lines like:
#   "DF 12,30m Deformasjon, Gradering 2, Type: Punkt, Kl 11-1"
#   "TK-PG 6,30m Tilkopling, Type: Prefabrikert grenrør, Kl 2-3"
#   "ME-PLA-BET 3,50m Materialendring fra Plast til Betong 125mm"
CAPTION_RE = re.compile(
    r"^(?P<code>[A-ZÆØÅ]{2,3}(?:\d)?(?:-[A-ZÆØÅ0-9]{2,6}){0,2})\s+"
    r"(?P<pos>\d+[,.]\d+)m\s+"
    r"(?P<text>.+)$"
)

# Non-defect marker codes seen in real reports (segment start/end), confirmed
# from actual report text, not guessed:
MARKER_CODES = {"SI", "SI-SL", "IF"}

GRADE_RE = re.compile(r"Gradering\s+(\d)")
KLOKKE_RE = re.compile(r"Kl\s+(\d{1,2})(?:-(\d{1,2}))?")


def find_captions_on_page(page):
    """Return list of (bbox, code, pos_m, text) for finding-caption lines on this page."""
    results = []
    d = page.get_text("dict")
    for block in d.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            line_text = "".join(span["text"] for span in line["spans"]).strip()
            m = CAPTION_RE.match(line_text)
            if m:
                bbox = line["bbox"]
                results.append((bbox, m.group("code"), m.group("pos").replace(",", "."), m.group("text")))
    return results


OVER_TOLERANSE_PT = 3.0


def image_above_caption(caption_bbox, img_infos, used_xrefs):
    """Bildet rett over bildeteksten (vannrett overlapp, ubrukt), ellers None."""
    cx0, cy0, cx1 = caption_bbox[0], caption_bbox[1], caption_bbox[2]
    best = None
    for y0, xref, ibbox in img_infos:
        if xref in used_xrefs or ibbox.y1 > cy0 + OVER_TOLERANSE_PT:
            continue
        if ibbox.x1 <= cx0 or ibbox.x0 >= cx1:
            continue
        if best is None or ibbox.y1 > best[2].y1:
            best = (y0, xref, ibbox)
    return best


def extract_report(pdf_path, out_dir):
    doc = fitz.open(pdf_path)
    address = pdf_path.stem
    findings = []
    markers = []
    img_dir = out_dir / "images" / address.replace(" ", "_")
    img_dir.mkdir(parents=True, exist_ok=True)

    img_counter = 0
    for page_num, page in enumerate(doc):
        captions = find_captions_on_page(page)
        if not captions:
            continue

        # Get image blocks with their bbox on this page, sorted top-to-bottom.
        img_infos = []
        for img in page.get_images(full=True):
            xref = img[0]
            try:
                bbox = page.get_image_bbox(img)
            except Exception:
                continue
            img_infos.append((bbox.y0, xref, bbox))
        img_infos.sort(key=lambda t: t[0])

        captions.sort(key=lambda t: t[0][1])  # sort by y0

        # Hver bildetekst får bildet rett OVER seg; bildeteksten står under
        # bildet i ekte rapporter (kontrollert 17.12.2026). Samme regel som
        # training/parse_reports.py. Markører tar også sitt bilde.
        used_xrefs = set()
        for bbox, code, pos_m, text in captions:
            best = image_above_caption(bbox, img_infos, used_xrefs)
            if best is not None:
                used_xrefs.add(best[1])
            if code in MARKER_CODES:
                markers.append({"address": address, "kode": code, "posisjon_m": float(pos_m), "text": text})
                continue
            image_rel = None
            if best is not None:
                _, xref, ibbox = best
                try:
                    pix = fitz.Pixmap(doc, xref)
                    if pix.n - pix.alpha >= 4:
                        pix = fitz.Pixmap(fitz.csRGB, pix)
                    img_counter += 1
                    img_name = f"{img_counter:04d}.jpg"
                    pix.save(str(img_dir / img_name))
                    image_rel = f"images/{address.replace(' ', '_')}/{img_name}"
                except Exception as e:
                    print(f"  ADVARSEL: kunne ikke lagre bilde for {code} @ {pos_m}m: {e}")

            grade_m = GRADE_RE.search(text)
            klokke_m = KLOKKE_RE.search(text)
            findings.append({
                "address": address,
                "page": page_num,
                "posisjon_m": float(pos_m),
                "kode": code,
                "observasjon": text,
                "gradering": int(grade_m.group(1)) if grade_m else None,
                "klokke_fra": int(klokke_m.group(1)) if klokke_m else None,
                "klokke_til": int(klokke_m.group(2)) if (klokke_m and klokke_m.group(2)) else None,
                "image": image_rel,
            })

    return address, findings, markers


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reports-dir", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    all_findings = []
    all_markers = []
    code_counts = {}
    for pdf_path in sorted(Path(args.reports_dir).glob("*.pdf")):
        address, findings, markers = extract_report(pdf_path, out_dir)
        with_image = sum(1 for f in findings if f["image"])
        print(f"{address}: {len(findings)} funn, {with_image} med bilde")
        all_findings.extend(findings)
        all_markers.extend(markers)
        for f in findings:
            code_counts[f["kode"]] = code_counts.get(f["kode"], 0) + 1

    (out_dir / "findings.json").write_text(json.dumps(all_findings, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "markers.json").write_text(json.dumps(all_markers, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\nTotalt {len(all_findings)} funn fra {len(list(Path(args.reports_dir).glob('*.pdf')))} rapporter")
    print(f"{sum(1 for f in all_findings if f['image'])} har tilknyttet bilde")
    print("\nKodefordeling:")
    for k, v in sorted(code_counts.items(), key=lambda x: -x[1]):
        print(f"  {k:15s} {v}")


if __name__ == "__main__":
    main()
