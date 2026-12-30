import csv
from io import BytesIO
from pathlib import Path
import sys
from PIL import Image

AI_DIR = Path(__file__).resolve().parent.parent
if str(AI_DIR) not in sys.path:
    sys.path.insert(0, str(AI_DIR))

from split_by_place import assign_splits_by_place, copy_split_files
from train import evaluate_per_class, train_model
from validate_dataset import validate_dataset
from verify import check_case_photos, detect_objects


def _write_sample_dataset(tmp_path: Path, count_per_place: int = 2):
    raw_img = tmp_path / "raw" / "images"
    raw_lbl = tmp_path / "raw" / "labels"
    raw_img.mkdir(parents=True)
    raw_lbl.mkdir(parents=True)
    meta = tmp_path / "raw" / "metadata.csv"

    places = ["hill_plot_1", "plain_plot_2", "estate_plot_3", "road_plot_4"]
    rows = []
    for p_idx, pg in enumerate(places):
        for i in range(count_per_place):
            cls_id = (p_idx + i) % 3
            fname = f"{pg}_{i}.jpg"
            buf = BytesIO()
            Image.new("RGB", (32, 32), color=(40, 100, 40)).save(buf, format="JPEG")
            (raw_img / fname).write_bytes(buf.getvalue())
            (raw_lbl / f"{pg}_{i}.txt").write_text(f"{cls_id} 0.5 0.5 0.3 0.3\n", encoding="utf-8")
            rows.append(
                {
                    "filename": fname,
                    "place_group": pg,
                    "date": "2026-12-27",
                    "phone": "sample-device",
                    "class": ["tree", "stump", "sapling"][cls_id],
                    "permission_by": "sample-landowner",
                }
            )

    with meta.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=["filename", "place_group", "date", "phone", "class", "permission_by"]
        )
        writer.writeheader()
        writer.writerows(rows)
    return raw_img, raw_lbl, meta


def test_small_dataset_leaves_detection_off(tmp_path):
    raw_img, raw_lbl, meta = _write_sample_dataset(tmp_path, count_per_place=2)
    report = validate_dataset(raw_img, raw_lbl, meta, min_per_class=300)
    assert report.sufficient_data is False
    assert report.ok is False
    assert "detection off" in report.message.lower()

    train_res = train_model(raw_img, raw_lbl, meta, min_per_class=300)
    assert train_res["trained"] is False
    assert train_res["detection_enabled"] is False


def test_split_by_place_has_zero_plot_overlap(tmp_path):
    raw_img, raw_lbl, meta = _write_sample_dataset(tmp_path, count_per_place=3)
    report = validate_dataset(raw_img, raw_lbl, meta, min_per_class=1)
    assert report.ok is True

    splits = assign_splits_by_place(meta)
    assert set(splits.keys()) == {"train", "val", "test"}
    assert len(splits["train"]) > 0
    assert len(splits["val"]) > 0
    assert len(splits["test"]) > 0

    def places_in(fnames):
        return {name.rsplit("_", 1)[0] for name in fnames}

    assert places_in(splits["train"]).isdisjoint(places_in(splits["val"]))
    assert places_in(splits["train"]).isdisjoint(places_in(splits["test"]))
    assert places_in(splits["val"]).isdisjoint(places_in(splits["test"]))

    copied = copy_split_files(splits, raw_img, raw_lbl, tmp_path / "split")
    assert sum(copied.values()) == 12


def test_per_class_evaluation_and_error_examples():
    preds = [
        ("img1.jpg", {"stump"}, {"stump"}),
        ("img2.jpg", {"stump"}, {"tree"}),
        ("img3.jpg", {"sapling"}, {"sapling"}),
    ]
    metrics, errors = evaluate_per_class(preds)
    assert metrics["stump"].precision == 1.0
    assert metrics["stump"].recall == 0.5
    assert metrics["sapling"].precision == 1.0
    assert metrics["sapling"].recall == 1.0
    assert len(errors) == 2


def test_optional_detection_graceful_fallback(tmp_path):
    res = detect_objects(tmp_path / "missing.jpg", weights_path=tmp_path / "missing.pt")
    assert res["available"] is False
    assert res["status"] == "stump detection: not checked"

    flags = check_case_photos(
        before={"tag": "T1", "point": (8.1, 77.4), "taken_at": "2026-12-27T10:00:00Z"},
        after={"tag": "T2", "point": (8.1, 77.4), "taken_at": "2026-12-27T11:00:00Z", "sha256": "x"},
        seen_hashes=set(),
        max_metres=100,
    )
    assert flags == ["Tag mismatch"]
