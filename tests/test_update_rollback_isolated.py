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
ROLLBACK = SCRIPT[SCRIPT.index("reconcile_matrix()"):SCRIPT.index("\ntrap rollback ERR")]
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

    def deploy(self, mode, target="main"):
        import sys
        self.git("checkout", "-q", "main")
        package = self.app / "universal_led"
        package.mkdir(exist_ok=True)
        (package / "__init__.py").touch()
        for module in ("matrix_settings.py", "brightness_schedule.py"):
            (package / module).write_bytes((ROOT / "universal_led" / module).read_bytes())
        source = package / "version.py"
        source.write_text("old")
        self.git("add", "universal_led")
        self.git("commit", "-qm", "baseline")
        old = self.git("rev-parse", "HEAD")
        self.git("checkout", "-qb", "next")
        source.write_text("new")
        self.git("commit", "-qam", "update")
        new = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        package.chmod(0o750)
        (package / "__init__.py").chmod(0o640)
        private = package / "local.secret"
        private.write_text("private")
        private.chmod(0o600)
        harness = r"""
umask 077
OWNER=installer
runuser() {
  if [[ "$2" == uls ]]; then
    echo "read $(cat universal_led/version.py) $(stat -c %a universal_led/version.py)"
    if [[ "$MODE" == denied && $(git rev-parse HEAD) == "$NEW" ]]; then
      cat >/dev/null
      return 1
    fi
  fi
  shift 3
  "$@"
}
install() { :; }
bash() {
  if [[ "$1" == */uls-matrix-control ]]; then
    echo apply
    (source "$CONTROLLER" apply)
  fi
}
systemctl() {
  echo "$*" >&2
  case "$1" in
    show)
      if [[ "$MODE" == query && $(git rev-parse HEAD) == "$NEW" ]]; then return 1; fi
      case "$MODE" in enabled|disabled) echo loaded ;; *) echo not-found ;; esac ;;
    is-active) [[ "$3" == uls-web.service || "$MODE" == enabled ]] ;;
  esac
}
sleep() { :; }
curl() { echo 200; }
"""
        controller = (ROOT / "scripts/uls-matrix-control").read_text()
        controller = controller.replace('"$EUID"', '0').replace('/etc/systemd/system/', '')
        controller = controller.replace('/etc/uls/', '').replace('/opt/uls/app', '"$APP"')
        controller = controller.replace('/opt/uls/venv/bin/python', '"$VENV/bin/python"')
        script = self.app / ".git/controller"
        self.addCleanup(script.unlink, missing_ok=True)
        script.write_text(controller)
        # Simulated system files live outside Git's status checks.
        (self.app / ".git/info/exclude").write_text("local.secret\nmatrix*.json\nuls-matrix.service\n")
        (self.app / "uls-matrix.service").touch()
        (self.app / "matrix.json").write_text('{"enabled":%s}' % str(mode == "enabled").lower())
        env = dict(os.environ, APP=str(self.app), OLD=old, NEW=new, OLD_BRANCH="main",
                   BRANCH=target, MODE=mode, CONTROLLER=str(script), VENV=sys.prefix,
                   PYTHONDONTWRITEBYTECODE="1")
        body = (SCRIPT[:SCRIPT.index("APP=")] + harness +
                SCRIPT[SCRIPT.index("as_owner()"):SCRIPT.index('cd "$APP"')] +
                SCRIPT[SCRIPT.index("wait_for_web()"):])
        result = subprocess.run(["bash", "-c", body], env=env, cwd=self.app,
                                capture_output=True, text=True, timeout=10)
        output = result.stdout + result.stderr
        self.assertIn("read new 644", output)
        self.assertEqual(package.stat().st_mode & 0o777, 0o755)
        self.assertEqual((package / "__init__.py").stat().st_mode & 0o777, 0o644)
        self.assertEqual(private.stat().st_mode & 0o777, 0o600)
        if mode in ("query", "denied"):
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(output.count("Restoring "), 1, output)
            self.assertIn("Rollback completed", output)
            self.assertIn("read old 644", output)
            self.assertEqual(self.git("rev-parse", "HEAD"), old)
            self.assertEqual(self.git("branch", "--show-current"), "main")
            self.assertIn("restart uls-web.service", output)
        else:
            self.assertEqual(result.returncode, 0, output)
            self.assertEqual(self.git("rev-parse", "HEAD"), new)
        return output

    def test_repair_only_recovers_baseline_without_fetch_or_restart(self):
        import sys
        import hashlib
        bootstrap = (ROOT / "scripts/bootstrap-reliability.sh").read_text()
        self.assertIn(hashlib.sha256(SCRIPT.encode()).hexdigest(), bootstrap)
        package = self.app / "universal_led"
        package.mkdir(mode=0o700)
        module = package / "__init__.py"
        module.touch(mode=0o600)
        self.git("add", "universal_led")
        self.git("commit", "-qm", "restricted")
        before = self.git("rev-parse", "HEAD")
        harness = """
runuser() { shift 3; "$@"; }
OWNER=installer
set -- --repair-readability
"""
        body = SCRIPT[:SCRIPT.index("APP=")] + harness + SCRIPT[SCRIPT.index("as_owner()"):]
        result = subprocess.run(["bash", "-c", body], cwd=self.app,
                                env=dict(os.environ, APP=str(self.app), VENV=sys.prefix),
                                capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("verified readable", result.stdout)
        self.assertNotIn("Checking remote", result.stdout)
        self.assertEqual(module.stat().st_mode & 0o777, 0o644)
        self.assertEqual(self.git("rev-parse", "HEAD"), before)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_emulator_merge(self):
        self.assertNotIn("apply", self.deploy("absent"))

    def test_enabled_matrix(self):
        self.assertIn("restart uls-matrix.service", self.deploy("enabled"))

    def test_disabled_matrix(self):
        self.assertIn("stop uls-matrix.service", self.deploy("disabled"))

    def test_query_failure_rolls_back_once(self):
        self.deploy("query")

    def test_unreadable_branch_checkout_rolls_back_once(self):
        self.deploy("denied", "next")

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
    "show uls-matrix.service "*) [[ "$FAILURE" != matrix_query ]] || return 7; echo loaded ;;
    *) printf 'systemctl %s\n' "$*" ;;
  esac
}
verify_readability() { :; }
VENV=/unused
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
