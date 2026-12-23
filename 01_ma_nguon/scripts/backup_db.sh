#!/usr/bin/env bash
set -euo pipefail

# Backup PostgreSQL database (Docker wms_postgres container or local PG instance).
# Usage: ./scripts/backup_db.sh [--local | --docker] [output_dir]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

if [ -f "${ROOT_DIR}/.env" ]; then
  set -a
  # shellcheck source=/dev/null
  . "${ROOT_DIR}/.env"
  set +a
fi

MODE="auto"
if [[ "${1:-}" == "--local" || "${1:-}" == "--docker" ]]; then
  MODE="${1#--}"
  shift
fi

BACKUP_DIR="${1:-${ROOT_DIR}/backups}"
mkdir -p "${BACKUP_DIR}"

PG_USER="${POSTGRES_USER:-wms_user}"
PG_DB="${POSTGRES_DB:-wms_db}"
PG_HOST="${POSTGRES_HOST:-localhost}"
PG_PORT="${POSTGRES_PORT:-5432}"
CONTAINER_NAME="${PG_CONTAINER:-wms_postgres}"

TIMESTAMP="$(date -u +%Y%m%d_%H%M%S)"
DUMP_FILE="${BACKUP_DIR}/wms_${PG_DB}_${TIMESTAMP}.dump"

if [[ "${MODE}" == "auto" ]]; then
  if command -v docker >/dev/null 2>&1 && docker ps --format '{{.Names}}' | grep -qx "${CONTAINER_NAME}"; then
    MODE="docker"
  else
    MODE="local"
  fi
fi

echo "[backup_db] Mode=${MODE}, DB=${PG_DB}, User=${PG_USER}"

if [[ "${MODE}" == "docker" ]]; then
  docker exec -e PGPASSWORD="${POSTGRES_PASSWORD:-wms_password}" "${CONTAINER_NAME}" \
    pg_dump -U "${PG_USER}" -d "${PG_DB}" --format=custom --no-owner --no-acl > "${DUMP_FILE}"
  docker exec -i "${CONTAINER_NAME}" pg_restore --list < "${DUMP_FILE}" >/dev/null
else
  PGPASSWORD="${POSTGRES_PASSWORD:-wms_password}" pg_dump \
    -h "${PG_HOST}" -p "${PG_PORT}" -U "${PG_USER}" -d "${PG_DB}" \
    --format=custom --no-owner --no-acl -f "${DUMP_FILE}"
  pg_restore --list "${DUMP_FILE}" >/dev/null
fi

(cd "$(dirname "${DUMP_FILE}")" && sha256sum "$(basename "${DUMP_FILE}")" > "$(basename "${DUMP_FILE}").sha256")
SIZE_HUMAN="$(du -h "${DUMP_FILE}" | cut -f1)"
echo "[backup_db] Verified backup created: ${DUMP_FILE} (${SIZE_HUMAN})"
echo "[backup_db] Checksum file: ${DUMP_FILE}.sha256"

