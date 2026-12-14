"""Regression tests for the local setup guide and privacy-bounded health data."""
from io import BytesIO
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile

from universal_led import onboarding, board_health
from universal_led.auth import Sessions
from universal_led.config_archive import export_portable
from universal_led.configurator import HTML, make_handler
from universal_led.sport_settings import DEFAULT_SETTINGS, save_settings


class OnboardingTests(TestCase):
    def test_existing_installation_never_opens_automatically(self):
        with TemporaryDirectory() as root:
            save_settings(root,DEFAULT_SETTINGS)
            self.assertEqual(onboarding.status(root),{'state':'available','step':0})
            self.assertFalse((Path(root)/'setup-guide.json').exists())
            with self.assertRaises(ValueError):
                onboarding.advance(root,'next')

    def test_fresh_install_resume_defer_finish_preserves_settings(self):
        with TemporaryDirectory() as root:
            save_settings(root,DEFAULT_SETTINGS)
            settings = (Path(root)/'settings.json').read_bytes()
            self.assertEqual(onboarding.initialize(root),{'state':'pending','step':0})
            self.assertEqual((Path(root)/'setup-guide.json').stat().st_mode & 0o777,0o600)
            self.assertEqual(onboarding.advance(root,'back')['step'],0)
            self.assertEqual(onboarding.advance(root,'next')['step'],1)
            self.assertEqual(onboarding.initialize(root)['step'],1)
            self.assertEqual(onboarding.advance(root,'defer'),{'state':'deferred','step':1})
            self.assertEqual(onboarding.status(root),{'state':'deferred','step':1})
            self.assertEqual(onboarding.advance(root,'start')['step'],1)
            with self.assertRaises(ValueError):
                onboarding.advance(root,'complete')
            for _ in range(10):
                onboarding.advance(root,'next')
            self.assertEqual(onboarding.advance(root,'complete'),{'state':'completed','step':5})
            self.assertEqual(onboarding.initialize(root)['state'],'completed')
            self.assertEqual(onboarding.advance(root,'start'),{'state':'pending','step':0})
            self.assertEqual((Path(root)/'settings.json').read_bytes(),settings)
            self.assertFalse((Path(root)/'reporting-private').exists())
            with ZipFile(BytesIO(export_portable(root))) as archive:
                self.assertNotIn('setup-guide.json',archive.namelist())

    def test_invalid_state_and_action_fail_closed(self):
        with TemporaryDirectory() as root:
            path=Path(root)/'setup-guide.json'
            for content in ('invalid','{"state":"pending","step":true}','{"state":"completed","step":1}'):
                path.write_text(content);path.chmod(0o600)
                self.assertEqual(onboarding.status(root)['state'],'unavailable')
                with self.assertRaises(ValueError):
                    onboarding.advance(root,'start')
            path.unlink()
            target=Path(root)/'target'
            target.write_text('do not modify')
            path.symlink_to(target)
            self.assertEqual(onboarding.status(root)['state'],'unavailable')
            with self.assertRaises(ValueError):
                onboarding.advance(root,'start')
            self.assertEqual(target.read_text(),'do not modify')

    def test_first_run_marker_after_permissions_including_early_resume(self):
        script=(Path(__file__).resolve().parents[1]/'scripts/install-system.sh').read_text()
        marker='-m universal_led.onboarding --initialize'
        self.assertIn('if (( ! RESUME || NEW_ADMIN )) || [[ ! -e "$WEB_UNIT" ]]; then',script)
        self.assertLess(script.index('-prune -o -exec chown -h uls:uls'),script.index(marker))
        self.assertLess(script.index(marker),script.index('sudo systemctl enable --now uls-web.service'))


class HealthTests(TestCase):
    def test_sanitization_and_frame_age(self):
        with TemporaryDirectory() as root:
            save_settings(root,DEFAULT_SETTINGS)
            frame=Path(root)/'frame.ppm'
            frame.write_bytes(b'PRIVATE FRAME')
            os.utime(frame,(100,100))
            with patch.object(board_health,'_command',side_effect=lambda a:
                'wifi:connected:PrivateSSID\nethernet:connected:private-connection\n' if a[0]=='nmcli'
                else 'LoadState=loaded\nActiveState=active\n'), \
                 patch.object(board_health,'service_status',return_value={'state':'active','hostname':'PRIVATE-HOST'}):
                data=board_health.collect(root,frame_path=frame,now=104,
                    sports_status=lambda:{'mlb':{'state':'running','last_success':99,'error':'https://private.invalid/?api_key=SECRET'},'nba':{'state':'PRIVATE_TOKEN'}},
                    plugin_status=lambda:[{'plugin_id':'PRIVATE_PLUGIN','status':'degraded','error':'SECRET'}, {'status':'SECRET_STATUS'}],
                    rotation_status=lambda:{'priority':'scoring_alert','eligible_sources':['PRIVATE_SOURCE'],'overdue':['PRIVATE_SOURCE'],'provider_errors':{'key':'SECRET'},'capacity_exceeded':True,'minimum_cycle_seconds':400,'maximum_wait_seconds':300},
                    news_status=lambda:{'running':True,'counts':{'private-feed':3},'error':'SECRET','custom_errors':{'https://private.invalid':'SECRET'}})
                self.assertEqual(data['published_frame'],{'state':'fresh','age_seconds':4})
                self.assertEqual(board_health._frame(frame,120)['state'],'stale')
                self.assertEqual(board_health._frame(frame,99)['state'],'unavailable')
                self.assertTrue(data['network']['wifi_connected'])
                self.assertTrue(data['network']['ethernet_connected'])
                self.assertFalse(data['network']['recovery_profile_active'])
                self.assertEqual(data['web_service'],'active')
                self.assertEqual(data['matrix']['state'],'active')
                self.assertEqual(data['sports'][0]['last_success_age_seconds'],5)
                self.assertTrue(data['sports'][0]['error'])
                self.assertEqual(data['sports'][2]['state'],'unavailable')
                self.assertEqual(data['plugins']['degraded'],1)
                self.assertEqual(data['plugins']['unavailable'],1)
                self.assertEqual(data['rotation']['overdue_count'],1)
                self.assertEqual(data['rotation']['priority'],'scoring_alert')
                self.assertEqual(data['news']['cached_headlines'],3)
                serialized=json.dumps(data)
                for private in ('PrivateSSID','private-connection','PRIVATE','SECRET','private.invalid','private-feed','api_key'):
                    self.assertNotIn(private,serialized)

    def test_missing_workers_and_hardware_are_not_reported_healthy(self):
        with TemporaryDirectory() as root, patch.object(board_health,'_command',return_value=None), patch.object(board_health,'service_status',return_value={}):
            def fail():
                raise RuntimeError('private secret')
            snapshot=board_health.collect(root,sports_status=fail,plugin_status=fail,rotation_status=fail,news_status=fail)
            self.assertEqual(snapshot['web_service'],'unavailable')
            self.assertEqual(snapshot['published_frame']['state'],'unavailable')
            self.assertIsNone(snapshot['plugins'])
            self.assertIsNone(snapshot['rotation']['capacity_exceeded'])
            self.assertIsNone(snapshot['network']['wifi_connected'])
            self.assertNotIn('private secret',json.dumps(snapshot))

    def test_snapshot_reuses_local_probe(self):
        with TemporaryDirectory() as root, patch.object(board_health,'collect',return_value={'schema':1}) as collect:
            health=board_health.HealthSnapshot(root)
            self.assertEqual(health.get(),health.get())
            collect.assert_called_once()


class AuthenticatedGuideHealthTests(TestCase):
    def test_authenticated_endpoints_csrf_and_read_only_report(self):
        with TemporaryDirectory() as root:
            session=Sessions(root).create()
            handler=make_handler(root,'test-token')
            with patch.object(handler,'log_message'), patch.object(board_health,'collect',return_value={'schema':1}) as collect, ThreadingHTTPServer(('127.0.0.1',0),handler) as server:
                thread=Thread(target=server.serve_forever,daemon=True)
                thread.start()
                base=f'http://127.0.0.1:{server.server_port}'
                def request(path,data=None,auth=True,token='test-token'):
                    headers={'X-Configurator-Token':token}
                    if auth:headers['Cookie']='uls_session='+session
                    if data is not None:headers['Content-Type']='application/json'
                    try:
                        with urlopen(Request(base+path,data=None if data is None else json.dumps(data).encode(),headers=headers),timeout=3) as r:
                            return r.status,json.loads(r.read())
                    except HTTPError as e:
                        return e.code
                try:
                    self.assertEqual(request('/api/onboarding',auth=False),401)
                    self.assertEqual(request('/api/onboarding',{'action':'start'},auth=False),401)
                    self.assertEqual(request('/api/onboarding',{'action':'start'},token='invalid'),403)
                    self.assertEqual(request('/api/onboarding',{'action':'start','enable_reporting':True}),400)
                    self.assertEqual(request('/api/onboarding')[1]['state'],'available')
                    self.assertEqual(request('/api/onboarding',{'action':'start'})[1]['state'],'pending')
                    self.assertEqual(request('/api/onboarding',{'action':'next'})[1]['step'],1)
                    self.assertEqual(request('/api/system/health-report',auth=False),401)
                    collect.assert_not_called()
                    self.assertEqual(request('/api/system/health-report'),(200,{'schema':1}))
                    self.assertEqual(request('/api/system/health-report',{}),404)
                finally:
                    server.shutdown();thread.join(timeout=3)
            self.assertFalse((Path(root)/'reporting-private').exists())

    def test_navigation_and_safe_rendering(self):
        for key in ('data-page="setup"','data-page="health"','id="onboarding-banner"','id="health-download"','loadOnboarding(true)'):
            self.assertIn(key,HTML)
        self.assertIn("autoOpen&&onboardingState.state==='pending'",HTML)
        self.assertIn("a.download='uls-health-report.json'",HTML)
        self.assertIn("new Blob([JSON.stringify(healthSnapshot",HTML)

    def test_guide_frontend_only_auto_opens_for_pending_state(self):
        import subprocess
        # Exercise the actual inline guide code with a minimal DOM harness,
        # without any network or physical matrix dependencies.
        start=HTML.index('const onboardingSteps=')
        end=HTML.index('let healthSnapshot=',start)
        script=HTML[start:end]
        harness="""
const assert=require('node:assert/strict');
const elements=new Map(), page={hidden:true}, visits=[], requests=[];
function el(id){if(!elements.has(id))elements.set(id,{hidden:false,disabled:false,textContent:'',value:0});return elements.get(id);}
const document={getElementById:el,querySelector:()=>page};
const token='test-token';
let server={state:'available',step:0};
function showPage(name){visits.push(name);page.hidden=name!=='setup';}
async function fetch(path,opts){
 requests.push([path,opts]);if(opts.method==='POST'){
 assert.equal(opts.headers['X-Configurator-Token'],token);
 const {action}=JSON.parse(opts.body);
 if(action==='start')server={state:'pending',step:server.step};
 if(action==='next')server={state:'pending',step:server.step+1};
 if(action==='defer')server={state:'deferred',step:server.step};
 }
 return {ok:true,json:async()=>({...server})};
}
"""
        run="""
(async()=>{
 await loadOnboarding(true);assert.equal(visits.length,0);
 server={state:'pending',step:0};await loadOnboarding(true);assert.equal(visits.at(-1),'setup');
 assert.equal(el('setup-step-number').textContent,'Step 1 of 6');
 openOnboardingStep();assert.equal(visits.at(-1),'wifi');
 await setupAction('continue');assert.equal(el('setup-step-number').textContent,'Step 2 of 6');
 await setupAction('defer');assert.equal(visits.at(-1),'dashboard');
 assert.equal(onboardingState.state,'deferred');
 await loadOnboarding(true);assert.equal(visits.at(-1),'dashboard');
 await setupAction('start');assert.equal(onboardingState.step,1);
 assert.ok(requests.every(([path])=>path==='/api/onboarding'));
})().catch(error=>{console.error(error);process.exitCode=1});
"""
        result=subprocess.run(['node','-'],input=harness+script+run,text=True,capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
