"""NASCAR parser, migration, cache and real scheduler regressions."""
from copy import deepcopy
from datetime import datetime
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from universal_led.automatic_news import AutomaticSportsNews
from universal_led.configurator import HTML
from universal_led.display import Framebuffer
from universal_led.f1_runtime import F1Runtime
from universal_led.mlb_classic import BaseballGame
from universal_led.multisport_runtime import MultiSportRenderer
from universal_led.nascar_runtime import CupRace, ESPNCup, NASCARRuntime, SEED_2027, races, standings
from universal_led.sport_settings import DEFAULT_SETTINGS, load_settings, save_settings, validate_settings
from universal_led.f1_data import DriverRow, timestamp

START = timestamp('2027-02-21T19:30:00Z')
ROW = DriverRow(1, 'ONE', '')
ROWS = (ROW, DriverRow(2, 'TWO', ''))
RACE = CupRace('r1','Daytona 500',START)
FINAL = CupRace('old','Last Race',timestamp('2026-11-08T20:00:00Z'),'final',ROWS)


def event(state='in', key='r1', period=20, start='2027-02-21T19:30:00Z'):
    return {'shortName':'Daytona 500','competitions':[{
        'id':key,'date':start,'timeValid':True,
        'status':{'period':period,'type':{'state':state,
                   'completed':state=='post','name':'STATUS_FINAL' if state=='post' else 'STATUS_IN_PROGRESS'}},
        'competitors':[{'order':2,'athlete':{'shortName':'R. Two','displayName':'R. Two'}},
                       {'athlete':{'shortName':'D. DNQ'}},
                       {'order':1,'athlete':{'shortName':'M. One','displayName':'M. One'}}]
    }]}


class Sport:
    def __init__(self, games=()):
        self.games = games
    def rotation_games(self):
        return self.games
    def frame_for_game(self, game, **kwargs):
        return Framebuffer()


class NASCARProviderTests(TestCase):
    def test_explicit_state_and_ranked_only_then_final(self):
        live = races({'events':[event()]})[0]
        self.assertEqual((live.status,live.lap,len(live.rows)),('live',20,2))
        self.assertEqual([(r.position,r.code,r.detail) for r in live.rows],[(1,'ONE',''),(2,'TWO','')])
        self.assertEqual(races({'events':[event('post')]})[0].status,'final')
        self.assertEqual(races({'events':[event('pre')]})[0].status,'pregame')
        wrong=event();wrong['competitions'][0]['status']['type']['completed']=True
        self.assertEqual(races({'events':[wrong]}),())
        delayed=event();delayed['competitions'][0]['status']['type']['state']='post'
        self.assertEqual(races({'events':[delayed]}),())

    def test_invalid_order_and_unknown_start(self):
        e=event(); e['competitions'][0]['competitors'][0]['order']=1
        self.assertEqual(races({'events':[e]})[0].rows,())
        e['competitions'][0]['timeValid']=False
        self.assertEqual(races({'events':[e]}),())

    def test_points_explicit_year_and_values(self):
        payload={'children':[{'standings':{'season':2026,'entries':[
            {'athlete':{'shortName':'D. One'}, 'stats':[{'name':'rank','value':1.0},
                {'name':'championshipPts','displayValue':'2400'}]}]}}]}
        self.assertEqual(standings(payload,2026)[0].detail,'2400')
        self.assertEqual(standings(payload,2027),())

    def test_poll_specific_provider_event_and_seed_match(self):
        fetch=Mock(return_value={'events':[event(key='other'),event()]})
        provider=ESPNCup(fetch)
        self.assertEqual(provider.live(RACE).key,'r1')
        self.assertIn('dates=20270220-20270222',fetch.call_args.args[0])
        fetch.return_value={'events':[event()]}
        self.assertEqual(provider.live(SEED_2027[1]).key,'seed:daytona')
        fetch.return_value={'events':[event('pre')]}
        self.assertIsNone(provider.live(RACE))

    def test_migration_roundtrip_bounds_and_dashboard(self):
        settings=deepcopy(DEFAULT_SETTINGS); settings.pop('nascar'); settings['sports'].pop('nascar')
        settings=validate_settings(settings)
        self.assertFalse(settings['sports']['nascar']['enabled'])
        settings['sports']['nascar']['enabled']=True
        settings['active_sport']='nascar'
        settings['nascar']['favorite_teams']=['Larson']
        with TemporaryDirectory() as directory:
            save_settings(directory,settings)
            self.assertEqual(load_settings(directory)['nascar']['favorite_teams'],['LARSON'])
        settings['nascar']['broadcast_delay']=121
        with self.assertRaises(ValueError): validate_settings(settings)
        for item in ('sport-state-nascar','data-sport-panel="nascar"','id="nascar-replay"',
                     'id="nascar-experimental_live"','id="nascar-news-enabled"',
                     'next.sports.nascar.enabled','nascar-live-source','nascar-map-status'):
            self.assertIn(item,HTML)
        self.assertIn('nascar',AutomaticSportsNews().providers)


class NASCARRuntimeTests(TestCase):
    def setUp(self):
        self.now=START-100
        self.settings=deepcopy(DEFAULT_SETTINGS)
        self.settings['sports']['nascar']['enabled']=True
        self.provider=Mock()
        self.provider.calendar.side_effect=lambda year: (RACE,) if year==2027 else (FINAL,) if year==2026 else ()
        self.provider.points.return_value=(DriverRow(1,'ONE','100'),)
        self.provider.live.return_value=None
        self.runtime=NASCARRuntime(lambda:self.settings,provider=self.provider,clock=lambda:self.now)

    def test_idle_pages_and_network_free_frames(self):
        self.runtime.refresh_once()
        pages=self.runtime.rotation_games()
        self.assertEqual({p.game_id for p in pages},{'next:r1','cup-points','old'})
        self.provider.reset_mock()
        for page in pages:
            self.assertEqual((self.runtime.frame_for_game(page).width,self.runtime.frame_for_game(page).height),(64,32))
        self.provider.calendar.assert_not_called()
        self.provider.points.assert_not_called()
        self.provider.live.assert_not_called()

    def test_offseason_seed_and_last_year_points(self):
        self.now=timestamp('2026-12-14T14:00:00Z')
        self.provider.calendar.side_effect=lambda year: (FINAL,) if year==2026 else ()
        self.runtime.refresh_once()
        self.assertTrue(any(p.game_id=='next:seed:clash' for p in self.runtime.rotation_games()))
        self.provider.points.assert_called_once_with(2026)
        self.provider.live.assert_not_called()

    def test_live_delay_expiry_and_final_handoff(self):
        self.settings['nascar']['broadcast_delay']=30
        self.now=START
        self.provider.live.return_value=CupRace('r1','Daytona',START,'live',ROWS,10)
        self.runtime.refresh_once()
        self.assertFalse(self.runtime.has_live_games())
        self.now += 30
        self.assertTrue(self.runtime.has_live_games())
        self.assertIsNone(self.runtime.game().map_data)
        self.assertEqual(self.runtime.status()['live_source'],'ESPN')
        self.provider.live.return_value=CupRace('r1','Daytona',START,'final',ROWS,200)
        self.runtime.refresh_once()
        self.assertTrue(self.runtime.has_live_games())
        self.assertNotEqual(self.runtime.result.game_id,'r1')
        self.now+=30
        self.assertFalse(self.runtime.has_live_games())
        self.assertEqual(self.runtime.game().status,'final')
        self.assertEqual(self.runtime.result.game_id,'r1')
        calls=self.provider.live.call_count
        self.runtime.refresh_once()
        self.assertEqual(self.provider.live.call_count,calls)
        self.now+=91
        self.assertFalse(self.runtime.has_live_games())

    def test_provider_failure_and_disabled_live(self):
        self.now=START
        self.provider.live.return_value=CupRace('r1','Daytona',START,'live',ROWS,1)
        self.runtime.refresh_once()
        self.assertTrue(self.runtime.has_live_games())
        self.now+=15
        self.provider.live.side_effect=OSError('secret')
        self.runtime.refresh_once()
        self.assertTrue(self.runtime.has_live_games())
        self.assertEqual(self.runtime.status()['error'],'ESPN NASCAR: OSError')
        self.now+=91
        self.assertFalse(self.runtime.has_live_games())
        self.settings['nascar']['experimental_live']=False
        self.runtime.refresh_once()
        self.assertFalse(self.runtime.has_live_games())

    def test_demo_map_flags_and_fair_rotation_with_f1_and_mlb(self):
        self.settings['nascar']['replay']=True
        self.settings['sports']['f1']['enabled']=True
        self.settings['f1']['replay']=True
        self.runtime.refresh_once()
        f1=F1Runtime(lambda:self.settings,clock=lambda:self.now)
        f1.refresh_once()
        mlb=Sport((BaseballGame(away='ATL',home='NYM',status='live',game_pk=10),))
        board=MultiSportRenderer(mlb,Sport(),settings_getter=lambda:self.settings,
                                   clock=lambda:self.now,wall_clock=lambda:self.now,
                                   f1_renderer=f1,nascar_renderer=self.runtime,maximum_wait=300)
        board.configure_rotation(('mlb','f1','nascar'))
        seen=set(); map_frames=set(); alerts=set()
        start=self.now
        for i in range(140):
            self.now=start+i
            frame=board.frame()
            diag=board.rotation_diagnostics()
            source=diag['current_source']
            if source:
                seen.add(source)
                if source.endswith('cup-demo:map'): map_frames.add(frame.ppm())
                if source.startswith('alert:'): alerts.add(source)
        self.assertTrue(any(key.startswith('game:mlb:') for key in seen))
        self.assertTrue(any(key.endswith('demo-race') for key in seen))
        self.assertTrue(any(key.endswith('cup-demo') for key in seen))
        self.assertTrue(any(key.endswith('cup-demo:map') for key in seen))
        self.assertGreater(len(map_frames),1)
        self.assertIn('alert:nascar',alerts)
        self.now=start+145
        self.assertEqual(self.runtime.game().status,'final')
        self.now=start+165
        self.assertEqual(self.runtime.game().status,'pregame')
        self.provider.calendar.assert_not_called()
        self.provider.live.assert_not_called()
        self.settings['sports']['nascar']['enabled']=False
        self.assertFalse(self.runtime.has_games())
