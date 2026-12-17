"""Pydantic-modeller for HTTP-API-et."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ScanRequest(BaseModel):
    root: str = Field(description="Mappe med rørinspeksjonsvideoer")
    recursive: bool = True
    max_videos: int = Field(default=0, ge=0, description="0 = alle")


class ExtractRequest(BaseModel):
    root: str = Field(description="Mappe med videoer, eller tom når 'videos' er satt")
    videos: list[str] | None = Field(
        default=None, description="Eksplisitte videostier; overstyrer 'root'"
    )
    stride_seconds: float = Field(default=2.0, gt=0)
    max_frames_per_video: int = Field(default=120, ge=1)
    start_fraction: float = Field(default=0.0, ge=0, lt=1)
    end_fraction: float = Field(default=1.0, gt=0, le=1)
    min_seconds: float = Field(default=0.0, ge=0)
    dedup_distance: int = Field(
        default=3, ge=0, le=64, description="Hamming-avstand for dHash-duplikat"
    )
    blur_threshold: float = Field(
        default=40.0, ge=0, description="Varians av Laplacian; under = EXCLUDE"
    )
    jpeg_quality: int = Field(default=95, ge=60, le=100)
    seed: int = 42


class ProjectRequest(BaseModel):
    name: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
    video_ids: list[str] | None = Field(
        default=None, description="Begrens til disse videoene; tom = alle"
    )
    taxonomy_version: str | None = None


class BuildRequest(BaseModel):
    project: str
    dataset_id: str | None = Field(
        default=None, description="Eksplisitt ID; må ikke finnes fra før"
    )
    taxonomy_version: str | None = None
    seed: int = 42
    train_fraction: float = Field(default=0.70, gt=0, lt=1)
    val_fraction: float = Field(default=0.15, gt=0, lt=1)
    test_fraction: float = Field(default=0.15, gt=0, lt=1)
    allow_video_split: bool = Field(
        default=False,
        description=(
            "Eksperiment: videoer uten inspeksjonsgruppe får egen gruppe, "
            "og fryseporten feiler"
        ),
    )


class TrainRequest(BaseModel):
    dataset_id: str
    model: str | None = Field(
        default=None, description="Sti eller modellnavn; standard er yolo26n.pt"
    )
    epochs: int = Field(default=180, ge=1)
    imgsz: int = Field(default=960, ge=320, le=1920)
    batch: int = Field(default=-1, description="-1 finner trygg GPU-batch automatisk")
    device: str = "0"
    workers: int = Field(default=4, ge=0, le=16)
    seed: int = 42


class JobKind(BaseModel):
    kind: Literal["extract", "build", "train"]
