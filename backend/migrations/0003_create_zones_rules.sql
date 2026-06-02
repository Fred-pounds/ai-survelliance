CREATE TABLE IF NOT EXISTS zones (
    id TEXT PRIMARY KEY,
    camera_id TEXT NOT NULL,
    polygon TEXT NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS rules (
    zone_id TEXT NOT NULL REFERENCES zones(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    threshold_seconds DOUBLE PRECISION NOT NULL,
    cooldown_seconds DOUBLE PRECISION NOT NULL,
    active_schedule TEXT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (zone_id, event_type)
);

CREATE INDEX IF NOT EXISTS idx_zones_camera_id ON zones (camera_id);
CREATE INDEX IF NOT EXISTS idx_rules_enabled ON rules (enabled);
