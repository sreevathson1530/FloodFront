"""Portable scoring for a small rainfall model."""

from dataclasses import dataclass
import json
from math import exp, isfinite, log1p
from pathlib import Path

FEATURES = ("last_60m_mm", "last_180m_mm")
MODEL_TYPE = "rain-logistic-v1"


def sigmoid(logit):
    if logit >= 0:
        return 1 / (1 + exp(-logit))
    exponential = exp(logit)
    return exponential / (1 + exponential)


@dataclass(frozen=True)
class RainModel:
    data_kind: str
    mean: tuple[float, float]
    scale: tuple[float, float]
    weights: tuple[float, float]
    intercept: float

    def __post_init__(self):
        if self.data_kind not in {"demo", "historical"}:
            raise ValueError("Unknown model data kind")
        for values in (self.mean, self.scale, self.weights):
            if len(values) != len(FEATURES) or any(not isfinite(x) for x in values):
                raise ValueError("Invalid model coefficients")
        if not isfinite(self.intercept) or any(x <= 0 for x in self.scale):
            raise ValueError("Invalid model intercept or scale")

    def score(self, last_hour, last_three_hours):
        inputs = (log1p(last_hour), log1p(last_three_hours))
        return sigmoid(
            self.intercept
            + sum(weight * (value - mean) / scale for weight, value, mean, scale in zip(
                self.weights, inputs, self.mean, self.scale
            ))
        )

    def as_json(self):
        return {
            "type": MODEL_TYPE,
            "data_kind": self.data_kind,
            "features": list(FEATURES),
            "mean": self.mean,
            "scale": self.scale,
            "weights": self.weights,
            "intercept": self.intercept,
        }

    @classmethod
    def load(cls, path):
        record = json.loads(Path(path).read_text(encoding="utf-8"))
        if record["type"] != MODEL_TYPE or tuple(record["features"]) != FEATURES:
            raise ValueError("The forecast model uses an unsupported feature schema")
        return cls(
            record["data_kind"], tuple(record["mean"]), tuple(record["scale"]),
            tuple(record["weights"]), record["intercept"],
        )
