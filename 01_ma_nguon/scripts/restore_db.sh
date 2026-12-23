#!/usr/bin/env bash
set -euo pipefail

# Restore PostgreSQL database from a custom .dump archive.
# Usage: ./scripts/restore_db.sh [--local | --docker] <dump_file> [--yes]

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

DUMP_FILE="${1:-}"
AUTO_YES="${2:-}"

if [[ -z "${DUMP_FILE}" || ! -f "${DUMP_FILE}" ]]; then
  echo "Usage: $0 [--local | --docker] <dump_file> [--yes]" >&2
  exit 1
fi

if [[ -f "${DUMP_FILE}.sha256" ]]; then
  echo "[restore_db] Verifying SHA-256 checksum..."
  (cd "$(dirname "${DUMP_FILE}")" && sha256sum -c "$(basename "${DUMP_FILE}.sha256")")
fi

if [[ "${AUTO_YES}" != "--yes" ]]; then
  read -r -p "[restore_db] WARNING: This overwrites tables in '${POSTGRES_DB:-wms_db}'. Continue? [y/N] " confirm
  if [[ ! "${confirm}" =~ ^[Yy]$ ]]; then
    echo "[restore_db] Aborted."
    exit 1
  fi
fi

PG_USER="${POSTGRES_USER:-wms_user}"
PG_DB="${POSTGRES_DB:-wms_db}"
PG_HOST="${POSTGRES_HOST:-localhost}"
PG_PORT="${POSTGRES_PORT:-5432}"
CONTAINER_NAME="${PG_CONTAINER:-wms_postgres}"

if [[ "${MODE}" == "auto" ]]; then
  if command -v docker >/dev/null 2>&1 && docker ps --format '{{.Names}}' | grep -qx "${CONTAINER_NAME}"; then
    MODE="docker"
  else
    MODE="local"
  fi
fi

echo "[restore_db] Restoring ${DUMP_FILE} into DB=${PG_DB} (Mode=${MODE})..."

if [[ "${MODE}" == "docker" ]]; then
  # Temporarily disable user triggers is not needed because --disable-triggers requires superuser or matching owner;
  # clean & recreate objects before data load so append-only triggers don't block schema recreate.
  docker exec -i -e PGPASSWORD="${POSTGRES_PASSWORD:-wms_password}" "${CONTAINER_NAME}" \
    pg_restore -U "${PG_USER}" -d "${PG_DB}" --clean --if-exists --no-owner --no-acl < "${DUMP_FILE}"
  docker exec -e PGPASSWORD="${POSTGRES_PASSWORD:-wms_password}" "${CONTAINER_NAME}" \
    psql -U "${PG_USER}" -d "${PG_DB}" -c "SELECT version_num FROM alembic_version;"
else
  PGPASSWORD="${POSTGRES_PASSWORD:-wms_password}" pg_restore \
    -h "${PG_HOST}" -p "${PG_PORT}" -U "${PG_USER}" -d "${PG_DB}" \
    --clean --if-exists --no-owner --no-acl "${DUMP_FILE}"
  PGPASSWORD="${POSTGRES_PASSWORD:-wms_password}" psql \
    -h "${PG_HOST}" -p "${PG_PORT}" -U "${PG_USER}" -d "${PG_DB}" \
    -c "SELECT version_num FROM alembic_version;"
fi

echo "[restore_db] Restore completed and verified."

