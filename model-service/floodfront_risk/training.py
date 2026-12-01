"""Assemble verified one-hour examples and train a portable rainfall model."""

import csv
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import log1p
from pathlib import Path
from statistics import fmean, pstdev

from .engine import HOUR, MONSOON_RAIN_MM, RAIN_MAX_AGE, fresh, nonnegative, timestamp
from .model import RainModel, sigmoid

OUTCOME_FIELDS = ("event_id", "site_id", "as_of", "flood_started_at", "clear_through")
TRAINING_FIELDS = OUTCOME_FIELDS + ("through", "available_at", "last_60m_mm", "last_180m_mm")
RAIN_FIELDS = ("site_id", "interval_start", "interval_end", "available_at", "rain_mm")


def read_rows(path, fields):
    with Path(path).open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        missing = set(fields) - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"{path} is missing columns: {', '.join(sorted(missing))}")
        return list(reader)


def verified_outcome(row, as_of):
    start = row.get("flood_started_at")
    clear = row.get("clear_through")
    if bool(start) == bool(clear):
        raise ValueError("Enter one verified flood start or one monitored clear-through time")
    if start:
        if not as_of < timestamp(start, "flood_started_at") <= as_of + HOUR:
            raise ValueError("Verified flood onset must fall in the next 60 minutes")
        return 1
    if timestamp(clear, "clear_through") < as_of + HOUR:
        raise ValueError("A clear example must be monitored through the full next hour")
    return 0


@dataclass(frozen=True)
class RainInterval:
    start: datetime
    end: datetime
    available: datetime
    rain_mm: float


def total_rain(by_end, end, duration):
    start = end - duration
    cursor, amount, latest_arrival = end, 0.0, end
    while cursor > start:
        interval = by_end.get(cursor)
        if interval is None or interval.start < start:
            return None
        amount += interval.rain_mm
        latest_arrival = max(latest_arrival, interval.available)
        cursor = interval.start
    return amount, latest_arrival


def assemble_examples(rain_csv, outcomes_csv):
    """Convert per-site rain intervals and monitored outcomes into feature rows."""
    rain_by_site = defaultdict(dict)
    for row in read_rows(rain_csv, RAIN_FIELDS):
        start = timestamp(row["interval_start"], "interval_start")
        end = timestamp(row["interval_end"], "interval_end")
        received = timestamp(row["available_at"], "available_at")
        if not start < end <= received:
            raise ValueError("A rain interval must end after it starts and before or at availability")
        rain = RainInterval(start, end, received, nonnegative(row["rain_mm"], "rain_mm"))
        versions = rain_by_site[row["site_id"]]
        key = (end, received)
        if key in versions and versions[key] != rain:
            raise ValueError(f"Conflicting rainfall intervals for {row['site_id']} at {end.isoformat()}")
        versions[key] = rain

    outcomes_by_site = defaultdict(list)
    for row in read_rows(outcomes_csv, OUTCOME_FIELDS):
        as_of = timestamp(row["as_of"], "as_of")
        verified_outcome(row, as_of)
        outcomes_by_site[row["site_id"]].append((as_of, row))

    result, skipped = [], 0
    for site, samples in outcomes_by_site.items():
        versions = sorted(rain_by_site[site].values(), key=lambda rain: rain.available)
        pending = iter(versions)
        next_reading = next(pending, None)
        by_end, end = {}, None
        for as_of, row in sorted(samples, key=lambda sample: sample[0]):
            # A correction replaces an earlier reading only after it arrives.
            while next_reading is not None and next_reading.available <= as_of:
                by_end[next_reading.end] = next_reading
                end = next_reading.end if end is None else max(end, next_reading.end)
                next_reading = next(pending, None)
            if end is None or not fresh(end, as_of, RAIN_MAX_AGE):
                skipped += 1
                continue
            hour = total_rain(by_end, end, HOUR)
            three = total_rain(by_end, end, timedelta(hours=3))
            if hour is None or three is None:
                skipped += 1
                continue
            result.append({
                **{field: row[field] for field in OUTCOME_FIELDS},
                "through": end.isoformat(),
                "available_at": three[1].isoformat(),
                "last_60m_mm": hour[0],
                "last_180m_mm": three[0],
            })
    if not result:
        raise ValueError("No usable examples with complete recent rainfall and verified outcomes")
    return result, skipped


@dataclass(frozen=True)
class Example:
    as_of: datetime
    last_hour: float
    last_three: float
    outcome: int


def historical_split(path):
    events = defaultdict(list)
    seen = set()
    for row in read_rows(path, TRAINING_FIELDS):
        as_of = timestamp(row["as_of"], "as_of")
        through = timestamp(row["through"], "through")
        available = timestamp(row["available_at"], "available_at")
        event, site = row["event_id"].strip(), row["site_id"].strip()
        if not event or not site:
            raise ValueError("Every training example needs an event ID and a site ID")
        if (site, as_of) in seen:
            raise ValueError(f"Duplicate training observation for {site} at {as_of.isoformat()}")
        seen.add((site, as_of))
        if not through <= available <= as_of or not fresh(through, as_of, RAIN_MAX_AGE):
            raise ValueError(f"Rain inputs must be recent and available by as_of for {site}")
        hour = nonnegative(row["last_60m_mm"], "last_60m_mm")
        three = nonnegative(row["last_180m_mm"], "last_180m_mm")
        if three + 1e-8 < hour:
            raise ValueError("Three-hour rainfall must include the last-hour rainfall")
        events[event].append(Example(as_of, hour, three, verified_outcome(row, as_of)))
    if len(events) < 2:
        raise ValueError("Provide at least two rain events so one can stay out of training")
    ordered = sorted(events, key=lambda event: min(row.as_of for row in events[event]))
    test_size = max(1, len(events) // 4)
    test_ids = ordered[-test_size:]
    test = [row for event in test_ids for row in events[event]]
    cutoff = min(row.as_of for row in test)
    train_ids = [
        event for event in ordered[:-test_size]
        if max(row.as_of for row in events[event]) + HOUR <= cutoff
    ]
    train = [row for event in train_ids for row in events[event]]
    if {row.outcome for row in train} != {0, 1}:
        raise ValueError("Training needs both flooded and monitored-clear examples before the holdout")
    return train, test, {
        "training_event_ids": train_ids,
        "test_event_ids": test_ids,
        "overlapping_events_excluded": len(events) - len(train_ids) - len(test_ids),
    }


def fit(train, data_kind):
    features = [(log1p(row.last_hour), log1p(row.last_three)) for row in train]
    mean = tuple(fmean(column) for column in zip(*features))
    scale = tuple(pstdev(column) or 1.0 for column in zip(*features))
    rows = [
        ((one - mean[0]) / scale[0], (three - mean[1]) / scale[1], example.outcome)
        for (one, three), example in zip(features, train)
    ]
    intercept = weight_one = weight_three = 0.0
    for _ in range(600):
        bias_change = one_change = three_change = 0.0
        for one, three, outcome in rows:
            error = sigmoid(intercept + one * weight_one + three * weight_three) - outcome
            bias_change += error
            one_change += error * one
            three_change += error * three
        intercept -= 0.25 * bias_change / len(rows)
        weight_one -= 0.25 * (one_change / len(rows) + 0.01 * weight_one)
        weight_three -= 0.25 * (three_change / len(rows) + 0.01 * weight_three)
    return RainModel(data_kind, mean, scale, (weight_one, weight_three), intercept)


def report_counts(predicted, test):
    true_positive = false_positive = true_negative = false_negative = 0
    for positive, row in zip(predicted, test):
        if positive and row.outcome:
            true_positive += 1
        elif positive:
            false_positive += 1
        elif row.outcome:
            false_negative += 1
        else:
            true_negative += 1
    precision_total = true_positive + false_positive
    recall_total = true_positive + false_negative
    return {
        "true_positive": true_positive,
        "false_positive": false_positive,
        "true_negative": true_negative,
        "false_negative": false_negative,
        "precision": true_positive / precision_total if precision_total else None,
        "recall": true_positive / recall_total if recall_total else None,
    }


def train_and_evaluate(path, data_kind):
    train, test, split = historical_split(path)
    model = fit(train, data_kind)
    gauge_rule = [row.last_hour > MONSOON_RAIN_MM for row in test]
    scores = [model.score(row.last_hour, row.last_three) for row in test]
    model_flags = [score >= 0.5 for score in scores]
    evaluation = {
        **split,
        "data_kind": data_kind,
        "training_rows": len(train),
        "test_rows": len(test),
        "gauge_rule": report_counts(gauge_rule, test),
        "trained_model": report_counts(model_flags, test),
        "combined_review_signal": report_counts(
            [gauge or model for gauge, model in zip(gauge_rule, model_flags)], test
        ),
    }
    return model, evaluation
