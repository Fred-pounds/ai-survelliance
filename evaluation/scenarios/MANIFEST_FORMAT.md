# Scenario Manifest Format

The scenario manifest defines one repeatable experiment setup.

## Required fields

- `scenario_id` (string): stable scenario identifier.
- `description` (string): short scenario summary.
- `video_source` (string): source video path or URI label.
- `ground_truth_file` (string): path to ground-truth alert CSV.
- `alignment_rules` (object):
  - `timestamp_tolerance_s` (number): max absolute timestamp difference for matching.
  - `require_zone_match` (boolean): enforce matching `zone_id`.
  - `require_camera_match` (boolean): enforce matching `camera_id`.

## Optional fields

- `model` (string): model used to generate predictions.
- `tracker` (string): tracker configuration.
- `thresholds` (string): confidence/IoU/temporal threshold notes.
- `tags` (array of strings): free-form labels.

## Ground truth and prediction CSV schema

Both CSV files should include:

- `timestamp` (number, seconds)
- `event_type` (`loitering` or `intrusion`)
- `zone_id` (string)
- `camera_id` (string)

Optional fields (used if present):

- `confidence` (number) in predictions
- `id` (string/int unique id per row)
