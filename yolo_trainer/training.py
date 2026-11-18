"""Start, overvåk og stopp treningskjøringer.

Serveren nekter å starte trening med mindre datasettets fryseport er bestått
og filene fortsatt har samme SHA-256 som da porten ble evaluert. Selve
treningen kjører i en egen prosess (``yolo_trainer.worker``) slik at GPU og
ultralytics holdes utenfor HTTP-prosessen.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from yolo_trainer.config import (
    DEFAULT_MODEL_PATH,
    REPO_ROOT,
    TrainerError,
    atomic_write_json,
    now_iso,
    read_json,
    runs_root,
)
from yolo_trainer.dataset import load_dataset, verify_fingerprint, verify_locked_files

RUN_ID_PATTERN = re.compile(r"^run-[A-Za-z0-9-]{4,80}$")
ACTIVE_STATUSES = {"queued", "training", "validating"}
TERMINAL_STATUSES = {"completed", "failed", "stopped"}


def run_dir(run_id: str) -> Path:
    if not RUN_ID_PATTERN.fullmatch(run_id):
        raise TrainerError(400, f"Ugyldig kjørings-ID: {run_id!r}")
    return runs_root() / run_id


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if not ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == 259
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _run_meta_path(path: Path) -> Path:
    return path / "run.json"


def update_run(path: Path, **fields: Any) -> dict[str, Any]:
    meta_path = _run_meta_path(path)
    meta = read_json(meta_path) if meta_path.is_file() else {}
    meta.update(fields)
    meta["updatedAt"] = now_iso()
    atomic_write_json(meta_path, meta)
    return meta


def _reconcile(path: Path) -> dict[str, Any]:
    meta_path = _run_meta_path(path)
    if not meta_path.is_file():
        raise TrainerError(404, f"Fant ikke kjøringen: {path.name}")
    meta = read_json(meta_path)
    if meta.get("status") in ACTIVE_STATUSES and not pid_alive(int(meta.get("pid") or 0)):
        meta = update_run(
            path,
            status="failed",
            phase="failed",
            finishedAt=now_iso(),
            error="Prosessen avsluttet uten å oppdatere status.",
        )
    return meta


def list_runs() -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
    for path in sorted(runs_root().iterdir(), reverse=True):
        if not path.is_dir() or not _run_meta_path(path).is_file():
            continue
        try:
            runs.append(_reconcile(path))
        except TrainerError:
            continue
    return runs


def get_run(run_id: str, log_tail: int = 100) -> dict[str, Any]:
    path = run_dir(run_id)
    if not path.is_dir():
        raise TrainerError(404, f"Fant ikke kjøringen: {run_id}")
    meta = _reconcile(path)
    log_path = path / "log.txt"
    lines: list[str] = []
    if log_path.is_file():
        content = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        lines = content[-max(1, log_tail) :]
    progress_path = path / "progress.json"
    progress = read_json(progress_path) if progress_path.is_file() else None
    return {**meta, "logTail": lines, "progress": progress}


def _active_run() -> str | None:
    for path in runs_root().iterdir():
        if not path.is_dir() or not _run_meta_path(path).is_file():
            continue
        try:
            meta = _reconcile(path)
        except TrainerError:
            continue
        if meta.get("status") in ACTIVE_STATUSES:
            return path.name
    return None


def _resolve_model(requested: str | None) -> Path:
    if requested:
        candidate = Path(requested)
        if candidate.is_file():
            return candidate.resolve()
        # La ultralytics løse modellnavn som "yolov8n.pt" selv.
        return candidate
    if DEFAULT_MODEL_PATH.is_file():
        return DEFAULT_MODEL_PATH
    fallback = REPO_ROOT / "yolov8n.pt"
    if fallback.is_file():
        return fallback
    return Path("yolov8n.pt")


def start_training(payload: dict[str, Any]) -> dict[str, Any]:
    dataset_id = str(payload["dataset_id"]).strip()
    dataset = load_dataset(dataset_id)
    verify_fingerprint(dataset)
    problems = verify_locked_files(dataset)
    if problems:
        raise TrainerError(
            409,
            "Datasettet er endret etter frysing: " + "; ".join(problems[:5]),
        )
    active = _active_run()
    if active:
        raise TrainerError(409, f"En kjøring er allerede aktiv: {active}")

    model = _resolve_model(payload.get("model"))
    run_id = "run-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    path = runs_root() / run_id
    path.mkdir(parents=True)
    config = {
        "runId": run_id,
        "datasetID": dataset_id,
        "datasetPath": str(dataset["path"]),
        "datasetFingerprint": dataset["fingerprint"],
        "dataYaml": str(dataset["data_yaml"]),
        "model": str(model),
        "epochs": int(payload.get("epochs", 180)),
        "imgsz": int(payload.get("imgsz", 960)),
        "batch": int(payload.get("batch", -1)),
        "device": str(payload.get("device", "0")),
        "workers": int(payload.get("workers", 4)),
        "seed": int(payload.get("seed", 42)),
        "taxonomyVersion": dataset["manifest"].get("taxonomyVersion"),
    }
    atomic_write_json(path / "config.json", config)
    atomic_write_json(
        path / "run.json",
        {
            "runId": run_id,
            "datasetID": dataset_id,
            "datasetFingerprint": dataset["fingerprint"],
            "status": "queued",
            "phase": "queued",
            "createdAt": now_iso(),
            "updatedAt": now_iso(),
            "pid": None,
            "error": None,
            "config": config,
        },
    )

    log_path = path / "log.txt"
    creationflags = 0
    if os.name == "nt":
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP
    with log_path.open("a", encoding="utf-8", newline="\n") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "yolo_trainer.worker", str(path)],
            cwd=str(REPO_ROOT),
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=creationflags,
        )
    update_run(path, pid=process.pid, status="training", phase="training", startedAt=now_iso())
    return get_run(run_id, log_tail=20)


def stop_run(run_id: str) -> dict[str, Any]:
    path = run_dir(run_id)
    if not path.is_dir():
        raise TrainerError(404, f"Fant ikke kjøringen: {run_id}")
    meta = _reconcile(path)
    pid = int(meta.get("pid") or 0)
    if meta.get("status") in ACTIVE_STATUSES and pid_alive(pid):
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                text=True,
            )
        else:
            os.kill(pid, 15)
        update_run(path, status="stopped", phase="stopped", finishedAt=now_iso())
    return get_run(run_id, log_tail=20)


def worker_env_summary() -> dict[str, Any]:
    info: dict[str, Any] = {"python": sys.version, "executable": sys.executable}
    try:
        import ultralytics  # noqa: PLC0415

        info["ultralytics"] = ultralytics.__version__
    except Exception as exc:  # noqa: BLE001
        info["ultralytics"] = f"utilgjengelig: {exc}"
    try:
        import torch  # noqa: PLC0415

        info["torch"] = torch.__version__
        info["cuda"] = torch.cuda.is_available()
        if torch.cuda.is_available():
            info["gpu"] = torch.cuda.get_device_name(0)
    except Exception as exc:  # noqa: BLE001
        info["torch"] = f"utilgjengelig: {exc}"
    return info


def read_progress(run_id: str) -> dict[str, Any] | None:
    path = run_dir(run_id) / "progress.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
