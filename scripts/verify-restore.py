#!/usr/bin/env python3
"""Checks that the latest restic snapshot can actually be restored.

1. restic check, reading a random 5% of the data packs
2. restores the postgres dump and its .sha256 into a temp dir
3. compares the checksum taken at backup time with the restored file
4. checks the file really is a pg_dumpall dump
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ENV_FILE = os.environ.get("ENV_FILE", "/etc/restic/restic.env")
DUMP_PATH = os.environ.get("DUMP_DIR", "/var/backups/db_dumps") + "/pg_dumpall.sql"
DUMP_HEADER = "PostgreSQL database cluster dump"


def load_env_file(path):
    """Same KEY=VALUE file the backup script uses, so restic gets the repo and keys."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def run_cmd(cmd):
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f'Command failed: {" ".join(cmd)}\n{res.stderr}')
    return res.stdout.strip()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    load_env_file(ENV_FILE)
    if not os.environ.get("RESTIC_REPOSITORY"):
        raise RuntimeError(f"RESTIC_REPOSITORY is not set (check {ENV_FILE})")

    print("[*] checking repository integrity (reading 5% of the data)...")
    run_cmd(["restic", "check", "--read-data-subset=5%"])

    tmp_dir = tempfile.mkdtemp(prefix="restore-test-")
    try:
        print(f"[*] restoring latest db dump into {tmp_dir}...")
        run_cmd([
            "restic", "restore", "latest", "--target", tmp_dir,
            "--include", DUMP_PATH, "--include", DUMP_PATH + ".sha256",
        ])

        restored = Path(tmp_dir) / DUMP_PATH.lstrip("/")
        checksum_file = Path(str(restored) + ".sha256")
        if not restored.exists() or restored.stat().st_size == 0:
            raise RuntimeError("restored SQL dump is missing or empty")
        if not checksum_file.exists():
            raise RuntimeError("no .sha256 next to the dump (snapshot made by an older backup script?)")

        expected = checksum_file.read_text().split()[0]
        actual = sha256_file(restored)
        if actual != expected:
            raise RuntimeError(f"checksum mismatch: expected {expected[:16]}..., got {actual[:16]}...")

        with open(restored, errors="replace") as f:
            head = f.read(4096)
        if DUMP_HEADER not in head:
            raise RuntimeError("restored file doesn't look like a pg_dumpall dump")

        size_kb = restored.stat().st_size / 1024
        print(f"[+] restore verified: {size_kb:.1f} KiB, sha256 {actual[:16]}... matches the backup")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        print(f"[!] restore verification FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
