#!/usr/bin/env bash
set -e

ENV_FILE='/etc/restic/restic.env'
if [ -f "$ENV_FILE" ]; then
    source "$ENV_FILE"
fi

DUMP_DIR='/var/backups/db_dumps'
mkdir -p "$DUMP_DIR"

echo '[*] dumping postgres databases...'
docker exec "$PG_CONTAINER" pg_dumpall -U "$PG_USER" > "$DUMP_DIR/pg_dumpall.sql"

echo '[*] running restic snapshot...'
restic backup /etc /opt/stacks "$DUMP_DIR" --tag automated-nightly --exclude '*.log' --exclude 'node_modules'

echo '[*] applying retention policy...'
restic forget --keep-daily 7 --keep-weekly 4 --keep-monthly 6
