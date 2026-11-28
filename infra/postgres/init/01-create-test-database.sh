#!/bin/sh
# Runs once, when the Postgres volume is first created.
# A separate database for integration tests, which migrate down to base and back up.
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<SQL
CREATE DATABASE ${POSTGRES_DB}_test OWNER "$POSTGRES_USER";
SQL
