#!/bin/bash
# Runs once, when the db volume is first created: makes the test database and turns on the
# extensions in both. The T02 migration also runs CREATE EXTENSION IF NOT EXISTS for hosted Postgres.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-SQL
	CREATE DATABASE copilot_test OWNER "$POSTGRES_USER";
SQL

for db in "$POSTGRES_DB" copilot_test; do
	psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$db" <<-SQL
		CREATE EXTENSION IF NOT EXISTS vector;
		CREATE EXTENSION IF NOT EXISTS pg_trgm;
	SQL
done
