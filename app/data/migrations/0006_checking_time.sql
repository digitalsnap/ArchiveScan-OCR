-- 0.12.0: time spent checking records in Review, for the checking report
-- (Users and audit log > Checking time).
-- One row each time a person leaves a record they could change or approve. Only time with
-- keyboard or mouse use is counted; pauses longer than two minutes are left out. No user is
-- stored: the report adds times up per record and per kind of document, never per person.
--   role     the role of whoever checked: encoder, reviewer or admin
--   seconds  active checking time
CREATE TABLE checking_sessions (
    id         INTEGER PRIMARY KEY,
    uuid       TEXT    NOT NULL UNIQUE,
    version    INTEGER NOT NULL DEFAULT 1,
    record_id  INTEGER NOT NULL REFERENCES records (id),
    role       TEXT    NOT NULL,
    seconds    REAL    NOT NULL CHECK (seconds >= 0),
    started_at TEXT    NOT NULL,
    ended_at   TEXT    NOT NULL
);
CREATE INDEX ix_checking_sessions_record ON checking_sessions (record_id);
