-- Least-privilege application DB role for RLS enforcement.
--
-- Postgres RLS (even FORCE'd) is bypassed by SUPERUSER and BYPASSRLS roles. The
-- default docker `benchmind` user is a SUPERUSER, so the app must connect as this
-- NON-superuser role for workspace isolation (migration 0010) to take effect.
--
-- Run once as the superuser:
--   docker exec -i backend-postgres-1 psql -U benchmind -d benchmind < scripts/create_app_role.sql
-- Then point the app at it:
--   DATABASE_URL=postgresql+asyncpg://benchmind_app:benchmind_app@127.0.0.1:55432/benchmind
-- (use a strong password outside local dev.)

DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'benchmind_app') THEN
    CREATE ROLE benchmind_app LOGIN PASSWORD 'benchmind_app'
      NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
  END IF;
END $$;

GRANT USAGE ON SCHEMA public TO benchmind_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO benchmind_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO benchmind_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO benchmind_app;
