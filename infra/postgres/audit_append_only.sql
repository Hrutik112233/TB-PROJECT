-- Append-only enforcement for audit_log (SPEC §4.1, NFR-6).
-- Apply to the Postgres database after the first migration creates audit_log.
-- Not applied by the SQLite development setup. There the application never issues
-- UPDATE or DELETE on audit_log, and the tests cover that path.

CREATE OR REPLACE FUNCTION audit_log_block_changes() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'audit_log is append-only';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS audit_log_no_update ON audit_log;
CREATE TRIGGER audit_log_no_update
  BEFORE UPDATE OR DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION audit_log_block_changes();

-- Application role: may read and append, nothing else.
-- REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM tb_app;
