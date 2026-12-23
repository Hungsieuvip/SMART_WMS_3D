#!/bin/sh
set -eu

# Run explicit DB readiness check (PostgreSQL reachable + Alembic head verified)
# Controlled by design: API workers NEVER blindly execute automatic schema migrations.
if [ "${SKIP_DB_READY_CHECK:-false}" != "true" ]; then
    python -m scripts.check_db_ready
fi

exec "$@"

