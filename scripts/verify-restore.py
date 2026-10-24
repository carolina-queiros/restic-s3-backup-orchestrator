#!/usr/bin/env python3
import os
import shutil
import subprocess
import tempfile
import hashlib

def run_cmd(cmd):
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if res.returncode != 0:
        raise RuntimeError(f'Command failed: {" ".join(cmd)}\n{res.stderr}')
    return res.stdout.strip()

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()

def main():
    print('[*] checking repository structure integrity...')
    run_cmd(['restic', 'check', '--read-data-subset=5%'])

    tmp_dir = tempfile.mkdtemp(prefix='restore-test-')
    try:
        print(f'[*] restoring latest db dump into {tmp_dir}...')
        run_cmd(['restic', 'restore', 'latest', '--target', tmp_dir, '--include', '/var/backups/db_dumps/pg_dumpall.sql'])

        restored_sql = os.path.join(tmp_dir, 'var/backups/db_dumps/pg_dumpall.sql')
        if not os.path.exists(restored_sql) or os.path.getsize(restored_sql) == 0:
            raise RuntimeError('Restored SQL dump is missing or empty')

        digest = sha256_file(restored_sql)
        print(f'[+] restore verified successfully (sha256: {digest[:16]}...)')
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

if __name__ == '__main__':
    main()
