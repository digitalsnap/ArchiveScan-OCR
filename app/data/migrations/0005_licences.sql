-- 0.11.0: subscription licences installed in this archive.
--   uuid     the licence's own id (from the licence file)
--   content  the licence file exactly as installed; its signature is checked every time
--            it is read, so a row changed by hand only stops counting
--   ends_on  last day it covers (YYYY-MM-DD), for listing
-- The trial's first day and the latest date seen are kept in ``settings`` under
-- licence_trial_started and licence_last_seen.
CREATE TABLE licences (
    id           INTEGER PRIMARY KEY,
    uuid         TEXT    NOT NULL UNIQUE,
    version      INTEGER NOT NULL DEFAULT 1,
    content      TEXT    NOT NULL,
    ends_on      TEXT    NOT NULL,
    installed_by INTEGER REFERENCES users (id),
    installed_at TEXT    NOT NULL
);
