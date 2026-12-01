"""Re-check the camera model on images already on this laptop.

1. The held-out TEST split of the public roadway-flooding dataset (ids from
   model_info.json): recompute water IoU / precision / recall from the masks.
2. Dry road photos (no water expected): report the water fraction.
3. Any extra folder of photos given with --extra (reports fractions only).

Usage:
    python work/camera_eval.py --roadway-zip <roadway.zip> --dry <folder> [--extra <folder>] --out <report.json>
"""

import argparse
import io
import json
from pathlib import Path
import sys
import time
from zipfile import ZipFile

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from floodfront_camera.vision import WaterDetector  # noqa: E402

MODEL_DIR = ROOT / "floodfront_camera" / "model"


def lower_road(image):
    width, height = image.size
    top = int(height * 0.4)
    return [(0, top), (width - 1, top), (width - 1, height - 1), (0, height - 1)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--roadway-zip", type=Path, required=True)
    parser.add_argument("--dry", type=Path)
    parser.add_argument("--extra", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    detector = WaterDetector(MODEL_DIR)
    info = json.loads((MODEL_DIR / "model_info.json").read_text(encoding="utf-8"))
    test_ids = info["split"]["test"]
    report = {"model_version": detector.version, "threshold": detector.threshold}

    tp = fp = fn = 0
    per_image = []
    started = time.perf_counter()
    with ZipFile(args.roadway_zip) as archive:
        names = set(archive.namelist())
        for image_id in test_ids:
            image_name = f"Dataset/images/image_{image_id}.jpg"
            label_name = next((n for n in (f"Dataset/labels/label_{image_id}.png", f"Dataset/labels/image_{image_id}.png") if n in names), None)
            if image_name not in names or label_name is None:
                continue
            image = Image.open(io.BytesIO(archive.read(image_name))).convert("RGB")
            label = Image.open(io.BytesIO(archive.read(label_name))).convert("L").resize(image.size, Image.Resampling.NEAREST)
            truth = np.asarray(label) > 0  # masks store 0 = background, 1 = water
            _, mask = detector.predict(image)
            predicted = np.asarray(mask) > 0
            a, b, c = int((predicted & truth).sum()), int((predicted & ~truth).sum()), int((~predicted & truth).sum())
            tp, fp, fn = tp + a, fp + b, fn + c
            per_image.append({"id": image_id, "iou": a / (a + b + c) if a + b + c else None})
    seconds = time.perf_counter() - started
    report["roadway_test_split"] = {
        "images": len(per_image),
        "water_iou": tp / (tp + fp + fn), "water_precision": tp / (tp + fp), "water_recall": tp / (tp + fn),
        "worst_images": sorted((p for p in per_image if p["iou"] is not None), key=lambda p: p["iou"])[:5],
        "seconds_per_image_cpu": seconds / max(1, len(per_image)),
        "claimed_in_model_info": info["test"],
    }

    for key, folder in (("dry_roads", args.dry), ("extra_photos", args.extra)):
        if not folder:
            continue
        rows = []
        for path in sorted(folder.iterdir()):
            if path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
                continue
            with Image.open(path) as source:
                image = source.convert("RGB")
            result, _ = detector.predict(image, road_polygon=lower_road(image))
            rows.append({"photo": path.name, "water_fraction_lower_60pct": result["water_fraction"],
                         "would_trigger_review": result["water_fraction"] >= 0.02})
        report[key] = rows

    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "roadway_test_split"} | {
        "roadway_test_split": {k: v for k, v in report["roadway_test_split"].items() if k != "worst_images"}}, indent=2))


if __name__ == "__main__":
    main()
