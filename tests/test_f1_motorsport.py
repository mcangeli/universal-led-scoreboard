"""Offline regression coverage of native F1 provider and scheduler integration."""
from copy import deepcopy
from datetime import datetime, timezone
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock
from universal_led.f1_data import schedule, standings, results, live_rows, RacePage, DriverRow
from universal_led.f1_runtime import F1Runtime, Jolpica, OpenF1
from universal_led.f1_screen import render_page
from universal_led.f1_circuit import circuit_map
from universal_led.multisport_runtime import MultiSportRenderer
from universal_led.sport_settings import DEFAULT_SETTINGS, validate_settings, save_settings, load_settings
from universal_led.configurator import HTML
from universal_led.display import Framebuffer
from universal_led.mlb_classic import BaseballGame


START = datetime(2027, 3, 14, 14, tzinfo=timezone.utc).timestamp()
RACE = {'season':'2027', 'round':'1', 'raceName':'Test Grand Prix',
        'Circuit':{'circuitName':'Test Circuit'}, 'date':'2027-03-14', 'time':'14:00:00Z',
        'FirstPractice':{'date':'2027-03-12', 'time':'11:00:00Z'},
        'Qualifying':{'date':'2027-03-13', 'time':'13:00:00Z'}}
def payload(*races):
    return {'MRData':{'RaceTable':{'Races':list(races)}}}


class Sport:
    def __init__(self):
        self.games = []
    def rotation_games(self):
        return self.games
    def frame_for_game(self, game, **kwargs):
        return Framebuffer()


class F1Tests(TestCase):
    def setUp(self):
        self.options = deepcopy(DEFAULT_SETTINGS)
        self.options['sports']['f1']['enabled'] = True
        self.now = START - 120
        self.calendar = Mock()
        self.calendar.calendar.return_value = schedule(payload(RACE))
        self.row = DriverRow(1, 'AAA', '25')
        self.calendar.tables.return_value = ((self.row,), (self.row,),
                                             RacePage('result', 'final', 'LAST GP', 'RESULT', (self.row,)))
        self.provider = Mock()
        self.provider.available.return_value = True
        self.provider.refresh.return_value = (None, None)
        self.runtime = F1Runtime(lambda:self.options, calendar=self.calendar, live=self.provider,
                                 clock=lambda:self.now)
        self.mlb = Sport()
        self.board = MultiSportRenderer(self.mlb, Sport(), clock=lambda:self.now,
                            wall_clock=lambda:self.now, settings_getter=lambda:self.options,
                            maximum_wait=300, f1_renderer=self.runtime)
        self.board.configure_rotation(('mlb','f1'))

    def test_settings_migrate_and_roundtrip(self):
        old = deepcopy(DEFAULT_SETTINGS)
        old.pop('f1')
        old['sports'].pop('f1')
        self.assertFalse(validate_settings(old)['sports']['f1']['enabled'])
        self.options['sports']['mlb']['enabled'] = False
        self.options['active_sport'] = 'f1'
        self.options['f1']['broadcast_delay'] = 30
        with TemporaryDirectory() as d:
            save_settings(d, self.options)
            self.assertEqual(load_settings(d)['f1']['broadcast_delay'], 30)
        self.options['f1']['broadcast_delay'] = 121
        with self.assertRaises(ValueError):
            validate_settings(self.options)

    def test_schedule_utc_and_missing_time(self):
        items = schedule(payload(RACE, {**RACE,'round':'2','time':None}))
        self.assertEqual([s.label for s in items if s.round == 1], ['FP1','QUALIFYING','RACE'])
        self.assertEqual(next(s.starts for s in items if s.kind=='race'), START)
        self.assertFalse(any(s.round==2 and s.kind=='race' for s in items))

    def test_idle_pages_in_fair_rotation_without_network(self):
        self.runtime.refresh_once()
        self.calendar.reset_mock()
        seen = set()
        for i in range(100):
            self.now += 1
            self.board.frame()
            seen.add(self.board.rotation_diagnostics()['current_source'])
        self.assertEqual(len(seen), 5)
        self.calendar.calendar.assert_not_called()
        self.calendar.tables.assert_not_called()
        self.provider.refresh.assert_not_called()

    def test_disable_and_demo_never_fetch(self):
        self.options['sports']['f1']['enabled'] = False
        self.runtime.refresh_once()
        self.calendar.calendar.assert_not_called()
        self.options['sports']['f1']['enabled'] = True
        self.options['f1']['replay'] = True
        self.runtime.refresh_once()
        self.assertTrue(self.runtime.rotation_games()[0].demo)
        self.calendar.calendar.assert_not_called()
        self.provider.refresh.assert_not_called()

    def test_simulation_live_alert_final_idle_and_other_live_sports(self):
        self.options['f1']['replay'] = True
        self.runtime.refresh_once()
        start = self.now
        self.mlb.games = [BaseballGame(away='ATL',home='NYM',status='live',game_pk=1)]
        seen = set()
        for i in range(39):
            self.now = start+i
            self.board.frame()
            seen.add(self.board.rotation_diagnostics()['selected_sport'])
        self.assertEqual(seen, {'mlb','f1'})
        self.now = start+40
        self.board.frame()
        self.assertEqual(self.board.rotation_diagnostics()['priority'], 'race_alert')
        self.mlb.games.clear()
        self.now = start+145
        self.board.frame()
        self.assertEqual(self.board.rotation_diagnostics()['priority'], 'normal')
        self.assertEqual(self.board.game().status, 'final')
        self.now = start+165
        self.assertEqual(self.runtime.rotation_games()[0].status, 'pregame')

    def test_exclusive_only_when_race_live(self):
        self.options['f1'].update(replay=True, exclusive=True)
        self.runtime.refresh_once()
        self.mlb.games = [BaseballGame(away='ATL',home='NYM',status='live',game_pk=1)]
        self.board.frame()
        self.assertEqual(self.board.rotation_diagnostics()['selected_sport'], 'f1')
        self.now += 150
        self.board.frame()
        self.assertEqual(self.board.rotation_diagnostics()['selected_sport'], 'mlb')

    def test_buffer_delays_live_and_expires_stale(self):
        self.options['f1']['broadcast_delay'] = 30
        self.now = START
        page = RacePage('race', 'live','GP','F1 LAP 2',(self.row,))
        self.provider.refresh.return_value = page, None
        self.runtime.refresh_once()
        self.assertFalse(self.runtime.has_live_games())
        self.now += 30
        self.assertTrue(self.runtime.has_live_games())
        self.now += 91
        self.assertFalse(self.runtime.has_live_games())

    def test_missing_credentials_does_not_claim_live(self):
        self.now = START
        self.provider.available.return_value = False
        self.runtime.refresh_once()
        self.assertFalse(self.runtime.has_live_games())
        self.provider.refresh.assert_not_called()
        self.assertIn('credentials', self.runtime.status()['error'])

    def test_provider_error_retains_idle_data(self):
        self.runtime.refresh_once()
        self.calendar.calendar.side_effect = OSError('private info')
        self.now += 1000
        self.runtime.refresh_once()
        self.assertTrue(self.runtime.rotation_games())
        self.assertNotIn('private info', self.runtime.status()['error'])

    def test_openf1_auth_and_confirmed_session_state(self):
        def fetch(url, *, headers=None, data=None):
            if url.endswith('/token'):
                self.assertIn(b'username=test',data)
                return {'access_token':'token','expires_in':3600}
            self.assertEqual(headers['Authorization'],'Bearer token')
            path=url.split('/v1/')[1].split('?')[0]
            return {
                'sessions':[{'date_start':'2027-03-14T14:00:00Z','session_key':123}],
                'drivers':[{'driver_number':1,'name_acronym':'AAA','team_colour':'112233'}],
                'position':[{'driver_number':1,'position':1,'date':'2027-03-14T14:00:00Z'}],
                'laps':[{'driver_number':1,'lap_number':1,'lap_duration':80.1}],
                'race_control':[{'category':'SessionStatus','message':'STARTED','date':'2027-03-14T14:00:00Z'}],
                'stints':[{'driver_number':1,'compound':'SOFT','stint_number':1}],
                'intervals':[],
            }[path]
        live=OpenF1(fetch=fetch,clock=lambda:START+60,credentials=lambda:('test','password'))
        session=next(s for s in schedule(payload(RACE)) if s.kind=='race')
        page,alert=live.refresh(session)
        self.assertEqual(page.status,'live')
        self.assertEqual(page.rows[0].color,(17,34,51))
        self.assertEqual(page.rows[0].tyre,'S')
        self.assertIsNone(alert)

    def test_render_all_rows_and_favorites(self):
        rows=tuple(DriverRow(i, f'D{i}', str(i)) for i in range(1,23))
        page=RacePage('r','live','GP','F1 LAP 1',rows)
        a=render_page(page,0, favorites=('D1',))
        b=render_page(page,15)
        self.assertEqual((a.width,a.height),(64,32))
        self.assertNotEqual(a.ppm(),b.ppm())
        self.assertNotEqual(a.ppm(),render_page(page,0).ppm())

    def test_circuit_map_uses_matching_coordinates_and_cached_pixels(self):
        track = circuit_map(43.73716, 7.4253)
        self.assertIn('Monaco', track['name'])
        self.assertIsNone(circuit_map(0, 0))
        self.assertIsNone(circuit_map(None, None))
        self.assertTrue(all(0 <= x < 64 and 8 <= y <= 26 for x, y in track['path']))
        race = {**RACE, 'Circuit': {'circuitName': 'Monaco', 'Location': {'lat': '43.73716', 'long': '7.4253'}}}
        self.calendar.calendar.return_value = schedule(payload(race))
        self.runtime.refresh_once()
        circuit = next(page for page in self.runtime.rotation_games() if page.game_id.startswith('circuit:'))
        self.assertTrue(circuit.track)
        self.assertNotEqual(render_page(circuit).ppm(), render_page(RacePage(circuit.game_id,'pregame',circuit.title,circuit.subtitle)).ppm())

    def test_dashboard_wiring(self):
        for item in ('sport-state-f1','data-sport-panel="f1"','id="f1-replay"',
                     'id="f1-delay"','id="f1-news-enabled"', 'next.sports.f1.enabled'):
            self.assertIn(item, HTML)
