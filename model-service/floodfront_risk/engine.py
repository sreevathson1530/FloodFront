"""Rank FloodFront sites for review from weather and camera evidence."""

from datetime import datetime, timedelta, timezone
from math import isfinite

HOUR = timedelta(hours=1)
RAIN_MAX_AGE = timedelta(minutes=90)
CAMERA_MAX_AGE = timedelta(minutes=15)
LIVE_FETCH_MAX_AGE = timedelta(minutes=15)
MONSOON_RAIN_MM = 20.0
CAMERA_REVIEW_FRACTION = 0.02


def timestamp(value, name):
    if not isinstance(value, str):
        raise ValueError(f"{name} must be an ISO 8601 timestamp with a timezone")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    except ValueError as error:
        raise ValueError(f"{name} must be an ISO 8601 timestamp with a timezone") from error
    if parsed.tzinfo is None:
        raise ValueError(f"{name} needs a timezone, such as +05:30")
    return parsed.astimezone(timezone.utc)


def nonnegative(value, name):
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} must be a nonnegative finite number") from error
    if not isfinite(number) or number < 0 or isinstance(value, bool):
        raise ValueError(f"{name} must be a nonnegative finite number")
    return number


def fresh(when, as_of, max_age):
    return as_of - max_age <= when <= as_of


def assess_rain(rain, as_of, model):
    observed = estimate = projected = score = None
    observed_three = estimate_three = None
    reasons = []
    gauge = rain.get("observed")
    if gauge:
        end = timestamp(gauge["through"], "observed.through")
        received = timestamp(gauge.get("available_at", gauge["through"]), "observed.available_at")
        hour = nonnegative(gauge["last_60m_mm"], "observed.last_60m_mm")
        if end <= received <= as_of and fresh(end, as_of, RAIN_MAX_AGE):
            observed = hour
            if model is not None and gauge.get("last_180m_mm") is not None:
                three_hours = nonnegative(gauge["last_180m_mm"], "observed.last_180m_mm")
                if three_hours + 1e-8 < hour:
                    raise ValueError("Three-hour rainfall must include the last-hour rainfall")
                observed_three = three_hours
                score = model.score(hour, three_hours)
        else:
            reasons.append("The gauge reading is outside the freshness window.")
    recent = rain.get("estimated_recent")
    if recent:
        end = timestamp(recent["through"], "estimated_recent.through")
        fetched = timestamp(recent["fetched_at"], "estimated_recent.fetched_at")
        if end <= as_of and fresh(end, as_of, RAIN_MAX_AGE) and fresh(fetched, as_of, LIVE_FETCH_MAX_AGE):
            estimate = nonnegative(recent["last_60m_mm"], "estimated_recent.last_60m_mm")
            if recent.get("last_180m_mm") is not None:
                three_hours = nonnegative(recent["last_180m_mm"], "estimated_recent.last_180m_mm")
                if three_hours + 1e-8 < estimate:
                    raise ValueError("Three-hour rainfall must include the last-hour rainfall")
                estimate_three = three_hours
                if model is not None and observed is None:
                    score = model.score(estimate, three_hours)
    forecast = rain.get("forecast")
    if forecast:
        start = timestamp(forecast["valid_from"], "forecast.valid_from")
        end = timestamp(forecast["valid_through"], "forecast.valid_through")
        if forecast.get("issued_at") is not None:
            source_time = timestamp(forecast["issued_at"], "forecast.issued_at")
            timely = fresh(source_time, as_of, RAIN_MAX_AGE)
        else:
            retrieved = timestamp(forecast["fetched_at"], "forecast.fetched_at")
            timely = fresh(retrieved, as_of, LIVE_FETCH_MAX_AGE)
        if timely and start == as_of and end == as_of + HOUR:
            projected = nonnegative(forecast["rain_mm"], "forecast.rain_mm")
        else:
            reasons.append("A current forecast for the decision hour is unavailable.")

    recent_amount = observed if observed is not None else estimate
    if observed is not None and observed > MONSOON_RAIN_MM:
        reasons.append(f"The gauge recorded {observed:g} mm over its latest hour.")
    if observed is None and estimate is not None and estimate > MONSOON_RAIN_MM:
        reasons.append(f"The weather model estimates {estimate:g} mm for the last completed hour.")
    if projected is not None and projected > MONSOON_RAIN_MM:
        reasons.append(f"The weather feed projects {projected:g} mm over the next hour.")
    if score is not None and score >= 0.5:
        reasons.append("The trained rainfall score crossed its review threshold.")

    amounts = [value for value in (recent_amount, projected) if value is not None]
    elevated = any(value > MONSOON_RAIN_MM for value in amounts) or (score is not None and score >= 0.5)
    if not amounts:
        reasons.append("Current rainfall inputs are unavailable.")
    elif not elevated:
        reasons.append("Available rainfall inputs did not cross the watch threshold.")
    return {
        "status": "elevated" if elevated else "monitor" if amounts else "insufficient_data",
        "method": "trained_score_and_rain_rules" if score is not None else "rain_rules",
        "last_hour_rain_mm": observed,
        "estimated_last_hour_rain_mm": estimate,
        "last_180m_rain_mm": observed_three,
        "estimated_last_180m_rain_mm": estimate_three,
        "next_hour_rain_mm": projected,
        "model_score": round(score, 4) if score is not None else None,
        "reasons": reasons,
    }


def assess_camera(camera, as_of):
    if not camera:
        return {"status": "unavailable", "water_fraction": None}
    capture = timestamp(camera["captured_at"], "camera.captured_at")
    if not fresh(capture, as_of, CAMERA_MAX_AGE):
        return {"status": "stale_or_future", "water_fraction": None}
    fraction = nonnegative(camera["water_fraction"], "camera.water_fraction")
    if fraction > 1:
        raise ValueError("camera.water_fraction must be between 0 and 1")
    if camera.get("region") != "road_polygon":
        status = "needs_road_region"
    else:
        status = "water_for_review" if fraction >= CAMERA_REVIEW_FRACTION else "below_review_threshold"
    result = {"status": status, "water_fraction": fraction, "captured_at": capture.isoformat()}
    for key in ("people_count", "people_in_road_area"):
        value = camera.get(key)
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"camera.{key} must be a whole number of 0 or more")
            result[key] = value
    return result


def assess_flood_model(site, rain, model):
    """Score next-hour site risk only when every required input is available.

    The returned score ranks examples; it is not a calibrated probability.
    """
    if model is None:
        return {
            "status": "not_configured", "ranking_score": None,
            "score_kind": "uncalibrated_logistic_ranking_score",
        }
    if rain["last_hour_rain_mm"] is not None and rain["last_180m_rain_mm"] is not None:
        last_hour, last_three = rain["last_hour_rain_mm"], rain["last_180m_rain_mm"]
    elif rain["estimated_last_hour_rain_mm"] is not None and rain["estimated_last_180m_rain_mm"] is not None:
        last_hour = rain["estimated_last_hour_rain_mm"]
        last_three = rain["estimated_last_180m_rain_mm"]
    else:
        last_hour = last_three = None
    forecast = rain["next_hour_rain_mm"]
    hotspot = site.get("known_hotspot")
    missing = []
    if last_hour is None:
        missing.append("last 60 minutes of rainfall")
    if last_three is None:
        missing.append("last 180 minutes of rainfall")
    if forecast is None:
        missing.append("next-hour rainfall forecast")
    if not isinstance(hotspot, bool):
        missing.append("verified hotspot-list status")
    if missing:
        return {
            "status": "insufficient_data", "ranking_score": None,
            "missing_inputs": missing,
            "score_kind": "uncalibrated_logistic_ranking_score",
        }
    score = model.score(last_hour, last_three, forecast, hotspot, site_id=site["id"])
    flagged = score >= model.threshold
    return {
        "status": "flag_for_review" if flagged else "below_review_threshold",
        "ranking_score": round(score, 4), "review_threshold": model.threshold,
        "score_kind": "uncalibrated_logistic_ranking_score",
        "site_effect": "learned_for_this_site" if site["id"] in model.site_offsets else "global_fallback",
        "is_probability": False,
        "model_data_kind": model.data_kind,
    }


def site_review(site, as_of, model, flood_model):
    rain = assess_rain(site.get("rain") or {}, as_of, model)
    camera = assess_camera(site.get("camera"), as_of)
    flood_risk = assess_flood_model(site, rain, flood_model)
    reasons = list(rain["reasons"])
    if camera["status"] == "water_for_review":
        priority = "water_evidence"
        action = "Review the current road image and confirm conditions."
        reasons.insert(0, f"The camera marked {camera['water_fraction']:.1%} of the selected area as water.")
        if camera.get("people_in_road_area"):
            reasons.insert(1, f"{camera['people_in_road_area']} people are visible in that road area; check them first.")
    elif flood_risk["status"] == "flag_for_review":
        priority = "model_watch"
        action = "Review the model's rainfall and hotspot signals for this site."
        label = {
            "weak_historical": "weak-label demo model",
            "simulated": "SIMULATED-data pipeline model",
        }.get(flood_model.data_kind, "historical risk model")
        reasons.insert(
            0,
            f"The {label} flagged this site for review; its score is uncalibrated and is not a probability.",
        )
    elif rain["status"] == "elevated":
        priority = "weather_watch"
        action = "Review rainfall and request a site check if needed."
    elif rain["status"] == "insufficient_data" or camera["status"] == "needs_road_region":
        priority = "check_inputs"
        action = "Check which inputs are available for this site."
    else:
        priority = "monitor"
        action = "Keep monitoring the site."
    camera_notes = {
        "unavailable": "A camera result is unavailable.",
        "stale_or_future": "The camera result is outside the freshness window.",
        "needs_road_region": "The camera result needs a marked road area.",
    }
    if camera["status"] in camera_notes:
        reasons.append(camera_notes[camera["status"]])
    if camera.get("people_count") is not None and not (
            priority == "water_evidence" and camera.get("people_in_road_area")):
        reasons.append(f"The people counter sees {camera['people_count']} people in the frame.")
    return {
        "site_id": site["id"], "name": site.get("name", site["id"]),
        "priority": priority, "action": action, "rain": rain, "camera": camera,
        "flood_risk_model": flood_risk, "reasons": reasons,
    }


def priority_order(review):
    levels = {"water_evidence": 0, "model_watch": 1, "weather_watch": 2, "check_inputs": 3, "monitor": 4}
    rain = review["rain"]
    recent = rain["last_hour_rain_mm"]
    if recent is None:
        recent = rain["estimated_last_hour_rain_mm"]
    water_first = review["priority"] == "water_evidence"
    return (
        levels[review["priority"]],
        # Among sites with water on the road, people standing in that water come first.
        -(review["camera"].get("people_in_road_area") or 0) if water_first else 0,
        -(review["camera"]["water_fraction"] or 0) if water_first else 0,
        -(review["flood_risk_model"]["ranking_score"] or 0),
        -(rain["model_score"] or 0),
        -max(recent or 0, rain["next_hour_rain_mm"] or 0),
        review["site_id"],
    )


def build_priorities(snapshot, model=None, flood_model=None):
    """Return an ordered list of monitored sites for human review."""
    mode = snapshot["mode"]
    if mode not in {"demo", "replay", "live"}:
        raise ValueError("Snapshot mode must be demo, replay, or live")
    if model is not None and model.data_kind == "demo" and mode != "demo":
        raise ValueError("Use a training artifact from historical data for replay or live input")
    if flood_model is not None and flood_model.data_kind not in {"historical", "weak_historical", "simulated"}:
        raise ValueError("Unknown flood-risk model data kind")
    as_of = timestamp(snapshot["as_of"], "as_of")
    sites = snapshot["sites"]
    ids = [site.get("id") for site in sites]
    if any(not isinstance(identity, str) or not identity.strip() for identity in ids):
        raise ValueError("Each site needs a nonempty string ID")
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate site IDs")
    queue = sorted((site_review(site, as_of, model, flood_model) for site in sites), key=priority_order)
    for index, review in enumerate(queue, 1):
        review["rank"] = index
    return {
        "mode": mode, "as_of": as_of.isoformat(), "valid_through": (as_of + HOUR).isoformat(),
        "review_required": True, "priorities": queue,
    }
