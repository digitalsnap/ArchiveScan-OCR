-- 0.9.0: each redaction mark remembers the page picture it was drawn on.
--   picture_sha256  SHA-256 of the page picture shown in review when the box was made or
--                   last checked; NULL: not known (the box is checked again before a copy)
-- A page read again can come out cropped or straightened a little differently, and the
-- boxes would then miss what they were drawn over. No redacted copy is made while a box's
-- picture differs from the page's picture now, until a person has looked at it again.
ALTER TABLE redactions ADD COLUMN picture_sha256 TEXT;
