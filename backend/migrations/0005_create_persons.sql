CREATE TABLE persons (
    id         SERIAL PRIMARY KEY,
    name       TEXT    NOT NULL,
    embedding  JSONB   NOT NULL,
    image_path TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE zone_access (
    person_id INTEGER NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
    zone_id   TEXT    NOT NULL,
    PRIMARY KEY (person_id, zone_id)
);
