#!/bin/sh
# Creates the app's local login (GLASSBOWL_APP_LOGIN, from .env) as a member of glassbowl_app, the
# role the migrations grant everything except changing the audit log. Idempotent: it runs when the
# database is first created and again on every `just db-up`. No password: the local database
# trusts connections (pg_hba.conf).
set -eu
psql -v ON_ERROR_STOP=1 -q -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v app_login="$GLASSBOWL_APP_LOGIN" <<'SQL'
SELECT 'CREATE ROLE glassbowl_app NOLOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'glassbowl_app') \gexec
SELECT format('CREATE ROLE %I LOGIN IN ROLE glassbowl_app', :'app_login')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'app_login') \gexec
SQL
