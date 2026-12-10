import unittest
from unittest.mock import patch
from universal_led.wifi_diagnostics import _split_nmcli, wifi_status
from universal_led.configurator import HTML

class WifiStatusReuseTests(unittest.TestCase):
    def test_escaped_connection_name(self):
        self.assertEqual(_split_nmcli('wlan0:wifi:connected:Home' + chr(92) + ':Guest'),
                         ['wlan0','wifi','connected','Home:Guest'])

    def test_connected_network_status(self):
        with patch('universal_led.wifi_diagnostics._nmcli',
                   side_effect=['enabled\n','wlan0:wifi:connected:Home\\:Guest\n', 'ap\n']):
            status=wifi_status()
        self.assertTrue(status['connected'])
        self.assertEqual(status['devices'][0]['connection'],'Home:Guest')
        self.assertFalse(status['hotspot_active'])
        self.assertEqual(status['setup'], 'enabled')

    def test_unavailable(self):
        with patch('universal_led.wifi_diagnostics._nmcli',return_value=None):
            self.assertFalse(wifi_status()['available'])

    def test_ui_reports_hotspot_status(self):
        self.assertIn('Fallback hotspot: not configured yet',HTML)
        self.assertIn('Connected: ',HTML)
        self.assertIn('Fallback hotspot: active',HTML)

    def test_active_hotspot_status(self):
        with patch('universal_led.wifi_diagnostics._nmcli',
                   side_effect=['enabled\n','wlan0:wifi:connected:Universal-LED-Setup\n','ap\n']):
            self.assertTrue(wifi_status()['hotspot_active'])

if __name__=='__main__':
    unittest.main()
