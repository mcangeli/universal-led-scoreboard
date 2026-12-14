"""Run the installer credential/setup section with only local test doubles.

This deliberately does not run apt, sudo, systemd, or the network provisioner.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / "scripts/install-system.sh").read_text()
CREDENTIALS = SCRIPT.split("# Keep the privileged hotspot directory out of permission repair", 1)[1]
CREDENTIALS = "# Keep the privileged hotspot directory out of permission repair" + CREDENTIALS.split("sudo tee /etc/tmpfiles.d/uls.conf", 1)[0]
HARNESS = r"""
set -Eeuo pipefail
sudo() {
  case "$1" in
    test) shift; test "$@" ;;
    find|chown) printf 'permission %s\n' "$*" ;;
    -u)
      [[ "$2" == uls ]] || return 91
      case "$*" in
        *--set-admin-password*) printf 'password-prompt\n'; printf 'new-password-hash' > "$CONFIG/admin.json" ;;
        *--initialize*) printf 'guide-initialize\n' ;;
        *) return 92 ;;
      esac ;;
    *) return 93 ;;
  esac
}
"""


class InstallResumeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = self.root / "config"
        self.config.mkdir()
        (self.config / "secrets").mkdir()
        self.secret = self.config / "secrets/hotspot-password"
        self.secret.write_text("original-secret")
        self.admin = self.config / "admin.json"
        self.unit = self.root / "uls-web.service"

    def run_section(self, resume=True):
        result = subprocess.run(["bash", "-c", HARNESS + "\n" + CREDENTIALS], cwd=self.root,
                                env=dict(os.environ, RESUME=str(int(resume)), CONFIG=str(self.config),
                                         APP=str(self.root), DATA=str(self.root/"data"),
                                         VENV=str(self.root/"venv"), WEB_UNIT=str(self.unit)),
                                text=True, capture_output=True, timeout=5)
        self.assertEqual(self.secret.read_text(), "original-secret")
        self.assertIn(f'-path {self.config}/secrets -prune', result.stdout)
        return result

    def test_fresh_install_prompts_and_initializes_guide(self):
        result = self.run_section(resume=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("password-prompt", result.stdout)
        self.assertIn("guide-initialize", result.stdout)

    def test_resume_before_password_prompts(self):
        result = self.run_section()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("password-prompt", result.stdout)
        self.assertIn("guide-initialize", result.stdout)

    def test_resume_after_password_before_service_preserves_password_and_initializes(self):
        self.admin.write_text("original-password-hash")
        result = self.run_section()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("password-prompt", result.stdout)
        self.assertIn("guide-initialize", result.stdout)
        self.assertEqual(self.admin.read_text(), "original-password-hash")

    def test_resume_existing_service_preserves_password_and_guide(self):
        self.admin.write_text("original-password-hash")
        self.unit.touch()
        result = self.run_section()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("password-prompt", result.stdout)
        self.assertNotIn("guide-initialize", result.stdout)
        self.assertEqual(self.admin.read_text(), "original-password-hash")

    def test_empty_credential_file_is_not_overwritten(self):
        self.admin.touch()
        result = self.run_section()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("password-prompt", result.stdout)
        self.assertEqual(self.admin.read_bytes(), b"")

    def test_symlink_credential_file_does_not_get_overwritten(self):
        self.admin.symlink_to(self.secret)
        result = self.run_section()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("password-prompt", result.stdout)

    def test_provisioner_repairs_historical_secret_owner(self):
        script = (ROOT / "scripts/provision-hotspot.sh").read_text()
        self.assertIn('chown -h root:root "$SECRET_FILE"', script)
        self.assertIn('[[ ! -L "$SECRET_FILE" ]]', script)
        self.assertIn('Existing recovery hotspot profile preserved.', script)


if __name__ == "__main__":
    unittest.main()
