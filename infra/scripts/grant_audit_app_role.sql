-- Application database role for audit_logs.
-- The application role may INSERT and SELECT audit rows.
-- It may not UPDATE or DELETE those rows.
-- Alembic continues to use a separate migration role.
--
-- Local Compose still connects as the bootstrap superuser until M10.
-- Re-run this file after creating the production application role.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'school_app') THEN
        CREATE ROLE school_app NOLOGIN;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO school_app;
GRANT SELECT, INSERT ON TABLE audit_logs TO school_app;
REVOKE UPDATE, DELETE, TRUNCATE ON TABLE audit_logs FROM school_app;
GRANT USAGE, SELECT ON SEQUENCE audit_logs_id_seq TO school_app;
