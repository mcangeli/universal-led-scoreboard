"""Exercise the production rollback function against a temporary real Git repo.

No installed ULS checkout, system service, matrix, or system configuration is modified.
"""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / "scripts" / "uls-update").read_text()
ROLLBACK = "rollback() {" + SCRIPT.split("rollback() {", 1)[1].split("\ntrap rollback ERR", 1)[0]
READY = "wait_for_web() {" + SCRIPT.split("wait_for_web() {", 1)[1].split("\nrollback() {", 1)[0]


class IsolatedRollbackTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = Path(temp.name)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "uls-test@example.invalid")
        self.git("config", "user.name", "ULS test")
        self.git("config", "commit.gpgSign", "false")
        (self.app / "version").write_text("old")
        self.git("add", "version")
        self.git("commit", "-qm", "stable")
        self.old = self.git("rev-parse", "HEAD")
        self.git("checkout", "-qb", "candidate")
        (self.app / "version").write_text("new")
        self.git("commit", "-qam", "candidate")
        self.new = self.git("rev-parse", "HEAD")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.app, text=True,
                                       stderr=subprocess.DEVNULL).strip()

    def run_rollback(self, failure="", trigger="false"):
        harness = r"""
set -Eeuo pipefail
as_owner() {
  printf 'git-call %s\n' "$*" >&2
  case "$*" in
    "git checkout -f "*) [[ "$FAILURE" != checkout ]] || return 7 ;;
    "git reset --hard "*) [[ "$FAILURE" != reset ]] || return 7 ;;
    "git status --porcelain") [[ "$FAILURE" != status ]] || return 7 ;;
  esac
  "$@"
}
install() { printf 'install %s\n' "$*"; }
bash() {
  printf 'bash %s\n' "$*"
  if [[ "$FAILURE" == helper && "$*" == *install-dashboard-update-helper.sh ]]; then return 7; fi
}
systemctl() {
  case "$*" in
    "list-unit-files uls-matrix.service --no-legend") [[ "$FAILURE" != matrix_query ]] || return 7; echo uls-matrix.service ;;
    *) printf 'systemctl %s\n' "$*" ;;
  esac
}
wait_for_web() { printf 'ready-check\n'; [[ "$FAILURE" != health ]]; }
"""
        env = dict(os.environ, APP=str(self.app), OLD=self.old, OLD_BRANCH="main", FAILURE=failure)
        result = subprocess.run(["bash", "-c", harness + "\n" + ROLLBACK +
                                 "\ntrap rollback ERR\n" + trigger + "\n"],
                                cwd=self.app, env=env, text=True, capture_output=True, timeout=10)
        return result.returncode, result.stdout + result.stderr

    def test_post_checkout_failure_restores_code_and_helpers(self):
        code, combined = self.run_rollback()
        self.assertEqual(code, 1, combined)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.old)
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.assertEqual((self.app / "version").read_text(), "old")
        self.assertNotIn("provision-hotspot.sh", combined)
        for expected in ("git checkout -f main", "git reset --hard " + self.old,
                         "install-dashboard-update-helper.sh", "install-dashboard-restart-helper.sh",
                         "install-wifi-scan-helper.sh", "install-wifi-control-helper.sh",
                         "systemctl restart uls-web.service", "uls-matrix-control apply",
                         "ready-check", "Rollback completed"):
            with self.subTest(expected=expected):
                # Git calls are prefixed with git-call; the command itself is unchanged.
                self.assertIn(expected, combined)

    def test_checkout_failure_never_resets_wrong_branch_or_runs_helpers(self):
        code, combined = self.run_rollback("checkout")
        self.assertEqual(code, 1)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.new)
        self.assertNotIn("git reset --hard", combined)
        self.assertNotIn("install-dashboard-update-helper.sh", combined)
        self.assertIn("No rollback helpers executed", combined)

    def test_reset_failure_never_runs_helpers(self):
        code, combined = self.run_rollback("reset")
        self.assertEqual(code, 1)
        self.assertNotIn("install-dashboard-update-helper.sh", combined)
        self.assertIn("No rollback helpers executed", combined)

    def test_git_status_failure_is_not_a_clean_checkout(self):
        code, combined = self.run_rollback("status")
        self.assertEqual(code, 1)
        self.assertNotIn("install-dashboard-update-helper.sh", combined)
        self.assertIn("No rollback helpers executed", combined)

    def test_helper_failure_is_reported_and_other_steps_attempted(self):
        code, combined = self.run_rollback("helper")
        self.assertEqual(code, 1)
        self.assertIn("Rollback step failed", combined)
        self.assertIn("install-wifi-control-helper.sh", combined)
        self.assertIn("ready-check", combined)
        self.assertIn("Rollback incomplete", combined)
        self.assertNotIn("Rollback completed", combined)

    def test_matrix_query_failure_is_not_successful_recovery(self):
        code, combined = self.run_rollback("matrix_query")
        self.assertEqual(code, 1)
        self.assertIn("could not determine matrix service state", combined)
        self.assertIn("Rollback incomplete", combined)
        self.assertNotIn("Rollback completed", combined)

    def test_health_failure_is_not_successful_recovery(self):
        code, combined = self.run_rollback("health")
        self.assertEqual(code, 1)
        self.assertIn("Rollback incomplete", combined)
        self.assertNotIn("Rollback completed", combined)

    def test_graceful_signal_uses_nonzero_signal_status(self):
        code, combined = self.run_rollback(trigger="rollback 143")
        self.assertEqual(code, 143, combined)
        self.assertIn("Rollback completed", combined)


class WebReadinessTests(unittest.TestCase):
    def check(self, http_status, active=True):
        harness = r"""
set -Eeuo pipefail
systemctl() { [[ "$ACTIVE" == yes ]]; }
curl() { printf '%s' "$HTTP_STATUS"; printf 'probe\n' >&2; }
sleep() { :; }
"""
        result = subprocess.run(["bash", "-c", harness + "\n" + READY + "\nwait_for_web"],
                                env=dict(os.environ, HTTP_STATUS=str(http_status),
                                         ACTIVE="yes" if active else "no"),
                                capture_output=True, text=True, timeout=5)
        return result

    def test_healthy_requires_two_probes(self):
        result = self.check(200)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr.count("probe"), 2)

    def test_redirect_is_not_ready(self):
        result = self.check(302)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stderr.count("probe"), 20)

    def test_inactive_service_never_passes_http(self):
        result = self.check(200, active=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("probe", result.stderr)


if __name__ == "__main__":
    unittest.main()
