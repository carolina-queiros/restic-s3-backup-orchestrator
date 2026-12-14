"""Runs scripts/verify-restore.py against a fake `restic` so the checks can be
tested without a real repository: good restore, corrupted dump, missing config."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "verify-restore.py"

DUMP = "--\n-- PostgreSQL database cluster dump\n--\nCREATE ROLE app;\n"

# fake restic: "check" succeeds, "restore" copies the files from $FAKE_SNAPSHOT
# into the --target dir, and appends junk to the dump when $CORRUPT is set
FAKE_RESTIC = """#!/bin/sh
case "$1" in
  check) exit 0 ;;
  restore)
    target="$4"
    mkdir -p "$target$DUMP_DIR"
    cp "$FAKE_SNAPSHOT"/* "$target$DUMP_DIR/"
    if [ -n "$CORRUPT" ]; then echo junk >> "$target$DUMP_DIR/pg_dumpall.sql"; fi
    exit 0 ;;
esac
exit 1
"""


class TestVerifyRestore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        tmp = Path(self.tmp.name)

        bin_dir = tmp / "bin"
        bin_dir.mkdir()
        restic = bin_dir / "restic"
        restic.write_text(FAKE_RESTIC)
        restic.chmod(0o755)

        # what the backup script would have put in the snapshot
        snapshot = tmp / "snapshot"
        snapshot.mkdir()
        (snapshot / "pg_dumpall.sql").write_text(DUMP)
        digest = subprocess.run(
            [sys.executable, "-c",
             "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())",
             str(snapshot / "pg_dumpall.sql")],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        (snapshot / "pg_dumpall.sql.sha256").write_text(f"{digest}  pg_dumpall.sql\n")

        env_file = tmp / "restic.env"
        env_file.write_text("RESTIC_REPOSITORY=s3:http://127.0.0.1:9000/test\n")

        self.env = dict(os.environ)
        self.env.update({
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "ENV_FILE": str(env_file),
            "DUMP_DIR": "/var/backups/db_dumps",
            "FAKE_SNAPSHOT": str(snapshot),
        })
        self.env.pop("RESTIC_REPOSITORY", None)

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, **extra_env):
        env = dict(self.env, **extra_env)
        return subprocess.run([sys.executable, str(SCRIPT)], env=env,
                              capture_output=True, text=True, timeout=30)

    def test_good_restore_passes(self):
        res = self.run_script()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("matches the backup", res.stdout)

    def test_corrupted_dump_fails(self):
        res = self.run_script(CORRUPT="1")
        self.assertEqual(res.returncode, 1)
        self.assertIn("checksum mismatch", res.stderr)

    def test_missing_config_fails(self):
        res = self.run_script(ENV_FILE="/nonexistent/restic.env")
        self.assertEqual(res.returncode, 1)
        self.assertIn("RESTIC_REPOSITORY is not set", res.stderr)


if __name__ == "__main__":
    unittest.main()
