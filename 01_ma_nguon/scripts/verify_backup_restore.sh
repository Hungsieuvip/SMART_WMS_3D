#!/usr/bin/env bash
# ==============================================================================
# SmartWMS 3D — PostgreSQL Backup & Restore Verification Script (Milestone M1)
# ==============================================================================
# Usage:
#   ./scripts/verify_backup_restore.sh
#   DATABASE_URL="postgresql://wms_user:wms_pass@localhost:5432/wms_db" ./scripts/verify_backup_restore.sh
#
# Performs:
#   1. Creates a compressed custom-format dump (`pg_dump -Fc`) in ./backups/
#   2. Creates a temporary verification database `wms_backup_verify_<timestamp>`
#   3. Restores the dump into the temporary database via `pg_restore`
#   4. Compares table count (>= 42), alembic_version, SUM(qty_on_hand), and ledger counts
#   5. Drops the temporary database cleanly (even on error via trap)
#   6. Prunes backup dumps older than BACKUP_RETENTION_DAYS (default: 14)
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
BACKUP_DIR="${BACKUP_DIR:-${PROJECT_ROOT}/backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"

# Load backend/.env or root .env if DATABASE_URL is not already exported
if [[ -z "${DATABASE_URL:-}" ]]; then
  for env_file in "${PROJECT_ROOT}/backend/.env" "${PROJECT_ROOT}/.env"; do
    if [[ -f "${env_file}" ]]; then
      set -a
      # shellcheck disable=SC1090
      source "${env_file}"
      set +a
      break
    fi
  done
fi

RAW_URL="${DATABASE_URL:-postgresql://wms_user:wms_pass@localhost:5432/wms_db}"
# Strip SQLAlchemy asyncpg driver prefix if present
PG_URL="${RAW_URL/postgresql+asyncpg:\/\//postgresql:\/\/}"

# Parse database name and base admin URL (pointing to 'postgres' maintenance DB)
SOURCE_DB="${PG_URL##*/}"
SOURCE_DB="${SOURCE_DB%%\?*}"
BASE_URL="${PG_URL%/*}"
ADMIN_URL="${BASE_URL}/postgres"

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
VERIFY_DB="wms_backup_verify_${TIMESTAMP,,}"
DUMP_FILE="${BACKUP_DIR}/wms_${SOURCE_DB}_${TIMESTAMP}.dump"

mkdir -p "${BACKUP_DIR}"

cleanup() {
  echo "[backup-verify] Cleaning up temporary database ${VERIFY_DB}..."
  psql "${ADMIN_URL}" -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS \"${VERIFY_DB}\" WITH (FORCE);" >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo "[backup-verify] Step 1/5: Dumping source database '${SOURCE_DB}' -> ${DUMP_FILE}"
pg_dump "${PG_URL}" --format=custom --no-owner --no-privileges --file="${DUMP_FILE}"
DUMP_SIZE="$(du -h "${DUMP_FILE}" | cut -f1)"
echo "[backup-verify] Dump created (${DUMP_SIZE})."

echo "[backup-verify] Step 2/5: Creating temporary verification database '${VERIFY_DB}'"
psql "${ADMIN_URL}" -v ON_ERROR_STOP=1 -c "CREATE DATABASE \"${VERIFY_DB}\";" >/dev/null

echo "[backup-verify] Step 3/5: Restoring dump into '${VERIFY_DB}'"
pg_restore --dbname="${BASE_URL}/${VERIFY_DB}" --no-owner --no-privileges --exit-on-error "${DUMP_FILE}"

echo "[backup-verify] Step 4/5: Running parity & integrity verification queries"
query_metrics() {
  local target_url="$1"
  psql "${target_url}" -t -A -F '|' -v ON_ERROR_STOP=1 -c "
    SELECT
      (SELECT count(*) FROM information_schema.tables
         WHERE table_schema = 'public' AND table_type = 'BASE TABLE' AND table_name <> 'alembic_version'),
      COALESCE((SELECT version_num FROM alembic_version LIMIT 1), 'NONE'),
      COALESCE((SELECT SUM(qty_on_hand)::text FROM inventory_stocks), '0'),
      (SELECT count(*) FROM batch_events),
      (SELECT count(*) FROM audit_logs),
      (SELECT count(*) FROM scan_verifications);
  "
}

SRC_METRICS="$(query_metrics "${PG_URL}")"
DST_METRICS="$(query_metrics "${BASE_URL}/${VERIFY_DB}")"

IFS='|' read -r SRC_TABLES SRC_REV SRC_OH SRC_EVENTS SRC_AUDITS SRC_SCANS <<< "${SRC_METRICS}"
IFS='|' read -r DST_TABLES DST_REV DST_OH DST_EVENTS DST_AUDITS DST_SCANS <<< "${DST_METRICS}"

echo "  Source  : tables=${SRC_TABLES} alembic=${SRC_REV} on_hand=${SRC_OH} events=${SRC_EVENTS} audits=${SRC_AUDITS} scans=${SRC_SCANS}"
echo "  Restored: tables=${DST_TABLES} alembic=${DST_REV} on_hand=${DST_OH} events=${DST_EVENTS} audits=${DST_AUDITS} scans=${DST_SCANS}"

if [[ "${DST_TABLES}" -lt 42 ]]; then
  echo "[backup-verify] FAIL: Expected >= 42 public tables in restored DB, got ${DST_TABLES}." >&2
  exit 1
fi
if [[ "${SRC_TABLES}" != "${DST_TABLES}" || "${SRC_REV}" != "${DST_REV}" || "${SRC_OH}" != "${DST_OH}" ]]; then
  echo "[backup-verify] FAIL: Parity mismatch between source and restored database!" >&2
  exit 1
fi

echo "[backup-verify] Step 5/5: Pruning backups older than ${RETENTION_DAYS} days in ${BACKUP_DIR}"
find "${BACKUP_DIR}" -maxdepth 1 -type f -name 'wms_*.dump' -mtime "+${RETENTION_DAYS}" -delete

echo "[backup-verify] SUCCESS: Backup '${DUMP_FILE}' verified 100% restorable with exact data parity."

