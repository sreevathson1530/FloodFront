"""Load the exported FloodFront camera model on a CPU."""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps

WIDTH = 320
HEIGHT = 256
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def pixels_for_model(image, size=(WIDTH, HEIGHT)):
    image = image.convert("RGB").resize(size, Image.Resampling.BILINEAR)
    return np.asarray(image)


def normalize(pixels):
    pixels = np.asarray(pixels, dtype=np.float32) / 255
    return np.moveaxis((pixels - MEAN) / STD, -1, -3)


class WaterDetector:
    def __init__(self, model_dir):
        import onnxruntime as ort

        model_dir = Path(model_dir)
        info = json.loads((model_dir / "model_info.json").read_text(encoding="utf-8"))
        self.threshold = info["threshold"]
        self.version = info["version"]
        self.input_size = (info.get("input_width", WIDTH), info.get("input_height", HEIGHT))
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.session = ort.InferenceSession(
            str(model_dir / info.get("onnx_file", "floodfront_water.onnx")),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )

    def predict(self, image, road_polygon=None):
        """Return (result, binary PIL mask) for a PIL image.

        road_polygon can contain x/y coordinates in the original image.
        """
        image = ImageOps.exif_transpose(image).convert("RGB")
        width, height = image.size
        inputs = normalize(pixels_for_model(image, self.input_size))[None].copy()
        probabilities = self.session.run(None, {"image": inputs})[0][0]
        probabilities = Image.fromarray(probabilities).resize(
            image.size, Image.Resampling.BILINEAR
        )
        water = np.asarray(probabilities) >= self.threshold
        if road_polygon is not None:
            if len(road_polygon) < 3:
                raise ValueError("A road polygon needs at least three points.")
            region = Image.new("1", image.size)
            ImageDraw.Draw(region).polygon([tuple(point) for point in road_polygon], fill=1)
            selected = np.asarray(region)
            if not selected.any():
                raise ValueError("The road polygon covers no pixels in this image.")
            water &= selected
            area_pixels = int(selected.sum())
        else:
            area_pixels = width * height
        water_pixels = int(water.sum())
        result = {
            "model_version": self.version,
            "status": "review_water_candidate" if water_pixels else "no_water_pixels_detected",
            "region": "road_polygon" if road_polygon is not None else "whole_frame",
            "water_fraction": round(water_pixels / area_pixels, 6),
            "water_pixels": water_pixels,
            "region_pixels": area_pixels,
            "width": width,
            "height": height,
        }
        return result, Image.fromarray(water.astype(np.uint8) * 255)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--model-dir", type=Path, default=Path(__file__).parent / "model")
    parser.add_argument("--mask", type=Path, help="Write a black-and-white PNG mask")
    parser.add_argument("--overlay", type=Path, help="Write a copy with water highlighted")
    parser.add_argument("--road-polygon", type=json.loads, help="JSON array of x/y pixel pairs")
    args = parser.parse_args()
    detector = WaterDetector(args.model_dir)
    with Image.open(args.image) as source:
        source = ImageOps.exif_transpose(source).convert("RGB")
    result, mask = detector.predict(source, args.road_polygon)
    if args.mask:
        mask.save(args.mask)
    if args.overlay:
        blue = Image.new("RGB", source.size, (30, 160, 255))
        Image.composite(Image.blend(source, blue, 0.5), source, mask).save(args.overlay)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
