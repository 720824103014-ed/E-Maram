"""Optional object detection (tree, stump, sapling) and verification helper."""

from math import asin, cos, radians, sin, sqrt
import os
from pathlib import Path


def metres(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(radians, (*a, *b))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * asin(sqrt(h))


def detect_objects(image_path: str | Path, weights_path: str | Path | None = None) -> dict:
    """
    Run optional YOLO detection for tree, stump, sapling.
    Never invents detections: if weights or ultralytics are missing, returns
    available=False and status='stump detection: not checked'.
    """
    resolved_weights = Path(weights_path or os.environ.get("AI_WEIGHTS_PATH", "ai/runs/detect/train/weights/best.pt"))
    if not resolved_weights.exists():
        return {
            "available": False,
            "status": "stump detection: not checked",
            "detected": [],
        }

    try:
        from ultralytics import YOLO
    except ImportError:
        return {
            "available": False,
            "status": "stump detection: not checked",
            "detected": [],
        }

    model = YOLO(str(resolved_weights))
    results = model.predict(source=str(image_path), verbose=False)
    labels: list[str] = []
    for res in results:
        names = getattr(res, "names", {}) or {}
        boxes = getattr(res, "boxes", None)
        if boxes is not None and getattr(boxes, "cls", None) is not None:
            for cls_idx in boxes.cls.tolist():
                label = names.get(int(cls_idx))
                if label:
                    labels.append(label)

    return {
        "available": True,
        "status": "checked",
        "detected": sorted(set(labels)),
    }


def check_case_photos(before: dict, after: dict, seen_hashes: set[str], max_metres: float) -> list[str]:
    """Return automated flags with reasons; empty list means no automatic flag, never approved."""
    flags: list[str] = []
    if after.get("tag") != before.get("tag"):
        flags.append("Tag mismatch")
    if before.get("point") and after.get("point"):
        if metres(before["point"], after["point"]) > max_metres:
            flags.append("Location too far")
    else:
        flags.append("Missing location")
    if after.get("taken_at") and before.get("taken_at"):
        if after["taken_at"] < before["taken_at"]:
            flags.append("Time out of order")
    if after.get("sha256") in seen_hashes:
        flags.append("Photo already used")
    if after.get("detection_available") and "stump" not in (after.get("detected") or []):
        flags.append("No stump detected")
    return flags
