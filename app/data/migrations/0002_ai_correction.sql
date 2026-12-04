-- 0.4.0: first-in-first-out queue key and the automatic correction stage.

-- When a record joined the reading queue. Import sets it; "Retry" moves it to the back of
-- the line. Queues are worked oldest first (queued_at, then id).
ALTER TABLE records ADD COLUMN queued_at TEXT;
UPDATE records SET queued_at = created_at;

-- Automatic correction after OCR:
--   none     not asked for (correction off, or the record was read before 0.4.0)
--   queued   waiting in line; running: being corrected now
--   done     corrected (or nothing to correct) and sent for approval
--   skipped  left alone, e.g. a person saved changes first
--   failed   could not be corrected twice; sent for approval as read
ALTER TABLE records ADD COLUMN ai_state TEXT NOT NULL DEFAULT 'none'
    CHECK (ai_state IN ('none', 'queued', 'running', 'done', 'skipped', 'failed'));
ALTER TABLE records ADD COLUMN ai_note TEXT;
ALTER TABLE records ADD COLUMN ai_attempts INTEGER NOT NULL DEFAULT 0;

CREATE INDEX ix_records_queue ON records (status, queued_at, id) WHERE deleted_at IS NULL;
CREATE INDEX ix_records_ai_queue ON records (ai_state, queued_at, id) WHERE deleted_at IS NULL;

-- versions.source gains 'ai'. SQLite cannot change a CHECK constraint, so the table is
-- rebuilt with the same columns and rows.
CREATE TABLE versions_new (
    id           INTEGER PRIMARY KEY,
    uuid         TEXT    NOT NULL UNIQUE,
    version      INTEGER NOT NULL DEFAULT 1,
    record_id    INTEGER NOT NULL REFERENCES records (id),
    version_no   INTEGER NOT NULL,
    source       TEXT    NOT NULL CHECK (source IN ('ocr', 'edit', 'ai')),
    content_json TEXT    NOT NULL,
    plain_text   TEXT    NOT NULL,
    created_by   INTEGER REFERENCES users (id),
    created_at   TEXT    NOT NULL,
    UNIQUE (record_id, version_no)
);
INSERT INTO versions_new (id, uuid, version, record_id, version_no, source, content_json,
                          plain_text, created_by, created_at)
    SELECT id, uuid, version, record_id, version_no, source, content_json, plain_text,
           created_by, created_at
    FROM versions;
DROP TABLE versions;
ALTER TABLE versions_new RENAME TO versions;
