CREATE TABLE IF NOT EXISTS alerts (
    id BIGSERIAL PRIMARY KEY,
    timestamp DOUBLE PRECISION NOT NULL,
    camera_id TEXT NOT NULL,
    track_id INTEGER NOT NULL,
    zone_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    confidence DOUBLE PRECISION NULL,
    snapshot_path TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
