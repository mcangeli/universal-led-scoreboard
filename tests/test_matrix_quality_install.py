"""Simulate Pi wiring selection and boot edits without system privileges."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / 'scripts/install-system.sh').read_text()
configure = runpy.run_path(str(ROOT / 'scripts/configure-matrix-quality.py'))['configure']


class QualityInstallTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.boot = self.folder / 'config.txt'
        self.rule = self.folder / 'uls-matrix-quality.conf'
        self.config = self.folder / 'matrix.json'

    def test_boot_edits_and_resume(self):
        before = b'# dtparam=audio=on\ndtparam=audio=on # stock\n[pi4]\ndtoverlay=vc4-kms-v3\n'
        self.boot.write_bytes(before)
        configure(self.boot, self.rule)
        after = self.boot.read_bytes()
        self.assertIn(b'# dtparam=audio=on\ndtparam=audio=off # stock', after)
        self.assertIn(b'[pi4]\ndtoverlay=vc4-kms-v3\n[all]', after)
        self.assertTrue(after.endswith(b'dtparam=audio=off\n'))
        self.assertIn('blacklist snd_bcm2835', self.rule.read_text())
        configure(self.boot, self.rule)
        self.assertEqual(self.boot.read_bytes(), after)
        self.assertEqual((self.folder / 'config.txt.pre-uls-quality').read_bytes(), before)

    def test_conflict_preserves_original(self):
        self.boot.write_text('dtparam=audio=on')
        self.rule.write_text('local configuration')
        with self.assertRaises(ValueError):
            configure(self.boot, self.rule)
        self.assertEqual(self.boot.read_text(), 'dtparam=audio=on')
        self.assertEqual(self.rule.read_text(), 'local configuration')

    def run_install(self, choice, mode='physical', resume=False):
        selection = SCRIPT[SCRIPT.index('# Select the wiring'):SCRIPT.index('  echo "Building physical')]
        selection = selection.rsplit('if [[ "$MODE" == physical ]]; then', 1)[0]
        finish = SCRIPT[SCRIPT.index('if [[ "$WIRING" == quality ]]; then'):]
        harness = """
set -euo pipefail
sudo() {
    if [[ $1 == -u ]]; then shift 2; "$@"
    elif [[ $1 == test ]]; then "$@"
    else echo "sudo $*"; fi
}
hostname() { echo localhost; }
"""
        body = harness + (selection + finish).replace('/etc/uls/matrix.json', str(self.config))
        result = subprocess.run(['bash', '-c', body], input=choice, text=True,
                                cwd=ROOT, capture_output=True, timeout=10,
                                env=dict(os.environ, APP=str(ROOT), VENV=sys.prefix,
                                         CONFIG=str(self.folder), WIRING='', MODE=mode,
                                         RESUME=str(int(resume))))
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_jumper_saves_pwm_and_defers_start(self):
        output = self.run_install('2\nn\n')
        self.assertIn('configure-matrix-quality.py', output)
        self.assertIn('enable uls-matrix.service', output)
        self.assertNotIn('uls-matrix-control', output)
        self.assertNotIn('systemctl reboot', output)
        self.assertEqual(json.loads(self.config.read_text())['mapping'], 'adafruit-hat-pwm')
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o600)

    def test_quality_resume_preserves_settings_and_accepts_reboot(self):
        self.config.write_text('{"mapping":"adafruit-hat-pwm","brightness":17}')
        output = self.run_install('yes\n', resume=True)
        self.assertIn('systemctl reboot', output)
        self.assertEqual(json.loads(self.config.read_text())['brightness'], 17)

    def test_default_and_emulator_preserve_audio(self):
        for mode in ('physical', 'emulator'):
            output = self.run_install('\n', mode)
            self.assertNotIn('configure-matrix-quality.py', output)
            self.assertIn('systemctl enable --now uls-web.service', output)
            self.assertEqual('uls-matrix-control' in output, mode == 'physical')
            self.assertFalse(self.config.exists())

    def test_emulator_rejects_quality_flag(self):
        result = subprocess.run(['bash', 'scripts/install-system.sh', '--mode', 'emulator',
                                 '--wiring', 'quality'], cwd=ROOT, capture_output=True)
        self.assertEqual(result.returncode, 2)
