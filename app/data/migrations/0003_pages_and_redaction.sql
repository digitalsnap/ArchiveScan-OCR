-- 0.9.0: page tools, blank pages and redaction marks.

-- How a person changed a page before it is read. The original file is never touched:
-- these are applied to a copy of the page each time it is read.
--   user_rotation  NULL: turned upright automatically; else clockwise degrees set by a person
--   part           '' the whole page; 'left'/'right' one half of a two-page spread
--   blank          1: the reader found the page blank and did not read it
--   read_anyway    1: a person asked for the page to be read even if it looks blank
--   removed_at     set: a person took the page out of the record (it can be put back)
--   needs_read     1: turned, split or put back since it was read: only it is read again,
--                  the text of the other pages is kept
ALTER TABLE pages ADD COLUMN user_rotation INTEGER
    CHECK (user_rotation IS NULL OR user_rotation IN (0, 90, 180, 270));
ALTER TABLE pages ADD COLUMN part TEXT NOT NULL DEFAULT '' CHECK (part IN ('', 'left', 'right'));
ALTER TABLE pages ADD COLUMN blank INTEGER NOT NULL DEFAULT 0;
ALTER TABLE pages ADD COLUMN read_anyway INTEGER NOT NULL DEFAULT 0;
ALTER TABLE pages ADD COLUMN removed_at TEXT;
ALTER TABLE pages ADD COLUMN needs_read INTEGER NOT NULL DEFAULT 0;

-- The scanner folder asks whether a file is already an original of a record.
CREATE INDEX ix_pages_source_sha256 ON pages(source_sha256);

-- Areas to black out in redacted copies. Boxes are in pixels of the page picture shown in
-- review; no text is stored here, only where it is and why it was marked.
CREATE TABLE redactions (
    id          INTEGER PRIMARY KEY,
    uuid        TEXT    NOT NULL UNIQUE,
    version     INTEGER NOT NULL DEFAULT 1,
    record_id   INTEGER NOT NULL REFERENCES records (id),
    page_id     INTEGER NOT NULL REFERENCES pages (id),
    left        INTEGER NOT NULL,
    top         INTEGER NOT NULL,
    width       INTEGER NOT NULL CHECK (width > 0),
    height      INTEGER NOT NULL CHECK (height > 0),
    source      TEXT    NOT NULL CHECK (source IN ('hand', 'found', 'list')),
    label       TEXT    NOT NULL DEFAULT '',
    created_by  INTEGER REFERENCES users (id),
    created_at  TEXT    NOT NULL,
    removed_at  TEXT,
    updated_at  TEXT    NOT NULL
);
CREATE INDEX ix_redactions_record ON redactions (record_id) WHERE removed_at IS NULL;
