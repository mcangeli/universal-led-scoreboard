"""Headless recovery preview uses the real renderer without reading secrets."""
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.request import urlopen

from universal_led.configurator import HTML, make_handler
from universal_led.wifi_setup_screen import preview_payload, render_setup, PAGE_SECONDS
from universal_led.wifi_setup_status import SetupStatus
from universal_led.web_preview import frame_payload


class RecoveryPreviewTests(unittest.TestCase):
    def test_demo_is_deterministic_and_never_probes_network_or_private_snapshot(self):
        with patch('universal_led.wifi_setup_status.probe', side_effect=AssertionError('network probe')), \
             patch('universal_led.wifi_setup_status.read_status', side_effect=AssertionError('private snapshot')):
            demo = preview_payload()
            self.assertEqual(demo, preview_payload())
        self.assertTrue(demo['available'])
        self.assertEqual(demo['mode'], 'demo')
        self.assertEqual(demo['page_seconds'], PAGE_SECONDS)
        self.assertEqual([p['label'] for p in demo['pages']],
                         ['CONNECT TO WIFI', 'WIFI PASSWORD', 'WIFI PASSWORD', 'OPEN BROWSER'])
        expected = SetupStatus('ULS-Demo-Setup', 'Sample-Only_AbC12345-Test4567', '10.42.0.1', 0)
        for i, page in enumerate(demo['pages']):
            self.assertEqual(page['frame'], frame_payload(render_setup(expected, i*PAGE_SECONDS)))

    def test_live_preview_always_removes_real_password_even_if_probe_returns_it(self):
        status = SetupStatus('ULS-Live-Setup', 'RealPasswordNotForWeb', '10.42.18.1', 0)
        with patch('universal_led.wifi_setup_status.probe', return_value=status) as fake, \
             patch('universal_led.wifi_setup_status.read_status', side_effect=AssertionError('private snapshot')):
            live = preview_payload(active=True)
        fake.assert_called_once_with(include_password=False)
        redacted = SetupStatus(status.ssid, '', status.address, 0)
        self.assertEqual(len(live['pages']), 3)
        for i, page in enumerate(live['pages']):
            self.assertEqual(page['frame'], frame_payload(render_setup(redacted, i*PAGE_SECONDS, password_hidden=True)))
        self.assertNotEqual(live['pages'][1]['frame'], frame_payload(render_setup(status, PAGE_SECONDS)))

    def test_active_preview_without_hotspot_not_available(self):
        with patch('universal_led.wifi_setup_status.probe', return_value=None):
            self.assertEqual(preview_payload(active=True),
                             {'mode':'active','available':False,'pages':[]})

    def test_http_authenticated_preview_routes(self):
        with tempfile.TemporaryDirectory() as root:
            handler = make_handler(root, 'test-token')
            with patch.object(handler, 'authenticated', return_value=True), \
                 patch.object(handler, 'log_message'), \
                 patch('universal_led.wifi_setup_status.probe', return_value=None):
                with ThreadingHTTPServer(('127.0.0.1',0), handler) as server:
                    thread=threading.Thread(target=server.serve_forever, daemon=True)
                    thread.start()
                    try:
                        base=f'http://127.0.0.1:{server.server_port}'
                        with urlopen(base+'/api/wifi/setup-preview',timeout=3) as response:
                            self.assertEqual(response.headers['Cache-Control'], 'no-store')
                            self.assertEqual(json.load(response)['mode'], 'demo')
                        with urlopen(base+'/api/wifi/setup-preview/active',timeout=3) as response:
                            self.assertFalse(json.load(response)['available'])
                    finally:
                        server.shutdown()
                        thread.join(timeout=3)

    def test_ui_exposes_simulation_and_live_snapshot_with_controls(self):
        for text in ('Simulate Recovery Display','Preview Active Hotspot','wifi-setup-preview',
                     'stepSetupPreview(-1)','stepSetupPreview(1)','toggleSetupPreview()',
                     'closeSetupPreview()','password hidden','no network changes'):
            self.assertIn(text, HTML)


if __name__ == '__main__':
    unittest.main()
