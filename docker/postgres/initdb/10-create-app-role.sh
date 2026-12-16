#!/usr/bin/env bash
# Runs once, on first initialisation of an empty data volume.
# Creates the non-owner application role. It owns no objects and cannot bypass RLS;
# table privileges are granted by Alembic migrations.
#
# The postgres entrypoint *sources* this file when it is not executable (e.g. a checkout made
# on Windows), so it must not change shell options. The entrypoint already runs with
# "set -Eeo pipefail"; the ":?" check and psql ON_ERROR_STOP make failures abort initialisation.

: "${BBH_APP_DB_PASSWORD:?BBH_APP_DB_PASSWORD must be set}"

psql -v ON_ERROR_STOP=1 \
  --username "$POSTGRES_USER" \
  --dbname "$POSTGRES_DB" \
  --set app_password="$BBH_APP_DB_PASSWORD" <<-'EOSQL'
	CREATE ROLE bbh_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS
	  PASSWORD :'app_password';
	REVOKE ALL ON DATABASE :"DBNAME" FROM PUBLIC;
	GRANT CONNECT ON DATABASE :"DBNAME" TO bbh_app;
	REVOKE CREATE ON SCHEMA public FROM PUBLIC;
	GRANT USAGE ON SCHEMA public TO bbh_app;
EOSQL
