"""Count people in a camera frame with the NEXTRAF YOLO26n detector (ONNX, CPU).

NEXTRAF (MIT, by Anvarsh and Sree Vathson) counts people with Ultralytics
YOLO26n pretrained on COCO. NEXTRAF ships ExecuTorch .pte files, which need
PyTorch. FloodFront instead loads the SAME YOLO26n exported to ONNX, so it runs
on the onnxruntime engine the water model already uses.

The YOLO26n weights are licensed AGPL-3.0 by Ultralytics (see
model/people/LICENSE-NOTE.txt). The pre- and post-processing below follows
NEXTRAF's nextraf_pi/core.py (letterbox to a square, confidence 0.4, a
stricter/looser threshold band of +/-0.2), rewritten with Pillow and NumPy
instead of OpenCV.

If no ONNX file is installed, PeopleCounter.available() is False and the rest
of FloodFront keeps working without people counts.
"""

import json
from pathlib import Path

import numpy as np
from PIL import Image

PERSON = 0
DEFAULT_CONF = 0.4
BAND = 0.2
FLOOR = 0.1


def letterbox(image, size):
    """Resize keeping aspect ratio and pad to size x size with grey 114 (Ultralytics style)."""
    width, height = image.size
    scale = min(size / width, size / height)
    new_w, new_h = round(width * scale), round(height * scale)
    resized = image.convert("RGB").resize((new_w, new_h), Image.Resampling.BILINEAR)
    pad_x, pad_y = round((size - new_w) / 2 - 0.1), round((size - new_h) / 2 - 0.1)
    canvas = Image.new("RGB", (size, size), (114, 114, 114))
    canvas.paste(resized, (pad_x, pad_y))
    blob = np.asarray(canvas, dtype=np.float32).transpose(2, 0, 1)[None] / 255.0
    return np.ascontiguousarray(blob), scale, pad_x, pad_y


def nms(boxes, scores, iou=0.5):
    order = scores.argsort()[::-1]
    keep = []
    while order.size:
        i = order[0]
        keep.append(i)
        x1 = np.maximum(boxes[i, 0], boxes[order[1:], 0])
        y1 = np.maximum(boxes[i, 1], boxes[order[1:], 1])
        x2 = np.minimum(boxes[i, 2], boxes[order[1:], 2])
        y2 = np.minimum(boxes[i, 3], boxes[order[1:], 3])
        inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
        area = lambda b: (b[..., 2] - b[..., 0]) * (b[..., 3] - b[..., 1])  # noqa: E731
        union = area(boxes[i]) + area(boxes[order[1:]]) - inter
        order = order[1:][inter / np.maximum(union, 1e-9) <= iou]
    return np.array(keep, dtype=int)


def decode_people(raw, scale, pad_x, pad_y, width, height, floor=FLOOR):
    """Model output -> person boxes (K, 5): x1, y1, x2, y2, score in original image pixels.

    Handles both YOLO output layouts, like NEXTRAF:
      end-to-end (1, N, 6): x1, y1, x2, y2, score, class
      classic    (1, 4 + 80, A): cx, cy, w, h, 80 class scores -> NMS here
    """
    a = np.asarray(raw, dtype=np.float32)
    if a.ndim == 3:
        a = a[0]
    if a.ndim != 2:
        raise ValueError(f"Unexpected people-model output shape {np.shape(raw)}")
    if a.shape[1] == 6:
        a = a[(a[:, 5].round() == PERSON) & (a[:, 4] >= floor)]
        boxes, scores = a[:, :4], a[:, 4]
    else:
        if a.shape[0] == 84 or a.shape[0] < a.shape[1]:  # (4 + 80 classes, anchors) -> (anchors, 84)
            a = a.T
        scores_all = a[:, 4:]
        best = scores_all.argmax(1)
        score = scores_all[np.arange(len(a)), best]
        keep = (best == PERSON) & (score >= floor)
        a, scores = a[keep], score[keep]
        cx, cy, w, h = a[:, 0], a[:, 1], a[:, 2], a[:, 3]
        boxes = np.stack([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], 1)
        if len(boxes):
            kept = nms(boxes, scores)
            boxes, scores = boxes[kept], scores[kept]
    if not len(boxes):
        return np.zeros((0, 5), np.float32)
    boxes = boxes.copy()
    boxes[:, [0, 2]] = ((boxes[:, [0, 2]] - pad_x) / scale).clip(0, width)
    boxes[:, [1, 3]] = ((boxes[:, [1, 3]] - pad_y) / scale).clip(0, height)
    return np.concatenate([boxes, scores[:, None]], 1).astype(np.float32)


def inside(point, polygon):
    """Ray-casting point-in-polygon test (pixel coordinates)."""
    x, y = point
    hit = False
    for (x1, y1), (x2, y2) in zip(polygon, polygon[1:] + polygon[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-9) + x1:
            hit = not hit
    return hit


def summarize(dets, conf=DEFAULT_CONF, road_polygon=None):
    scores = dets[:, 4] if len(dets) else np.zeros(0)
    counted = dets[scores >= conf]
    result = {
        "people_count": int(len(counted)),
        "people_count_low": int((scores >= min(conf + BAND, 0.95)).sum()),
        "people_count_high": int((scores >= max(conf - BAND, FLOOR)).sum()),
        "confidence_threshold": conf,
        "boxes": [[round(float(v), 1) for v in box[:4]] + [round(float(box[4]), 3)] for box in counted],
    }
    if road_polygon is not None:
        polygon = [tuple(map(float, p)) for p in road_polygon]
        # A person counts as "in the road area" when the bottom-centre of the box (the feet) is inside it.
        result["people_in_road_area"] = int(sum(inside(((b[0] + b[2]) / 2, b[3]), polygon) for b in counted))
    return result


class PeopleCounter:
    def __init__(self, model_dir):
        self.model_dir = Path(model_dir)
        self.session = None
        self.info = None
        info_path = self.model_dir / "people_info.json"
        if info_path.exists():
            self.info = json.loads(info_path.read_text(encoding="utf-8"))

    def available(self):
        return self.info is not None and (self.model_dir / self.info["onnx_file"]).exists()

    def _session(self):
        if self.session is None:
            import onnxruntime as ort

            options = ort.SessionOptions()
            options.intra_op_num_threads = 2
            self.session = ort.InferenceSession(
                str(self.model_dir / self.info["onnx_file"]), sess_options=options,
                providers=["CPUExecutionProvider"],
            )
            self.input_name = self.session.get_inputs()[0].name
        return self.session

    def count(self, image, road_polygon=None, conf=DEFAULT_CONF):
        """Return a JSON-ready dict with the person count (and boxes) for a PIL image."""
        if not self.available():
            return {"status": "not_installed", "people_count": None}
        image = image.convert("RGB")
        size = int(self.info["imgsz"])
        blob, scale, pad_x, pad_y = letterbox(image, size)
        raw = self._session().run(None, {self.input_name: blob})[0]
        dets = decode_people(raw, scale, pad_x, pad_y, *image.size)
        return {"status": "ok", "model": self.info["model"], **summarize(dets, conf, road_polygon)}
