from pathlib import Path
import json
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_yolo_reannotation_queue import build


def main() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        source = root / "source"
        (source / "images").mkdir(parents=True)
        (source / "labels").mkdir()
        (source / "project.json").write_text(json.dumps({"classes": ["obs"]}), encoding="utf-8")
        (source / "images" / "AM1_image.jpg").write_bytes(b"image")
        (source / "labels" / "AM1_image.txt").write_text("0 0.5 0.5 0.9 0.8\n", encoding="utf-8")
        (source / "images" / "AM2_image.jpg").write_bytes(b"image2")
        (source / "labels" / "AM2_image.txt").write_text("0 0.5 0.5 0.1 0.1\n", encoding="utf-8")
        result = build(source, root / "queue")
        assert result["images_for_review"] == 1
        assert result["broad_boxes_for_review"] == 1
        assert (root / "queue" / "images" / "AM1_image.jpg").exists()
        assert not (root / "queue" / "images" / "AM2_image.jpg").exists()
    print("build_yolo_reannotation_queue_ok")


if __name__ == "__main__":
    main()
