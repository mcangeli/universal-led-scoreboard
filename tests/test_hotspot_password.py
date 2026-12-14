import unittest
from types import SimpleNamespace
from unittest.mock import patch
from universal_led.wifi_privileged_bridge import execute
from universal_led.configurator import HTML

class HotspotPasswordTests(unittest.TestCase):
    def test_admin_page_has_password_confirmation(self):
        self.assertIn('id="hotspot-password"', HTML)
        self.assertIn('id="hotspot-confirm"', HTML)
        self.assertIn("action:'hotspot_password'", HTML)
    def test_rejects_weak_password(self):
        with patch('universal_led.wifi_privileged_bridge.os.geteuid', return_value=0):
            with self.assertRaisesRegex(ValueError,'8-63'):
                execute({'action':'hotspot_password','password':'short'})
    @patch('universal_led.wifi_privileged_bridge.store_recovery_password')
    def test_password_not_in_argv_or_response(self, store):
        calls=[]
        def fake_run(args,**kwargs):
            calls.append((args,kwargs))
            return SimpleNamespace(returncode=0,stdout='ReadablePass24\n' if '--show-secrets' in args else 'ap\n')
        with patch('universal_led.wifi_privileged_bridge.os.geteuid', return_value=0):
            result=execute({'action':'hotspot_password','password':'ReadablePass24'},run=fake_run)
        self.assertTrue(result['ok'])
        store.assert_called_once_with('ReadablePass24')
        self.assertNotIn('ReadablePass24',str(result))
        self.assertNotIn('ReadablePass24',str([args for args,_ in calls]))
        self.assertIn('ReadablePass24',calls[2][1]['input'])
    def test_active_hotspot_password_change_is_rejected(self):
        calls = []
        def run(args, **kwargs):
            calls.append(args)
            return SimpleNamespace(returncode=0, stdout='Universal-LED-Setup\n' if '--active' in args else 'ap\n')
        with patch('universal_led.wifi_privileged_bridge.os.geteuid', return_value=0):
            with self.assertRaisesRegex(ValueError, 'leaving setup mode'):
                execute({'action':'hotspot_password','password':'ReadablePass24'}, run=run)
        self.assertFalse(any('edit' in call for call in calls))

    def test_missing_profile_fails_closed(self):
        def fake_run(args,**kwargs):
            return SimpleNamespace(returncode=10,stdout='')
        with patch('universal_led.wifi_privileged_bridge.os.geteuid', return_value=0):
            with self.assertRaisesRegex(ValueError,'missing'):
                execute({'action':'hotspot_password','password':'ReadablePass24'},run=fake_run)
if __name__=='__main__':
    unittest.main()
