"""OpenF1 secrets are isolated from normal settings and public HTTP surfaces."""
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer
from threading import Thread
from zipfile import ZipFile

from universal_led.auth import Sessions
from universal_led.config_archive import export_portable
from universal_led.configurator import HTML, make_handler
from universal_led.f1_credentials import (account_status, clear_openf1_credentials,
                                          load_openf1_credentials, save_openf1_credentials)
from universal_led.f1_runtime import OpenF1
from universal_led.sport_settings import DEFAULT_SETTINGS, save_settings

USERNAME = 'mock-account-527'
PASSWORD = 'mock-password-671&=+'
ENV = {'ULS_OPENF1_USERNAME':'', 'ULS_OPENF1_PASSWORD':''}


class CredentialsTests(TestCase):
    def test_private_atomic_storage_and_backup_exclusion(self):
        with TemporaryDirectory() as root, patch.dict(os.environ,ENV):
            self.assertEqual(account_status(root),{'source':'none','configured':False,'has_saved':False})
            save_settings(root,DEFAULT_SETTINGS)
            status=save_openf1_credentials(root,USERNAME,PASSWORD)
            self.assertEqual(status,{'source':'dashboard','configured':True,'has_saved':True})
            secret=Path(root)/'account-private/openf1.json'
            self.assertEqual(secret.parent.stat().st_mode & 0o777,0o700)
            self.assertEqual(secret.stat().st_mode & 0o777,0o600)
            self.assertEqual(load_openf1_credentials(root),(USERNAME,PASSWORD))
            self.assertNotIn(USERNAME,json.dumps(status))
            self.assertNotIn(PASSWORD,json.dumps(status))
            with ZipFile(io.BytesIO(export_portable(root))) as archive:
                self.assertNotIn('account-private/openf1.json',archive.namelist())
                self.assertNotIn(USERNAME,archive.read('settings.json').decode())
                self.assertNotIn(PASSWORD,archive.read('settings.json').decode())
            before=secret.read_bytes()
            with self.assertRaises(ValueError):
                save_openf1_credentials(root,USERNAME,'')
            self.assertEqual(secret.read_bytes(),before)
            self.assertEqual(clear_openf1_credentials(root)['source'],'none')
            self.assertFalse(secret.exists())

    def test_hotspot_secrets_are_not_needed_for_dashboard_accounts(self):
        with TemporaryDirectory() as root, patch.dict(os.environ,ENV):
            hotspot = Path(root) / 'secrets'
            hotspot.mkdir(mode=0o700)
            secret = hotspot / 'hotspot-password'
            secret.write_text('test-only-password')
            hotspot.chmod(0)
            try:
                self.assertEqual(account_status(root)['source'],'none')
                self.assertTrue(save_openf1_credentials(root,USERNAME,PASSWORD)['configured'])
                self.assertEqual(load_openf1_credentials(root),(USERNAME,PASSWORD))
                self.assertEqual(clear_openf1_credentials(root)['source'],'none')
                self.assertEqual(hotspot.stat().st_mode & 0o777,0)
            finally:
                hotspot.chmod(0o700)
            self.assertEqual(secret.read_text(),'test-only-password')

    def test_legacy_account_is_not_implicitly_reactivated(self):
        with TemporaryDirectory() as root, patch.dict(os.environ,ENV):
            old = Path(root) / 'secrets' / 'openf1.json'
            old.parent.mkdir(mode=0o700)
            old.write_text(json.dumps({'username':USERNAME,'password':PASSWORD}))
            old.chmod(0o600)
            self.assertEqual(account_status(root)['source'],'none')
            save_openf1_credentials(root,'replacement','new-password')
            self.assertEqual(load_openf1_credentials(root),('replacement','new-password'))
            self.assertEqual(clear_openf1_credentials(root)['source'],'none')
            self.assertEqual(load_openf1_credentials(root),('',''))

    def test_symlinked_account_directory_rejects_save_read_and_remove(self):
        with TemporaryDirectory() as root, patch.dict(os.environ,ENV):
            target = Path(root) / 'elsewhere'
            target.mkdir(mode=0o700)
            existing = target / 'openf1.json'
            original = json.dumps({'username':USERNAME,'password':PASSWORD})
            existing.write_text(original)
            existing.chmod(0o600)
            (Path(root) / 'account-private').symlink_to(target, target_is_directory=True)
            self.assertEqual(account_status(root)['source'],'unreadable')
            self.assertEqual(load_openf1_credentials(root),('',''))
            with self.assertRaises(OSError):
                save_openf1_credentials(root,'replacement','new-password')
            with self.assertRaises(OSError):
                clear_openf1_credentials(root)
            self.assertEqual(existing.read_text(),original)

    def test_environment_fallback_and_override(self):
        with TemporaryDirectory() as root, patch.dict(os.environ,{
            'ULS_OPENF1_USERNAME':'environment-user','ULS_OPENF1_PASSWORD':'environment-password'}):
            self.assertEqual(account_status(root)['source'],'environment')
            self.assertEqual(load_openf1_credentials(root),('environment-user','environment-password'))
            save_openf1_credentials(root,USERNAME,PASSWORD)
            self.assertEqual(load_openf1_credentials(root),(USERNAME,PASSWORD))
            self.assertEqual(clear_openf1_credentials(root)['source'],'environment')

    def test_unsafe_or_corrupt_file_is_not_read(self):
        with TemporaryDirectory() as root, patch.dict(os.environ,ENV):
            save_openf1_credentials(root,USERNAME,PASSWORD)
            path=Path(root)/'account-private/openf1.json'
            path.chmod(0o644)
            self.assertEqual(account_status(root)['source'],'unreadable')
            self.assertEqual(load_openf1_credentials(root),('',''))
            save_openf1_credentials(root,USERNAME,PASSWORD)
            path.write_text('not JSON')
            self.assertFalse(account_status(root)['configured'])
            target=Path(root)/'other.json'
            target.write_text(json.dumps({'username':USERNAME,'password':PASSWORD}))
            path.unlink()
            path.symlink_to(target)
            self.assertEqual(account_status(root)['source'],'unreadable')
            self.assertFalse(account_status(root)['configured'])
            save_openf1_credentials(root,USERNAME,PASSWORD)
            self.assertFalse(path.is_symlink())
            self.assertEqual(account_status(root)['source'],'dashboard')

    def test_token_changes_immediately_on_account_replacement(self):
        pair=[USERNAME,PASSWORD]
        requests=[]
        def fetch(url,headers=None,data=None):
            if url.endswith('/token'):
                requests.append(parse_qs(data.decode()))
                return {'access_token':f'token-{len(requests)}','expires_in':3600}
            self.assertEqual(headers['Authorization'],f'Bearer token-{len(requests)}')
            return []
        live=OpenF1(fetch=fetch,clock=lambda:100,credentials=lambda:tuple(pair))
        live.get('sessions',{'year':2026})
        live.get('sessions',{'year':2026})
        self.assertEqual(len(requests),1)
        self.assertEqual(requests[0],{'username':[USERNAME],'password':[PASSWORD]})
        pair[1]='replacement'
        live.get('sessions',{'year':2026})
        self.assertEqual(len(requests),2)
        self.assertEqual(requests[1]['password'],['replacement'])
        pair[:]=['','']
        with self.assertRaises(ValueError):
            live.get('sessions',{'year':2026})
        self.assertIsNone(live.token)

    def test_authenticated_routes_never_echo_credentials(self):
        with TemporaryDirectory() as root, patch.dict(os.environ,ENV):
            save_settings(root,DEFAULT_SETTINGS)
            session=Sessions(root).create()
            handler=make_handler(root,'test-token')
            with patch.object(handler,'log_message'), ThreadingHTTPServer(('127.0.0.1',0),handler) as server:
                thread=Thread(target=server.serve_forever,daemon=True);thread.start()
                base=f'http://127.0.0.1:{server.server_port}'
                def request(path='/api/f1-account',data=None,auth=True,csrf='test-token'):
                    headers={'X-Configurator-Token':csrf}
                    if auth: headers['Cookie']='uls_session='+session
                    if data is not None: headers['Content-Type']='application/json'
                    req=Request(base+path,data=None if data is None else json.dumps(data).encode(),headers=headers)
                    try:
                        with urlopen(req,timeout=3) as response:
                            raw=response.read()
                            self.assertEqual(response.headers['Cache-Control'],'no-store')
                            self.assertNotIn(USERNAME.encode(),raw)
                            self.assertNotIn(PASSWORD.encode(),raw)
                            return response.status,json.loads(raw)
                    except HTTPError as exc:
                        raw=exc.read()
                        self.assertNotIn(USERNAME.encode(),raw)
                        self.assertNotIn(PASSWORD.encode(),raw)
                        return exc.code,json.loads(raw)
                try:
                    payload={'action':'save','username':USERNAME,'password':PASSWORD}
                    self.assertEqual(request(auth=False)[0],401)
                    self.assertEqual(request(data=payload,auth=False)[0],401)
                    self.assertEqual(request(data=payload,csrf='wrong')[0],403)
                    self.assertFalse(account_status(root)['configured'])
                    self.assertEqual(request(data=payload)[0],200)
                    self.assertTrue(request()[1]['configured'])
                    self.assertEqual(request(data={'action':'save','username':USERNAME,'password':''})[0],400)
                    self.assertEqual(load_openf1_credentials(root),(USERNAME,PASSWORD))
                    self.assertEqual(request('/api/settings')[0],200)
                    self.assertEqual(request('/api/status')[0],200)
                    # Test sign-in uses the saved pair, never exposes provider tokens
                    # or forwards exception bodies (which might contain secrets).
                    with patch('universal_led.f1_runtime.OpenF1.authenticate',autospec=True) as authenticate:
                        def check(adapter):
                            self.assertEqual(adapter.credentials(),(USERNAME,PASSWORD))
                            adapter.token='private-provider-token'
                        authenticate.side_effect=check
                        code,result=request(data={'action':'test'})
                        self.assertEqual(code,200)
                        self.assertIn('sign-in successful',result['message'])
                        self.assertNotIn('private-provider-token',json.dumps(result))
                        authenticate.side_effect=RuntimeError(USERNAME+PASSWORD)
                        self.assertEqual(request(data={'action':'test'})[0],503)
                    self.assertEqual(request(data={'action':'remove'})[0],200)
                    self.assertFalse(request()[1]['configured'])
                finally:
                    server.shutdown();thread.join(timeout=3)

    def test_account_fields_are_write_only_and_separate_from_sports_snapshot(self):
        self.assertIn('id="f1-account-password" type="password"',HTML)
        self.assertIn('id="f1-account-username"',HTML)
        self.assertIn('Test sign-in',HTML)
        self.assertIn("!el.closest('#f1-account')",HTML)
        self.assertIn("event.target.closest('#f1-account')",HTML)
        self.assertIn('clearF1AccountFields()',HTML)
