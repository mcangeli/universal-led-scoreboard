import string
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from universal_led.wifi_setup_status import SetupStatus, probe, read_status, publish
from universal_led.wifi_setup_screen import pages, render_setup, SetupDisplay, _credential
from universal_led.display import Framebuffer


class SetupStatusTests(unittest.TestCase):
    def fake(self, active=True, mode='ap', password='MiXeD:Pass_01', address='10.42.7.1/24', lose=False):
        calls = []
        def run(args, **kwargs):
            calls.append(args)
            val = ''
            if '--active' in args:
                if active and not (lose and len(calls) > 1):
                    val = 'Universal-LED-Setup:uuid:wifi:wlan0\n'
            elif '802-11-wireless.mode' in args:
                val = mode + '\n'
            elif '802-11-wireless.ssid' in args:
                val = 'Universal-LED-Setup\n'
            elif 'IP4.ADDRESS' in args:
                val = address + '\n'
            elif '802-11-wireless-security.psk' in args:
                val = password + '\n'
            return SimpleNamespace(returncode=0, stdout=val)
        return run, calls

    def test_active_ap_actual_values(self):
        run, calls = self.fake()
        status = probe(run=run, clock=lambda: 42)
        self.assertEqual(status, SetupStatus('Universal-LED-Setup', 'MiXeD:Pass_01', '10.42.7.1', 42))
        self.assertNotIn(status.password, repr(status))
        secret_calls = [a for a in calls if '--show-secrets' in a]
        self.assertEqual(len(secret_calls), 1)
        self.assertEqual(secret_calls[0][-2:], ['uuid', 'uuid'])
        self.assertNotIn(status.password, repr(calls))

    def test_no_secrets_for_inactive_or_wrong_mode(self):
        for options in ({'active': False}, {'mode': 'infrastructure'}, {'address': '--'}):
            run, calls = self.fake(**options)
            self.assertIsNone(probe(run=run))
            self.assertFalse(any('--show-secrets' in a for a in calls))

    def test_unprivileged_live_preview_probe_never_queries_password(self):
        run, calls = self.fake()
        status = probe(run=run, include_password=False)
        self.assertEqual(status.password, '')
        self.assertEqual(status.address, '10.42.7.1')
        self.assertFalse(any('--show-secrets' in a for a in calls))
        self.assertFalse(any('802-11-wireless-security.psk' in a for a in calls))

    def test_ap_disappears_during_probe(self):
        run, _ = self.fake(lose=True)
        self.assertIsNone(probe(run=run))

    def test_missing_secret_still_shows_ssid_and_address(self):
        run, _ = self.fake(password='--')
        self.assertEqual(probe(run=run).password, '')

    def test_control_and_timer_cannot_run_at_same_time(self):
        from universal_led.wifi_control_lock import control_lock
        with TemporaryDirectory() as folder:
            path = Path(folder, 'control.lock')
            with control_lock(path):
                with self.assertRaises(BlockingIOError):
                    with control_lock(path):
                        self.fail('Concurrent lock acquired')
            with control_lock(path):
                pass

    def test_expiry_and_invalid_snapshot(self):
        import json
        with TemporaryDirectory() as folder:
            path = Path(folder, 'status.json')
            path.write_text(json.dumps(dict(ssid='ULS', password='TestPass123', address='10.42.0.1', observed_at=10)))
            self.assertIsNotNone(read_status(path=path, clock=lambda: 40))
            self.assertIsNone(read_status(path=path, clock=lambda: 41))
            self.assertIsNone(read_status(path=path, clock=lambda: 9))
            path.write_text('{}')
            self.assertIsNone(read_status(path=path))
            publish(None, path=path)
            self.assertFalse(path.exists())


class SetupScreenTests(unittest.TestCase):
    def test_preserves_exact_case_and_every_password_character(self):
        password = 'AbCdeF0123456789_!@#$%^&*()+=- abcdefghijklmnopqrstuvwxyzXYZ'
        status = SetupStatus('Universal-LED-Setup', password, '192.168.100.123', 0)
        screens = pages(status)
        self.assertEqual(''.join(a+b for label,a,b in screens if label == 'WIFI PASSWORD'), password)
        self.assertEqual(''.join(a+b for label,a,b in screens if label == 'CONNECT TO WIFI'), status.ssid)
        for i in range(len(screens)):
            frame = render_setup(status, i*5)
            self.assertEqual((frame.width,frame.height), (64,32))
            self.assertTrue(any(pixel != (0,0,0) for row in frame.pixels for pixel in row))
        self.assertEqual(render_setup(status, len(screens)*5).pixels, render_setup(status,0).pixels)

    def test_all_printable_ascii_supported_and_case_distinct(self):
        for char in string.ascii_letters+string.digits+string.punctuation+' ':
            frame = Framebuffer()
            _credential(frame, char, 9)
            self.assertTrue(any(pixel != (0,0,0) for row in frame.pixels for pixel in row), char)
        for upper in string.ascii_uppercase:
            a,b=Framebuffer(),Framebuffer()
            _credential(a,upper,9)
            _credential(b,upper.lower(),9)
            self.assertNotEqual(a.pixels,b.pixels,upper)

    def test_override_rotates_and_resumes_even_if_normal_frame_unchanged(self):
        status = SetupStatus('Universal-LED-Setup', 'MixedCase12', '10.42.0.1', 0)
        display = SetupDisplay()
        first, resumed = display.update(status, 100)
        self.assertIsNotNone(first)
        self.assertFalse(resumed)
        self.assertEqual(display.update(status, 104), (None, False))
        next_frame, _ = display.update(status, 105)
        self.assertNotEqual(first.pixels, next_frame.pixels)
        self.assertEqual(display.update(None, 106), (None, True))
        self.assertFalse(display.active)
        renewed, _ = display.update(status, 107)
        self.assertEqual(renewed.pixels, first.pixels)

    def test_missing_password_does_not_render_a_fake_one(self):
        status = SetupStatus('ULS', '', '10.42.0.1', 0)
        self.assertEqual(pages(status)[1], ('WIFI PASSWORD', '', ''))
        render_setup(status, 5)


class SetupSwitchTests(unittest.TestCase):
    def test_setup_switch_confirms_only_verified_client(self):
        from universal_led.wifi_privileged_bridge import execute
        data = {'action':'connect_new','interface':'wlan0','previous_connection':'Universal-LED-Setup',
                'target_ssid':'Home','password':'test-password-123'}
        for observed, verified in [('infrastructure\nHome\n', True),
                                   ('infrastructure\nOther\n', False), ('ap\nHome\n', False)]:
            def run(args, **kwargs):
                if 'GENERAL.CONNECTION,IP4.ADDRESS' in args:
                    out = 'Home\n192.168.1.10/24\n'
                elif '802-11-wireless.mode,802-11-wireless.ssid' in args:
                    out = observed
                else:
                    out = 'Universal-LED-Setup\n'
                return SimpleNamespace(returncode=0,stdout=out)
            with patch('universal_led.wifi_privileged_bridge.os.geteuid', return_value=0), \
                 patch('universal_led.wifi_recovery_scheduler.arm_recovery', return_value='a'*32), \
                 patch('universal_led.wifi_recovery_confirmation.confirm_recovery', return_value={'confirmed':True}) as confirm:
                result = execute(data, run=run)
                self.assertEqual(result['confirmation_required'], not verified)
                self.assertEqual(confirm.called, verified)


if __name__ == '__main__':
    unittest.main()
