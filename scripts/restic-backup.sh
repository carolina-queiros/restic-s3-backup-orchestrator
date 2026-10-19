#!/usr/bin/env bash
set -euo pipefail

ENV_FILE='/etc/restic/restic.env'
if [ -f "$ENV_FILE" ]; then
    source "$ENV_FILE"
fi

notify_failure() {
    if [ -n "${ALERT_WEBHOOK_URL:-}" ]; then
        curl -s -X POST -d "Backup job failed on $(hostname)" "$ALERT_WEBHOOK_URL" >/dev/null || true
    fi
}
trap notify_failure ERR

DUMP_DIR='/var/backups/db_dumps'
mkdir -p "$DUMP_DIR"

echo '[*] dumping postgres databases...'
docker exec "$PG_CONTAINER" pg_dumpall -U "$PG_USER" > "$DUMP_DIR/pg_dumpall.sql"

echo '[*] running restic snapshot...'
restic backup /etc /opt/stacks "$DUMP_DIR" --tag automated-nightly --exclude '*.log' --exclude 'node_modules'

echo '[*] applying retention policy and pruning s3 blocks...'
restic forget --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune
