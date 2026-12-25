"""Inspeksjonsgrupper for den lekkasjesikre splitten.

Splitten skal gå per inspeksjon, ikke per videofil. En inspeksjon kan ha flere
videoer. Havner de i hver sin splitt, ser modellen samme rør i både train og
test, og testtallene blir for gode uten at det synes.

Prosjektfil ``annotations/inspection_groups.csv`` (UTF-8, komma):

=================  ==========================================================
Kolonne            Innhold
=================  ==========================================================
video_id           yolo_trainer-ID-en fra prosjektets manifest.csv (påkrevd)
inspeksjonsgruppe  f.eks. AM-kode eller batchgruppe (påkrevd)
video_key          SHA-256 (64 heks) eller VideoID ``V-<16 heks>`` (valgfri)
=================  ==========================================================

Regler, de samme som ``training/video_identity.splittgrupper`` og PR #20:

* Grupper som deler en ``video_id`` eller en ``video_key``, slås sammen
  transitivt. Splittgruppen er det minste gruppenavnet i komponenten.
* Samme ``video_id`` med to ulike ``video_key`` er en identitetskonflikt.
* Filen leses, men skrives aldri av tjenesten. Operatøren eier den.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

from yolo_trainer.config import TrainerError

GROUPS_FILE = "inspection_groups.csv"
REQUIRED_COLUMNS = ("video_id", "inspeksjonsgruppe")
KEY_COLUMN = "video_key"
GROUP_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
VIDEO_ID_PATTERN = re.compile(r"^V-[0-9A-F]{16}$")
VIDEO_FALLBACK_PREFIX = "video:"
MAX_ERRORS_IN_MESSAGE = 5


@dataclass(frozen=True)
class GroupRow:
    line: int
    video_id: str
    group: str
    video_key: str | None


@dataclass
class GroupResolution:
    """Resultatet av gruppeoppslaget for videoene i et datasett."""

    split_group: dict[str, str]
    missing: list[str]
    inspection_groups: int
    merged_groups: int
    videos_in_several_groups: int
    aliases: dict[str, str] = field(default_factory=dict)

    def summary(self) -> dict[str, object]:
        videos = len(self.split_group)
        return {
            "basis": "inspeksjon" if not self.missing else "delvis_videofil",
            "videos": videos,
            "videosWithoutInspectionGroup": len(self.missing),
            "inspectionGroups": self.inspection_groups,
            "splitGroups": len(set(self.split_group.values())),
            "mergedGroups": self.merged_groups,
            "videosInSeveralGroups": self.videos_in_several_groups,
        }


def normalize_video_key(value: str) -> str:
    """Normaliser SHA-256 til små og VideoID til store bokstaver, eller avvis."""
    text = value.strip()
    if SHA256_PATTERN.fullmatch(text.lower()):
        return text.lower()
    if VIDEO_ID_PATTERN.fullmatch(text.upper()):
        return text.upper()
    raise ValueError("video_key må være SHA-256 (64 heks) eller VideoID V-<16 heks>")


def _fail(errors: list[str], path: Path) -> None:
    shown = "; ".join(errors[:MAX_ERRORS_IN_MESSAGE])
    more = len(errors) - MAX_ERRORS_IN_MESSAGE
    suffix = f" (+{more} til)" if more > 0 else ""
    raise TrainerError(409, f"Ugyldig {path.name}: {shown}{suffix}")


def read_group_rows(path: Path) -> list[GroupRow]:
    """Les og valider gruppefilen. Feilmeldinger viser linjenummer, ikke innhold."""
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            fields = reader.fieldnames or []
            absent = [column for column in REQUIRED_COLUMNS if column not in fields]
            if absent:
                raise TrainerError(409, f"{path.name} mangler kolonne(r): {', '.join(absent)}")
            raw = list(reader)
    except UnicodeDecodeError as exc:
        raise TrainerError(409, f"{path.name} er ikke UTF-8") from exc

    rows: list[GroupRow] = []
    errors: list[str] = []
    has_key = KEY_COLUMN in fields
    for number, record in enumerate(raw, start=2):
        video = (record.get("video_id") or "").strip()
        group = (record.get("inspeksjonsgruppe") or "").strip()
        key_text = (record.get(KEY_COLUMN) or "").strip() if has_key else ""
        if not video and not group and not key_text:
            continue
        if not video:
            errors.append(f"linje {number}: video_id mangler")
            continue
        if not GROUP_PATTERN.fullmatch(group):
            errors.append(
                f"linje {number}: inspeksjonsgruppe mangler eller har ugyldige tegn "
                "(bokstaver, tall, punktum, bindestrek og understrek, maks 80)"
            )
            continue
        key: str | None = None
        if key_text:
            try:
                key = normalize_video_key(key_text)
            except ValueError as exc:
                errors.append(f"linje {number}: {exc}")
                continue
        rows.append(GroupRow(number, video, group, key))
    if errors:
        _fail(errors, path)
    return rows


class _UnionFind:
    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def add(self, item: str) -> None:
        self.parent.setdefault(item, item)

    def find(self, item: str) -> str:
        root = item
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[item] != root:
            self.parent[item], item = root, self.parent[item]
        return root

    def union(self, first: str, second: str) -> bool:
        a, b = self.find(first), self.find(second)
        if a == b:
            return False
        small, large = sorted((a, b))
        self.parent[large] = small
        return True


def resolve_split_groups(
    video_ids: set[str],
    rows: list[GroupRow],
    *,
    allow_video_fallback: bool,
    path: Path,
) -> GroupResolution:
    """Finn splittgruppen for hver video i datasettet.

    Uten ``allow_video_fallback`` må hver video ha en inspeksjonsgruppe. Med
    flagget får en video uten gruppe sin egen gruppe (``video:<id>``), og
    kalleren skal da stoppe fryseporten.
    """
    key_of: dict[str, str] = {}
    conflicts: list[str] = []
    groups_of: dict[str, set[str]] = {}
    groups_of_key: dict[str, set[str]] = {}
    for row in rows:
        groups_of.setdefault(row.video_id, set()).add(row.group)
        if row.video_key is None:
            continue
        previous = key_of.get(row.video_id)
        if previous is not None and previous != row.video_key:
            conflicts.append(f"linje {row.line}: samme video_id har to ulike video_key")
            continue
        key_of[row.video_id] = row.video_key
        groups_of_key.setdefault(row.video_key, set()).add(row.group)
    if conflicts:
        _fail(conflicts, path)

    missing = sorted(video for video in video_ids if video not in groups_of)
    if missing and not allow_video_fallback:
        raise TrainerError(
            409,
            f"{len(missing)} av {len(video_ids)} videoer mangler inspeksjonsgruppe i "
            f"annotations/{GROUPS_FILE}. Splitten må være per inspeksjon. Legg dem inn, "
            "eller bygg med allow_video_split for et eksperiment (fryseporten feiler da).",
        )

    # Alle rader kobler, også videoer uten bilder i datasettet. Ellers kan to
    # grupper som er samme inspeksjon havne i hver sin splitt.
    union = _UnionFind()
    for groups in (*groups_of.values(), *groups_of_key.values()):
        ordered = sorted(groups)
        union.add(ordered[0])
        for other in ordered[1:]:
            union.add(other)
            union.union(ordered[0], other)
    relevant = video_ids & set(groups_of)
    used_groups = {group for video in relevant for group in groups_of[video]}
    several = sum(len(groups_of[video]) > 1 for video in relevant)
    merged = len(used_groups) - len({union.find(group) for group in used_groups})

    split_group: dict[str, str] = {}
    for video in sorted(video_ids):
        if video in groups_of:
            split_group[video] = union.find(sorted(groups_of[video])[0])
        else:
            split_group[video] = f"{VIDEO_FALLBACK_PREFIX}{video}"
    aliases = {group: union.find(group) for group in sorted(used_groups)}
    return GroupResolution(
        split_group=split_group,
        missing=missing,
        inspection_groups=len(used_groups),
        merged_groups=merged,
        videos_in_several_groups=several,
        aliases=aliases,
    )
