"""Small, portable next-hour flood-risk ranking model.

The model is trained only from verified historical examples. Its logistic output
is an uncalibrated ranking score, not a probability of flooding. A shrunk
site-specific offset helps distinguish sites seen in training; unseen sites use
the shared weather and hotspot score.
"""

from dataclasses import dataclass, field
import json
from math import isfinite, log1p
from pathlib import Path

from .model import sigmoid

FEATURES = (
    "last_60m_mm",
    "last_180m_mm",
    "forecast_next_60m_mm",
    "known_hotspot",
)
MODEL_TYPE = "flood-risk-logistic-v2"
# historical: every label verified. weak_historical: some labels are unconfirmed
# public reports or proxy clear hours; usable for a labelled demo only.
# simulated: labels made by a rule; shows the pipeline only.
DATA_KINDS = ("historical", "weak_historical", "simulated")


def _finite_nonnegative(value, name):
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a nonnegative finite number")
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} must be a nonnegative finite number") from error
    if not isfinite(number) or number < 0:
        raise ValueError(f"{name} must be a nonnegative finite number")
    return number


def transform_features(last_60m_mm, last_180m_mm, forecast_next_60m_mm, known_hotspot):
    rainfall = (
        _finite_nonnegative(last_60m_mm, "last_60m_mm"),
        _finite_nonnegative(last_180m_mm, "last_180m_mm"),
        _finite_nonnegative(forecast_next_60m_mm, "forecast_next_60m_mm"),
    )
    if not isinstance(known_hotspot, bool):
        raise ValueError("known_hotspot must be true or false")
    return (log1p(rainfall[0]), log1p(rainfall[1]), log1p(rainfall[2]), float(known_hotspot))


@dataclass(frozen=True)
class FloodRiskModel:
    data_kind: str
    mean: tuple[float, ...]
    scale: tuple[float, ...]
    weights: tuple[float, ...]
    intercept: float
    threshold: float = 0.5
    site_offsets: dict[str, float] = field(default_factory=dict)
    provenance: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.data_kind not in DATA_KINDS:
            raise ValueError("FloodRiskModel data_kind must be historical, weak_historical or simulated")
        for values in (self.mean, self.scale, self.weights):
            if len(values) != len(FEATURES) or any(not isfinite(value) for value in values):
                raise ValueError("Invalid flood model coefficients")
        if any(value <= 0 for value in self.scale):
            raise ValueError("Flood model feature scales must be positive")
        if not isfinite(self.intercept):
            raise ValueError("Invalid flood model intercept")
        if not isfinite(self.threshold) or not 0 < self.threshold < 1:
            raise ValueError("Flood model threshold must be between 0 and 1")
        if not isinstance(self.site_offsets, dict) or any(
            not isinstance(site_id, str) or not site_id
            or isinstance(offset, bool) or not isinstance(offset, (int, float)) or not isfinite(offset)
            for site_id, offset in self.site_offsets.items()
        ):
            raise ValueError("Invalid site-specific model offsets")
        if not isinstance(self.provenance, dict):
            raise ValueError("Model provenance must be a JSON object")

    def score_transformed(self, values, site_id=None):
        """Score features that already passed through transform_features."""
        logit = self.intercept + sum(
            weight * (value - mean) / scale
            for value, mean, scale, weight in zip(values, self.mean, self.scale, self.weights)
        )
        if site_id is not None:
            logit += self.site_offsets.get(site_id, 0.0)
        return sigmoid(logit)

    def score(self, last_60m_mm, last_180m_mm, forecast_next_60m_mm, known_hotspot, site_id=None):
        values = transform_features(
            last_60m_mm, last_180m_mm, forecast_next_60m_mm, known_hotspot,
        )
        return self.score_transformed(values, site_id)

    def as_json(self):
        return {
            "type": MODEL_TYPE,
            "data_kind": self.data_kind,
            "features": list(FEATURES),
            "score_kind": "uncalibrated_logistic_ranking_score",
            "mean": self.mean,
            "scale": self.scale,
            "weights": self.weights,
            "intercept": self.intercept,
            "threshold": self.threshold,
            "site_offsets": self.site_offsets,
            "provenance": self.provenance,
        }

    def save(self, path):
        Path(path).write_text(json.dumps(self.as_json(), indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path):
        record = json.loads(Path(path).read_text(encoding="utf-8"))
        if record.get("type") != MODEL_TYPE or tuple(record.get("features", ())) != FEATURES:
            raise ValueError("The flood-risk model uses an unsupported feature schema")
        if record.get("score_kind") != "uncalibrated_logistic_ranking_score":
            raise ValueError("The flood-risk model does not declare its score type")
        return cls(
            record["data_kind"], tuple(record["mean"]), tuple(record["scale"]),
            tuple(record["weights"]), record["intercept"], record.get("threshold", 0.5),
            record.get("site_offsets", {}), record.get("provenance", {}),
        )
