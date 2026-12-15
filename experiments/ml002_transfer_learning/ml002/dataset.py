"""Image-datasett med konsistent maskering av toppoverlegg."""

from __future__ import annotations

from typing import Any

from .core import Sample


def _runtime_imports():
    try:
        import numpy as np
        import torch
        from PIL import Image, ImageDraw
    except ImportError as exc:  # pragma: no cover - local runtime dependent
        raise RuntimeError("ML-002 runtime trenger lokale torch, NumPy og Pillow.") from exc
    return np, torch, Image, ImageDraw


def image_tensor(image_path: str, preprocessing: dict[str, Any]):
    """Åpne et bilde, maskér konfigurerte topperlegg og normaliser uten nettverk."""
    np, torch, Image, ImageDraw = _runtime_imports()
    image_size = int(preprocessing["image_size"])
    with Image.open(image_path) as opened:
        image = opened.convert("RGB")
    overlay = preprocessing.get("overlay_mask", {})
    if overlay.get("enabled"):
        drawer = ImageDraw.Draw(image)
        width, height = image.size
        for rectangle in overlay.get("rectangles", []):
            if len(rectangle) != 4:
                raise ValueError(f"overlay rectangle må ha fire verdier, fikk {rectangle}")
            x0, y0, x1, y1 = (float(value) for value in rectangle)
            if not (0 <= x0 <= x1 <= 1 and 0 <= y0 <= y1 <= 1):
                raise ValueError(f"ugyldig normalisert overlay rectangle: {rectangle}")
            drawer.rectangle((round(x0 * width), round(y0 * height), round(x1 * width), round(y1 * height)), fill=(0, 0, 0))
    image = image.resize((image_size, image_size), Image.Resampling.BILINEAR)
    array = np.asarray(image, dtype=np.float32).copy() / 255.0
    tensor = torch.from_numpy(array).permute(2, 0, 1)
    if preprocessing.get("normalize") == "imagenet":
        mean = torch.tensor((0.485, 0.456, 0.406), dtype=tensor.dtype)[:, None, None]
        std = torch.tensor((0.229, 0.224, 0.225), dtype=tensor.dtype)[:, None, None]
        tensor = (tensor - mean) / std
    return tensor


class MultiLabelImageDataset:
    """Map-style datasett for torch DataLoader.

    Definert på modulnivå (ikke inne i en funksjon) slik at det kan pickles når
    DataLoader starter worker-prosesser med `num_workers > 0` på Windows (spawn).
    DataLoader krever bare `__len__` og `__getitem__`; torch importeres først når
    et element faktisk leses.
    """

    def __init__(self, samples: list[Sample], preprocessing: dict[str, Any], split: str) -> None:
        self.rows = [row for row in samples if row.split == split]
        self.preprocessing = preprocessing
        self.split = split

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, index: int):
        _, torch, _, _ = _runtime_imports()
        row = self.rows[index]
        return {
            "image": image_tensor(row.image_path, self.preprocessing),
            "target": torch.tensor(row.labels, dtype=torch.float32),
            "image_rel": row.image_rel,
            "group": row.group,
        }


def make_dataset(samples: list[Sample], preprocessing: dict[str, Any], split: str) -> MultiLabelImageDataset:
    _runtime_imports()  # feil tidlig og tydelig hvis torch/NumPy/Pillow mangler
    return MultiLabelImageDataset(samples, preprocessing, split)
