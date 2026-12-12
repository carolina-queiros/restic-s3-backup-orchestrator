#!/usr/bin/env bash
set -euo pipefail

ENV_FILE="${ENV_FILE:-/etc/restic/restic.env}"
if [ -f "$ENV_FILE" ]; then
    # set -a exports every variable the file defines. A plain `source` only
    # sets them inside this script, so restic never saw RESTIC_REPOSITORY.
    set -a
    # shellcheck disable=SC1090
    source "$ENV_FILE"
    set +a
fi

: "${RESTIC_REPOSITORY:?RESTIC_REPOSITORY is not set (check $ENV_FILE)}"
: "${PG_CONTAINER:?PG_CONTAINER is not set}"
: "${PG_USER:?PG_USER is not set}"

notify_failure() {
    echo "[!] backup failed (line $1)" >&2
    if [ -n "${ALERT_WEBHOOK_URL:-}" ]; then
        curl -s -X POST -d "Backup job failed on $(hostname)" "$ALERT_WEBHOOK_URL" >/dev/null || true
    fi
}
trap 'notify_failure $LINENO' ERR

# the dump has every role and password hash in it, keep it root-only
umask 077

DUMP_DIR="${DUMP_DIR:-/var/backups/db_dumps}"
DUMP_FILE="$DUMP_DIR/pg_dumpall.sql"
mkdir -p "$DUMP_DIR"

echo '[*] dumping postgres databases...'
# write to a temp file first: if pg_dumpall fails halfway, the last good dump
# is still there instead of a truncated one
docker exec "$PG_CONTAINER" pg_dumpall -U "$PG_USER" > "$DUMP_FILE.tmp"
if [ ! -s "$DUMP_FILE.tmp" ]; then
    echo '[!] pg_dumpall produced an empty file' >&2
    exit 1
fi
mv "$DUMP_FILE.tmp" "$DUMP_FILE"
# the checksum goes into the snapshot with the dump, verify-restore.py uses it
(cd "$DUMP_DIR" && sha256sum pg_dumpall.sql > pg_dumpall.sql.sha256)

# only back up paths that exist, a missing /opt/stacks shouldn't kill the whole job
read -r -a WANTED <<< "${BACKUP_PATHS:-/etc /opt/stacks}"
PATHS=("$DUMP_DIR")
for p in "${WANTED[@]}"; do
    if [ -e "$p" ]; then
        PATHS+=("$p")
    else
        echo "[!] skipping $p (does not exist)" >&2
    fi
done

echo "[*] running restic snapshot of: ${PATHS[*]}"
restic backup "${PATHS[@]}" --tag automated-nightly --exclude '*.log' --exclude 'node_modules'

echo '[*] applying retention policy and pruning old data...'
restic forget --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune

echo '[+] backup finished'
