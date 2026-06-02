# Alert Event Contract (v1)

This document freezes the backend/vision alert payload contract for version `v1`.

## Canonical fields

Every alert event uses the following JSON fields:

- `timestamp` (number): Unix epoch timestamp in seconds.
- `camera_id` (string): Camera identifier that produced the event.
- `track_id` (integer): Tracker identity for the person/object.
- `zone_id` (string): Logical zone label where event occurred.
- `event_type` (string enum): One of `loitering` or `intrusion`.
- `confidence` (number or null): Confidence score constrained to `[0.0, 1.0]`.
- `snapshot_path` (string or null): Path to associated image frame.

## Naming and compatibility rules

- Field names in this list are frozen for `v1`; do not rename or remove them.
- Existing field types are frozen for `v1`; do not change scalar type semantics.
- New fields must be additive and optional to remain backward compatible.
- Producers must tolerate unknown fields from newer consumers.
- Consumers must tolerate missing optional fields.

## Extension strategy

- Backward-compatible additions:
  - Add optional fields only.
  - Keep `event_type` existing values stable.
- Backward-incompatible changes:
  - If fields are renamed/removed or required semantics change, publish `v2`.
  - During migration, support both `v1` and `v2` in backend ingestion when feasible.

## Example payload (v1)

```json
{
  "timestamp": 1710000000.0,
  "camera_id": "cam-01",
  "track_id": 77,
  "zone_id": "zone-a",
  "event_type": "loitering",
  "confidence": 0.91,
  "snapshot_path": null
}
```
