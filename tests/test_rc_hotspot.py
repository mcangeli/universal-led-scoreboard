"""Run the provisioning code and the HTTP boundary without touching NetworkManager."""
from contextlib import redirect_stdout
from http.server import ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from universal_led.configurator import make_handler
from universal_led import wifi_privileged_bridge as bridge

NAME = 'Universal-LED-Setup'
SCRIPT = (Path(__file__).resolve().parents[1] / 'scripts/provision-hotspot.sh').read_text()
CODE = SCRIPT.split("<<'PY'\n")[1].split('\nPY\n')[0]


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.secret = Path(temp.name) / 'hotspot-password'
        self.password = ''
        self.profile = ''
        self.mode = 'ap'
        self.fail = False
        self.calls = []

    def nm(self, args, **kwargs):
        self.calls.append(args)
        output = ''
        if '--show-secrets' in args:
            if self.fail:
                return SimpleNamespace(returncode=1, stdout='')
            output = self.password
        elif 'NAME' in args:
            output = self.profile
        elif 'add' in args:
            self.profile = NAME
        elif 'edit' in args:
            self.password = kwargs['input'].splitlines()[0].removeprefix('set wifi-sec.psk ')
        elif '802-11-wireless.mode' in args:
            output = self.mode
        return SimpleNamespace(returncode=0, stdout=output + '\n')

    def provision(self):
        log = io.StringIO()
        # Simulate ownership only for the temporary directory.
        real = os.fstat
        def owner(fd):
            return SimpleNamespace(st_uid=0, st_mode=real(fd).st_mode)
        with patch.object(sys, 'argv', ['-', str(self.secret), NAME]), \
             patch.object(sys, 'path', sys.path.copy()), patch.object(os, 'fstat', owner), \
             patch.object(subprocess, 'run', self.nm), redirect_stdout(log):
            exec(compile(CODE, 'provision-hotspot.sh', 'exec'), {})
        self.assertEqual(self.secret.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.secret.read_text(), self.password + '\n')
        self.assertNotIn(self.password, log.getvalue() + str(self.calls))
        return log.getvalue()

    def test_fresh_then_idempotent(self):
        self.assertIn('Warning', self.provision())
        self.assertEqual(self.password, 'ULS-Setup')
        self.provision()
        self.assertEqual(sum('edit' in call for call in self.calls), 1)
        self.assertFalse(any('up' in call for call in self.calls))

    def test_custom_profile_wins_over_stale_file(self):
        self.profile, self.password = NAME, 'Custom: pass42'
        self.secret.write_text('ULS-Setup\n')
        self.provision()
        self.assertFalse(any('edit' in call for call in self.calls))

    def test_interrupted_profile_uses_private_fallback(self):
        self.profile = NAME
        self.secret.write_text('CustomPass22\n')
        self.provision()
        self.assertEqual(self.password, 'CustomPass22')

    def test_missing_profile_reuses_secret(self):
        self.secret.write_text('KeptPass22\n')
        self.provision()
        self.assertEqual(self.password, 'KeptPass22')

    def test_failure_or_wrong_mode_never_writes(self):
        self.profile = NAME
        for self.mode, self.fail in [('ap', True), ('infrastructure', False)]:
            with self.assertRaises(SystemExit):
                self.provision()
        self.assertFalse(self.secret.exists())
        self.assertFalse(any('edit' in call for call in self.calls))

    @patch.object(os, 'geteuid', return_value=0)
    @patch.object(bridge, 'store_recovery_password')
    def test_status_view_reset(self, store, uid):
        self.password = 'CustomPass22'
        def request(action):
            return bridge.execute({'action': action}, run=self.nm)
        self.assertEqual(request('hotspot_status'), {'ok': True, 'default': False})
        self.assertEqual(request('hotspot_view')['password'], self.password)
        self.assertTrue(request('hotspot_reset')['default'])
        store.assert_called_once_with('ULS-Setup')
        with self.assertRaises(ValueError):
            bridge.execute({'action': 'hotspot_view', 'profile': 'other'}, run=self.nm)

    def test_view_requires_session_and_token_and_is_not_cached(self):
        handler = make_handler(self.secret.parent, 'token')
        with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server, \
             patch.object(handler, 'log_message'), \
             patch('universal_led.wifi_web_bridge.request_wifi_change') as send:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                def post(token):
                    req = Request(f'http://127.0.0.1:{server.server_port}/api/wifi/control',
                                  data=b'{"action":"hotspot_view"}',
                                  headers={'Content-Type': 'application/json', 'X-Configurator-Token': token})
                    return urlopen(req, timeout=3)
                with self.assertRaises(HTTPError) as error:
                    post('token')
                self.assertEqual(error.exception.code, 401)
                with patch.object(handler, 'authenticated', return_value=True):
                    with self.assertRaises(HTTPError) as error:
                        post('bad')
                    self.assertEqual(error.exception.code, 403)
                    send.assert_not_called()
                    send.return_value = {'ok': True, 'password': 'test-value'}
                    with post('token') as response:
                        self.assertEqual(response.headers['Cache-Control'], 'no-store')
                        self.assertEqual(json.load(response), send.return_value)
            finally:
                server.shutdown()
                worker.join()
