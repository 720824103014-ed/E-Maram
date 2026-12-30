"""Validate a YOLO dataset for E-Maram (classes: 0=tree, 1=stump, 2=sapling)."""

from collections import Counter
import csv
from dataclasses import dataclass
from pathlib import Path
from PIL import Image, UnidentifiedImageError

CLASSES = {0: "tree", 1: "stump", 2: "sapling"}
DEFAULT_MIN_PER_CLASS = 300
REQUIRED_META_COLUMNS = {"filename", "place_group", "date", "phone", "class", "permission_by"}


@dataclass
class ValidationReport:
    ok: bool
    image_count: int
    class_counts: dict[str, int]
    place_groups: dict[str, int]
    errors: list[str]
    sufficient_data: bool
    message: str


def _validate_label_file(label_path: Path) -> tuple[list[int], list[str]]:
    class_ids: list[int] = []
    errors: list[str] = []
    if not label_path.exists():
        return class_ids, [f"Missing label file: {label_path.name}"]

    lines = [ln.strip() for ln in label_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not lines:
        return class_ids, [f"Empty label file: {label_path.name}"]

    for line_no, line in enumerate(lines, start=1):
        parts = line.split()
        if len(parts) != 5:
            errors.append(f"{label_path.name}:{line_no} expected 5 fields, got {len(parts)}")
            continue
        try:
            cls_id = int(parts[0])
            coords = [float(x) for x in parts[1:]]
        except ValueError:
            errors.append(f"{label_path.name}:{line_no} non-numeric label values")
            continue
        if cls_id not in CLASSES:
            errors.append(f"{label_path.name}:{line_no} invalid class_id {cls_id}")
            continue
        if not all(0.0 <= v <= 1.0 for v in coords) or coords[2] <= 0 or coords[3] <= 0:
            errors.append(f"{label_path.name}:{line_no} box coordinates out of [0, 1] bounds")
            continue
        class_ids.append(cls_id)

    return class_ids, errors


def validate_dataset(
    images_dir: str | Path,
    labels_dir: str | Path,
    metadata_csv: str | Path,
    min_per_class: int = DEFAULT_MIN_PER_CLASS,
) -> ValidationReport:
    images_path = Path(images_dir)
    labels_path = Path(labels_dir)
    meta_path = Path(metadata_csv)
    errors: list[str] = []
    class_counter: Counter[str] = Counter({name: 0 for name in CLASSES.values()})
    place_counter: Counter[str] = Counter()

    if not meta_path.exists():
        return ValidationReport(
            ok=False,
            image_count=0,
            class_counts=dict(class_counter),
            place_groups={},
            errors=[f"Metadata file not found: {meta_path}"],
            sufficient_data=False,
            message="Metadata missing; detection remains off.",
        )

    meta_rows: dict[str, dict[str, str]] = {}
    with meta_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or not REQUIRED_META_COLUMNS.issubset(set(reader.fieldnames)):
            missing_cols = sorted(REQUIRED_META_COLUMNS - set(reader.fieldnames or []))
            return ValidationReport(
                ok=False,
                image_count=0,
                class_counts=dict(class_counter),
                place_groups={},
                errors=[f"Metadata missing required columns: {', '.join(missing_cols)}"],
                sufficient_data=False,
                message="Invalid metadata columns; detection remains off.",
            )
        for row in reader:
            fname = (row.get("filename") or "").strip()
            if fname:
                meta_rows[fname] = row

    image_files = sorted(
        p for p in images_path.glob("*") if p.suffix.lower() in {".jpg", ".jpeg", ".png"}
    )
    if not image_files:
        return ValidationReport(
            ok=False,
            image_count=0,
            class_counts=dict(class_counter),
            place_groups={},
            errors=["No JPEG/PNG images found."],
            sufficient_data=False,
            message="Dataset empty; detection remains off.",
        )

    for img_file in image_files:
        try:
            with Image.open(img_file) as img:
                img.verify()
        except (UnidentifiedImageError, OSError, ValueError):
            errors.append(f"Unreadable image: {img_file.name}")
            continue

        row = meta_rows.get(img_file.name)
        if row is None or not (row.get("place_group") or "").strip():
            errors.append(f"Missing metadata or place_group for {img_file.name}")
        else:
            place_counter[row["place_group"].strip()] += 1

        cls_ids, lbl_errors = _validate_label_file(labels_path / f"{img_file.stem}.txt")
        errors.extend(lbl_errors)
        for cid in cls_ids:
            class_counter[CLASSES[cid]] += 1

    if len(place_counter) < 3:
        errors.append("At least 3 distinct place_group values are required for train/val/test split.")

    min_found = min(class_counter.values())
    sufficient = min_found >= min_per_class
    if not sufficient:
        msg = (
            f"Not enough labelled examples (minimum {min_per_class} per class required, "
            f"lowest class has {min_found}). Leaving detection off."
        )
    elif errors:
        msg = f"Dataset validation failed with {len(errors)} error(s)."
    else:
        msg = "Dataset validated and ready for place-grouped splitting."

    return ValidationReport(
        ok=(len(errors) == 0 and sufficient),
        image_count=len(image_files),
        class_counts=dict(class_counter),
        place_groups=dict(place_counter),
        errors=errors,
        sufficient_data=sufficient,
        message=msg,
    )


if __name__ == "__main__":
    import argparse, json

    parser = argparse.ArgumentParser(description="Validate E-Maram YOLO dataset.")
    parser.add_argument("--images", default="ai/data/raw/images")
    parser.add_argument("--labels", default="ai/data/raw/labels")
    parser.add_argument("--meta", default="ai/data/raw/metadata.csv")
    parser.add_argument("--min-per-class", type=int, default=DEFAULT_MIN_PER_CLASS)
    args = parser.parse_args()

    rep = validate_dataset(args.images, args.labels, args.meta, min_per_class=args.min_per_class)
    print(json.dumps(rep.__dict__, indent=2))
    raise SystemExit(0 if rep.ok else 1)
