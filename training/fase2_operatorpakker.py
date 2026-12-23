"""Fase 2: pakker for operatørbeslutninger, og telling av svarene.

Kommandoer:

  bygg  Lager pakkene i en ny lokal mappe som git ignorerer:
          A  de 20 TK-forslagene fra 13.09 (Claudes forslag, ikke fasit);
          C  de 117 kandidatnegative bildene (runde 1 er de 30 fra Casper-pakken);
          D  de øvrige 160 USER_REVIEW-radene (43 TK først, så 117 RE).
        Hver rad får et kontaktark og tomme beslutningsfelt. Verktøyet fyller
        aldri ut en beslutning.
  tell  Leser de utfylte CSV-ene og avviser ugyldige svar. Teller utfallet per
        bilde og viser avstanden til kravene i fp-tk-re-v1 og fp-tk-v1.

Radene fra ML-009.2 (pakke B) vurderes i kjøringens egne CSV-er (fase 0) og lages
ikke her.

Regler, i tråd med CLAUDE.md:
* NO_FINDING på en boks gjør aldri bildet negativt alene. Bildet blir negativt
  bare når operatøren har oppgitt at hele bildet er kontrollert.
* Et negativt bilde gjelder fp-tk-re-v1 bare når hele bildet er kontrollert for
  både TK og RE. Er bare TK kontrollert, gjelder det bare fp-tk-v1 (beslutning 9).
* Et uklart bilde er EXCLUDE og aldri negativt.
* En klasse uten boks ("TEGNES") telles som ventende, ikke som treningsklar.
* Hver beslutning må ha vurdert_av og dato.

Bildene, filnavnene og de lokale stiene inneholder kundedata. Derfor nekter
«bygg» å skrive inne i repoet, med mindre git ignorerer utmappen.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import functools
import hashlib
import importlib.util
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path, PureWindowsPath

REPO_ROOT = Path(__file__).resolve().parent.parent
REVIEW = REPO_ROOT / ".codex_review"
PACKAGE_1309 = REVIEW / "casper_review_package_20260906"

DEFAULT_SOURCES = {
    "user_review": REVIEW / "tk_re_postcheck_user_review_20260905.csv",
    "tk_boxes": REVIEW / "tk_full_review_20260903" / "tk_boxes_with_neighbors.csv",
    "re_boxes": REVIEW / "re_full_review_20260904" / "re_boxes_with_neighbors.csv",
    "claude_tk": PACKAGE_1309 / "vurdering_claude_tk_20260913.csv",
    "tk_priority": REVIEW / "tk_user_review_priority_20261113.csv",
    "candidate_negative": REVIEW / "tk_re_postcheck_candidate_negative_20260905.csv",
    "negative_round1": PACKAGE_1309 / "candidate_negative_batch.csv",
}
DEFAULT_BASELINE = REVIEW / "reviewed_candidate_v2_freeze_gate_result_20260905.json"
BASELINE_SEED = 42
SIM_PATH = REPO_ROOT / "training" / "simulate_freeze_gate.py"
FULL_PRECISION_PATH = REPO_ROOT / "training" / "full_precision_bbox.py"

FORMAT_VERSION = "fase2-operatorpakker-v1"
MANIFEST_FILE = "pakke_manifest.json"
DECISION_FILE = "beslutninger.csv"
SHEET_DIR = "kontaktark"
PACKAGES = {"A": "A_tk_forslag_1309", "C": "C_kandidatnegative", "D": "D_user_review"}

BOX_DECISIONS = ("KEEP", "CLAUDE_BOKS", "ADJUST", "RECLASS", "NO_FINDING", "EXCLUDE", "UNRESOLVED")
IMAGE_DECISIONS = ("NEGATIVE", "FUNN", "EXCLUDE", "UNRESOLVED")
CLASSES = ("TK", "RE", "RB", "FS")
ACTIVE_CLASSES = ("TK", "RE")
CLASS_NAME = {"TK": "stikkledning", "RE": "retningsendring"}
YES_NO = ("JA", "NEI")
DRAW = "TEGNES"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MIDT_RE = re.compile(r"^(?P<prefix>.*__)midt(?:_pluss30s|_minus30s)?$")

BOX_FIXED = ["nr", "pakke", "run", "review_id", "stem", "gruppe", "kategori", "bilde_funnet", "kontaktark",
             "naboer", "andre_bokser", "opprinnelig_boks", "forslag", "forslag_boks", "forslag_begrunnelse",
             "tidligere_begrunnelse"]
BOX_DECISION_COLUMNS = ["beslutning", "ny_klasse", "ny_boks", "annen_tk_i_bildet", "annen_re_i_bildet",
                        "vurdert_av", "dato", "merknad"]
IMAGE_FIXED = ["nr", "pakke", "runde", "stem", "gruppe", "bilde_funnet", "kontaktark", "tidligere_grunnlag"]
IMAGE_DECISION_COLUMNS = ["beslutning", "vurdert_for_tk", "vurdert_for_re", "bokser", "vurdert_av", "dato",
                          "merknad"]
# Kolonnene som identifiserer en rad. Endres de, avviser «tell» filen. Boksene er med, så KEEP og
# CLAUDE_BOKS alltid kontrolleres mot boksen pakken ble laget med.
IDENTITY = {"A": ("nr", "run", "review_id", "stem", "gruppe", "opprinnelig_boks", "forslag_boks"),
            "D": ("nr", "run", "review_id", "stem", "gruppe", "opprinnelig_boks", "forslag_boks"),
            "C": ("nr", "stem", "gruppe")}

# Presisjonen til originalboksen. Boks-CSV-ene er avrundet til 6 desimaler; kildefilene har flere.
PRECISION_SOURCE = "kilde"
PRECISION_ROUNDED = "6_desimaler"
PRECISION_MISMATCH = "kilde_avviker"

# fp-tk-v1 finnes ikke i server/dataset_taxonomies.json ennå. Tallene er hentet fra
# beslutning 10 i ML-planen (PR #22) og utgangsporten for fase 3 i PLAN_RESTEN (PR #25).
FP_TK_V1_REQUIREMENTS = {
    "minTkInTest": 30,
    "minAddressGroupsWithTkInTest": 10,
    "minTkNegatives": 20,
    "estimatedTkTotal": 200,
    "source": "Beslutning 10 i ML-planen (PR #22) og fase 3 i PLAN_RESTEN (PR #25). Ikke i dataset_taxonomies.json.",
}


class PackageError(Exception):
    """Feil som stopper kommandoen med en forklaring."""


# ---------------------------------------------------------------- felles hjelpere


def load_simulator():
    spec = importlib.util.spec_from_file_location("_fase2_sim", SIM_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def read_csv(path: Path) -> list[dict]:
    """Les CSV med komma eller semikolon som skilletegn (Excel med norsk oppsett bruker semikolon)."""
    text = path.read_text(encoding="utf-8-sig")
    header = text.split("\n", 1)[0]
    delimiter = ";" if header.count(";") > header.count(",") else ","
    return list(csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter))


def write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="raise")
        writer.writeheader()
        for row in rows:
            writer.writerow({c: row.get(c, "") for c in columns})


def stem_of(review_id: str) -> str:
    return review_id.split("#", 1)[0]


def file_stem(path_text: str) -> str:
    name = PureWindowsPath(path_text).name if "\\" in path_text else Path(path_text).name
    return Path(name).stem


def format_box(box: tuple[float, float, float, float]) -> str:
    return ";".join(f"{v:.6f}" for v in box)


def format_box_exact(box: tuple[float, float, float, float]) -> str:
    """Som format_box, men uten avrunding: teksten leses tilbake til nøyaktig samme tall."""
    return ";".join(format(Decimal(repr(v)), "f") for v in box)


@functools.lru_cache(maxsize=1)
def _full_precision_module():
    spec = importlib.util.spec_from_file_location("_fase2_full_precision", FULL_PRECISION_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def full_precision_box(review_id: str, origin: str, run: str) -> tuple[float, float, float, float] | None:
    """Originalboksen med kildefilens egen presisjon, eller None hvis kilden ikke finnes.

    En boks helt inntil bildekanten kan etter avrunding til 6 desimaler havne et hårstrå utenfor og feile
    boksporten. Oppslaget er det samme som build_reviewed_candidate_v2.py bruker.
    """
    box = _full_precision_module().get_full_precision_bbox(review_id, origin, run, REPO_ROOT)
    return None if box is None else tuple(float(box[k]) for k in ("cx", "cy", "w", "h"))


def parse_box(text: str) -> tuple[float, float, float, float]:
    """Tolk «cx;cy;w;h» med punktum eller komma som desimaltegn."""
    parts = [p.strip().replace(",", ".") for p in text.split(";")]
    if len(parts) != 4:
        raise ValueError("boksen må ha fire tall: cx;cy;w;h")
    try:
        values = tuple(float(p) for p in parts)
    except ValueError as exc:
        raise ValueError("boksen inneholder noe som ikke er et tall") from exc
    if not all(math.isfinite(v) for v in values):
        raise ValueError("boksen inneholder et ugyldig tall")
    return values  # type: ignore[return-value]


def safe_name(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", text).strip("_")[:80]


def ascii_text(text: str) -> str:
    return text.encode("ascii", "replace").decode("ascii")


def git_commit() -> str:
    try:
        result = subprocess.run(["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], capture_output=True,
                                text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return ""
    return result.stdout.strip()


def ensure_output_allowed(out: Path) -> None:
    """Nekt å skrive kundedata til en sti git kan spore."""
    out = out.resolve()
    if out.exists() and any(out.iterdir()):
        raise PackageError(f"Utmappen finnes og er ikke tom: {out}. Velg en ny mappe.")
    try:
        relative = out.relative_to(REPO_ROOT.resolve())
    except ValueError:
        return
    probe = (relative / DECISION_FILE).as_posix()
    try:
        result = subprocess.run(["git", "-C", str(REPO_ROOT), "check-ignore", "-q", probe], capture_output=True)
    except OSError as exc:
        raise PackageError("Utmappen ligger i repoet, og git kunne ikke kontrollere at den ignoreres.") from exc
    if result.returncode != 0:
        raise PackageError("Utmappen ligger i repoet, men git ignorerer den ikke. Bruk en mappe utenfor repoet "
                           "eller et navn som slutter på .local, for eksempel .codex_review/fase2_pakker.local")


# ---------------------------------------------------------------- bildeoppslag


class ImageFinder:
    """Finn bilder på lagret sti, ellers på filnavn under oppgitte rotmapper."""

    def __init__(self, roots: list[Path]):
        self.index: dict[str, list[Path]] = defaultdict(list)
        for root in roots:
            if not root.is_dir():
                raise PackageError(f"Bilderoten finnes ikke: {root}")
            for dirpath, _dirnames, filenames in os.walk(root):
                for name in filenames:
                    self.index[name.casefold()].append(Path(dirpath) / name)
        self.digests: dict[Path, str] = {}

    def digest(self, path: Path) -> str:
        if path not in self.digests:
            self.digests[path] = sha256_file(path)
        return self.digests[path]

    def find(self, stored: str) -> tuple[Path | None, str]:
        """Returner (sti, status). Status er funnet, mangler eller tvetydig."""
        if not stored:
            return None, "mangler"
        direct = Path(stored)
        if direct.is_file():
            return direct, "funnet"
        name = PureWindowsPath(stored).name if "\\" in stored else direct.name
        hits = self.index.get(name.casefold(), [])
        if not hits:
            return None, "mangler"
        if len({self.digest(h) for h in hits}) > 1:
            return None, "tvetydig"
        return hits[0], "funnet"

    def siblings(self, image: Path) -> list[Path]:
        """Zapit-bilder fra samme video heter …__midt, …__midt_pluss30s og …__midt_minus30s."""
        match = MIDT_RE.match(image.stem)
        if not match:
            return []
        found = []
        for suffix in ("midt_minus30s", "midt", "midt_pluss30s"):
            candidate = image.with_name(f"{match['prefix']}{suffix}{image.suffix}")
            if candidate != image and candidate.is_file():
                found.append(candidate)
        return found


# ---------------------------------------------------------------- kontaktark


def _cv():
    import cv2
    import numpy as np
    return cv2, np


def read_image(path: Path):
    cv2, np = _cv()
    data = np.fromfile(str(path), dtype=np.uint8)  # tåler æ, ø og å i Windows-stier
    image = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if image is None:
        raise PackageError(f"Bildet kan ikke leses: {path.name}")
    return image


def write_jpg(path: Path, image) -> None:
    cv2, _np = _cv()
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if not ok:
        raise PackageError(f"Kontaktarket kunne ikke kodes: {path.name}")
    encoded.tofile(str(path))


def fit_height(image, height: int):
    cv2, _np = _cv()
    h, w = image.shape[:2]
    return cv2.resize(image, (max(1, round(w * height / h)), height), interpolation=cv2.INTER_AREA)


def draw_box(image, box, color, label: str, thickness: int = 3):
    cv2, _np = _cv()
    h, w = image.shape[:2]
    cx, cy, bw, bh = box
    p1 = (int((cx - bw / 2) * w), int((cy - bh / 2) * h))
    p2 = (int((cx + bw / 2) * w), int((cy + bh / 2) * h))
    cv2.rectangle(image, p1, p2, color, thickness)
    y = p1[1] - 6 if p1[1] >= 24 else p1[1] + 22  # inni boksen når den ligger helt øverst
    cv2.putText(image, ascii_text(label), (p1[0] + 4, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)


def zoom(clean, boxes, height: int):
    """Utsnitt uten påtegning rundt boksene, så kantene ikke dekkes av streker.

    Dekker utsnittet det meste av bildet, vises hele bildet uten påtegning i stedet.
    """
    h, w = clean.shape[:2]
    x1 = min(cx - bw / 2 for cx, _cy, bw, _bh in boxes)
    x2 = max(cx + bw / 2 for cx, _cy, bw, _bh in boxes)
    y1 = min(cy - bh / 2 for _cx, cy, _bw, bh in boxes)
    y2 = max(cy + bh / 2 for _cx, cy, _bw, bh in boxes)
    mx, my = max(0.04, (x2 - x1) * 0.25), max(0.04, (y2 - y1) * 0.25)
    left, right = max(0.0, x1 - mx), min(1.0, x2 + mx)
    top, bottom = max(0.0, y1 - my), min(1.0, y2 + my)
    if (right - left) * (bottom - top) > 0.6:
        return fit_height(clean, height)
    return fit_height(clean[int(top * h):int(bottom * h), int(left * w):int(right * w)], height)


def compose_sheet(title: str, panels: list, strip: list[tuple[object, str]]):
    """Tittel øverst, hovedpaneler i én rad og eventuelle nabobilder under."""
    cv2, np = _cv()
    main = np.hstack([p for p in panels])
    rows = [main]
    if strip:
        thumbs = []
        for image, label in strip:
            thumb = fit_height(image, 220)
            cv2.putText(thumb, ascii_text(label)[:40], (6, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)
            thumbs.append(thumb)
        rows.append(np.hstack(thumbs))
    width = max(r.shape[1] for r in rows)
    rows = [np.hstack([r, np.zeros((r.shape[0], width - r.shape[1], 3), dtype=np.uint8)]) if r.shape[1] < width
            else r for r in rows]
    header = np.full((44, width, 3), 32, dtype=np.uint8)
    cv2.putText(header, ascii_text(title)[:150], (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    return np.vstack([header, *rows])


def render_box_sheet(row: dict, image_path: Path, others: list[tuple[str, tuple]], neighbors: list[Path],
                     target: Path) -> None:
    image = read_image(image_path)
    full = image.copy()
    focus = []
    for other_id, box in others:
        draw_box(full, box, (0, 220, 255), other_id.split("#")[-1], 2)
    if row["opprinnelig_boks"]:
        box = parse_box(row["opprinnelig_boks"])
        draw_box(full, box, (0, 0, 255), f"{row['run']} {row['review_id'].split('#')[-1]}")
        focus.append(box)
    if row["forslag_boks"]:
        box = parse_box(row["forslag_boks"])
        draw_box(full, box, (0, 200, 0), "forslag")
        focus.append(box)
    panels = [fit_height(full, 640)]
    panels.append(zoom(image, focus, 640) if focus else fit_height(image, 640))
    strip = [(read_image(p), p.stem) for p in neighbors[:4]]
    title = f"{row['pakke']}-{row['nr']}  {row['review_id']}  gruppe {row['gruppe']}  {row['kategori']}"
    if row["forslag"]:
        title += f"  forslag: {row['forslag']}"
    write_jpg(target, compose_sheet(title, panels, strip))


def render_image_sheet(row: dict, image_path: Path, target: Path) -> None:
    """Hele bildet og en kontrastforsterket kopi. Ingen gamle bokser, så hele bildet vurderes likt."""
    cv2, _np = _cv()
    image = read_image(image_path)
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
    lab[:, :, 0] = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8)).apply(lab[:, :, 0])
    enhanced = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    title = (f"{row['pakke']}-{row['nr']}  runde {row['runde']}  {row['stem']}  gruppe {row['gruppe']}"
             "  (til hoyre: kontrastforsterket)")
    write_jpg(target, compose_sheet(title, [fit_height(image, 640), fit_height(enhanced, 640)], []))


# ---------------------------------------------------------------- bygg


def load_sources(paths: dict[str, Path]) -> dict[str, list[dict]]:
    missing = [name for name, path in paths.items() if not path.is_file()]
    if missing:
        raise PackageError("Kildefiler mangler: " + ", ".join(missing))
    return {name: read_csv(path) for name, path in paths.items()}


def category(reason: str) -> str:
    for key in ("TEMPORAL_CONTEXT_NEEDED", "VERIFY_DISAGREEMENT", "MISSING_SOURCE"):
        if key in reason:
            return key
    return "OTHER"


def plan_rows(src: dict[str, list[dict]]) -> dict[str, list[dict]]:
    """Fordel kildene på pakkene A, C og D. Kaster feil ved overlapp eller manglende rader."""
    boxes = {"TK": {r["review_id"]: r for r in src["tk_boxes"]}, "RE": {r["review_id"]: r for r in src["re_boxes"]}}
    by_stem: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for run, table in boxes.items():
        for review_id in table:
            by_stem[stem_of(review_id)].append((run, review_id))

    user_review = {(r["run"], r["review_id"]): r for r in src["user_review"]}
    if len(user_review) != len(src["user_review"]):
        raise PackageError("USER_REVIEW-køen har samme (run, review_id) flere ganger.")

    def box_row(package: str, nr: int, run: str, review_id: str, proposal: dict | None) -> dict:
        source = user_review[(run, review_id)]
        original = boxes[run].get(review_id)
        if original is None:
            raise PackageError(f"Ingen originalboks for {run} {review_id}.")
        stem = stem_of(review_id)
        others = [rid for other_run, rid in by_stem[stem] if (other_run, rid) != (run, review_id)]
        claude_box = (proposal or {}).get("claude_ny_bbox_cx_cy_w_h", "").strip()
        csv_box = tuple(float(original[k]) for k in ("cx", "cy", "w", "h"))
        exact = full_precision_box(review_id, original.get("origin", ""), run)
        precision = PRECISION_SOURCE if exact else PRECISION_ROUNDED
        if exact and max(abs(a - b) for a, b in zip(exact, csv_box)) > 1e-6:
            exact, precision = None, PRECISION_MISMATCH  # kildefilen er endret etter at CSV-en ble laget
        return {
            "nr": str(nr), "pakke": package, "run": run, "review_id": review_id, "stem": stem,
            "gruppe": original["inspection_group"], "kategori": category(source["post_check_reason"]),
            "opprinnelig_boks": format_box_exact(exact or csv_box),
            "forslag": (proposal or {}).get("claude_forslag", ""),
            "forslag_boks": format_box(parse_box(claude_box)) if claude_box else "",
            "forslag_begrunnelse": (proposal or {}).get("claude_begrunnelse", ""),
            "tidligere_begrunnelse": source["post_check_reason"],
            "andre_bokser": ";".join(others),
            "_precision": precision,
            "_source_path": original["source_path"] or source["path"],
            "_neighbors": [p for p in original.get("neighbor_paths", "").split(";") if p],
            "_others": [(rid, boxes[o_run][rid]) for o_run, rid in by_stem[stem] if (o_run, rid) != (run, review_id)],
        }

    claude = src["claude_tk"]
    package_a = []
    for nr, proposal in enumerate(claude, 1):
        key = (proposal["run"], proposal["review_id"])
        if key not in user_review:
            raise PackageError(f"Forslaget {proposal['review_id']} finnes ikke i USER_REVIEW-køen.")
        package_a.append(box_row("A", nr, *key, proposal))
    in_a = {(r["run"], r["review_id"]) for r in package_a}

    priority = {r["review_id"]: int(r["prioritet"]) for r in src["tk_priority"]}
    tk_rest = sorted((k for k in user_review if k[0] == "TK" and k not in in_a),
                     key=lambda k: (priority.get(k[1], 10**6), k[1]))
    re_rest = sorted((k for k in user_review if k[0] == "RE"),
                     key=lambda k: (boxes["RE"].get(k[1], {}).get("inspection_group", ""), k[1]))
    package_d = [box_row("D", nr, *key, None) for nr, key in enumerate(tk_rest + re_rest, 1)]

    review_stems = {r["stem"] for r in package_a + package_d}
    negatives = {r["stem"]: r for r in src["candidate_negative"]}
    if len(negatives) != len(src["candidate_negative"]):
        raise PackageError("Kandidatnegative har samme stamme flere ganger.")
    overlap = review_stems & set(negatives)
    if overlap:
        raise PackageError(f"{len(overlap)} bilder står både i USER_REVIEW og blant kandidatnegative.")
    round1 = [r["review_id_or_stem"] for r in src["negative_round1"]]
    unknown = [s for s in round1 if s not in negatives]
    if unknown:
        raise PackageError(f"{len(unknown)} bilder i runde 1 finnes ikke blant kandidatnegative.")
    rest_by_group: dict[str, list[str]] = defaultdict(list)
    for stem in sorted(set(negatives) - set(round1)):
        rest_by_group[negatives[stem]["group"]].append(stem)
    round2 = []
    while any(rest_by_group.values()):  # én per gruppe om gangen gir flest grupper tidlig
        for group in sorted(rest_by_group):
            if rest_by_group[group]:
                round2.append(rest_by_group[group].pop(0))
    package_c = []
    for nr, (stem, runde) in enumerate([(s, "1") for s in round1] + [(s, "2") for s in round2], 1):
        source = negatives[stem]
        package_c.append({"nr": str(nr), "pakke": "C", "runde": runde, "stem": stem, "gruppe": source["group"],
                          "tidligere_grunnlag": source["evidence"], "_source_path": source["image_path"]})
    return {"A": package_a, "C": package_c, "D": package_d}


def build(args) -> int:
    out = Path(args.ut)
    ensure_output_allowed(out)
    paths = dict(DEFAULT_SOURCES)
    for override in args.kilde:
        name, _, value = override.partition("=")
        if name not in paths or not value:
            raise PackageError(f"Ukjent kilde «{name}». Gyldige: {', '.join(paths)}")
        paths[name] = Path(value)
    rows = plan_rows(load_sources(paths))
    finder = ImageFinder([Path(r) for r in args.bilderot])

    # Skriv til en midlertidig mappe og gi den riktig navn til slutt, så en feil aldri etterlater en halv
    # pakke. Navnet slutter likt med utmappen, så git ignorerer også den midlertidige mappen.
    out.parent.mkdir(parents=True, exist_ok=True)
    temp = out.parent / f".tmp-{os.getpid()}-{out.name}"
    if temp.exists():
        shutil.rmtree(temp)
    try:
        manifest = write_packages(temp, rows, finder, paths)
        if out.exists():
            out.rmdir()  # tom, kontrollert i ensure_output_allowed
        os.replace(temp, out)
    except BaseException:
        shutil.rmtree(temp, ignore_errors=True)
        raise

    for key, folder in PACKAGES.items():
        status = Counter(e["bildeStatus"] for e in manifest["pakker"][key]["rader"])
        print(f"{folder}: {sum(status.values())} rader, bilde funnet {status['funnet']}, "
              f"mangler {status['mangler']}, tvetydig {status['tvetydig']}")
        if key != "C":
            precision = Counter(e["opprinneligBoksPresisjon"] for e in manifest["pakker"][key]["rader"])
            print(f"  originalboks med kildens presisjon {precision[PRECISION_SOURCE]}, bare 6 desimaler "
                  f"{precision[PRECISION_ROUNDED]}, kilden avviker {precision[PRECISION_MISMATCH]}")
    print(f"Pakkene ligger i {out.resolve()}")
    return 0


def write_packages(out: Path, rows: dict[str, list[dict]], finder: ImageFinder, paths: dict[str, Path]) -> dict:
    out.mkdir(parents=True)
    manifest = {
        "format": FORMAT_VERSION, "laget": dt.datetime.now().isoformat(timespec="seconds"), "gitCommit": git_commit(),
        "kilder": {name: {"fil": str(path), "sha256": sha256_file(path)} for name, path in paths.items()},
        "pakker": {}, "baselineSeed": BASELINE_SEED,
    }
    for key, folder in PACKAGES.items():
        target = out / folder
        (target / SHEET_DIR).mkdir(parents=True)
        entries = []
        for row in rows[key]:
            image, status = finder.find(row["_source_path"])
            sheet_name = f"{int(row['nr']):03d}_{safe_name(row.get('review_id') or row['stem'])}.jpg"
            row["bilde_funnet"] = {"funnet": "JA", "mangler": "NEI", "tvetydig": "TVETYDIG"}[status]
            neighbors: list[Path] = []
            if image is not None:
                if key == "C":
                    render_image_sheet(row, image, target / SHEET_DIR / sheet_name)
                else:
                    for stored in row["_neighbors"]:
                        found, found_status = finder.find(stored)
                        if found is not None and found_status == "funnet" and found != image:
                            neighbors.append(found)
                    if not neighbors:
                        neighbors = finder.siblings(image)
                    others = [(rid, tuple(float(o[k]) for k in ("cx", "cy", "w", "h"))) for rid, o in row["_others"]]
                    render_box_sheet(row, image, others, neighbors, target / SHEET_DIR / sheet_name)
                row["kontaktark"] = f"{SHEET_DIR}/{sheet_name}"
            row["naboer"] = str(len(neighbors))
            entries.append({
                **{c: row[c] for c in IDENTITY[key]},
                "bildeStatus": status, "bilde": str(image) if image else "",
                "bildeSha256": finder.digest(image) if image else "",
                **({} if key == "C" else {"opprinneligBoksPresisjon": row["_precision"]}),
            })
        if key == "C":
            write_csv(target / DECISION_FILE, IMAGE_FIXED + IMAGE_DECISION_COLUMNS, rows[key])
        else:
            write_csv(target / DECISION_FILE, BOX_FIXED + BOX_DECISION_COLUMNS, rows[key])
        manifest["pakker"][key] = {"mappe": folder, "rader": entries}
    (out / MANIFEST_FILE).write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "LES_MEG.md").write_text(readme_text(), encoding="utf-8")
    return manifest


# ---------------------------------------------------------------- tell


class RowError(Exception):
    pass


def required(row: dict, column: str, allowed: tuple[str, ...]) -> str:
    value = row.get(column, "").strip().upper()
    if value not in allowed:
        raise RowError(f"{column} må være {' eller '.join(allowed)}")
    return value


def optional_yes_no(row: dict, column: str) -> str:
    value = row.get(column, "").strip().upper()
    if value not in ("", *YES_NO):
        raise RowError(f"{column} må være JA, NEI eller tom")
    return value


def checked_box(sim, text: str) -> tuple[float, float, float, float]:
    box = parse_box(text)
    if not sim.box_passes_gate(*box):
        raise RowError("boksen består ikke den tekniske boksporten (innenfor bildet, side ≤ 0,9 og areal ≤ 0,45)")
    return box


def common_checks(row: dict) -> None:
    if not row.get("vurdert_av", "").strip():
        raise RowError("vurdert_av mangler")
    date = row.get("dato", "").strip()
    if not DATE_RE.match(date):
        raise RowError("dato må skrives ÅÅÅÅ-MM-DD")
    try:
        dt.date.fromisoformat(date)
    except ValueError as exc:
        raise RowError("dato er ikke en gyldig dato") from exc


def interpret_box_row(sim, row: dict, precision: str = PRECISION_SOURCE) -> dict | None:
    """Returner beslutningen for én boksrad, None hvis den ikke er vurdert ennå."""
    decision = row.get("beslutning", "").strip().upper()
    if not decision:
        if any(row.get(c, "").strip() for c in BOX_DECISION_COLUMNS):
            raise RowError("beslutning mangler, men andre beslutningsfelt er fylt ut")
        return None
    if decision not in BOX_DECISIONS:
        raise RowError(f"ukjent beslutning «{decision}»; gyldige er {', '.join(BOX_DECISIONS)}")
    common_checks(row)
    new_class = row.get("ny_klasse", "").strip().upper()
    new_box = row.get("ny_boks", "").strip()
    result = {"decision": decision, "class": None, "box": None, "pending": False,
              "other_tk": optional_yes_no(row, "annen_tk_i_bildet"),
              "other_re": optional_yes_no(row, "annen_re_i_bildet")}
    if decision in ("KEEP", "CLAUDE_BOKS", "NO_FINDING", "EXCLUDE", "UNRESOLVED") and (new_class or new_box):
        raise RowError(f"ny_klasse og ny_boks skal være tomme ved {decision}")
    if decision == "KEEP":
        try:
            box = checked_box(sim, row["opprinnelig_boks"])
        except RowError as exc:
            if precision in (PRECISION_ROUNDED, PRECISION_MISMATCH):
                raise RowError(f"{exc}. Originalboksen har bare 6 desimaler, fordi kildefilen ikke ble funnet eller "
                               "var endret da pakken ble laget, og kan feile porten bare på grunn av avrunding. "
                               "Bygg pakkene på PC-en med originalfilene, eller bruk ADJUST") from exc
            raise
        result.update({"class": row["run"], "box": box})
    elif decision == "CLAUDE_BOKS":
        if not row.get("forslag_boks", "").strip():
            raise RowError("CLAUDE_BOKS krever at raden har en foreslått boks")
        result.update({"class": row["run"], "box": checked_box(sim, row["forslag_boks"])})
    elif decision in ("ADJUST", "RECLASS"):
        if decision == "ADJUST" and new_class not in ("", row["run"]):
            raise RowError("ADJUST beholder klassen; bruk RECLASS for ny klasse")
        if decision == "RECLASS" and (new_class not in CLASSES or new_class == row["run"]):
            raise RowError(f"RECLASS krever ny_klasse som er en annen enn {row['run']}: TK, RE, RB eller FS")
        if not new_box:
            raise RowError(f"{decision} krever ny_boks (cx;cy;w;h) eller {DRAW}")
        result["class"] = new_class or row["run"]
        if new_box.upper() == DRAW:
            result["pending"] = True
        else:
            result["box"] = checked_box(sim, new_box)
    return result


def interpret_image_row(sim, row: dict) -> dict | None:
    decision = row.get("beslutning", "").strip().upper()
    if not decision:
        if any(row.get(c, "").strip() for c in IMAGE_DECISION_COLUMNS):
            raise RowError("beslutning mangler, men andre beslutningsfelt er fylt ut")
        return None
    if decision not in IMAGE_DECISIONS:
        raise RowError(f"ukjent beslutning «{decision}»; gyldige er {', '.join(IMAGE_DECISIONS)}")
    common_checks(row)
    checked_tk = optional_yes_no(row, "vurdert_for_tk")
    checked_re = optional_yes_no(row, "vurdert_for_re")
    boxes_text = row.get("bokser", "").strip()
    result = {"decision": decision, "boxes": [], "pending": Counter(), "checked_tk": checked_tk == "JA",
              "checked_re": checked_re == "JA"}
    if decision == "NEGATIVE":
        if boxes_text:
            raise RowError("et negativt bilde kan ikke ha bokser")
        if checked_tk != "JA":
            raise RowError("NEGATIVE krever vurdert_for_tk=JA (hele bildet kontrollert for TK)")
    elif decision == "FUNN":
        if not boxes_text:
            raise RowError(f"FUNN krever bokser, for eksempel TK:cx;cy;w;h eller TK:{DRAW}")
        for part in boxes_text.split("|"):
            label, _, value = part.strip().partition(":")
            label = label.strip().upper()
            if label not in CLASSES or not value.strip():
                raise RowError("hver boks skrives KLASSE:cx;cy;w;h eller KLASSE:TEGNES, skilt med |")
            if value.strip().upper() == DRAW:
                result["pending"][label] += 1
            else:
                result["boxes"].append((label, checked_box(sim, value.strip())))
    elif boxes_text:
        raise RowError(f"bokser skal være tom ved {decision}")
    return result


def image_outcome_from_boxes(decisions: list[dict | None]) -> dict:
    """Slå sammen boksradene for ett bilde til ett utfall."""
    outcome = {"status": "", "classes": Counter(), "pending": Counter(), "scope": None, "tk_checked": False}
    kinds = {d["decision"] for d in decisions if d is not None}
    if "EXCLUDE" in kinds:  # gjelder hele bildet, også om andre rader for bildet ikke er fylt ut
        outcome["status"] = "EXCLUDE"
        return outcome
    if any(d is None for d in decisions):
        outcome["status"] = "IKKE_VURDERT" if all(d is None for d in decisions) else "IKKE_FERDIG"
        return outcome
    if "UNRESOLVED" in kinds:
        outcome["status"] = "UNRESOLVED"
        return outcome
    for d in decisions:
        if d["class"] is None:
            continue
        if d["pending"]:
            outcome["pending"][d["class"]] += 1
        else:
            outcome["classes"][d["class"]] += 1
    if any(d["other_tk"] == "JA" for d in decisions):
        outcome["pending"]["TK"] += 1
    if any(d["other_re"] == "JA" for d in decisions):
        outcome["pending"]["RE"] += 1
    outcome["tk_checked"] = all(d["other_tk"] == "NEI" for d in decisions)
    re_checked = all(d["other_re"] == "NEI" for d in decisions)
    return _finish(outcome, re_checked)


def image_outcome_from_image_row(decision: dict | None) -> dict:
    outcome = {"status": "", "classes": Counter(), "pending": Counter(), "scope": None, "tk_checked": False}
    if decision is None:
        outcome["status"] = "IKKE_VURDERT"
        return outcome
    if decision["decision"] in ("EXCLUDE", "UNRESOLVED"):
        outcome["status"] = decision["decision"]
        return outcome
    for label, _box in decision["boxes"]:
        outcome["classes"][label] += 1
    outcome["pending"].update(decision["pending"])
    outcome["tk_checked"] = decision["checked_tk"]
    return _finish(outcome, decision["checked_re"])


def _finish(outcome: dict, re_checked: bool) -> dict:
    active = {c: n for c, n in outcome["classes"].items() if c in ACTIVE_CLASSES and n}
    if any(outcome["pending"][c] for c in ACTIVE_CLASSES):
        outcome["status"] = "VENTER_PA_BOKS"
    elif active:
        outcome["status"] = "POSITIV"
    elif outcome["tk_checked"]:
        outcome["status"] = "NEGATIV"
        outcome["scope"] = "fp-tk-re-v1" if re_checked else "fp-tk-v1"
    else:
        # NO_FINDING uten kontroll av hele bildet gir aldri negativ.
        outcome["status"] = "KANDIDAT_NEGATIV"
    return outcome


def load_package(folder: Path, key: str, manifest_rows: list[dict]) -> list[dict]:
    path = folder / DECISION_FILE
    if not path.is_file():
        raise PackageError(f"Mangler {path}")
    rows = read_csv(path)
    if len(rows) != len(manifest_rows):
        raise PackageError(f"{folder.name}: {len(rows)} rader, men pakken ble laget med {len(manifest_rows)}. "
                           "Rader skal ikke legges til eller slettes.")
    for row, expected in zip(rows, manifest_rows):
        for column in IDENTITY[key]:
            if column not in expected:  # pakker laget før kolonnen ble en del av identiteten
                continue
            if row.get(column, "").strip() != expected[column]:
                raise PackageError(f"{folder.name} rad {expected['nr']}: kolonnen {column} er endret eller "
                                   "radene er sortert om. Bruk den opprinnelige rekkefølgen.")
    return rows


def count(args) -> int:
    root = Path(args.pakker)
    manifest = json.loads((root / MANIFEST_FILE).read_text(encoding="utf-8"))
    if manifest.get("format") != FORMAT_VERSION:
        raise PackageError(f"Ukjent pakkeformat: {manifest.get('format')}")
    sim = load_simulator()
    errors: list[str] = []
    images: dict[str, dict] = {}
    rows_by_stem: dict[str, list[tuple[str, dict, dict | None]]] = defaultdict(list)
    row_counts: dict[str, Counter] = {}

    for key, info in manifest["pakker"].items():
        rows = load_package(root / info["mappe"], key, info["rader"])
        counter: Counter = Counter()
        for row, entry in zip(rows, info["rader"]):
            try:
                decision = (interpret_image_row(sim, row) if key == "C" else
                            interpret_box_row(sim, row, entry.get("opprinneligBoksPresisjon", PRECISION_SOURCE)))
            except (RowError, ValueError) as exc:
                errors.append(f"{info['mappe']} rad {entry['nr']} ({entry.get('review_id') or entry['stem']}): {exc}")
                continue
            if decision is not None and entry["bildeStatus"] != "funnet":
                errors.append(f"{info['mappe']} rad {entry['nr']}: bildet ble ikke funnet da pakken ble laget, "
                              "så beslutningen kan ikke spores til et bilde")
                continue
            counter[decision["decision"] if decision else "IKKE_VURDERT"] += 1
            rows_by_stem[entry["stem"]].append((key, entry, decision))
        row_counts[key] = counter

    if errors:
        report = {"gyldig": False, "feil": errors}
        write_report(root, report, render_errors(errors))
        print(f"{len(errors)} feil. Ingen telling er laget. Se telling.md.", file=sys.stderr)
        return 1

    for stem, items in rows_by_stem.items():
        keys = {k for k, _e, _d in items}
        if keys == {"C"}:
            outcome = image_outcome_from_image_row(items[0][2])
        else:
            outcome = image_outcome_from_boxes([d for _k, _e, d in items])
        entry = items[0][1]
        outcome.update({"stem": stem, "group": entry["gruppe"], "sha256": entry["bildeSha256"],
                        "packages": sorted(keys)})
        images[stem] = outcome

    report = summarize(sim, images, row_counts, load_baseline(Path(args.grunnlinje)))
    write_report(root, report, render_report(report))
    print(render_report(report))
    return 0


def load_baseline(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    return {
        "file": str(path), "sha256": sha256_file(path),
        "classCounts": dict(data["class_counts"]), "confirmedNegatives": int(data["confirmed_negatives_in_gate"]),
        "splits": {s: {"negatives": int(v["negatives"]), "classes": dict(v["classes"])}
                   for s, v in data["splits"].items()},
    }


def summarize(sim, images: dict[str, dict], row_counts: dict[str, Counter], baseline: dict) -> dict:
    status = Counter(o["status"] for o in images.values())
    ready = Counter()
    pending = Counter()
    other = Counter()
    for o in images.values():
        if o["status"] == "POSITIV":
            ready.update({c: n for c, n in o["classes"].items() if c in ACTIVE_CLASSES})
        pending.update({c: n for c, n in o["pending"].items() if n})
        if o["status"] in ("POSITIV", "VENTER_PA_BOKS", "NEGATIV", "KANDIDAT_NEGATIV"):
            other.update({c: n for c, n in o["classes"].items() if c not in ACTIVE_CLASSES})
    negatives = Counter(o["scope"] for o in images.values() if o["status"] == "NEGATIV")
    re_only = [o for o in images.values() if o["status"] == "POSITIV" and not o["classes"].get("TK")]
    tk_negative_re_images = sum(1 for o in re_only if o["tk_checked"])

    digests = Counter(o["sha256"] for o in images.values()
                      if o["status"] in ("POSITIV", "NEGATIV") and o["sha256"])
    duplicates = sorted(d for d, n in digests.items() if n > 1)

    policy, class_names = sim.load_policy("fp-tk-re-v1")
    splits = {s: {"negatives": v["negatives"], "classes": {n: v["classes"].get(n, 0) for n in class_names}}
              for s, v in baseline["splits"].items()}
    totals = {n: baseline["classCounts"].get(n, 0) for n in class_names}
    total_negatives = baseline["confirmedNegatives"]
    new_groups: dict[str, set[str]] = {s: set() for s in splits}
    for o in images.values():
        if o["status"] == "POSITIV" or (o["status"] == "NEGATIV" and o["scope"] == "fp-tk-re-v1"):
            split = sim.split_for_group(o["group"], BASELINE_SEED)
            new_groups[split].add(o["group"])
            if o["status"] == "NEGATIV":
                splits[split]["negatives"] += 1
                total_negatives += 1
            for short, n in o["classes"].items():
                if short in CLASS_NAME:
                    splits[split]["classes"][CLASS_NAME[short]] += n
                    totals[CLASS_NAME[short]] += n
    gate_errors = []
    if duplicates:
        gate_errors.append(f"{len(duplicates)} bildefingeravtrykk forekommer i flere godkjente bilder.")
    low = {n: c for n, c in totals.items() if c < policy["minBoxesPerClass"]}
    if low:
        gate_errors.append(f"Minst {policy['minBoxesPerClass']} bokser per klasse: "
                           + ", ".join(f"{n}={c}" for n, c in low.items()) + ".")
    smallest = min(totals.values())
    ratio = max(totals.values()) / smallest if smallest else None
    if ratio is None or ratio > policy["maxClassRatio"]:
        shown = "uendelig" if ratio is None else f"{ratio:.2f}"
        gate_errors.append(f"Klasseforholdet er {shown}:1; maksimum er {policy['maxClassRatio']}:1.")
    if total_negatives < policy["minConfirmedNegatives"]:
        gate_errors.append(f"Minst {policy['minConfirmedNegatives']} bekreftede negative; har {total_negatives}.")
    for split, data in splits.items():
        missing = [n for n, c in data["classes"].items() if c == 0]
        if data["negatives"] == 0:
            missing.append("negative")
        if missing:
            gate_errors.append(f"{split} mangler {', '.join(missing)}.")
    tk_name, re_name = CLASS_NAME["TK"], CLASS_NAME["RE"]
    need = {
        "TK_for_minimum": max(0, policy["minBoxesPerClass"] - totals[tk_name]),
        "RE_for_minimum": max(0, policy["minBoxesPerClass"] - totals[re_name]),
        "TK_for_klasseforhold": max(0, math.ceil(totals[re_name] / policy["maxClassRatio"]) - totals[tk_name]),
        "negative": max(0, policy["minConfirmedNegatives"] - total_negatives),
    }

    tk_total = baseline["classCounts"].get(tk_name, 0) + ready["TK"]
    # Negative under fp-tk-re-v1 gjelder også fp-tk-v1 (beslutning 9), også grunnlinjens.
    tk_negatives = (baseline["confirmedNegatives"] + negatives["fp-tk-re-v1"] + negatives["fp-tk-v1"]
                    + tk_negative_re_images)
    tk_groups_new = sorted({o["group"] for o in images.values() if o["status"] == "POSITIV" and o["classes"].get("TK")})
    return {
        "gyldig": True,
        "rader": {k: dict(v) for k, v in row_counts.items()},
        "bilder": dict(status),
        "nyeBokserKlare": dict(ready),
        "nyeBokserVenterPaTegning": dict(pending),
        "rbFsRegistrert": dict(other),
        "negative": {"fp-tk-re-v1": negatives["fp-tk-re-v1"], "bareFpTkV1": negatives["fp-tk-v1"],
                     "reBilderVurdertForTk": tk_negative_re_images},
        "uavklartForTk": len(re_only) - tk_negative_re_images,
        "duplikater": len(duplicates),
        "fpTkReV1": {
            "seed": BASELINE_SEED, "policy": policy, "grunnlinje": {k: baseline[k] for k in ("file", "sha256")},
            "klasser": totals, "negative": total_negatives, "klasseforhold": ratio, "splitter": splits,
            "nyeGrupperPerSplitt": {s: len(g) for s, g in new_groups.items()},
            "mangler": need, "bestatt": not gate_errors, "feil": gate_errors,
        },
        "fpTkV1": {
            "krav": FP_TK_V1_REQUIREMENTS, "tkTotalt": tk_total, "tkNegativeTotalt": tk_negatives,
            "nyeInspeksjonsgrupperMedTk": len(tk_groups_new),
            "tkSomManglerMotEstimat": max(0, FP_TK_V1_REQUIREMENTS["estimatedTkTotal"] - tk_total),
            "tkNegativeSomMangler": max(0, FP_TK_V1_REQUIREMENTS["minTkNegatives"] - tk_negatives),
        },
    }


def write_report(root: Path, report: dict, markdown: str) -> None:
    (root / "telling.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (root / "telling.md").write_text(markdown, encoding="utf-8")


def render_errors(errors: list[str]) -> str:
    body = "\n".join(f"- {e}" for e in errors)
    return f"# Telling avvist\n\nRett radene under og kjør «tell» på nytt.\n\n{body}\n"


def render_report(r: dict) -> str:
    gate = r["fpTkReV1"]
    tk_v1 = r["fpTkV1"]
    ratio = "uendelig" if gate["klasseforhold"] is None else f"{gate['klasseforhold']:.2f}"
    lines = [
        "# Telling av operatørbeslutninger (fase 2)", "",
        "## Rader per pakke", "",
        "| Pakke | " + " | ".join(("IKKE_VURDERT",) + BOX_DECISIONS + ("NEGATIVE", "FUNN")) + " |",
        "|---|" + "---:|" * (len(BOX_DECISIONS) + 3),
    ]
    for key, counts in sorted(r["rader"].items()):
        values = [counts.get(k, 0) for k in ("IKKE_VURDERT",) + BOX_DECISIONS + ("NEGATIVE", "FUNN")]
        lines.append(f"| {key} | " + " | ".join(str(v) for v in values) + " |")
    lines += ["", "## Utfall per bilde", "", "| Utfall | Bilder |", "|---|---:|"]
    lines += [f"| {k} | {v} |" for k, v in sorted(r["bilder"].items())]
    lines += [
        "", "## Bokser og negative", "",
        f"- Nye treningsklare bokser: TK {r['nyeBokserKlare'].get('TK', 0)}, RE {r['nyeBokserKlare'].get('RE', 0)}.",
        f"- Venter på tegning: TK {r['nyeBokserVenterPaTegning'].get('TK', 0)}, "
        f"RE {r['nyeBokserVenterPaTegning'].get('RE', 0)}.",
        f"- RB {r['rbFsRegistrert'].get('RB', 0)} og FS {r['rbFsRegistrert'].get('FS', 0)} registrert "
        "(inngår ikke i fp-tk-re-v1).",
        f"- Negative for fp-tk-re-v1 (hele bildet kontrollert for TK og RE): {r['negative']['fp-tk-re-v1']}.",
        f"- Negative bare for fp-tk-v1 (kontrollert for TK, ikke RE): {r['negative']['bareFpTkV1']}.",
        f"- RE-bilder kontrollert for TK (TK-negative i fp-tk-v1): {r['negative']['reBilderVurdertForTk']}.",
        f"- RE-bilder som er `uavklart_for_TK`: {r['uavklartForTk']}.",
        f"- Identiske bilder blant godkjente: {r['duplikater']}.",
        "", f"## fp-tk-re-v1: tørr fryseport (seed {gate['seed']}, samme som grunnlinjen 05.09)", "",
        f"- Klasser: TK {gate['klasser']['stikkledning']}, RE {gate['klasser']['retningsendring']}. "
        f"Bekreftede negative: {gate['negative']}. Klasseforhold {ratio}:1.",
        f"- Mangler: TK {gate['mangler']['TK_for_minimum']} for minimum, "
        f"TK {gate['mangler']['TK_for_klasseforhold']} for klasseforholdet, "
        f"RE {gate['mangler']['RE_for_minimum']}, negative {gate['mangler']['negative']}.",
        "", "| Splitt | TK | RE | Negative | Nye grupper |", "|---|---:|---:|---:|---:|",
    ]
    for split, data in gate["splitter"].items():
        lines.append(f"| {split} | {data['classes']['stikkledning']} | {data['classes']['retningsendring']} | "
                     f"{data['negatives']} | {gate['nyeGrupperPerSplitt'][split]} |")
    lines += ["", "**Bestått.**" if gate["bestatt"] else "**Ikke bestått:**"]
    lines += [f"- {e}" for e in gate["feil"]]
    lines += [
        "", "Projeksjonen er en nedre grense: bokser i de samme bildene som ikke står i pakkene, er ikke med. "
        "Den erstatter ikke fryseporten på v3.",
        "", "## fp-tk-v1 (første modell, bare TK)", "",
        f"- TK totalt: {tk_v1['tkTotalt']}. Estimert behov er omtrent {tk_v1['krav']['estimatedTkTotal']}, "
        f"så det mangler omtrent {tk_v1['tkSomManglerMotEstimat']}.",
        f"- Nye inspeksjonsgrupper med TK: {tk_v1['nyeInspeksjonsgrupperMedTk']}. Antall adressegrupper kan være "
        "lavere. Koblingstabellen ligger bare på Caspers PC.",
        f"- TK-negative totalt, med grunnlinjen: {tk_v1['tkNegativeTotalt']} "
        f"(krav {tk_v1['krav']['minTkNegatives']}; mangler {tk_v1['tkNegativeSomMangler']}).",
        f"- Kravet om minst {tk_v1['krav']['minTkInTest']} TK i test fra minst "
        f"{tk_v1['krav']['minAddressGroupsWithTkInTest']} adressegrupper kan ikke kontrolleres her. Det krever "
        "adressegruppene og Codex' fp-tk-v1-port.",
        f"- Kilde for kravene: {tk_v1['krav']['source']}",
    ]
    return "\n".join(lines) + "\n"


def readme_text() -> str:
    return f"""# Fase 2: operatørbeslutninger

Lokale filer med kundedata. Skal ikke committes eller deles.

Rekkefølge: A, så C runde 1, så D (TK først), så C runde 2. Pakke B er radene fra ML-009.2.
De vurderes i kjøringens egne CSV-er (05 og 06, se `ML009_2_LOKAL_VALIDERING_20261217.md`).

Fyll bare inn beslutningsfeltene. Ikke endre, sorter eller slett rader. Lagre som CSV (komma eller semikolon).
Hver beslutning krever `vurdert_av` og `dato` (ÅÅÅÅ-MM-DD).

## A og D: én rad per boks

Kontaktarket viser hele bildet med bokser til venstre. Til høyre er et utsnitt uten påtegning, eller hele
bildet uten påtegning når boksen er stor. Rød er boksen som vurderes. Grønn er Claudes forslag (bare i A).
Gul er andre bokser i samme bilde. Under vises opptil fire andre bilder fra samme inspeksjonsgruppe. De er
ikke nødvendigvis nabobilder i tid.

| beslutning | Betydning | ny_klasse | ny_boks |
|---|---|---|---|
| KEEP | Boksen er riktig, klassen også | tom | tom |
| CLAUDE_BOKS | Klassen er riktig, bruk den grønne boksen | tom | tom |
| ADJUST | Klassen er riktig, men boksen må flyttes | tom | `cx;cy;w;h` eller `{DRAW}` |
| RECLASS | Funnet er en annen klasse | TK, RE, RB eller FS | `cx;cy;w;h` eller `{DRAW}` |
| NO_FINDING | Boksen er ikke et funn | tom | tom |
| EXCLUDE | Bildet er uklart. Hele bildet tas ut, også de andre radene for bildet | tom | tom |
| UNRESOLVED | Kan ikke avgjøres nå | tom | tom |

`annen_tk_i_bildet` og `annen_re_i_bildet`: NEI betyr at hele bildet er kontrollert og at det ikke finnes
flere funn av klassen enn det beslutningene gir. JA betyr at det finnes et funn uten boks. Tom betyr ikke
kontrollert.

- NO_FINDING alene gjør aldri bildet negativt. Bildet blir negativt bare med NEI i begge feltene, og da
  gjelder det fp-tk-re-v1. NEI bare for TK gjør det til TK-negativ for fp-tk-v1.
- Et RE-bilde med `annen_tk_i_bildet` = NEI teller som TK-negativ i fp-tk-v1. Uten det er bildet
  `uavklart_for_TK`.
- TK-boksen dekker bare tilkoblingspunktet. RE-boksen dekker bare den lokale overgangen. To reelle
  sidegrener er to TK. Hovedløpets fortsettelse gjennom en retningsendring er RE.

## C: ett bilde per rad

Kontaktarket viser hele bildet og en kontrastforsterket kopi. Den gamle kandidatboksen vises ikke, fordi
hele bildet skal vurderes.

| beslutning | Betydning | Krav |
|---|---|---|
| NEGATIVE | Ingen TK noe sted i bildet | `vurdert_for_tk` = JA. Med `vurdert_for_re` = JA også fp-tk-re-v1 |
| FUNN | Bildet har TK, RE, RB eller FS | `bokser`, for eksempel `TK:{DRAW}` eller `TK:0.5;0.4;0.1;0.1\\|RE:{DRAW}` |
| EXCLUDE | Bildet er uklart | Aldri negativt |
| UNRESOLVED | Kan ikke avgjøres nå | |

## Telling

```powershell
python training/fase2_operatorpakker.py tell --pakker <denne mappen>
```

`tell` avviser ugyldige rader og skriver `telling.md` og `telling.json` her. Bokser med `{DRAW}` telles som
ventende til de er tegnet.
"""


# ---------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="kommando", required=True)
    b = sub.add_parser("bygg", help="Lag pakkene i en ny lokal mappe")
    b.add_argument("--ut", required=True, help="Ny mappe utenfor git, eller en mappe som slutter på .local")
    b.add_argument("--bilderot", action="append", default=[],
                   help="Mappe der bildene søkes på filnavn hvis den lagrede stien ikke finnes. Kan gjentas.")
    b.add_argument("--kilde", action="append", default=[], metavar="NAVN=FIL",
                   help="Bytt en kildefil. Navn: " + ", ".join(DEFAULT_SOURCES))
    t = sub.add_parser("tell", help="Valider og tell de utfylte pakkene")
    t.add_argument("--pakker", required=True, help="Mappen «bygg» laget")
    t.add_argument("--grunnlinje", default=str(DEFAULT_BASELINE), help="Fryseportresultatet fra 05.09")
    args = parser.parse_args(argv)
    try:
        return build(args) if args.kommando == "bygg" else count(args)
    except PackageError as exc:
        print(f"Stopp: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
