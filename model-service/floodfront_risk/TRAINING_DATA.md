# Flood risk training data

`flood_training_template.csv` is a header-only template. It contains no training
examples. Add one row for one site at one decision time only when the input
readings and the outcome are supported by a source.

## Columns

| Column | What to enter |
| --- | --- |
| `event_id` | A stable ID for one rain event. Reuse it for all sites and timestamps from that same event so the trainer can hold the full event out together. |
| `site_id` | A stable ID for one underpass, road segment, or other monitored site. |
| `as_of` | The time FloodFront would have made the prediction, with timezone. |
| `flood_started_at` | Verified time flooding began, if it began after `as_of` and within the next 60 minutes. Leave blank for a clear example. |
| `clear_through` | Time the site was monitored through for a clear example. It must be at least `as_of` plus 60 minutes. Leave blank for a flood example. |
| `rain_60m_from` | Start of the measured or estimated one-hour rainfall window. |
| `rain_180m_from` | Start of the measured or estimated three-hour rainfall window. |
| `rain_through` | End of both rain windows. It must be no later than `as_of`. |
| `rain_available_at` | When those rain values became available to the system. It must be no later than `as_of`. |
| `last_60m_mm` | Rain amount in millimetres during the exact 60-minute window. |
| `last_180m_mm` | Rain amount in millimetres during the exact 180-minute window. It must include at least the one-hour amount. |
| `forecast_valid_from` | Must equal `as_of`. |
| `forecast_valid_through` | Must equal `as_of` plus 60 minutes. |
| `forecast_issued_at` | When the forecast was issued. It must be recent and no later than `as_of`. |
| `forecast_available_at` | When the system could first use that forecast. It must be no later than `as_of`. |
| `forecast_next_60m_mm` | Forecast rainfall in millimetres for the exact next-hour window. |
| `known_hotspot` | `true` or `false`, based on checking an official hotspot list. Use neither value when the status is unknown; get the site checked first. |
| `rain_source` | Name or link for the gauge or weather source used for the row. |
| `label_source` | Name or link for the verified flood report or clear-site monitoring record. |
| `label_quality` | Optional. `verified` (default if the column is missing), `social_or_news_report_unconfirmed`, `proxy_clear_dry_hour`, or `simulated`. Any non-verified row makes the saved model `weak_historical`, which the live page labels as an unvalidated demo model. An all-`simulated` file makes a `simulated` model; mixing simulated and real rows is refused. |

Use ISO 8601 timestamps with an explicit timezone, for example the format
`2026-11-29T14:30:00+05:30`. That timestamp is a format example only, not an
event record.

Each row must have exactly one of `flood_started_at` or `clear_through`. Do not
make a negative example from a lack of a flood report; a site must have been
checked and monitored clear through the whole prediction hour. The trainer
rejects rows whose forecast or rain inputs were unavailable at `as_of`.

The target is flood onset in the next 60 minutes. Camera water fraction is kept
out of this predictor because it shows water already visible at prediction time;
the existing vision model reports that as a separate current-condition signal.
pH and turbidity are water-quality measures and are excluded. A water-level
sensor and rate-of-rise may be useful later, but need documented units and
historical readings paired with the same verified outcomes before adding them.

Run `python -m floodfront_risk.flood_training --examples <file> --check-only`
first. It validates every row and reports the line number of the first problem.

## Where inputs can come from

- Rain inputs: a Telangana gauge with timestamped readings, or the Open-Meteo
  historical forecast archive. The archive stitches together the first hours of
  each model run, so record the model run time you used as
  `forecast_issued_at`, and set `forecast_available_at` no earlier than that.
- Outcomes: only time-stamped records of when flooding began (for example an
  agency incident log or a reviewed camera recording) and records showing a
  site was watched and stayed clear for the full hour. A hotspot list, a news
  article without a time, or the absence of a complaint is not an outcome.

The trainer holds out later `event_id` groups. The model learns a shrunk
site-specific adjustment for sites represented in training. A new site uses the
shared rainfall and hotspot signal until it has verified examples. Review
`unseen_test_site_ids` in the report: if that list is empty, the holdout says
nothing about performance at new locations. Keep the model score labeled
uncalibrated unless a separate, adequately sized calibration dataset supports
interpreting it as a probability.
