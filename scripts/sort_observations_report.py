"""Sort job observations by category and distance along the pipe, and flag suspicious rows.

The script opens the app server's SQLite database read-only and writes a report
(two CSV files and a markdown summary) to a new directory. It never writes to
the database file; SQLite may still update the -shm index file of a WAL database
while reading, which is not data.

Sort order, decided by the user 2026-12-06:
  1. category (observation_type) in the order of OBSERVATIONS in
     src/constants/observations.js, then "normal", then MATERIAL_KLASSER,
     then unknown categories, then observations without a category;
  2. distance along the pipe (distance_m), ascending; a missing or
     non-numeric distance sorts last within its category;
  3. original order (created_at, id) for equal keys.

With --scope segment (default) the order applies within each job and pipe
segment, because distance_m is measured from the start of each segment.
"""

from __future__ import annotations

import argparse
import csv
import math
import os
import re
import sqlite3
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OBSERVATIONS_JS = REPO_ROOT / "src" / "constants" / "observations.js"
REQUIRED_TABLES = ("jobs", "segments", "observations")
# distance_m is REAL: allow for binary rounding (3.6 - 3.3 > 0.3) when comparing with the tolerance.
DISTANCE_EPSILON_M = 1e-9

ID_PATTERN = re.compile(r"\{\s*id:\s*'([^']+)'(?:\s*,\s*kode:\s*'([^']*)')?")

FLAG_DESCRIPTIONS = {
    "D1": "Eksakt duplikat: alle innholdsfelt like (unntatt id, bruker, status, confidence og tidsstempler)",
    "D2": "Sannsynlig duplikat: samme jobb, strekning og kategori, avstand innenfor toleransen (kjedet)",
    "F1": "Mangler kategori",
    "F2": "Ukjent kategori (finnes ikke i src/constants/observations.js)",
    "F3": "Mangler avstand",
    "F4": "Avstand er ikke et tall (lagret som tekst)",
    "F5": "Negativ avstand: kontroller mot strekningens lengdereferanse",
    "F6": "Avstand er større enn strekningens registrerte lengde (length_m)",
    "F7": "Kode stemmer ikke med kategorien",
}

EXACT_DUPLICATE_FIELDS = (
    "job_id",
    "segment_id",
    "observation_type",
    "code",
    "name",
    "severity",
    "clock_position",
    "note",
    "distance_m",
    "frame_time_s",
    "bbox_cx",
    "bbox_cy",
    "bbox_w",
    "bbox_h",
    "source_file_id",
)

QUERY = """
SELECT o.id, o.job_id, o.segment_id, o.observation_type, o.code, o.name, o.severity,
       o.clock_position, o.note, o.distance_m, typeof(o.distance_m) AS distance_type,
       o.frame_time_s, o.status, o.bbox_cx, o.bbox_cy, o.bbox_w, o.bbox_h,
       o.source_file_id, o.created_at,
       j.inspection_date AS job_inspection_date, j.created_at AS job_created_at,
       s.id AS segment_row_id, s.name AS segment_name, s.sort_order AS segment_sort_order,
       s.created_at AS segment_created_at, s.length_m AS segment_length_m,
       typeof(s.length_m) AS segment_length_type
FROM observations o
LEFT JOIN jobs j ON j.id = o.job_id
LEFT JOIN segments s ON s.id = o.segment_id
ORDER BY o.created_at, o.id
"""


class InputError(ValueError):
    """Raised when the input cannot be read without guessing."""


@dataclass(frozen=True)
class Taxonomy:
    order: dict[str, int]
    codes: dict[str, str]
    observation_type_count: int
    material_ids: tuple[str, ...]
    source_line: int


@dataclass
class Observation:
    row: dict
    distance: float | None
    flags: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    duplicate_groups: list[str] = field(default_factory=list)

    def flag(self, code: str, reason: str) -> None:
        if code not in self.flags:
            self.flags.append(code)
            self.reasons.append(reason)


def _array_block(text: str, name: str) -> tuple[str, int]:
    match = re.search(rf"export const {name} = \[", text)
    if not match:
        raise InputError(f"Fant ikke «export const {name} = [» i observations.js.")
    end = text.find("\n]", match.end())
    if end < 0:
        raise InputError(f"Fant ikke slutten på {name} i observations.js.")
    return text[match.end():end], text.count("\n", 0, match.start()) + 1


def load_taxonomy(path: Path) -> Taxonomy:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise InputError(f"Kunne ikke lese {path}: {error}") from error
    observation_block, source_line = _array_block(text, "OBSERVATIONS")
    material_block, _ = _array_block(text, "MATERIAL_KLASSER")
    observations = ID_PATTERN.findall(observation_block)
    materials = tuple(material_id for material_id, _ in ID_PATTERN.findall(material_block))
    if not observations:
        raise InputError("OBSERVATIONS i observations.js inneholder ingen typer.")

    order: dict[str, int] = {}
    for type_id, _ in observations:
        order.setdefault(type_id, len(order))
    observation_type_count = len(order)
    order.setdefault("normal", len(order))
    for material_id in materials:
        order.setdefault(material_id, len(order))
    codes = {type_id: code for type_id, code in observations if code}
    return Taxonomy(order, codes, observation_type_count, materials, source_line)


def open_readonly(db_path: Path) -> sqlite3.Connection:
    if not db_path.is_file():
        raise InputError(f"Fant ikke databasen: {db_path}")
    connection = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    missing = [table for table in REQUIRED_TABLES if table not in tables]
    if missing:
        connection.close()
        raise InputError(f"Databasen mangler tabellene: {', '.join(missing)}")
    return connection


def load_observations(connection: sqlite3.Connection) -> list[Observation]:
    observations = []
    for row in connection.execute(QUERY):
        record = dict(row)
        distance = float(record["distance_m"]) if record["distance_type"] in ("real", "integer") else None
        observations.append(Observation(record, distance))
    return observations


def _segment_length(record: dict) -> float | None:
    if record["segment_length_type"] in ("real", "integer"):
        return float(record["segment_length_m"])
    return None


def apply_flags(observations: Sequence[Observation], taxonomy: Taxonomy, tolerance_m: float | None) -> None:
    for observation in observations:
        record = observation.row
        observation_type = (record["observation_type"] or "").strip()
        if not observation_type:
            observation.flag("F1", "Kategorifeltet er tomt")
        elif observation_type not in taxonomy.order:
            observation.flag("F2", f"Ukjent kategori «{observation_type}»")

        distance_type = record["distance_type"]
        if distance_type == "null":
            observation.flag("F3", "distance_m er tom")
        elif distance_type not in ("real", "integer"):
            observation.flag("F4", f"distance_m er lagret som {distance_type}: «{record['distance_m']}»")
        elif observation.distance < 0:
            observation.flag("F5", f"distance_m = {format_distance(observation.distance)}")

        length = _segment_length(record)
        if observation.distance is not None and length is not None and observation.distance > length:
            observation.flag(
                "F6",
                f"distance_m = {format_distance(observation.distance)} > length_m = {format_distance(length)}",
            )

        code = (record["code"] or "").strip()
        expected = taxonomy.codes.get(observation_type)
        if code and expected and code != expected:
            observation.flag("F7", f"Kode {code}, forventet {expected} for {observation_type}")

    exact_groups: dict[tuple, list[Observation]] = {}
    for observation in observations:
        key = tuple(observation.row[name] for name in EXACT_DUPLICATE_FIELDS)
        exact_groups.setdefault(key, []).append(observation)
    exact_group_of: dict[int, str] = {}
    number = 0
    for members in exact_groups.values():
        if len(members) < 2:
            continue
        number += 1
        group_id = f"D1-{number:03d}"
        for member in members:
            exact_group_of[id(member)] = group_id
            member.flag("D1", f"Eksakt duplikat i gruppe {group_id} ({len(members)} poster)")
            member.duplicate_groups.append(group_id)

    if tolerance_m is None:
        return
    candidates: dict[tuple, list[Observation]] = {}
    for observation in observations:
        observation_type = (observation.row["observation_type"] or "").strip()
        if observation.distance is None or not observation_type:
            continue
        key = (observation.row["job_id"], observation.row["segment_id"], observation_type)
        candidates.setdefault(key, []).append(observation)
    number = 0
    for members in candidates.values():
        members.sort(key=lambda item: item.distance)
        chains: list[list[Observation]] = [[members[0]]]
        for previous, current in zip(members, members[1:]):
            if current.distance - previous.distance <= tolerance_m + DISTANCE_EPSILON_M:
                chains[-1].append(current)
            else:
                chains.append([current])
        for chain in chains:
            if len(chain) < 2:
                continue
            exact_ids = {exact_group_of.get(id(member)) for member in chain}
            if len(exact_ids) == 1 and None not in exact_ids:
                continue
            number += 1
            group_id = f"D2-{number:03d}"
            for member in chain:
                member.flag("D2", f"Sannsynlig duplikat i gruppe {group_id} ({len(chain)} poster, toleranse {format_distance(tolerance_m)} m)")
                member.duplicate_groups.append(group_id)


def category_key(observation_type: str, taxonomy: Taxonomy) -> tuple[int, str]:
    unknown = len(taxonomy.order)
    if not observation_type:
        return (unknown + 1, "")
    if observation_type in taxonomy.order:
        return (taxonomy.order[observation_type], "")
    return (unknown, observation_type)


def sort_observations(observations: Sequence[Observation], taxonomy: Taxonomy, scope: str) -> list[Observation]:
    def key(observation: Observation):
        record = observation.row
        category = category_key((record["observation_type"] or "").strip(), taxonomy)
        distance = (0, observation.distance) if observation.distance is not None else (1, 0.0)
        original = (record["created_at"] or "", record["id"])
        job = (record["job_inspection_date"] or "", record["job_created_at"] or "", record["job_id"] or "")
        if record["segment_row_id"] is None:
            segment = (1, 0, "", "")
        else:
            segment = (0, record["segment_sort_order"] or 0, record["segment_created_at"] or "", record["segment_row_id"])
        if scope == "segment":
            return (job, segment, category, distance, original)
        return (category, distance, job, segment, original)

    return sorted(observations, key=key)


def format_distance(value: float) -> str:
    return format(value, ".10g")


def max_decimals(observations: Sequence[Observation]) -> int | None:
    values = [observation.distance for observation in observations if observation.distance is not None]
    if not values:
        return None
    decimals = 0
    for value in values:
        text = format_distance(value)
        if "e" in text or "E" in text:
            continue
        if "." in text:
            decimals = max(decimals, len(text.split(".", 1)[1]))
    return decimals


def git_reference() -> str:
    try:
        branch = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True, text=True, check=True, timeout=10,
        ).stdout.strip()
        commit = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, check=True, timeout=10,
        ).stdout.strip()
        return f"{branch} @ {commit}"
    except (OSError, subprocess.SubprocessError):
        return "ukjent"


def category_label(observation_type: str, taxonomy: Taxonomy) -> str:
    if not observation_type:
        return "(mangler kategori)"
    if observation_type not in taxonomy.order:
        return f"{observation_type} (ukjent)"
    return observation_type


def write_sorted_csv(path: Path, ordered: Sequence[Observation], taxonomy: Taxonomy) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.writer(target)
        writer.writerow([
            "rekkefolge", "job_id", "segment_id", "strekning", "strekning_rekkefolge", "observasjon_id",
            "kategori", "kategori_nr", "kode", "avstand_m", "klokke", "grad", "status", "opprettet",
            "flagg", "duplikatgruppe",
        ])
        for rank, observation in enumerate(ordered, start=1):
            record = observation.row
            observation_type = (record["observation_type"] or "").strip()
            index = taxonomy.order.get(observation_type)
            writer.writerow([
                rank,
                record["job_id"],
                record["segment_id"] or "",
                record["segment_name"] or "",
                "" if record["segment_row_id"] is None else record["segment_sort_order"],
                record["id"],
                observation_type,
                "" if index is None else index + 1,
                record["code"] or "",
                "" if record["distance_m"] is None else record["distance_m"],
                record["clock_position"] or "",
                "" if record["severity"] is None else record["severity"],
                record["status"] or "",
                record["created_at"] or "",
                ";".join(observation.flags),
                ";".join(observation.duplicate_groups),
            ])


def write_flags_csv(path: Path, ordered: Sequence[Observation]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(["observasjon_id", "job_id", "segment_id", "kategori", "avstand_m", "flaggkode", "arsak", "duplikatgruppe"])
        for observation in ordered:
            record = observation.row
            for code, reason in zip(observation.flags, observation.reasons):
                group = ";".join(group for group in observation.duplicate_groups if group.startswith(code))
                writer.writerow([
                    record["id"], record["job_id"], record["segment_id"] or "",
                    (record["observation_type"] or "").strip(),
                    "" if record["distance_m"] is None else record["distance_m"],
                    code, reason, group,
                ])


def write_report(
    path: Path,
    ordered: Sequence[Observation],
    taxonomy: Taxonomy,
    db_path: Path,
    scope: str,
    tolerance_m: float | None,
    taxonomy_path: Path,
) -> None:
    jobs = {observation.row["job_id"] for observation in ordered}
    segments = {observation.row["segment_row_id"] for observation in ordered if observation.row["segment_row_id"]}
    without_segment = sum(1 for observation in ordered if observation.row["segment_row_id"] is None)
    try:
        taxonomy_display = taxonomy_path.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        taxonomy_display = str(taxonomy_path)

    counts: dict[str, int] = {}
    for observation in ordered:
        observation_type = (observation.row["observation_type"] or "").strip()
        counts[observation_type] = counts.get(observation_type, 0) + 1
    category_rows = sorted(counts.items(), key=lambda item: category_key(item[0], taxonomy))

    flag_counts = {code: 0 for code in FLAG_DESCRIPTIONS}
    for observation in ordered:
        for code in observation.flags:
            flag_counts[code] += 1
    flagged = sum(1 for observation in ordered if observation.flags)
    decimals = max_decimals(ordered)

    lines = [
        "# Sortering av jobbobservasjoner – Rorinspektor",
        "",
        f"- Tidspunkt: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC",
        f"- Database: `{db_path}` (åpnet skrivebeskyttet: databasefilen endres ikke, men SQLite kan oppdatere indeksfilen `-shm` ved lesing av en WAL-database)",
        f"- Git: {git_reference()}",
        f"- Observasjoner: {len(ordered)} i {len(jobs)} jobber og {len(segments)} strekninger ({without_segment} uten strekning)",
        f"- Omfang: {'per jobb og strekning' if scope == 'segment' else 'globalt på tvers av jobber og strekninger'}",
        "",
        "## Regler som ble brukt",
        "",
        f"- Kategorirekkefølge: OBSERVATIONS ({taxonomy.observation_type_count} typer) fra `{taxonomy_display}:{taxonomy.source_line}`, "
        f"deretter `normal`, deretter MATERIAL_KLASSER ({len(taxonomy.material_ids)}), deretter ukjente kategorier, til slutt observasjoner uten kategori.",
        "- Innen hver kategori: `distance_m` stigende. Manglende eller ikke-numerisk avstand står sist i kategorien.",
        "- Lik nøkkel: opprinnelig rekkefølge (`created_at`, deretter `id`).",
    ]
    if scope == "segment":
        lines.append("- Jobber står etter inspeksjonsdato og opprettelsestid. Strekninger står etter `sort_order` og opprettelsestid, som i appserveren. Observasjoner uten strekning står sist i jobben.")
    else:
        lines.append("- Advarsel: `distance_m` måles fra starten av hver strekning. Globalt omfang blander avstander fra ulike strekninger.")
    if tolerance_m is None:
        lines.append("- D2 (sannsynlig duplikat) er ikke vurdert, fordi ingen toleranse ble oppgitt (`--duplicate-tolerance-m`).")
    else:
        lines.append(f"- D2-toleranse: {format_distance(tolerance_m)} m. Naboer innenfor toleransen kjedes sammen, så en gruppe kan spenne over mer enn toleransen.")
    if decimals is not None:
        lines.append(f"- Største antall desimaler i `distance_m`: {decimals}. Bruk dette som støtte når D2-toleransen skal velges.")

    lines += ["", "## Antall per kategori", "", "| Nr | Kategori | Kode | Antall |", "| --- | --- | --- | --- |"]
    for observation_type, count in category_rows:
        index = taxonomy.order.get(observation_type)
        lines.append(
            f"| {'' if index is None else index + 1} | {category_label(observation_type, taxonomy)} | "
            f"{taxonomy.codes.get(observation_type, '')} | {count} |"
        )
    lines.append(f"| | **Totalt** | | **{len(ordered)}** |")

    lines += ["", "## Flagg", "", f"{flagged} av {len(ordered)} observasjoner har minst ett flagg. Ingenting er slettet eller endret.", "",
              "| Kode | Betydning | Antall |", "| --- | --- | --- |"]
    for code, description in FLAG_DESCRIPTIONS.items():
        value = "ikke vurdert" if code == "D2" and tolerance_m is None else str(flag_counts[code])
        lines.append(f"| {code} | {description} | {value} |")

    lines += [
        "",
        "## Filer",
        "",
        "- `sortert.csv`: alle observasjoner i ny rekkefølge, med flagg og duplikatgruppe.",
        "- `flagg.csv`: én rad per flagg, med årsak.",
        "",
        "Rapporten inneholder ikke adresser, kundedata eller merknadstekst. Merknaden brukes bare i duplikatsammenligningen.",
        "",
        "## Ikke gjort / ikke verifisert",
        "",
        "- Rekkefølgen og flaggene er ikke skrevet tilbake til databasen. Det krever endringer i låste filer, se forslaget til Codex i `.codex_review/`.",
        "- Flaggene er kandidater for manuell kontroll, ikke avgjørelser.",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def default_db_path() -> Path:
    return Path(os.environ.get("APP_DB_PATH") or Path("app_data") / "rorinspektor.sqlite").resolve()


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=None,
                        help="SQLite-databasen (standard: APP_DB_PATH eller app_data/rorinspektor.sqlite, som appserveren)")
    parser.add_argument("--out", type=Path, default=None,
                        help="Ny mappe for rapporten (standard: observasjonssortering/<tidsstempel> ved siden av databasen)")
    parser.add_argument("--scope", choices=("segment", "global"), default="segment",
                        help="segment: sorter innen hver jobb og strekning (standard). global: på tvers av alt.")
    parser.add_argument("--duplicate-tolerance-m", type=float, default=None,
                        help="Toleranse i meter for D2 (sannsynlig duplikat). Uten denne vurderes ikke D2.")
    parser.add_argument("--observations-js", type=Path, default=DEFAULT_OBSERVATIONS_JS,
                        help="Filen som definerer kategorirekkefølgen")
    return parser.parse_args(argv)


def run(argv: Sequence[str] | None = None) -> Path:
    args = parse_args(argv)
    tolerance = args.duplicate_tolerance_m
    if tolerance is not None and (not math.isfinite(tolerance) or tolerance < 0):
        raise InputError("--duplicate-tolerance-m må være et endelig tall >= 0.")
    db_path = args.db.resolve() if args.db else default_db_path()
    taxonomy = load_taxonomy(args.observations_js)

    connection = open_readonly(db_path)
    try:
        observations = load_observations(connection)
    finally:
        connection.close()

    apply_flags(observations, taxonomy, tolerance)
    ordered = sort_observations(observations, taxonomy, args.scope)

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = args.out.resolve() if args.out else db_path.parent / "observasjonssortering" / timestamp
    try:
        out_dir.mkdir(parents=True, exist_ok=False)
    except FileExistsError as error:
        raise InputError(f"Rapportmappen finnes allerede og overskrives ikke: {out_dir}") from error

    write_sorted_csv(out_dir / "sortert.csv", ordered, taxonomy)
    write_flags_csv(out_dir / "flagg.csv", ordered)
    write_report(out_dir / "rapport.md", ordered, taxonomy, db_path, args.scope, tolerance, args.observations_js)
    flagged = sum(1 for observation in ordered if observation.flags)
    print(f"{len(ordered)} observasjoner sortert, {flagged} flagget.")
    print(f"Rapport: {out_dir}")
    return out_dir


def main(argv: Sequence[str] | None = None) -> int:
    try:
        run(argv)
    except InputError as error:
        print(f"Feil: {error}", file=sys.stderr)
        return 2
    except sqlite3.Error as error:
        print(f"Databasefeil: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
