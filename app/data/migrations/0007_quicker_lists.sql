-- 0.13.0: indexes only, so that archives with many records stay quick.
-- The work queue lists the newest records first; the audit log shows the history of one item.
CREATE INDEX ix_records_recent ON records (updated_at DESC, id DESC) WHERE deleted_at IS NULL;
CREATE INDEX ix_audit_log_item ON audit_log (entity_uuid, id);
