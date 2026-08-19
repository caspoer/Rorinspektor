"""Kontraktstest for YOLO-serverens trygge énklasse-flyt.

Kjøres med ``server/venv/Scripts/python.exe``. Ingen ekte modell eller GPU
trengs; testen erstatter modellkallet med to kontrollerte bokser.
"""
from __future__ import annotations

import base64
import io
import sys
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
import main  # noqa: E402


class Scalar:
    def __init__(self, value: float):
        self.value = value

    def __getitem__(self, _index: int) -> float:
        return self.value


class Coords:
    def __init__(self, values: list[float]):
        self.values = values

    def __getitem__(self, _index: int):
        return self

    def tolist(self) -> list[float]:
        return self.values


class Box:
    def __init__(self, class_id: int, confidence: float, coords: list[float]):
        self.cls = Scalar(class_id)
        self.conf = Scalar(confidence)
        self.xyxy = Coords(coords)


class FakeModel:
    names = {0: "observasjon", 1: "person"}

    def __call__(self, _image, verbose: bool):
        return [type("Result", (), {"boxes": [
            Box(0, 0.91, [10, 10, 40, 40]),
            Box(0, 0.83, [55, 20, 90, 60]),
            Box(1, 0.99, [5, 5, 15, 15]),
        ]})()]


def jpeg_base64() -> str:
    image = Image.new("RGB", (100, 100), "white")
    payload = io.BytesIO()
    image.save(payload, format="JPEG")
    return base64.b64encode(payload.getvalue()).decode("ascii")


def main_test() -> None:
    original_model = main.get_model
    original_material_model = main.get_material_model
    try:
        main.get_model = lambda: FakeModel()
        main.get_material_model = lambda: None
        response = main.analyze(main.AnalyzeRequest(frames=[main.Frame(
            base64Jpeg=jpeg_base64(), timeSeconds=12.5, distanceMeters=3.75,
        )]))
    finally:
        main.get_model = original_model
        main.get_material_model = original_material_model

    findings = response["findings"]
    assert len(findings) == 2, findings
    assert [finding["kode"] for finding in findings] == ["OBS", "OBS"]
    assert all(finding["type"] == "observasjon" for finding in findings)
    assert len({finding["id"] for finding in findings}) == 2
    assert all(finding["status"] == "pending" for finding in findings)
    print("yolo_analyze_contract_ok")


if __name__ == "__main__":
    main_test()
