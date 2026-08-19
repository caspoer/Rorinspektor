from pathlib import Path
import json
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audit_yolo_annotation_project import audit


def write_project(root: Path, classes: list[str]) -> None:
    (root / "labels").mkdir(parents=True)
    (root / "project.json").write_text(json.dumps({"classes": classes}), encoding="utf-8")


def main() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        write_project(root, ["A", "B"])
        (root / "labels" / "AM1_a.txt").write_text("0 0.5 0.5 0.2 0.2\n", encoding="utf-8")
        (root / "labels" / "AM2_a.txt").write_text("1 0.5 0.5 1.2 0.2\n", encoding="utf-8")
        report = audit(root)
        assert report["labelled_images"] == 2
        assert report["valid_boxes"] == 1
        assert len(report["invalid_label_lines"]) == 1
        assert report["training_ready"] is False
    print("yolo_annotation_audit_ok")


if __name__ == "__main__":
    main()
