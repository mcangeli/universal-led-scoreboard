"""Persisted progress must distinguish a running job from interruption."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock

from universal_led.update_progress import read_progress, unit_state, MAX_LOG_BYTES


class UpdateProgressTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_scheduled_without_log_is_still_scheduled(self):
        (self.root/"status").write_text("scheduled\n")
        self.assertEqual(read_progress(self.root,state_probe=lambda:"active"),
                         {"status":"scheduled","log":""})

    def test_interrupted_after_power_cut_or_failed_unit_is_read_only(self):
        status = self.root/"status"
        status.write_text("running\n")
        (self.root/"latest.log").write_text("Testing candidate…")
        for state in ("inactive","failed"):
            result = read_progress(self.root,state_probe=lambda:state)
            self.assertEqual(result["status"],"interrupted")
            self.assertIn("Testing candidate",result["log"])
            self.assertIn("no longer active",result["log"])
            self.assertEqual(status.read_text(),"running\n")

    def test_unknown_unit_status_is_not_a_false_interruption(self):
        (self.root/"status").write_text("running\n")
        self.assertEqual(read_progress(self.root,state_probe=lambda:None)["status"],"running")

    def test_completed_race_is_not_reported_as_interruption(self):
        status = self.root/"status"
        status.write_text("running\n")
        def probe():
            status.write_text("completed\n")
            return "inactive"
        self.assertEqual(read_progress(self.root,state_probe=probe)["status"],"completed")

    def test_finished_log_is_bounded_without_probing_systemd(self):
        (self.root/"status").write_text("failed\n")
        (self.root/"latest.log").write_bytes(b"x"*(MAX_LOG_BYTES+1))
        probe = Mock(side_effect=AssertionError("finished state does not need systemd"))
        result=read_progress(self.root,state_probe=probe)
        self.assertEqual(result["status"],"failed")
        self.assertIn("Log exceeds 2 MiB",result["log"])
        self.assertLess(len(result["log"]),MAX_LOG_BYTES+100)
        probe.assert_not_called()

    def test_probe_not_found_and_failure(self):
        run=Mock(return_value=subprocess.CompletedProcess([],1,"LoadState=not-found\nActiveState=inactive\n",""))
        self.assertEqual(unit_state(run=run),"inactive")
        run.return_value=subprocess.CompletedProcess([],1,"","permission denied")
        self.assertIsNone(unit_state(run=run))
        run.side_effect=subprocess.TimeoutExpired("systemctl",2)
        self.assertIsNone(unit_state(run=run))


if __name__ == "__main__":
    unittest.main()
