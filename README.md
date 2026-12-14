# restic-s3-backup-orchestrator

[![ci](https://github.com/carolina-queiros/restic-s3-backup-orchestrator/actions/workflows/ci.yml/badge.svg)](https://github.com/carolina-queiros/restic-s3-backup-orchestrator/actions/workflows/ci.yml)

Nightly backups for my homelab: a bash script dumps PostgreSQL, backs up the dump and `/etc` with [restic](https://restic.net/) to an S3-compatible bucket (MinIO), and applies a retention policy. A second script restores the latest dump every Sunday and checks that it matches what was backed up. Both run from systemd timers.

restic encrypts everything on the client and deduplicates, so only changed chunks are uploaded after the first run.

## What's in here

~~~
config/restic.env.example        repo URL, S3 keys, postgres container (goes to /etc/restic/restic.env)
scripts/restic-backup.sh         dump postgres, restic backup, restic forget --prune
scripts/verify-restore.py        restic check + restore the dump + compare sha256
systemd/restic-backup.*          every night at 03:15 (+ up to 10 min random delay)
systemd/restic-verify.*          every Sunday at 05:00, after that night's backup
~~~

**Backup** (`restic-backup.sh`):

- runs `pg_dumpall` inside the postgres container and writes it to a temp file first, so a dump that fails halfway never replaces the last good one
- the dump is root-only (`umask 077`), since it has every role and password hash in it
- saves a `sha256` of the dump next to it, so it ends up in the same snapshot
- backs up the dump folder plus `/etc` and `/opt/stacks`, skipping any path that doesn't exist instead of failing the whole job
- keeps 7 daily, 4 weekly and 6 monthly snapshots and prunes the rest
- on any error it posts to `ALERT_WEBHOOK_URL` if one is set (ntfy, Discord, ...)

**Restore test** (`verify-restore.py`):

- `restic check --read-data-subset=5%` (reads a random 5% of the stored data, not just the index)
- restores the latest dump and its `sha256` into a temp dir
- fails if the checksum doesn't match, the file is empty, or it doesn't look like a `pg_dumpall` dump
- exits with 1 on failure, so systemd marks the unit as failed

## How I tested it

On the same Debian 12 VM (UTM on my MacBook) I use for [proxmox-homelab-iac](https://github.com/carolina-queiros/proxmox-homelab-iac) and [homelab-log-auditor](https://github.com/carolina-queiros/homelab-log-auditor). MinIO and PostgreSQL 16 run as containers, MinIO only on `127.0.0.1`, and there's a small `shop` database with an `orders` table:

![minio, postgres and sample data](docs/screenshots/01-minio-postgres-sample-data.png)

First backup. `/opt/stacks` doesn't exist on this VM, so it's skipped with a warning:

![first backup](docs/screenshots/02-first-backup.png)

Restore test, checksum matches:

![verify restore](docs/screenshots/03-verify-restore-ok.png)

Then the real test: I dropped the `shop` database...

![database dropped](docs/screenshots/04-database-dropped.png)

...and got it back only from the backup in MinIO. The `role "postgres" already exists` error is expected, `pg_dumpall` tries to create roles that are already there:

![database restored](docs/screenshots/05-database-restored.png)

Finally both scripts running from their systemd units, not by hand:

![systemd timers](docs/screenshots/06-systemd-timers.png)

## Things that went wrong

**Backups never ran.** The script loaded the config with a plain `source /etc/restic/restic.env`. That sets the variables inside the script but doesn't export them, so restic, which is a separate process, never saw `RESTIC_REPOSITORY` or the S3 keys. The deployment command in the old README had the same bug. The fix is `set -a` before the `source`. Easy to show: after a plain `source`, `env | grep -c RESTIC_` prints 0.

**The restore check didn't check anything.** `verify-restore.py` calculated the sha256 of the restored dump, printed it and stopped. There was nothing to compare it with. It also didn't load the config file, so it couldn't have opened the repo either, and no timer ever ran it. Now the backup saves the checksum at dump time, the restore test compares against it, and there's a weekly timer.

**The dump wasn't safe.** It was written straight over the previous one (a failed dump would leave a truncated file and no good copy) and it was readable by any user on the host.

**MinIO is gone from Docker Hub.** `docker pull minio/minio` now fails with `pull access denied`: MinIO stopped publishing images in 2025 and later closed the quay.io copy too. I used `cgr.dev/chainguard/minio` instead. It runs as uid 65532, so the volume needs a `chown -R 65532:65532` first or MinIO can't write to it.

**Docker ports skip ufw.** Ports published by Docker go straight into iptables and don't go through ufw, so `-p 9000:9000` would expose MinIO even with ufw on. I bind it to `127.0.0.1:9000` only.

## Running it

~~~bash
sudo apt-get install -y restic

# config, root-only
sudo install -d -m 700 /etc/restic
sudo sh -c 'umask 077; openssl rand -base64 32 > /etc/restic/repo.pw'   # keep a copy somewhere safe
sudo install -m 600 config/restic.env.example /etc/restic/restic.env    # then edit it

# create the repo (also creates the bucket)
sudo bash -c 'set -a; source /etc/restic/restic.env; set +a; restic init'

# scripts and timers
sudo install -m 700 scripts/restic-backup.sh /usr/local/bin/
sudo install -m 700 scripts/verify-restore.py /usr/local/bin/
sudo cp systemd/restic-* /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now restic-backup.timer restic-verify.timer
~~~

Losing `repo.pw` means losing every backup, there's no way to decrypt them without it.

Restoring the database by hand:

~~~bash
sudo bash -c 'set -a; source /etc/restic/restic.env; set +a; \
  restic restore latest --target /tmp/dr --include /var/backups/db_dumps/pg_dumpall.sql'
sudo cat /tmp/dr/var/backups/db_dumps/pg_dumpall.sql | docker exec -i postgres-db psql -U postgres
sudo rm -rf /tmp/dr
~~~

## Not done yet

This is not a full 3-2-1 setup. There's one off-host copy (the bucket), and in my test the bucket is on the same VM as the data, which only proves the scripts work. A real setup needs the bucket on another machine, plus a second copy somewhere else (Backblaze B2, for example).

## Next steps

- [ ] point it at a MinIO on a different machine, and add a second repo on B2 with `restic copy`
- [ ] get the webhook alert working and test it by breaking the backup on purpose
- [ ] alert when the restore test fails, not only the backup
- [ ] use a MinIO user with access to this bucket only, instead of the root user
- [ ] restore into a separate test container instead of the live one
