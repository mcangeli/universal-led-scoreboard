"""Privacy, correctness and isolation of the optional installation heartbeat."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer
import json
import os
import sqlite3
import uuid
import zipfile

from universal_led.auth import Sessions
from universal_led.config_archive import export_portable
from universal_led.configurator import HTML, make_handler
from universal_led.install_reporting import InstallReporter, DEFAULT_ENDPOINT, INTERVAL, RETRY, send_heartbeat, validate_endpoint, _NoRedirect
from universal_led.reporting_server import create_app, ReportingStore, RETENTION, DAY, HEARTBEAT_PATH, STATS_PATH
from universal_led.public_demo import demo_payload

ENDPOINT='https://uls.example.test/api/v1/installations/heartbeat'


class ReportingClientTests(TestCase):
    def setUp(self):
        self.root=TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.now=1700000000
        self.sender=Mock()
        self.reporter=InstallReporter(self.root.name,endpoint=ENDPOINT,sender=self.sender,
                                      clock=lambda:self.now,version='0.10.0')

    def test_disabled_default_no_identifier_or_request(self):
        self.assertFalse(self.reporter.status()['enabled'])
        self.assertFalse(self.reporter.refresh_once())
        self.sender.assert_not_called()
        self.assertFalse(self.reporter.path.exists())
        reporter=InstallReporter(self.root.name,endpoint='',sender=self.sender)
        with self.assertRaises(ValueError):
            reporter.set_enabled(True)
        self.assertFalse(reporter.status()['configured'])
        self.sender.assert_not_called()

    def test_default_official_recipient_requires_fresh_explicit_consent(self):
        with patch.dict(os.environ, {}, clear=True):
            reporter = InstallReporter(self.root.name, sender=self.sender,clock=lambda:self.now)
            self.assertEqual(reporter.status()['endpoint'],
                             'https://uls.dadstoolbx.com/api/v1/installations/heartbeat')
            self.assertTrue(reporter.status()['configured'])
            self.assertFalse(reporter.status()['enabled'])
            self.assertFalse(reporter.refresh_once())
            self.assertFalse(reporter.path.exists())
            self.sender.assert_not_called()
            reporter.set_enabled(True)
            self.sender.assert_not_called()
            self.assertTrue(reporter.refresh_once())
            self.assertEqual(self.sender.call_args.args[0], DEFAULT_ENDPOINT)
            self.assertFalse(reporter.set_enabled(False)['enabled'])
            self.assertFalse(reporter.refresh_once())

    def test_recipient_override_disable_and_same_receiver_upgrade(self):
        with patch.dict(os.environ, {'ULS_REPORTING_URL': DEFAULT_ENDPOINT}):
            previous = InstallReporter(self.root.name, sender=self.sender,clock=lambda:self.now)
            previous.set_enabled(True)
            previous.refresh_once()
            old_id = self.sender.call_args.args[1]['installation_id']
        with patch.dict(os.environ, {}, clear=True):
            upgraded = InstallReporter(self.root.name, sender=self.sender,clock=lambda:self.now)
            self.assertTrue(upgraded.status()['enabled'])
            self.assertFalse(upgraded.refresh_once())
            self.assertEqual(upgraded._load()['installation_id'],old_id)
        for override in ('', 'http://invalid.test/api/v1/installations/heartbeat', ENDPOINT):
            with patch.dict(os.environ, {'ULS_REPORTING_URL': override}):
                disabled = InstallReporter(self.root.name, sender=self.sender,clock=lambda:self.now)
                self.assertFalse(disabled.status()['enabled'])
                self.assertFalse(disabled.refresh_once())
                self.assertEqual(disabled.status()['configured'], override == ENDPOINT)
        self.sender.assert_called_once()

    def test_reporting_does_not_require_hotspot_secret_directory_access(self):
        # Pi installation and updates deliberately restrict secrets/ to root.
        # In a non-root test process mode 000 models that denied access.
        hotspot = Path(self.root.name) / 'secrets'
        hotspot.mkdir(mode=0o700)
        secret = hotspot / 'hotspot-password'
        secret.write_text('test-only-password')
        hotspot.chmod(0)
        self.addCleanup(hotspot.chmod, 0o700)
        self.assertTrue(self.reporter.set_enabled(True)['enabled'])
        self.assertEqual(self.reporter.path.parent.name, 'reporting-private')
        self.assertEqual(self.reporter.path.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.reporter.path.stat().st_mode & 0o777, 0o600)
        self.assertTrue(self.reporter.refresh_once())
        self.assertFalse(self.reporter.set_enabled(False)['enabled'])
        self.assertFalse(self.reporter.path.exists())
        self.assertEqual(hotspot.stat().st_mode & 0o777, 0)
        hotspot.chmod(0o700)
        self.assertEqual(secret.read_text(), 'test-only-password')

    def test_old_candidate_state_never_grants_implicit_consent(self):
        legacy_dir = Path(self.root.name) / 'secrets'
        legacy_dir.mkdir(mode=0o700)
        legacy = legacy_dir / 'install-reporting.json'
        old_id = str(uuid.uuid4())
        legacy.write_text(json.dumps({'schema':1,'endpoint':ENDPOINT,
                                      'installation_id':old_id,'last_success':None}))
        legacy.chmod(0o600)
        self.assertFalse(self.reporter.status()['enabled'])
        self.assertFalse(self.reporter.refresh_once())
        self.sender.assert_not_called()
        self.reporter.set_enabled(True)
        self.assertTrue(self.reporter.refresh_once())
        self.assertNotEqual(self.sender.call_args.args[1]['installation_id'],old_id)
        self.assertFalse(self.reporter.set_enabled(False)['enabled'])
        self.assertFalse(self.reporter.refresh_once())

    def test_explicit_consent_payload_interval_privacy_and_backup(self):
        self.reporter.set_enabled(True)
        self.sender.assert_not_called()
        self.assertEqual(self.reporter.path.stat().st_mode&0o777,0o600)
        self.assertTrue(self.reporter.refresh_once())
        url,payload=self.sender.call_args.args
        self.assertEqual(url,ENDPOINT)
        self.assertEqual(set(payload),{'schema','installation_id','version'})
        self.assertEqual(payload['version'],'0.10.0')
        ident=payload['installation_id']
        self.assertEqual(uuid.UUID(ident).version,4)
        self.assertNotIn(ident,json.dumps(self.reporter.status()))
        with zipfile.ZipFile(BytesIO(export_portable(self.root.name))) as archive:
            self.assertFalse(any('reporting' in name for name in archive.namelist()))
            self.assertNotIn(ident.encode(),archive.read('manifest.json'))
        self.now+=100
        other=InstallReporter(self.root.name,endpoint=ENDPOINT,sender=self.sender,clock=lambda:self.now)
        self.assertFalse(other.refresh_once())
        due=other.status()['next_attempt']
        self.assertGreaterEqual(due,1700000000+INTERVAL)
        self.now=due
        self.assertTrue(other.refresh_once())
        self.assertEqual(self.sender.call_args.args[1]['installation_id'],ident)

    def test_opt_out_erases_identity_and_new_recipient_requires_consent(self):
        self.reporter.set_enabled(True)
        self.reporter.refresh_once()
        previous=self.sender.call_args.args[1]['installation_id']
        switched=InstallReporter(self.root.name,endpoint=ENDPOINT.replace('uls.','other.'),sender=self.sender)
        self.assertFalse(switched.status()['enabled'])
        self.assertTrue(switched.status()['consent_saved'])
        self.assertFalse(switched.refresh_once())
        self.reporter.set_enabled(False)
        self.assertFalse(self.reporter.path.exists())
        self.assertFalse(self.reporter.refresh_once())
        self.reporter.set_enabled(True)
        self.reporter.refresh_once()
        self.assertNotEqual(self.sender.call_args.args[1]['installation_id'],previous)

    def test_failure_backoff_and_no_sensitive_error(self):
        self.reporter.set_enabled(True)
        self.sender.side_effect=OSError('private network details')
        self.assertFalse(self.reporter.refresh_once())
        self.assertEqual(self.reporter.status()['error'],'Heartbeat failed (OSError)')
        self.assertEqual(self.reporter.status()['next_attempt'],self.now+RETRY)
        self.now+=RETRY-1
        self.assertFalse(self.reporter.refresh_once())
        self.sender.assert_called_once()
        self.now+=1
        self.sender.side_effect=None
        self.assertTrue(self.reporter.refresh_once())

    def test_disable_during_send_does_not_restore_consent(self):
        self.reporter.set_enabled(True)
        self.sender.side_effect=lambda *_:self.reporter.set_enabled(False)
        self.assertFalse(self.reporter.refresh_once())
        self.assertFalse(self.reporter.path.exists())
        self.assertFalse(self.reporter.status()['enabled'])

    def test_malformed_and_unsafe_files_fail_closed(self):
        self.reporter.set_enabled(True)
        self.reporter.path.chmod(0o644)
        self.assertFalse(self.reporter.refresh_once())
        self.reporter.path.chmod(0o600)
        self.reporter.path.write_text('not json')
        self.assertFalse(self.reporter.refresh_once())
        self.reporter.path.unlink()
        self.reporter.path.symlink_to('/dev/null')
        self.assertFalse(self.reporter.refresh_once())
        self.sender.assert_not_called()

    def test_https_recipient_and_no_redirects(self):
        for url in ('http://example.com/api/v1/installations/heartbeat',
                    ENDPOINT+'?secret=1',ENDPOINT+'#abc',ENDPOINT.replace('https://','https://user@'),
                    'https://example.com/wrong', 'https://'):
            self.assertIsNone(validate_endpoint(url))
        self.assertEqual(validate_endpoint(ENDPOINT),ENDPOINT)
        self.assertIsNone(_NoRedirect().redirect_request(None,None,302,'redirect',{},'https://other.test/'))
        response=Mock(status=204)
        context=Mock()
        context.__enter__=Mock(return_value=response)
        context.__exit__=Mock(return_value=False)
        opener=Mock()
        opener.open.return_value=context
        payload={'schema':1,'installation_id':str(uuid.uuid4()),'version':'0.10.0'}
        with patch('universal_led.install_reporting.build_opener',return_value=opener):
            send_heartbeat(ENDPOINT,payload)
        req=opener.open.call_args.args[0]
        self.assertEqual(json.loads(req.data),payload)
        self.assertEqual(req.get_header('User-agent'),'Universal-LED-Scoreboard-Reporting/1')
        self.assertIsNone(req.get_header('Cookie'))


class ReportingReceiverTests(TestCase):
    def setUp(self):
        self.root=TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.path=Path(self.root.name)/'reporting.sqlite3'
        self.now=1700000000
        self.app=create_app(self.path,clock=lambda:self.now)
        self.payload={'schema':1,'installation_id':str(uuid.uuid4()),'version':'0.10.0'}

    def request(self,path,method='GET',payload=None,body=None,ctype='application/json'):
        raw=body if body is not None else b'' if payload is None else json.dumps(payload).encode()
        seen=[]
        environ={'PATH_INFO':path,'REQUEST_METHOD':method,'CONTENT_LENGTH':str(len(raw)),
                 'CONTENT_TYPE':ctype,'wsgi.input':BytesIO(raw),'REMOTE_ADDR':'203.0.113.15',
                 'HTTP_USER_AGENT':'private client'}
        response=b''.join(self.app(environ,lambda status,headers:seen.append((status,dict(headers)))))
        status,headers=seen[0]
        return int(status.split()[0]),headers,response

    def stats(self):
        return json.loads(self.request(STATS_PATH)[2])

    def test_deduplicate_active_windows_and_purge(self):
        self.assertEqual(self.stats()['active_24h'],0)
        self.assertEqual(self.request(HEARTBEAT_PATH,'POST',self.payload)[0],204)
        self.assertEqual(self.request(HEARTBEAT_PATH,'POST',self.payload)[0],204)
        self.assertEqual(self.stats()['active_24h'],1)
        second={**self.payload,'installation_id':str(uuid.uuid4())}
        self.now+=DAY+1
        self.assertEqual(self.request(HEARTBEAT_PATH,'POST',second)[0],204)
        self.assertEqual((self.stats()['active_24h'],self.stats()['active_7d']),(1,2))
        with sqlite3.connect(self.path) as db:
            rows=db.execute('SELECT * FROM installations').fetchall()
            self.assertEqual(len(rows),2)
            self.assertNotIn(self.payload['installation_id'],repr(rows))
            self.assertNotIn('203.0.113.15',repr(rows))
            self.assertNotIn('private client',repr(rows))
        self.now+=RETENTION+1
        self.assertEqual(self.stats()['active_7d'],0)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM installations').fetchone()[0],0)

    def test_validation_and_boundaries(self):
        for payload in ({**self.payload,'hostname':'private'}, {**self.payload,'schema':True},
                        {**self.payload,'version':'private/branch'}, {**self.payload,'installation_id':'not UUID'}):
            self.assertEqual(self.request(HEARTBEAT_PATH,'POST',payload)[0],400)
        self.assertEqual(self.request(HEARTBEAT_PATH,'POST',body=b'x'*513)[0],413)
        self.assertEqual(self.request(HEARTBEAT_PATH,'POST',self.payload,ctype='text/plain')[0],415)
        self.assertEqual(self.request(HEARTBEAT_PATH)[0],405)
        self.assertEqual(self.request(STATS_PATH,'POST',self.payload)[0],405)
        self.assertEqual(self.stats()['active_24h'],0)
        with patch('universal_led.reporting_server.MAX_INSTALLATIONS',1):
            self.assertEqual(self.request(HEARTBEAT_PATH,'POST',self.payload)[0],204)
            self.assertEqual(self.request(HEARTBEAT_PATH,'POST',{**self.payload,'installation_id':str(uuid.uuid4())})[0],503)
            self.assertEqual(self.request(HEARTBEAT_PATH,'POST',self.payload)[0],204)

    def test_public_demo_isolated_from_configurator(self):
        for path in ('/','/board','/frame.json','/api/settings','/api/wifi/control','/api/install-reporting'):
            self.assertEqual(self.request(path)[0],404)
        code,headers,body=self.request('/demo')
        self.assertEqual(code,200)
        self.assertIn('Content-Security-Policy',headers)
        self.assertIn(b'simulated sports data',body)
        for path in ('/demo/demo.js','/demo/demo.css','/demo/frame.json'):
            self.assertEqual(self.request(path)[0],200)
            self.assertEqual(self.request(path,'POST',self.payload)[0],405)
        for t in range(90):
            data=demo_payload(t)
            self.assertTrue(data['simulation'])
            self.assertEqual((data['width'],data['height'],len(data['pixels'])),(64,32,2048))
        self.assertNotEqual(demo_payload(45)['pixels'],demo_payload(46)['pixels'])


class ReportingDashboardTests(TestCase):
    def test_system_page_loads_reporting_preference(self):
        from universal_led.configurator import HTML
        self.assertIn("if(name==='system'){refreshSystem();checkSoftwareUpdate();loadInstallReporting();}", HTML)
        self.assertIn('id="reporting-enabled"', HTML)

    def test_api_requires_session_and_csrf_and_only_accepts_consent(self):
        with TemporaryDirectory() as root:
            reporter=InstallReporter(root,endpoint=ENDPOINT,sender=Mock())
            token='test-token'
            session=Sessions(root).create()
            handler=make_handler(root,token,install_reporting=reporter)
            with patch.object(handler,'log_message'), ThreadingHTTPServer(('127.0.0.1',0),handler) as server:
                thread=Thread(target=server.serve_forever,daemon=True)
                thread.start()
                base=f'http://127.0.0.1:{server.server_port}/api/install-reporting'
                def req(data=None,auth=True,csrf=token):
                    headers={'X-Configurator-Token':csrf}
                    if auth: headers['Cookie']='uls_session='+session
                    if data is not None: headers['Content-Type']='application/json'
                    try:
                        with urlopen(Request(base,data=None if data is None else json.dumps(data).encode(),headers=headers),timeout=3) as response:
                            return response.status,json.loads(response.read())
                    except HTTPError as exc:
                        return exc.code,json.loads(exc.read())
                try:
                    self.assertEqual(req(auth=False)[0],401)
                    self.assertEqual(req({'enabled':True},auth=False)[0],401)
                    self.assertEqual(req({'enabled':True},csrf='wrong')[0],403)
                    self.assertEqual(req({'enabled':True,'endpoint':'https://wrong.test'})[0],400)
                    self.assertFalse(req()[1]['enabled'])
                    self.assertTrue(req({'enabled':True})[1]['enabled'])
                    self.assertNotIn('installation_id',json.dumps(req()[1]))
                    reporter.sender.assert_not_called()
                    self.assertFalse(req({'enabled':False})[1]['enabled'])
                finally:
                    server.shutdown();thread.join(timeout=3)
        self.assertIn('id="reporting-enabled" disabled',HTML)
        self.assertIn('No reporting receiver is configured. No data will be sent.',HTML)
