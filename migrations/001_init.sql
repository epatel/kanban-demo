-- 001_init.sql — baseline schema.
-- The migration runner manages `schema_migrations` itself; this file holds the
-- first application table so the migration path is proven end to end. Feature
-- tasks add their own higher-numbered migrations (002_*, 003_*, ...).

CREATE TABLE IF NOT EXISTS app_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

INSERT OR IGNORE INTO app_meta (key, value) VALUES ('app_name', 'Doodle Together');
INSERT OR IGNORE INTO app_meta (key, value) VALUES ('schema_baseline', '001');
