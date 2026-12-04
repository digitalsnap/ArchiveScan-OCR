-- ArchiveScan OCR initial schema.
-- Every syncable row carries uuid + version so a future SaaS sync can reconcile it.
-- Timestamps are UTC ISO-8601 text. Paths are relative to the archive root.

CREATE TABLE users (
    id                   INTEGER PRIMARY KEY,
    uuid                 TEXT    NOT NULL UNIQUE,
    version              INTEGER NOT NULL DEFAULT 1,
    username             TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    full_name            TEXT    NOT NULL DEFAULT '',
    role                 TEXT    NOT NULL CHECK (role IN ('encoder', 'reviewer', 'admin')),
    password_hash        TEXT    NOT NULL,
    active               INTEGER NOT NULL DEFAULT 1,
    failed_attempts      INTEGER NOT NULL DEFAULT 0,
    locked_until         TEXT,
    must_change_password INTEGER NOT NULL DEFAULT 0,
    created_at           TEXT    NOT NULL,
    updated_at           TEXT    NOT NULL,
    last_login_at        TEXT
);

CREATE TABLE records (
    id            INTEGER PRIMARY KEY,
    uuid          TEXT    NOT NULL UNIQUE,
    version       INTEGER NOT NULL DEFAULT 1,
    ref_no        TEXT    NOT NULL,
    title         TEXT    NOT NULL DEFAULT '',
    doc_type      TEXT    NOT NULL DEFAULT '',
    office        TEXT    NOT NULL DEFAULT '',
    doc_date      TEXT,
    tags          TEXT    NOT NULL DEFAULT '',
    language      TEXT    NOT NULL DEFAULT 'eng+fil',
    status        TEXT    NOT NULL CHECK (status IN ('imported', 'processing', 'needs_review',
                          'returned', 'approved', 'archived', 'failed')),
    status_note   TEXT,
    error         TEXT,
    attempts      INTEGER NOT NULL DEFAULT 0,
    record_dir    TEXT    NOT NULL,
    created_by    INTEGER REFERENCES users (id),
    submitted_at  TEXT,
    submitted_by  INTEGER REFERENCES users (id),
    approved_at   TEXT,
    approved_by   INTEGER REFERENCES users (id),
    created_at    TEXT    NOT NULL,
    updated_at    TEXT    NOT NULL,
    deleted_at    TEXT
);
CREATE UNIQUE INDEX ux_records_ref_no ON records (ref_no) WHERE deleted_at IS NULL;
CREATE INDEX ix_records_status ON records (status) WHERE deleted_at IS NULL;

CREATE TABLE pages (
    id                INTEGER PRIMARY KEY,
    uuid              TEXT    NOT NULL UNIQUE,
    version           INTEGER NOT NULL DEFAULT 1,
    record_id         INTEGER NOT NULL REFERENCES records (id),
    page_no           INTEGER NOT NULL,
    source_file       TEXT    NOT NULL,
    source_name       TEXT    NOT NULL,
    source_sha256     TEXT    NOT NULL,
    source_page_index INTEGER NOT NULL DEFAULT 0,
    display_path      TEXT,
    width             INTEGER,
    height            INTEGER,
    dpi               INTEGER,
    low_dpi           INTEGER NOT NULL DEFAULT 0,
    created_at        TEXT    NOT NULL,
    updated_at        TEXT    NOT NULL,
    UNIQUE (record_id, page_no)
);

CREATE TABLE ocr_results (
    id         INTEGER PRIMARY KEY,
    uuid       TEXT    NOT NULL UNIQUE,
    version    INTEGER NOT NULL DEFAULT 1,
    page_id    INTEGER NOT NULL REFERENCES pages (id),
    engine     TEXT    NOT NULL,
    languages  TEXT    NOT NULL,
    words_json TEXT    NOT NULL,
    mean_conf  REAL    NOT NULL DEFAULT 0,
    weak_words INTEGER NOT NULL DEFAULT 0,
    rotation   INTEGER NOT NULL DEFAULT 0,
    skew       REAL    NOT NULL DEFAULT 0,
    steps      TEXT    NOT NULL DEFAULT '',
    seconds    REAL    NOT NULL DEFAULT 0,
    created_at TEXT    NOT NULL
);
CREATE INDEX ix_ocr_results_page ON ocr_results (page_id, id);

CREATE TABLE versions (
    id           INTEGER PRIMARY KEY,
    uuid         TEXT    NOT NULL UNIQUE,
    version      INTEGER NOT NULL DEFAULT 1,
    record_id    INTEGER NOT NULL REFERENCES records (id),
    version_no   INTEGER NOT NULL,
    source       TEXT    NOT NULL CHECK (source IN ('ocr', 'edit')),
    content_json TEXT    NOT NULL,
    plain_text   TEXT    NOT NULL,
    created_by   INTEGER REFERENCES users (id),
    created_at   TEXT    NOT NULL,
    UNIQUE (record_id, version_no)
);

CREATE VIRTUAL TABLE records_fts USING fts5 (
    ref_no, title, metadata, body,
    tokenize = 'unicode61 remove_diacritics 2'
);

CREATE TABLE audit_log (
    id          INTEGER PRIMARY KEY,
    uuid        TEXT    NOT NULL UNIQUE,
    version     INTEGER NOT NULL DEFAULT 1,
    at          TEXT    NOT NULL,
    user_id     INTEGER,
    username    TEXT,
    action      TEXT    NOT NULL,
    entity_type TEXT,
    entity_uuid TEXT,
    details     TEXT    NOT NULL DEFAULT '{}'
);
CREATE INDEX ix_audit_log_at ON audit_log (at);
CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only');
END;
CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only');
END;

CREATE TABLE settings (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Change feed for a future sync service. Written by the services on every change;
-- nothing reads it in this offline build.
CREATE TABLE outbox (
    id             INTEGER PRIMARY KEY,
    entity_type    TEXT    NOT NULL,
    entity_uuid    TEXT    NOT NULL,
    entity_version INTEGER NOT NULL,
    operation      TEXT    NOT NULL CHECK (operation IN ('insert', 'update', 'delete')),
    payload        TEXT    NOT NULL DEFAULT '{}',
    created_at     TEXT    NOT NULL,
    sent_at        TEXT
);
CREATE INDEX ix_outbox_unsent ON outbox (id) WHERE sent_at IS NULL;
