"""Exercise real branch scheduling without sudo, Git, systemd or device changes."""
import fcntl
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
SELECT = runpy.run_path(str(ROOT / "scripts" / "uls-update-select"))
SCHEDULE = SELECT["schedule"]


class UpdateJobIsolationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.state = Path(temporary.name)
        self.run = Mock()

    def schedule(self, branch, **extra):
        return SCHEDULE(branch, state=self.state, run=self.run,
                        owner_uid=os.getuid(), status_gid=os.getgid(), **extra)

    def test_one_pinned_job_per_valid_selection(self):
        self.schedule("feature/0.12.0-reliability")
        args = self.run.call_args.args[0]
        self.assertIn("--unit=uls-dashboard-update", args)
        self.assertIn("--setenv=ULS_UPDATE_BRANCH=feature/0.12.0-reliability", args)
        self.assertEqual(args[-1], "/usr/local/libexec/uls-update-worker")
        self.assertEqual((self.state/"status").read_text(), "scheduled\n")
        self.assertFalse((self.state/"target-branch").exists())
        self.assertEqual((self.state/"lock").stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.state/"status").stat().st_mode & 0o777, 0o640)

    def test_bad_branch_never_queues_job(self):
        for branch in ("", "../main", "main;echo", "/main", "main/", "x"*161):
            with self.subTest(branch=branch), self.assertRaises(ValueError):
                self.schedule(branch)
        self.run.assert_not_called()
        self.assertFalse((self.state/"status").exists())

    def test_cli_or_existing_worker_lock_blocks_selection(self):
        with (self.state/"lock").open("w") as file:
            fcntl.flock(file, fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError):
                self.schedule("main")
            self.run.assert_not_called()
        self.assertFalse((self.state/"status").exists())

    def test_rejected_systemd_job_preserves_existing_status(self):
        (self.state/"status").write_text("running\n")
        self.run.side_effect = subprocess.CalledProcessError(1, "systemd-run")
        with self.assertRaises(subprocess.CalledProcessError):
            self.schedule("main")
        self.assertEqual((self.state/"status").read_text(), "running\n")
        self.assertFalse((self.state/"target-branch").exists())

    def test_symlink_lock_and_writable_directory_are_rejected(self):
        target = self.state/"untouched"
        target.write_text("safe")
        (self.state/"lock").symlink_to(target)
        with self.assertRaises(OSError):
            self.schedule("main")
        self.assertEqual(target.read_text(), "safe")
        (self.state/"lock").unlink()
        self.state.chmod(0o777)
        with self.assertRaises(OSError):
            self.schedule("main")
        self.run.assert_not_called()

    def test_same_root_owned_state_and_lock_for_all_update_paths(self):
        scripts = {name:(ROOT/"scripts"/name).read_text() for name in
                   ("uls-update", "uls-update-select", "uls-update-worker", "install-dashboard-update-helper.sh")}
        for name, script in scripts.items():
            with self.subTest(script=name):
                self.assertIn("/var/lib/uls-update", script)
                self.assertNotIn("/run/uls/update.lock", script)
                self.assertNotIn("/var/lib/uls/update", script)
        self.assertIn('flock -n 9', scripts["uls-update"])
        self.assertIn('flock -w 15 9', scripts["uls-update-worker"])
        self.assertIn('9>&-', scripts["uls-update"])
        self.assertNotIn('uls-update-launch ""', scripts["install-dashboard-update-helper.sh"])
        self.assertIn('--worker-lock', scripts["uls-update-worker"])
        self.assertIn('--worker-lock', scripts["uls-update"])
        for name in ("uls-update","uls-update-worker","install-dashboard-update-helper.sh"):
            subprocess.run(["bash","-n",str(ROOT/"scripts"/name)],check=True)


if __name__ == "__main__":
    unittest.main()
