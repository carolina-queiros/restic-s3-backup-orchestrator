# Automated Off-Site Backup Engine (Restic + S3)

Backup scripts and `systemd` timers used in my homelab to enforce a 3-2-1 disaster recovery policy. Dumps stateful PostgreSQL databases, creates block-level deduplicated and AES-256 encrypted snapshots with `restic`, and ships them to an S3-compatible bucket (MinIO / Backblaze B2).

## Features

- **Pre-Backup Database Dumps:** `scripts/restic-backup.sh` executes atomic `pg_dumpall` snapshots before indexing `/etc` and `/opt/stacks`.
- **Encryption & Deduplication:** Uses Restic chunk-based deduplication and client-side AES-256 encryption before data leaves the host.
- **Automated Retention:** Enforces a rolling retention policy (`7 daily`, `4 weekly`, `6 monthly`) with automated block pruning.
- **Non-Destructive Restore Testing:** `scripts/verify-restore.py` runs `restic check` (sampling 5% of pack data), restores the latest database dump into an isolated `/tmp` sandbox, verifies file size and SHA-256 checksums, and cleans up.

## Structure

- `config/restic.env.example` — Environment template for S3 endpoint credentials and webhook alerts.
- `scripts/restic-backup.sh` — Main backup wrapper with error trap notifications.
- `scripts/verify-restore.py` — Automated snapshot integrity and test-restore verifier.
- `systemd/restic-backup.service` & `.timer` — Nightly execution schedule (`03:15` with randomized delay).

## Deployment

1. Copy `config/restic.env.example` to `/etc/restic/restic.env` and initialize the repository:
   `source /etc/restic/restic.env && restic init`
2. Install the scripts and enable the timer:
   `sudo cp scripts/restic-backup.sh /usr/local/bin/ && sudo chmod +x /usr/local/bin/restic-backup.sh`
   `sudo cp systemd/restic-backup.* /etc/systemd/system/ && sudo systemctl enable --now restic-backup.timer`
