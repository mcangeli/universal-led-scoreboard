"""Process interruption tests exercise the on-disk recovery journal."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from universal_led.config_archive import export_portable, recover_pending_restore, restore_portable
from universal_led.config_store import save_config
from universal_led.config_transaction import PENDING

ROOT = Path(__file__).resolve().parents[1]
CHILD = """
import os, sys
from pathlib import Path
import universal_led.config_archive as ca
src, dst, when, mode = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4]
original = ca.atomic_write
def interrupt(path, data, **kwargs):
    original(path, data, **kwargs)
    if Path(path) == dst / when:
        os._exit(93)
ca.atomic_write = interrupt
if mode == 'restore':
    ca.restore_portable(ca.export_portable(src), dst, ['teams', 'scoreboard'])
else:
    ca.recover_pending_restore(dst)
"""


class PortableRestoreRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.src = Path(self.temp.name) / "src"
        self.dst = Path(self.temp.name) / "dst"
        self.src.mkdir()
        self.dst.mkdir()
        self.new = {"teams.json": b'{"ATL":{"primary":"#123456"}}',
                    "scoreboard.json": b'{"text":"#112233"}'}
        self.old = {"teams.json": b'{"ATL":{"primary":"#654321"}}',
                    "matrix.json": b'{"enabled":true}', "admin.json": b'{"local":true}',
                    "wifi.json": b'{"local":true}'}
        for path, data in self.new.items():
            (self.src / path).write_bytes(data)
        for path, data in self.old.items():
            (self.dst / path).write_bytes(data)
        self.marker = self.dst / PENDING

    def interrupt(self, when, mode="restore"):
        proc = subprocess.run([sys.executable, "-c", CHILD, str(self.src), str(self.dst),
                               when, mode], cwd=ROOT, capture_output=True, timeout=20)
        self.assertEqual(proc.returncode, 93, proc.stderr.decode())
        self.assertTrue(self.marker.is_file())

    def assert_originals(self):
        for name, data in self.old.items():
            self.assertEqual((self.dst / name).read_bytes(), data, name)
        self.assertFalse((self.dst / "scoreboard.json").exists())
        self.assertFalse(self.marker.exists())

    def test_process_exit_after_first_replacement(self):
        self.interrupt("teams.json")
        self.assertEqual((self.dst / "teams.json").read_bytes(), self.new["teams.json"])
        self.assertFalse((self.dst / "scoreboard.json").exists())
        with self.assertRaisesRegex(ValueError, "needs recovery"):
            save_config(self.dst, "teams", {"ATL": {"primary": "#FFFFFF"}})
        with self.assertRaisesRegex(ValueError, "needs recovery"):
            export_portable(self.dst)
        recovery = Path(recover_pending_restore(self.dst))
        self.assertEqual(recovery.stat().st_mode & 0o777, 0o700)
        self.assertEqual((recovery / "teams.json").stat().st_mode & 0o777, 0o600)
        self.assert_originals()
        self.assertIsNone(recover_pending_restore(self.dst))

    def test_uncommitted_new_section_removed_on_restart(self):
        self.interrupt("scoreboard.json")
        self.assertEqual((self.dst / "scoreboard.json").read_bytes(), self.new["scoreboard.json"])
        recover_pending_restore(self.dst)
        self.assert_originals()

    def test_recovery_can_be_interrupted_and_replayed(self):
        self.interrupt("scoreboard.json")
        self.interrupt("teams.json", mode="recover")
        self.assertTrue((self.dst / "scoreboard.json").exists())
        recover_pending_restore(self.dst)
        self.assert_originals()

    def test_corrupted_snapshot_fails_closed(self):
        self.interrupt("scoreboard.json")
        journal = json.loads(self.marker.read_bytes())
        snapshot = self.dst / "backups" / journal["recovery"] / "teams.json"
        snapshot.write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            recover_pending_restore(self.dst)
        self.assertTrue(self.marker.exists())
        for name, data in self.new.items():
            self.assertEqual((self.dst / name).read_bytes(), data)
        self.assertEqual((self.dst / "matrix.json").read_bytes(), self.old["matrix.json"])

    def test_unapproved_journal_section_fails_closed(self):
        self.interrupt("scoreboard.json")
        journal = json.loads(self.marker.read_bytes())
        journal["sections"]["matrix"] = None
        self.marker.write_text(json.dumps(journal))
        with self.assertRaisesRegex(ValueError, "section list"):
            recover_pending_restore(self.dst)
        self.assertTrue(self.marker.exists())
        self.assertEqual((self.dst / "teams.json").read_bytes(), self.new["teams.json"])
        self.assertEqual((self.dst / "matrix.json").read_bytes(), self.old["matrix.json"])

    def test_committed_restore_is_not_rolled_back(self):
        result = restore_portable(export_portable(self.src), self.dst, ["teams", "scoreboard"])
        self.assertTrue(result["verified"])
        self.assertFalse(self.marker.exists())
        self.assertIsNone(recover_pending_restore(self.dst))
        for name, data in self.new.items():
            self.assertEqual((self.dst / name).read_bytes(), data)
        for name in ("matrix.json", "admin.json", "wifi.json"):
            self.assertEqual((self.dst / name).read_bytes(), self.old[name])


if __name__ == "__main__":
    unittest.main()
