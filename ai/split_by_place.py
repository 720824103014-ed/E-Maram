"""Split dataset by place_group (approx 70% train / 15% val / 15% test) without plot leakage."""

from collections import defaultdict
import csv
import hashlib
from pathlib import Path
import shutil


def assign_splits_by_place(
    metadata_csv: str | Path,
    train_ratio: float = 0.70,
    val_ratio: float = 0.15,
) -> dict[str, list[str]]:
    """
    Group filenames by place_group so all photos of one plot stay in the same split.
    """
    groups: dict[str, list[str]] = defaultdict(list)
    with Path(metadata_csv).open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            fname = (row.get("filename") or "").strip()
            pg = (row.get("place_group") or "").strip()
            if fname and pg:
                groups[pg].append(fname)

    # Sort groups deterministically by hash + size so splits are reproducible
    ordered = sorted(
        groups.items(),
        key=lambda kv: (-len(kv[1]), hashlib.sha256(kv[0].encode("utf-8")).hexdigest()),
    )

    total_items = sum(len(files) for _, files in ordered)
    splits: dict[str, list[str]] = {"train": [], "val": [], "test": []}

    if len(ordered) < 3:
        raise ValueError("Need at least 3 place_group values to populate train, val, and test.")

    # Guarantee at least one place_group per split first, then fill proportionally
    splits["train"].extend(ordered[0][1])
    splits["val"].extend(ordered[1][1])
    splits["test"].extend(ordered[2][1])

    for pg, files in ordered[3:]:
        train_deficit = (total_items * train_ratio) - len(splits["train"])
        val_deficit = (total_items * val_ratio) - len(splits["val"])
        test_deficit = (total_items * (1.0 - train_ratio - val_ratio)) - len(splits["test"])
        target = max(
            [("train", train_deficit), ("val", val_deficit), ("test", test_deficit)],
            key=lambda x: x[1],
        )[0]
        splits[target].extend(files)

    return splits


def copy_split_files(
    splits: dict[str, list[str]],
    raw_images_dir: str | Path,
    raw_labels_dir: str | Path,
    output_root: str | Path,
) -> dict[str, int]:
    raw_img = Path(raw_images_dir)
    raw_lbl = Path(raw_labels_dir)
    out = Path(output_root)

    counts = {}
    for split_name, filenames in splits.items():
        img_out = out / "images" / split_name
        lbl_out = out / "labels" / split_name
        img_out.mkdir(parents=True, exist_ok=True)
        lbl_out.mkdir(parents=True, exist_ok=True)
        copied = 0
        for fname in filenames:
            src_img = raw_img / fname
            src_lbl = raw_lbl / f"{Path(fname).stem}.txt"
            if src_img.exists() and src_lbl.exists():
                shutil.copy2(src_img, img_out / src_img.name)
                shutil.copy2(src_lbl, lbl_out / src_lbl.name)
                copied += 1
        counts[split_name] = copied
    return counts


if __name__ == "__main__":
    import argparse, json

    parser = argparse.ArgumentParser(description="Split YOLO dataset by place_group.")
    parser.add_argument("--images", default="ai/data/raw/images")
    parser.add_argument("--labels", default="ai/data/raw/labels")
    parser.add_argument("--meta", default="ai/data/raw/metadata.csv")
    parser.add_argument("--out", default="ai/data")
    args = parser.parse_args()

    split_map = assign_splits_by_place(args.meta)
    copied = copy_split_files(split_map, args.images, args.labels, args.out)
    print(json.dumps(copied, indent=2))
