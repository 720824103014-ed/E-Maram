"""Train YOLO11n only when dataset passes validation; compute honest per-class metrics."""

from dataclasses import dataclass
from pathlib import Path

from validate_dataset import CLASSES, DEFAULT_MIN_PER_CLASS, validate_dataset


@dataclass
class ClassMetrics:
    class_name: str
    tp: int
    fp: int
    fn: int
    precision: float
    recall: float


def evaluate_per_class(
    predictions: list[tuple[str, set[str], set[str]]],
) -> tuple[dict[str, ClassMetrics], list[dict]]:
    """
    Evaluate predicted vs ground-truth class sets per image.
    `predictions` is a list of (image_name, ground_truth_classes, predicted_classes).
    Returns per-class metrics and explicit error examples (false positives / false negatives).
    """
    counts = {name: {"tp": 0, "fp": 0, "fn": 0} for name in CLASSES.values()}
    error_examples: list[dict] = []

    for image_name, gt_set, pred_set in predictions:
        for cls_name in CLASSES.values():
            in_gt = cls_name in gt_set
            in_pred = cls_name in pred_set
            if in_gt and in_pred:
                counts[cls_name]["tp"] += 1
            elif in_pred and not in_gt:
                counts[cls_name]["fp"] += 1
                error_examples.append(
                    {"image": image_name, "class": cls_name, "error_type": "false_positive"}
                )
            elif in_gt and not in_pred:
                counts[cls_name]["fn"] += 1
                error_examples.append(
                    {"image": image_name, "class": cls_name, "error_type": "false_negative"}
                )

    metrics: dict[str, ClassMetrics] = {}
    for cls_name, c in counts.items():
        tp, fp, fn = c["tp"], c["fp"], c["fn"]
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        metrics[cls_name] = ClassMetrics(
            class_name=cls_name,
            tp=tp,
            fp=fp,
            fn=fn,
            precision=round(precision, 4),
            recall=round(recall, 4),
        )
    return metrics, error_examples


def train_model(
    images_dir: str | Path = "ai/data/raw/images",
    labels_dir: str | Path = "ai/data/raw/labels",
    metadata_csv: str | Path = "ai/data/raw/metadata.csv",
    data_yaml: str | Path = "ai/data.yaml",
    epochs: int = 50,
    min_per_class: int = DEFAULT_MIN_PER_CLASS,
) -> dict:
    report = validate_dataset(images_dir, labels_dir, metadata_csv, min_per_class=min_per_class)
    if not report.ok:
        return {
            "trained": False,
            "detection_enabled": False,
            "reason": report.message,
            "errors": report.errors,
        }

    try:
        from ultralytics import YOLO
    except ImportError:
        return {
            "trained": False,
            "detection_enabled": False,
            "reason": "ultralytics package is not installed. Leaving detection off.",
        }

    model = YOLO("yolo11n.pt")
    results = model.train(data=str(data_yaml), epochs=epochs, imgsz=640)
    val_results = model.val(data=str(data_yaml), split="test")
    return {
        "trained": True,
        "detection_enabled": True,
        "save_dir": str(getattr(results, "save_dir", "")),
        "test_metrics": str(val_results),
    }


if __name__ == "__main__":
    import json

    print(json.dumps(train_model(), indent=2))
