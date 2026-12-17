"""FastAPI-tjeneste for YOLO-trening på rørinspeksjonsvideoer.

Start lokalt:

    uvicorn yolo_trainer.main:app --host 127.0.0.1 --port 8010

Bare treningsarbeideren importerer torch/ultralytics. Denne prosessen kan
kjøre uten GPU-pakker, men endepunktene som starter trening krever at
arbeidsmiljøet har dem installert.
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import JSONResponse

from yolo_trainer import __version__
from yolo_trainer.config import (
    API_HOST,
    API_PORT,
    DEFAULT_TAXONOMY_VERSION,
    TRAINER_TOKEN,
    TrainerError,
    class_names,
    datasets_root,
    load_contract,
    load_taxonomy,
    read_json,
    workspace,
)
from yolo_trainer.dataset import build_dataset, load_dataset
from yolo_trainer.project import add_frames_to_project, create_project, list_projects
from yolo_trainer.schemas import (
    BuildRequest,
    ExtractRequest,
    ProjectRequest,
    ScanRequest,
    TrainRequest,
)
from yolo_trainer.training import get_run, list_runs, start_training, stop_run
from yolo_trainer.video_ingest import all_frame_entries, extract, load_video_results, scan

app = FastAPI(title="Rørinspektør YOLO-treningsserver", version=__version__)
_EXTRACT_LOCK = threading.Lock()
_BUILD_LOCK = threading.Lock()


def require_token(x_trainer_token: str | None = Header(default=None)) -> None:
    if TRAINER_TOKEN and x_trainer_token != TRAINER_TOKEN:
        raise HTTPException(status_code=401, detail="Ugyldig eller manglende X-Trainer-Token.")


@app.exception_handler(TrainerError)
async def trainer_error_handler(_: Any, exc: TrainerError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(FileNotFoundError)
async def missing_path_handler(_: Any, exc: FileNotFoundError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(ValueError)
async def value_error_handler(_: Any, exc: ValueError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.get("/")
def index() -> dict[str, Any]:
    return {
        "name": "rorinspektor-yolo-trainer",
        "version": __version__,
        "workspace": str(workspace()),
        "defaultTaxonomy": DEFAULT_TAXONOMY_VERSION,
        "docs": "/docs",
    }


@app.get("/health")
def health() -> dict[str, Any]:
    taxonomy = load_taxonomy(DEFAULT_TAXONOMY_VERSION)
    return {
        "status": "ok",
        "workspace": str(workspace()),
        "taxonomy": taxonomy["version"],
        "classes": class_names(taxonomy),
        "activeRun": next(
            (run["runId"] for run in list_runs() if run.get("status") in {"queued", "training", "validating"}),
            None,
        ),
    }


@app.get("/taxonomies")
def taxonomies() -> dict[str, Any]:
    contract = load_contract()
    return {
        "schemaVersion": contract.get("schemaVersion"),
        "taxonomies": {
            version: {
                "label": payload.get("label"),
                "status": payload.get("status"),
                "trainingSupported": payload.get("trainingSupported"),
                "classes": list((payload.get("classMap") or {}).values()),
            }
            for version, payload in contract["taxonomies"].items()
        },
    }


@app.post("/videos/scan", dependencies=[Depends(require_token)])
def scan_videos(request: ScanRequest) -> dict[str, Any]:
    return scan(Path(request.root), recursive=request.recursive, max_videos=request.max_videos)


@app.get("/videos")
def videos() -> dict[str, Any]:
    results = load_video_results()
    return {"count": len(results), "results": results}


@app.post("/frames/extract", dependencies=[Depends(require_token)])
def extract_frames(request: ExtractRequest) -> dict[str, Any]:
    root = Path(request.root)
    if request.videos:
        paths = [Path(item) for item in request.videos]
        missing = [str(path) for path in paths if not path.is_file()]
        if missing:
            raise TrainerError(404, "Fant ikke videofiler: " + ", ".join(missing[:5]))
        if not root.is_dir():
            root = paths[0].resolve().parent
    else:
        if not root.is_dir():
            raise TrainerError(404, f"Fant ikke videomappen: {root}")
        from yolo_trainer.video_ingest import iter_videos  # noqa: PLC0415

        paths = iter_videos(root, recursive=True)
        if not paths:
            raise TrainerError(404, f"Fant ingen videofiler under {root}")
    with _EXTRACT_LOCK:
        return extract(
            paths,
            root,
            stride_seconds=request.stride_seconds,
            max_frames_per_video=request.max_frames_per_video,
            start_fraction=request.start_fraction,
            end_fraction=request.end_fraction,
            min_seconds=request.min_seconds,
            dedup_distance=request.dedup_distance,
            blur_threshold=request.blur_threshold,
            jpeg_quality=request.jpeg_quality,
            seed=request.seed,
        )


@app.get("/frames/summary")
def frame_summary() -> dict[str, Any]:
    entries = all_frame_entries()
    counts: dict[str, int] = {}
    videos: set[str] = set()
    for entry in entries:
        status = str(entry.get("status"))
        counts[status] = counts.get(status, 0) + 1
        videos.add(str(entry.get("video_id")))
    return {
        "videosWithFrames": len(videos),
        "frames": len(entries),
        "statusCounts": counts,
    }


@app.get("/projects")
def get_projects() -> dict[str, Any]:
    return {"projects": list_projects()}


@app.post("/projects", dependencies=[Depends(require_token)])
def post_project(request: ProjectRequest) -> dict[str, Any]:
    return create_project(
        request.name,
        video_ids=request.video_ids,
        taxonomy_version=request.taxonomy_version,
    )


@app.post("/projects/{name}/extend", dependencies=[Depends(require_token)])
def extend_project(name: str) -> dict[str, Any]:
    return add_frames_to_project(name)


@app.get("/datasets")
def get_datasets() -> dict[str, Any]:
    entries: list[dict[str, Any]] = []
    for path in sorted(datasets_root().iterdir()):
        if not path.is_dir():
            continue
        gate_path = path / "gate_report.json"
        gate = read_json(gate_path) if gate_path.is_file() else None
        entries.append(
            {
                "datasetID": path.name,
                "passed": bool(gate.get("passed")) if gate else False,
                "taxonomyVersion": gate.get("taxonomyVersion") if gate else None,
                "builtAt": gate.get("evaluatedAt") if gate else None,
            }
        )
    return {"datasets": entries}


@app.post("/datasets", dependencies=[Depends(require_token)])
def post_dataset(request: BuildRequest) -> dict[str, Any]:
    with _BUILD_LOCK:
        result = build_dataset(
            request.project,
            dataset_id=request.dataset_id,
            taxonomy_version=request.taxonomy_version,
            seed=request.seed,
            train_fraction=request.train_fraction,
            val_fraction=request.val_fraction,
            test_fraction=request.test_fraction,
            allow_video_split=request.allow_video_split,
        )
    result["manifest"] = {
        key: result["manifest"][key]
        for key in ("taxonomyVersion", "classMap", "trainingSeed", "fingerprint", "groups")
    }
    return result


@app.get("/datasets/{dataset_id}")
def get_dataset(dataset_id: str) -> dict[str, Any]:
    dataset = load_dataset(dataset_id)
    return {
        "datasetID": dataset_id,
        "path": str(dataset["path"]),
        "fingerprint": dataset["fingerprint"],
        "gate": dataset["gate"],
        "taxonomyVersion": dataset["manifest"].get("taxonomyVersion"),
        "splits": {
            split: {
                "images": payload["images"],
                "boxes": payload["boxes"],
                "negatives": payload["negatives"],
                "perClass": payload["perClass"],
            }
            for split, payload in dataset["manifest"]["splits"].items()
        },
    }


@app.get("/datasets/{dataset_id}/gate")
def get_gate(dataset_id: str) -> dict[str, Any]:
    dataset = load_dataset(dataset_id)
    return dataset["gate"]


@app.get("/runs")
def get_runs() -> dict[str, Any]:
    return {"runs": list_runs()}


@app.post("/train", dependencies=[Depends(require_token)])
def post_train(request: TrainRequest) -> dict[str, Any]:
    return start_training(request.model_dump())


@app.get("/runs/{run_id}")
def get_run_endpoint(run_id: str, log_tail: int = Query(default=100, ge=0, le=2000)) -> dict[str, Any]:
    return get_run(run_id, log_tail=log_tail)


@app.post("/runs/{run_id}/stop", dependencies=[Depends(require_token)])
def stop_run_endpoint(run_id: str) -> dict[str, Any]:
    return stop_run(run_id)


def run() -> None:
    import uvicorn  # noqa: PLC0415

    uvicorn.run("yolo_trainer.main:app", host=API_HOST, port=API_PORT)
