"""Video-skanning og frame-uttrekk med sporbarhet.

Regler fra samarbeidsavtalen som håndheves her:

* Uklart bilde blir ``exclude_blur`` — aldri automatisk negativt.
* Et utrukket frame er en *kandidat*, ikke et negativt eksempel.
* Alle frames får provenance (video, kildeframe, tidspunkt) i manifestet.

Kun stdlib importeres på modulnivå; numpy og OpenCV hentes i funksjonene som
trenger dem, slik at rene hjelpefunksjoner kan testes uten treningsmiljøet.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from pathlib import Path
from typing import Any, Iterable

from yolo_trainer.config import (
    VIDEO_SUFFIXES,
    atomic_write_json,
    frames_root,
    now_iso,
    sha256_file,
    videos_manifest_path,
    workspace,
)

CANDIDATE = "candidate"
EXCLUDED_BLUR = "exclude_blur"
DUPLICATE = "duplicate"
EXTRACTABLE_STATUSES = {CANDIDATE}


def video_id(video: Path, root: Path) -> str:
    try:
        relative = str(video.resolve().relative_to(root.resolve())).replace("\\", "/")
    except ValueError:
        relative = video.name
    digest = hashlib.sha256(relative.encode("utf-8")).hexdigest()[:12]
    safe_stem = (
        "".join(char if char.isalnum() else "_" for char in video.stem)[:55]
        .strip("_")
        or "video"
    )
    return f"{safe_stem}_{digest}"


def iter_videos(root: Path, recursive: bool = True, max_videos: int = 0) -> list[Path]:
    if not root.is_dir():
        raise FileNotFoundError(root)
    pattern = "**/*" if recursive else "*"
    videos = sorted(
        path
        for path in root.glob(pattern)
        if path.is_file() and path.suffix.lower() in VIDEO_SUFFIXES
    )
    if max_videos:
        videos = videos[:max_videos]
    return videos


def sample_indices(
    frame_count: int,
    fps: float,
    stride_seconds: float,
    max_frames: int,
    start_fraction: float,
    end_fraction: float,
    min_seconds: float,
    seed: int,
    identifier: str,
) -> list[int]:
    if frame_count <= 0 or fps <= 0:
        return []
    start = max(int(frame_count * start_fraction), math.ceil(min_seconds * fps))
    end = max(start + 1, int(frame_count * end_fraction))
    end = min(end, frame_count)
    if start >= end:
        return []
    step = max(1, round(fps * stride_seconds))
    indices = list(range(start, end, step))
    if not indices:
        return []
    if len(indices) > max_frames:
        rng = random.Random(
            int(hashlib.sha256(f"{seed}:{identifier}".encode("utf-8")).hexdigest(), 16)
        )
        indices = sorted(rng.sample(indices, max_frames))
    return indices


def hamming64(first: int, second: int) -> int:
    return bin(first ^ second).count("1")


def blur_score_from_gray(gray: Any) -> float:
    """Varians av en 4-nabo-Laplace — høy verdi = skarpt bilde."""
    import numpy as np

    image = gray.astype(np.float64)
    laplacian = -4.0 * image
    laplacian[1:, :] += image[:-1, :]
    laplacian[:-1, :] += image[1:, :]
    laplacian[:, 1:] += image[:, :-1]
    laplacian[:, :-1] += image[:, 1:]
    interior = laplacian[1:-1, 1:-1]
    if interior.size == 0:
        return 0.0
    return float(interior.var())


def dhash_from_gray(gray: Any) -> int:
    import cv2

    resized = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    bits = resized[:, 1:] > resized[:, :-1]
    value = 0
    for bit in bits.flatten():
        value = (value << 1) | int(bit)
    return value


def write_jpeg(path: Path, frame: Any, quality: int) -> bool:
    """Skriv JPEG med imencode + write_bytes.

    ``cv2.imwrite`` feiler stille på Windows for stier med æ/ø/å, og det finnes
    videoer i Zapit-materialet med slike navn. Returverdien sjekkes alltid.
    """
    import cv2

    ok, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        return False
    try:
        path.write_bytes(buffer.tobytes())
    except OSError:
        return False
    return path.is_file() and path.stat().st_size > 0


def _load_existing_manifest(path: Path) -> dict[str, dict[str, Any]]:
    entries: dict[str, dict[str, Any]] = {}
    if not path.is_file():
        return entries
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        name = entry.get("name")
        if isinstance(name, str):
            entries[name] = entry
    return entries


def extract_video(
    video: Path,
    root: Path,
    *,
    stride_seconds: float,
    max_frames_per_video: int,
    start_fraction: float,
    end_fraction: float,
    min_seconds: float,
    dedup_distance: int,
    blur_threshold: float,
    jpeg_quality: int,
    seed: int,
) -> dict[str, Any]:
    import cv2

    identifier = video_id(video, root)
    destination = frames_root() / identifier
    destination.mkdir(parents=True, exist_ok=True)
    manifest_path = destination / "manifest.jsonl"
    previous = _load_existing_manifest(manifest_path)

    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        capture.release()
        return {
            "video": str(video),
            "video_id": identifier,
            "status": "unreadable",
            "saved": 0,
            "excluded_blur": 0,
            "duplicates": 0,
        }
    try:
        frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = float(capture.get(cv2.CAP_PROP_FPS))
    finally:
        pass
    if frame_count <= 0 or fps <= 0:
        capture.release()
        return {
            "video": str(video),
            "video_id": identifier,
            "status": "no_frame_count" if frame_count <= 0 else "no_fps",
            "saved": 0,
            "excluded_blur": 0,
            "duplicates": 0,
        }

    indices = sample_indices(
        frame_count,
        fps,
        stride_seconds,
        max_frames_per_video,
        start_fraction,
        end_fraction,
        min_seconds,
        seed,
        identifier,
    )
    wanted = set(indices)
    entries: list[dict[str, Any]] = []
    kept_hashes: list[int] = []
    saved = excluded_blur = duplicates = failed = 0
    last_index = max(indices) if indices else -1

    try:
        for index in range(last_index + 1):
            ok, frame = capture.read()
            if not ok or frame is None:
                failed += 1 if index in wanted else 0
                break
            if index not in wanted:
                continue
            name = f"frame_{index:09d}.jpg"
            relative = f"frames/{identifier}/{name}"
            target = destination / name
            timestamp = round(index / fps, 3)
            base: dict[str, Any] = {
                "name": name,
                "relative": relative,
                "video": str(video),
                "video_id": identifier,
                "source_frame": index,
                "timestamp_s": timestamp,
            }
            cached = previous.get(name)
            if (
                cached
                and cached.get("status") in EXTRACTABLE_STATUSES | {DUPLICATE, EXCLUDED_BLUR}
                and target.is_file()
                and target.stat().st_size > 0
            ):
                entries.append(cached)
                if cached["status"] == CANDIDATE:
                    kept_hashes.append(int(cached["dhash"], 16))
                    saved += 1
                elif cached["status"] == DUPLICATE:
                    duplicates += 1
                else:
                    excluded_blur += 1
                continue

            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            blur = round(blur_score_from_gray(gray), 3)
            if blur < blur_threshold:
                excluded_blur += 1
                entries.append({**base, "status": EXCLUDED_BLUR, "blur": blur, "file": None})
                continue

            digest_value = dhash_from_gray(gray)
            if any(hamming64(digest_value, kept) <= dedup_distance for kept in kept_hashes):
                duplicates += 1
                entries.append(
                    {**base, "status": DUPLICATE, "blur": blur, "dhash": f"{digest_value:016x}", "file": None}
                )
                continue

            if not target.is_file() or target.stat().st_size == 0:
                if not write_jpeg(target, frame, jpeg_quality):
                    failed += 1
                    entries.append({**base, "status": "write_failed", "blur": blur, "file": None})
                    continue
            kept_hashes.append(digest_value)
            saved += 1
            entries.append(
                {
                    **base,
                    "status": CANDIDATE,
                    "blur": blur,
                    "dhash": f"{digest_value:016x}",
                    "sha256": sha256_file(target),
                    "file": str(target),
                }
            )
    finally:
        capture.release()

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = manifest_path.with_suffix(".jsonl.tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        for entry in entries:
            stream.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
    temporary.replace(manifest_path)

    result = {
        "video": str(video),
        "video_id": identifier,
        "status": "ok" if not failed else "partial",
        "frame_count": frame_count,
        "fps": round(fps, 3),
        "requested": len(indices),
        "saved": saved,
        "excluded_blur": excluded_blur,
        "duplicates": duplicates,
        "failed_frames": failed,
        "finished_at": now_iso(),
    }
    append_video_manifest(result)
    return result


def append_video_manifest(result: dict[str, Any]) -> None:
    path = videos_manifest_path()
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")


def load_video_results() -> list[dict[str, Any]]:
    path = videos_manifest_path()
    if not path.is_file():
        return []
    results: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            results.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return results


def list_videos() -> list[Path]:
    path = workspace() / "videos_scanned.json"
    if not path.is_file():
        return []
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [Path(item) for item in payload.get("videos", [])]


def scan(root: Path, recursive: bool = True, max_videos: int = 0) -> dict[str, Any]:
    videos = iter_videos(root, recursive=recursive, max_videos=max_videos)
    if not videos:
        raise ValueError(f"Fant ingen videofiler under {root}")
    atomic_write_json(
        workspace() / "videos_scanned.json",
        {
            "root": str(root.resolve()),
            "recursive": recursive,
            "scanned_at": now_iso(),
            "videos": [str(video) for video in videos],
        },
    )
    return {
        "root": str(root.resolve()),
        "recursive": recursive,
        "count": len(videos),
        "videos": [{"path": str(video), "size_bytes": video.stat().st_size} for video in videos],
    }


def extract(
    videos: Iterable[Path],
    root: Path,
    *,
    stride_seconds: float,
    max_frames_per_video: int,
    start_fraction: float,
    end_fraction: float,
    min_seconds: float,
    dedup_distance: int,
    blur_threshold: float,
    jpeg_quality: int,
    seed: int,
) -> dict[str, Any]:
    items = list(videos)
    if not items:
        raise ValueError("Ingen videoer å trekke frames fra")
    if not 0 <= start_fraction < end_fraction <= 1:
        raise ValueError("uttrekksvinduet må være innenfor 0–1 og ha positiv bredde")
    totals = {
        "videos": len(items),
        "ok": 0,
        "partial": 0,
        "unreadable": 0,
        "no_frame_count": 0,
        "no_fps": 0,
        "saved": 0,
        "excluded_blur": 0,
        "duplicates": 0,
    }
    results: list[dict[str, Any]] = []
    for video in items:
        result = extract_video(
            video,
            root,
            stride_seconds=stride_seconds,
            max_frames_per_video=max_frames_per_video,
            start_fraction=start_fraction,
            end_fraction=end_fraction,
            min_seconds=min_seconds,
            dedup_distance=dedup_distance,
            blur_threshold=blur_threshold,
            jpeg_quality=jpeg_quality,
            seed=seed,
        )
        results.append(result)
        status = str(result.get("status"))
        totals[status] = int(totals.get(status, 0)) + 1
        for key in ("saved", "excluded_blur", "duplicates"):
            totals[key] += int(result.get(key, 0))
    return {"totals": totals, "results": results}


def frame_entries(video_id_value: str) -> list[dict[str, Any]]:
    path = frames_root() / video_id_value / "manifest.jsonl"
    if not path.is_file():
        return []
    entries: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return entries


def all_frame_entries() -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for manifest in sorted(frames_root().glob("*/manifest.jsonl")):
        entries.extend(frame_entries(manifest.parent.name))
    return entries
