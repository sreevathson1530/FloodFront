from __future__ import annotations

from datetime import datetime
from typing import Any

from app.timeutil import iso


def to_json(value: Any) -> Any:
    """Make a value JSON-safe: datetimes become ISO 8601 UTC strings."""
    if isinstance(value, datetime):
        return iso(value)
    if isinstance(value, dict):
        return {str(k): to_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_json(v) for v in value]
    return value


def json_default(value: Any) -> Any:
    if isinstance(value, datetime):
        return iso(value)
    raise TypeError(f"{type(value).__name__} is not JSON serialisable")
