"""Deterministic position and rotation tests; no network or real credentials."""
from copy import deepcopy
from datetime import datetime, timezone
from math import cos, sin, pi
from unittest import TestCase
from unittest.mock import Mock
from urllib.parse import unquote
from universal_led.f1_data import DriverRow, RacePage, Session
from universal_led.f1_map import (CarTrace, MapData, car_position, geometry_from_lap,
                                  location_samples, map_snapshot, demo_snapshot)
from universal_led.f1_runtime import F1Runtime, OpenF1
from universal_led.f1_screen import render_page
from universal_led.sport_settings import DEFAULT_SETTINGS, validate_settings
from universal_led.configurator import HTML
from universal_led.multisport_runtime import MultiSportRenderer
from universal_led.mlb_classic import BaseballGame
from universal_led.display import Framebuffer

START = 1805032800
NOW = START+130
DRIVER = DriverRow(1,'AAA','LEAD',(80,160,240),'Blue','M',1)
SESSION = Session('session','GP','Circuit','RACE','race',START,2027,1)


def stamp(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


def trace(start=START, duration=80, driver=1):
    # A non-square closed synthetic Cartesian lap, intentionally translated.
    return [{'driver_number':driver,'date':stamp(start+i*duration/160),
             'x':5000+2000*cos(i/160*2*pi), 'y':1000+1000*sin(i/160*2*pi)}
            for i in range(161)]


class Sport:
    def __init__(self, games=()):
        self.games = games
    def rotation_games(self):
        return self.games
    def frame_for_game(self, *a, **kw):
        return Framebuffer()


class MapTests(TestCase):
    def test_trace_validation_and_transform(self):
        points = location_samples(trace(), START, START+80)[1]
        shape = geometry_from_lap(points,80)
        self.assertIsNotNone(shape)
        self.assertEqual(shape.path[0],shape.path[-1])
        self.assertTrue(all(1<=x<=62 and 8<=y<=26 for x,y in shape.path))
        self.assertIsNone(geometry_from_lap(points[:60],80))
        self.assertIsNone(geometry_from_lap(points[:-35],80))
        self.assertIsNone(geometry_from_lap(points[:60]+points[100:],80))
        self.assertIsNone(shape.project(1e6,1e6))
        self.assertEqual(shape.project(5000,1000),(31.5,17))
        data = map_snapshot(shape,{1:points,2:points},(DRIVER,))
        self.assertEqual(len(data.cars),1)
        self.assertEqual(data.cars[0].driver,DRIVER)

    def test_location_samples_reject_invalid_and_sort(self):
        rows = [{'driver_number':1,'date':stamp(START+2),'x':2,'y':3},
                {'driver_number':1,'date':stamp(START+1),'x':1,'y':2},
                {'driver_number':1,'date':stamp(START+3),'x':float('nan'),'y':0},
                {'driver_number':1,'date':stamp(START-1),'x':1,'y':1},
                {'driver_number':1,'date':None,'x':1,'y':1},None]
        self.assertEqual(location_samples(rows,START,START+4)[1],((START+1,1.,2.),(START+2,2.,3.)))

    def test_never_extrapolate_or_show_stale_or_future_cars(self):
        samples = ((1,10,10),(2,20,20),(10,30,20))
        self.assertIsNone(car_position(samples,0))
        self.assertEqual(car_position(samples,1.5),(15,15))
        self.assertEqual(car_position(samples,4),(20,20))
        self.assertIsNone(car_position(samples,6))
        self.assertIsNone(car_position(samples,14))
        self.assertEqual(car_position(samples,10),(30,20))

    def test_demo_positions_move_stop_and_resume(self):
        a=demo_snapshot((DRIVER,),START+10,START)
        b=demo_snapshot((DRIVER,),START+11,START)
        self.assertNotEqual(a.cars[0].samples[0][1:],b.cars[0].samples[0][1:])
        red1=demo_snapshot((DRIVER,),START+71,START)
        red2=demo_snapshot((DRIVER,),START+79,START)
        self.assertEqual(red1.cars[0].samples[0][1:],red2.cars[0].samples[0][1:])
        resumed=demo_snapshot((DRIVER,),START+81,START)
        self.assertNotEqual(red2.cars[0].samples[0][1:],resumed.cars[0].samples[0][1:])

    def test_provider_fetches_bounded_locations_and_isolates_failure(self):
        calls=[]
        failure=False
        def fetch(url, **kw):
            nonlocal failure
            if url.endswith('/token'):
                return {'access_token':'token','expires_in':3600}
            path=url.split('/v1/')[1].split('?')[0]
            calls.append(unquote(url))
            if path=='location':
                self.assertIn('date>',unquote(url))
                self.assertIn('date<',unquote(url))
                self.assertIn('session_key=123',url)
                if failure:
                    raise OSError('private')
                return trace() if 'driver_number=1' in url else trace(NOW-35,35)
            return {
                'sessions':[{'date_start':stamp(START),'session_key':123}],
                'drivers':[{'driver_number':1,'name_acronym':'AAA','team_colour':'50A0F0'}],
                'position':[{'driver_number':1,'position':1,'date':stamp(NOW)}],
                'laps':[{'driver_number':1,'lap_number':1,'date_start':stamp(START),'lap_duration':80}],
                'race_control':[{'category':'SessionStatus','message':'STARTED','date':stamp(START)}],
                'stints':[], 'intervals':[],
            }[path]
        adapter=OpenF1(fetch=fetch,clock=lambda:NOW,credentials=lambda:('test','secret'))
        page,_=adapter.refresh(SESSION,include_map=False)
        self.assertIsNone(page.map_data)
        self.assertFalse(any('/location?' in call for call in calls))
        page,_=adapter.refresh(SESSION,include_map=True)
        self.assertEqual(page.status,'live')
        self.assertTrue(page.map_data.cars)
        self.assertEqual(sum('/location?' in call for call in calls),2)
        self.assertIsNotNone(car_position(page.map_data.cars[0].samples,NOW-20))
        page,_=adapter.refresh(SESSION,include_map=True)
        self.assertEqual(sum('/location?' in call for call in calls),3) # reused lap shape
        failure=True
        page,_=adapter.refresh(SESSION,include_map=True)
        self.assertEqual(page.status,'live')
        self.assertTrue(page.rows)
        self.assertIsNone(page.map_data)
        self.assertEqual(adapter.map_error,'Location: OSError')

    def test_new_session_drops_old_geometry_and_waits_for_valid_lap(self):
        adapter=OpenF1(fetch=lambda *a,**kw:None,clock=lambda:NOW)
        points=location_samples(trace(),START,START+80)[1]
        adapter.geometry=geometry_from_lap(points,80)
        adapter.session='old'
        adapter.session_key=99
        adapter.map_attempts.add((1,1))
        new=Session('new','GP','Circuit','RACE','race',START,2027,2)
        adapter.get=Mock(side_effect=lambda endpoint,params:{
            'sessions':[{'date_start':stamp(START),'session_key':123}],
            'drivers':[{'driver_number':1,'name_acronym':'AAA'}],
            'position':[{'driver_number':1,'position':1,'date':stamp(NOW)}],
            'laps':[], 'race_control':[{'category':'SessionStatus','message':'STARTED','date':stamp(START)}],
            'stints':[], 'intervals':[],
        }[endpoint])
        page,_=adapter.refresh(new,include_map=True)
        self.assertEqual(page.status,'live')
        self.assertIsNone(page.map_data)
        self.assertIsNone(adapter.geometry)
        self.assertFalse(adapter.map_attempts)
        self.assertFalse(any(call.args[0]=='location' for call in adapter.get.call_args_list))

    def test_map_is_separate_fair_slot_and_can_be_disabled(self):
        options=deepcopy(DEFAULT_SETTINGS)
        options['sports']['f1']['enabled']=True
        options['f1']['replay']=True
        now=START
        runtime=F1Runtime(lambda:options,clock=lambda:now)
        runtime.refresh_once()
        board=MultiSportRenderer(Sport((BaseballGame(away='ATL',home='NYM',status='live',game_pk=1),)),
                                 Sport(),clock=lambda:now,wall_clock=lambda:now,
                                 settings_getter=lambda:options,maximum_wait=300,f1_renderer=runtime)
        board.configure_rotation(('mlb','f1'))
        seen=set()
        map_frames=set()
        for i in range(120):
            now=START+i
            frame=board.frame()
            diag=board.rotation_diagnostics()
            if diag['current_source']:
                seen.add(diag['current_source'])
                if diag['current_source'].endswith(':map'):
                    map_frames.add(frame.ppm())
        self.assertTrue(any(key.startswith('game:mlb:') for key in seen))
        self.assertTrue(any(key.endswith('demo-race') for key in seen))
        self.assertTrue(any(key.endswith('demo-race:map') for key in seen))
        self.assertGreater(len(map_frames),2)
        options['f1']['show_live_map']=False
        self.assertEqual(len(runtime.rotation_games()),1)
        options['f1']['show_live_map']=True
        now=START+145
        self.assertEqual(len(runtime.rotation_games()),1)
        self.assertEqual(runtime.rotation_games()[0].status,'final')
        now=START+165
        self.assertEqual(runtime.rotation_games()[0].status,'pregame')

    def test_map_respects_spoiler_delay_and_expiry(self):
        options=deepcopy(DEFAULT_SETTINGS)
        options['sports']['f1']['enabled']=True
        options['f1']['broadcast_delay']=30
        data=MapData(((10,10),(20,20),(10,10)),
                     (CarTrace(DRIVER,((NOW-20,10,10),(NOW-19,20,20))),))
        page=RacePage('session','live','GP','F1 LAP 2',(DRIVER,),map_data=data)
        provider=Mock()
        provider.available.return_value=True
        provider.refresh.return_value=page,None
        calendar=Mock()
        calendar.calendar.return_value=(SESSION,)
        calendar.tables.return_value=(),(),None
        now=NOW
        runtime=F1Runtime(lambda:options,calendar=calendar,live=provider,clock=lambda:now)
        runtime.refresh_once()
        self.assertFalse(runtime.has_live_games())
        now+=30
        map_page=runtime.rotation_games()[1]
        self.assertTrue(map_page.map_view)
        a=runtime.frame_for_game(map_page)
        self.assertEqual(a.pixels[10][10],DRIVER.color)
        now+=1
        b=runtime.frame_for_game(map_page)
        self.assertEqual(b.pixels[20][20],DRIVER.color)
        now+=5
        c=runtime.frame_for_game(map_page)
        self.assertNotIn(DRIVER.color,[pixel for row in c.pixels for pixel in row])
        self.assertEqual(len(runtime.rotation_games()),1)
        self.assertIn('Waiting for fresh locations',runtime.status()['map_status'])
        now+=100
        self.assertFalse(runtime.has_live_games())
        self.assertFalse(any(p.map_view for p in runtime.rotation_games()))
        provider.refresh.assert_called_once()

    def test_demo_map_eligible_with_advancing_clock(self):
        # Real clocks advance between scheduler eligibility and snapshot reads,
        # unlike the older tests' fixed per-frame timestamps.
        options=deepcopy(DEFAULT_SETTINGS)
        options['sports']['f1']['enabled']=True
        options['f1']['replay']=True
        now=START
        reads=0
        def clock():
            nonlocal reads
            reads+=1
            return now+reads*0.0001
        runtime=F1Runtime(lambda:options,clock=clock)
        runtime.refresh_once()
        pages=runtime.rotation_games()
        self.assertEqual([p.game_id for p in pages],['demo-race','demo-race:map'])
        self.assertEqual(runtime.status()['map_status'],'DEMO circuit')
        first=runtime.frame_for_game(pages[1])
        now=START+4
        self.assertEqual(first.ppm(),runtime.frame_for_game(pages[1]).ppm())
        # The captured demo positions remain valid for that frame; real
        # telemetry still uses the strict stale-observation rules.
        now=START
        # Drive the production scheduler through full slots with subframe
        # clock advancement, verifying the frame contains actual car pixels.
        board=MultiSportRenderer(Sport(),Sport(),clock=clock,wall_clock=clock,
                                 settings_getter=lambda:options,maximum_wait=300,f1_renderer=runtime)
        board.configure_rotation(('f1',))
        seen=set()
        rendered=set()
        for i in range(120):
            now=START+i
            frame=board.frame()
            key=board.rotation_diagnostics()['current_source']
            seen.add(key)
            if key and key.endswith(':map'):
                self.assertIn((55,155,255),[pixel for row in frame.pixels for pixel in row])
                rendered.add(frame.ppm())
        self.assertTrue(any(key and key.endswith('demo-race') for key in seen))
        self.assertTrue(any(key and key.endswith('demo-race:map') for key in seen))
        self.assertGreater(len(rendered),2)

    def test_map_settings_migrate_validate_and_ui(self):
        old=deepcopy(DEFAULT_SETTINGS)
        old['f1'].pop('show_live_map')
        self.assertTrue(validate_settings(old)['f1']['show_live_map'])
        old['f1']['show_live_map']='yes'
        with self.assertRaises(ValueError): validate_settings(old)
        self.assertIn('id="f1-show_live_map"',HTML)
        self.assertIn('id="f1-map-status"',HTML)
