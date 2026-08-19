from pathlib import Path
import json
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_yolo_observation_v1 import split_for_group
from build_yolo_observation_v4 import build, snapshot_hashes


def prefix_for(split: str) -> str:
    for number in range(10000):
        prefix = f"AM{number:04d}"
        if split_for_group(prefix) == split:
            return prefix
    raise AssertionError("Fant ingen passende gruppe")


def touch(path: Path, text: str = "image") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def main() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        baseline = root / "baseline"
        for split in ("train", "val", "test"):
            name = f"{prefix_for(split)}_base.jpg"
            touch(baseline / "images" / split / name, f"{split}-image")
            touch(baseline / "labels" / split / f"{Path(name).stem}.txt", "" if split == "train" else "0 0.5 0.5 0.2 0.2\n")
        source = root / "source"
        (source / "labels").mkdir(parents=True)
        (source / "images").mkdir()
        (source / "project.json").write_text(json.dumps({"classes": ["rare"]}), encoding="utf-8")
        train_name = f"{prefix_for('train')}_new.jpg"
        val_name = f"{prefix_for('val')}_new.jpg"
        touch(source / "images" / train_name, "new-train")
        touch(source / "images" / val_name, "new-val")
        touch(source / "labels" / f"{Path(train_name).stem}.txt", "0 0.5 0.5 0.2 0.2\n")
        touch(source / "labels" / f"{Path(val_name).stem}.txt", "0 0.5 0.5 0.2 0.2\n")
        val_hashes, test_hashes = snapshot_hashes(baseline, "val"), snapshot_hashes(baseline, "test")
        result = build(source, baseline, root / "out")
        assert result["added_train_images"] == 1
        assert result["skipped_nontrain_labelled_images"] == 1
        assert snapshot_hashes(root / "out", "val") == val_hashes
        assert snapshot_hashes(root / "out", "test") == test_hashes
        assert (root / "out" / "labels" / "train" / f"{Path(train_name).stem}.txt").read_text() == "0 0.50000000 0.50000000 0.20000000 0.20000000\n"
    print("build_yolo_observation_v4_ok")


if __name__ == "__main__":
    main()
