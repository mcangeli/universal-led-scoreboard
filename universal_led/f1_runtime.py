"""Cached F1 provider and scheduler adapter. HTTP runs only in the worker."""
from collections import deque
from dataclasses import replace
from datetime import datetime, timezone
import json
import os
from threading import RLock
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .f1_data import (DriverRow, RacePage, schedule, standings, results,
                      live_rows, number, timestamp, UTC)
from .f1_screen import render_page, render_alert
from .f1_espn import ESPNF1
from .f1_circuit import circuit_map
from .f1_map import (MAP_PLAYBACK_DELAY, MAP_SAMPLE_WINDOW, car_position, demo_snapshot, finite,
                     geometry_from_lap, location_samples, map_snapshot)

JOLPICA = 'https://api.jolpi.ca/ergast/f1/'
OPENF1 = 'https://api.openf1.org/'
LIVE_INTERVAL = 15
LIVE_MAX_AGE = 90
MAX_RESPONSE = 8_000_000
DEFAULT_F1 = {
    'rotation_seconds': 18, 'refresh_seconds': 900, 'broadcast_delay': 0,
    'live_sessions': ['race', 'sprint', 'qualifying'],
    'exclusive': False, 'show_results': True, 'show_standings': True,
    'show_countdown': True, 'show_circuit': True, 'show_live_map': True, 'alerts': True,
    'favorite_teams': [], 'replay': False, 'espn_fallback': False,
}
SESSION_WINDOWS = {'race': 4 * 3600, 'sprint': 2 * 3600, 'qualifying': 3 * 3600, 'practice': 2 * 3600}


def fetch_json(url, *, headers=None, data=None):
    request = Request(url, headers={'User-Agent': 'UniversalLEDScoreboard/0.10',
                                    'Accept': 'application/json', **(headers or {})}, data=data)
    with urlopen(request, timeout=8) as response:
        payload = response.read(MAX_RESPONSE + 1)
    if len(payload) > MAX_RESPONSE:
        raise ValueError('F1 response too large')
    return json.loads(payload)


class Jolpica:
    def __init__(self, fetch=fetch_json):
        self.fetch = fetch

    def get(self, endpoint):
        return self.fetch(JOLPICA + endpoint + '?limit=100')

    def calendar(self, now):
        year = datetime.fromtimestamp(now, UTC).year
        current = schedule(self.get(f'{year}/races/'))
        if not any(s.starts > now for s in current):
            try:
                current += schedule(self.get(f'{year+1}/races/'))
            except (OSError, ValueError, KeyError):
                pass  # Calendar may not yet have been published.
        return tuple(sorted(current, key=lambda session: session.starts))

    def tables(self, now):
        year = datetime.fromtimestamp(now, UTC).year
        return (standings(self.get(f'{year}/driverstandings/')),
                standings(self.get(f'{year}/constructorstandings/'), constructors=True),
                results(self.get(f'{year}/last/results/')))


class OpenF1:
    """Optional account-backed live adapter; credentials never enter settings JSON."""
    def __init__(self, fetch=fetch_json, clock=time.time, credentials=None):
        self.fetch, self.clock = fetch, clock
        self.credentials = credentials or (lambda: (os.getenv('ULS_OPENF1_USERNAME'),
                                                     os.getenv('ULS_OPENF1_PASSWORD')))
        self.token = None
        self.expires = 0
        self._authenticated_pair = None
        self.session = None
        self.drivers = []
        self.positions = {}
        self.laps = {}
        self.controls = []
        self.checked = None
        self.geometry = None
        self.map_next_attempt = 0
        self.map_attempts = set()
        self.map_error = None
        self._last_request = None

    def _pace(self):
        # Supporter API limits are 6 requests/s; keep headroom even at session
        # startup. Injected fixture providers do not incur sleeps.
        if self.fetch is fetch_json:
            if self._last_request is not None:
                time.sleep(max(0, 0.21 - (time.monotonic() - self._last_request)))
            self._last_request = time.monotonic()

    def available(self):
        return all(self.credentials())

    def authenticate(self):
        """Refresh a token when credentials change, even before token expiry."""
        now = self.clock()
        pair = tuple(self.credentials())
        if pair != self._authenticated_pair:
            self.token = None
            self.expires = 0
            self._authenticated_pair = None
        username, password = pair
        if not username or not password:
            raise ValueError('OpenF1 credentials not configured')
        if not self.token or now >= self.expires:
            self._pace()
            token = self.fetch(OPENF1 + 'token', headers={'Content-Type': 'application/x-www-form-urlencoded'},
                               data=urlencode({'username': username, 'password': password}).encode())
            access_token = token.get('access_token') if isinstance(token, dict) else None
            if not isinstance(access_token, str) or not access_token:
                raise ValueError('Invalid OpenF1 authentication response')
            expires = now + max(1, int(token['expires_in']) - 60)
            self.token = access_token
            self.expires = expires
            self._authenticated_pair = pair

    def get(self, endpoint, params):
        self.authenticate()
        # Relational filters use the documented date>value/date<value syntax.
        query = '&'.join(urlencode({key: value}).replace('%3E=', '>').replace('%3C=', '<')
                         if key.endswith(('>', '<')) else urlencode({key: value})
                         for key, value in params.items())
        from urllib.error import HTTPError
        try:
            self._pace()
            rows = self.fetch(OPENF1 + 'v1/' + endpoint + '?' + query,
                              headers={'Authorization': 'Bearer ' + self.token})
        except HTTPError as exc:
            if exc.code == 401:
                self.token = None
            raise
        if not isinstance(rows, list):
            raise ValueError('Invalid OpenF1 response')
        return rows

    def _location(self, start, end, driver=None):
        params = {'session_key': self.session_key,
                  'date>': datetime.fromtimestamp(start, UTC).isoformat(),
                  'date<': datetime.fromtimestamp(end, UTC).isoformat()}
        if driver is not None:
            params['driver_number'] = driver
        return location_samples(self.get('location', params), start, end)

    def _refresh_map(self, rows, now):
        # OpenF1's Cartesian origin is arbitrary: derive the shape in the
        # same session, never overlay positions on geographic coordinates.
        if self.geometry is None and now >= self.map_next_attempt:
            self.map_next_attempt = now + 45
            candidates = []
            for key, lap in self.laps.items():
                start = timestamp(lap.get('date_start'))
                duration = lap.get('lap_duration')
                if (key not in self.map_attempts and start is not None and finite(duration)
                        and 35 <= duration <= 240 and start+duration <= now-3
                        and not lap.get('is_pit_out_lap')):
                    candidates.append((duration, -start, key, start))
            if candidates:
                duration, _, key, start = min(candidates)
                self.map_attempts.add(key)
                locations = self._location(start, start+duration, key[0])
                self.geometry = geometry_from_lap(locations.get(key[0], ()), duration)
        if self.geometry is None:
            self.map_error = 'Waiting for a complete circuit trace'
            return None
        locations = self._location(now-MAP_SAMPLE_WINDOW, now)
        snapshot = map_snapshot(self.geometry, locations, rows)
        self.map_error = None if snapshot.cars else 'Waiting for car locations'
        return snapshot if snapshot.cars else None

    def refresh(self, session, *, include_map=False):
        now = self.clock()
        if self.session != session.key:
            choices = self.get('sessions', {'year': session.season})
            matches = [(abs(start-session.starts), row) for row in choices
                       if (start := timestamp(row.get('date_start'))) is not None
                       and abs(start-session.starts) <= 1800]
            if not matches:
                return None, None
            _, entry = min(matches, key=lambda item: item[0])
            session_key = entry['session_key']
            drivers = self.get('drivers', {'session_key': session_key})
            self.session, self.session_key, self.drivers = session.key, session_key, drivers
            self.positions, self.laps, self.controls = {}, {}, []
            self.geometry = None
            self.map_next_attempt = 0
            self.map_attempts.clear()
            self.map_error = None
            self.checked = None
        params = {'session_key': self.session_key}
        # Retain last known positions and completed laps across incremental refreshes.
        since = datetime.fromtimestamp((self.checked or session.starts) - 120, UTC).isoformat()
        pos_params = dict(params) if self.checked is None else {**params, 'date>': since}
        lap_params = dict(params) if self.checked is None else {**params, 'date_start>': since}
        positions = self.get('position', pos_params)
        laps = self.get('laps', lap_params)
        controls = self.get('race_control', params)
        stints = self.get('stints', params)
        intervals = self.get('intervals', {**params, 'date>': datetime.fromtimestamp(now-120, UTC).isoformat()}) if session.kind in ('race', 'sprint') else []
        for row in sorted(positions, key=lambda row: row.get('date', '')):
            driver = number(row.get('driver_number'))
            if driver and str(row.get('date', '')) >= str(self.positions.get(driver, {}).get('date', '')):
                self.positions[driver] = row
        for row in laps:
            key = (number(row.get('driver_number')), number(row.get('lap_number')))
            if all(key):
                self.laps[key] = row
        self.checked = now
        controls = sorted(controls, key=lambda row: row.get('date', ''))
        state, alert, phase = 'pregame', None, ''
        for row in controls:
            message = str(row.get('message', '')).upper()
            flag = str(row.get('flag') or '').upper()
            category = str(row.get('category', '')).upper()
            if row.get('qualifying_phase'):
                phase = 'Q' + str(row['qualifying_phase'])
            if category == 'SESSIONSTATUS':
                if 'STARTED' in message or 'RESUMED' in message:
                    state = 'live'
                elif 'FINISHED' in message or 'FINALISED' in message or 'FINALIZED' in message:
                    state = 'final'
            # A red flag/safety car is a live interruption, not a final.
            if session.kind in ('race', 'sprint') and flag == 'CHEQUERED' and str(row.get('scope', '')).upper() == 'TRACK':
                state = 'final'
            if flag in ('RED', 'GREEN', 'YELLOW', 'DOUBLE YELLOW', 'CHEQUERED'):
                alert = (str(row.get('date')), flag + ' FLAG', message)
            elif category == 'SAFETYCAR':
                alert = (str(row.get('date')), 'VIRTUAL SC' if 'VIRTUAL' in message else 'SAFETY CAR', message)
        race = session.kind in ('race', 'sprint')
        rows = live_rows(self.drivers, self.positions.values(), intervals, self.laps.values(),
                         sorted(stints, key=lambda row: number(row.get('stint_number'))), race=race)
        lap = max((number(row.get('lap_number')) for row in self.laps.values()), default=0)
        if state == 'pregame':
            return None, None  # Schedule alone never asserts LIVE.
        subtitle = (f'F1 LAP {lap}' if race else f'F1 {phase or session.label}') if state == 'live' else 'F1 FINAL'
        data = None
        if state == 'live' and include_map:
            try:
                data = self._refresh_map(rows, now)
            except Exception as exc:
                # Optional map data must not take down the live timing page.
                self.map_error = 'Location: ' + type(exc).__name__
        else:
            self.map_error = None
        return RacePage(session.key, state, session.event, subtitle, rows, tyre=race, map_data=data), alert


class F1Runtime:
    """Thread-safe native sport; fair rotation consumes immutable cached pages."""
    def __init__(self, settings_getter, *, calendar=None, live=None, espn=None, clock=time.time,
                 timezone_getter=lambda: 'UTC'):
        self.settings_getter = settings_getter
        self.calendar = calendar or Jolpica()
        self.live = live or OpenF1(clock=clock)
        self.espn = espn or ESPNF1(fetch_json)
        self.clock, self.timezone_getter = clock, timezone_getter
        self.lock = RLock()
        self.sessions = ()
        self.maps = {}
        self.drivers = self.teams = ()
        self.result = None
        self.history = deque(maxlen=32)
        self.live_page = None
        self.live_updated = None
        self.signal = None
        self.alert_until = 0
        self.last_alert = None
        self.alert_session = None
        self.last_success = None
        self.error = None
        self.live_error = None
        self.next_calendar = self.next_live = 0
        self.replay_started = None

    def options(self):
        return self.settings_getter().get('f1', DEFAULT_F1)

    def status(self):
        with self.lock:
            options = self.options()
            now = self.clock()
            page, _ = self._snapshot(now=now, options=options)
            if not options['show_live_map']:
                map_status = 'Disabled'
            elif not self.settings_getter().get('sports', {}).get('f1', {}).get('enabled'):
                map_status = 'F1 disabled'
            elif page is None or page.status != 'live':
                map_status = 'No live session'
            elif page.demo:
                map_status = 'DEMO circuit' if page.map_data and page.map_data.cars else 'Waiting for demo circuit'
            elif page.source == 'ESPN':
                map_status = 'ESPN timing only (no car locations)'
            elif page.map_data:
                target = now-options['broadcast_delay']-MAP_PLAYBACK_DELAY
                count = sum(car_position(car.samples,target) is not None for car in page.map_data.cars)
                map_status = f'{count} tracked cars' if count else 'Waiting for fresh locations'
            else:
                error = getattr(self.live,'map_error',None)
                map_status = error if isinstance(error,str) else 'Waiting for circuit trace'
            return {'state': 'error' if self.error else 'running' if self.last_success is not None else 'starting',
                    'games': len(self.sessions), 'last_success': self.last_success,
                    'error': self.error or self.live_error,
                    'live_configured': self.live.available(), 'map_status': map_status,
                    'live_source': ('DEMO' if page.demo else page.source or 'OpenF1') if page else 'None'}

    def refresh_once(self):
        now = self.clock()
        options = self.options()
        if not self.settings_getter().get('sports', {}).get('f1', {}).get('enabled'):
            with self.lock:
                self.replay_started = None
                self.history.clear()
                self.live_page = self.signal = None
                self.live_updated = None
                self.last_alert = self.alert_session = None
                self.alert_until = 0
                self.next_calendar = self.next_live = 0
            return 1
        if options['replay']:
            with self.lock:
                if self.replay_started is None:
                    self.replay_started = now
                    self.last_alert = self.signal = None
                    self.history.clear()
                    self.live_page = self.live_updated = None
                    self.alert_session = None
                    self.alert_until = 0
                self.last_success = now
                self.error = self.live_error = None
            return 1
        with self.lock:
            if self.replay_started is not None:
                self.next_calendar = self.next_live = 0
                self.alert_session = self.last_alert = None
                self.alert_until = 0
            self.replay_started = None
        if now >= self.next_calendar:
            self.next_calendar = now + options['refresh_seconds']
            try:
                sessions = self.calendar.calendar(now)
                maps = {session.key: circuit_map(session.latitude, session.longitude) for session in sessions}
                with self.lock:
                    self.sessions = sessions or self.sessions
                    self.maps.update(maps)
                    self.last_success = now
                drivers, teams, result = self.calendar.tables(now)
                with self.lock:
                    self.drivers, self.teams, self.result = drivers, teams, result
                    self.error = None
            except Exception as exc:
                with self.lock:
                    self.error = 'F1 calendar: ' + type(exc).__name__
                self.next_calendar = now + 60
        if now >= self.next_live:
            self.next_live = now + LIVE_INTERVAL
            with self.lock:
                candidates = [s for s in self.sessions if s.kind in options['live_sessions']
                              and s.starts <= now <= s.starts + SESSION_WINDOWS[s.kind]]
            session = max(candidates, key=lambda s: s.starts, default=None)
            if session is None:
                with self.lock:
                    self.live_error = None
                    self.history.append((now, None, None))
                return 1
            page = signal = None
            error = None
            failed = False
            openf1_available = self.live.available()
            # Preserve the full timing/map provider when available. Only fall
            # back after a missing snapshot or error, not a confirmed final.
            if openf1_available:
                try:
                    page, signal = self.live.refresh(session, include_map=options['show_live_map'])
                except Exception as exc:
                    error = 'OpenF1: ' + type(exc).__name__
                    failed = True
            else:
                error = 'Live timing requires OpenF1 credentials'
            if page is None and options.get('espn_fallback'):
                try:
                    page, signal = self.espn.refresh(session, include_map=False)
                    error = None if page is not None else 'ESPN: no confirmed session classification'
                    failed = False
                except Exception as exc:
                    error = 'ESPN: ' + type(exc).__name__
                    failed = True
            with self.lock:
                self.live_error = error
                if not failed:
                    self.history.append((now, page, signal))
                if failed:
                    self.next_live = now + 60
        return 1

    def run(self, stop):
        while not stop.is_set():
            try:
                delay = self.refresh_once()
            except Exception as exc:
                with self.lock:
                    self.error = 'F1 worker: ' + type(exc).__name__
                delay = 60
            stop.wait(delay)

    def _replay(self, now, options):
        """Explicit, deterministic synthetic session; no network or fake live data."""
        if self.replay_started is None:
            return None, None
        elapsed = int(max(0, now - self.replay_started))
        t = elapsed % 180
        cycle = self.replay_started + elapsed // 180 * 180
        base = (DriverRow(1, 'ALP', 'LEAD', (55, 155, 255), 'BLUE', 'M'),
                DriverRow(2, 'BRV', '+1.72', (255, 98, 50), 'ORANGE', 'S'),
                DriverRow(3, 'CHR', '+4.28', (235, 65, 65), 'RED', 'M'),
                DriverRow(4, 'DLT', '+8.11', (65, 215, 180), 'GREEN', 'H'),
                DriverRow(5, 'ECH', '+12.3', (210, 210, 210), 'WHITE', 'H'))
        status, signal, title = 'live', None, f'LAP {1+t//3}'
        if 40 <= t < 50:
            signal = (f'{cycle}:sc', 'SAFETY CAR', 'DEMO SESSION')
        elif 70 <= t < 80:
            signal = (f'{cycle}:red', 'RED FLAG', 'DEMO SESSION')
        elif 140 <= t < 160:
            status, title = 'final', 'RACE FINAL'
        elif t >= 160:
            return None, None
        if t >= 25:
            base = (replace(base[1], position=1, detail='LEAD'), replace(base[0], position=2, detail='+0.65'), *base[2:])
        data = demo_snapshot(base, now, self.replay_started) if status == 'live' and options['show_live_map'] else None
        return RacePage('demo-race', status, 'DEMO GP', title, base, tyre=True, demo=True, map_data=data), signal

    def _snapshot(self, *, now=None, options=None):
        # Callers that test map eligibility must use exactly the same clock
        # sample that timestamps the synthetic locations. A second time.time()
        # read can advance by microseconds and make every demo car "future".
        now = self.clock() if now is None else now
        options = self.options() if options is None else options
        if options['replay']:
            return self._replay(now, options)
        # Delay all displayed live snapshots, including flags and final states.
        target = now - options['broadcast_delay']
        while self.history and self.history[0][0] <= target:
            self.live_updated, self.live_page, signal = self.history.popleft()
            self.signal = signal
        if self.live_updated is None or target - self.live_updated > LIVE_MAX_AGE:
            return None, None
        if self.live_page and self.live_page.source == 'ESPN' and not options.get('espn_fallback'):
            return None, None
        return self.live_page, self.signal

    def rotation_games(self):
        with self.lock:
            options = self.options()
            now = self.clock()
            page, _ = self._snapshot(now=now, options=options)
            if page is not None and page.status == 'live':
                target = now if page.demo else now-options['broadcast_delay']-MAP_PLAYBACK_DELAY
                if (options['show_live_map'] and page.map_data and
                        any(car_position(car.samples,target) is not None for car in page.map_data.cars)):
                    # Separate fair rotation slot; never shorten the timing
                    # leaderboard's configured appearance.
                    return (page, replace(page, game_id=page.game_id+':map', rows=(),
                                          map_view=True, track=page.map_data.path))
                return (page,)
            if options['replay']:
                if page:
                    return (page,)
                return (RacePage('demo-countdown', 'pregame', 'DEMO GP', 'DEMO NEXT',
                                 starts=now+20, demo=True),)
            pages = []
            if page and page.status == 'final':
                pages.append(page)
            next_session = next((s for s in self.sessions if s.starts > now and s.kind in options['live_sessions']), None)
            if next_session:
                if options['show_countdown']:
                    pages.append(RacePage('next:'+next_session.key, 'pregame', next_session.event,
                                          'F1 '+next_session.label, starts=next_session.starts))
                if options['show_circuit']:
                    geometry = self.maps.get(next_session.key) or {}
                    pages.append(RacePage('circuit:'+next_session.key, 'pregame', next_session.circuit,
                                          'NEXT CIRCUIT', track=tuple(tuple(p) for p in geometry.get('path', ())),
                                          length_m=geometry.get('metres')))
            if options['show_standings']:
                if self.drivers:
                    pages.append(RacePage('drivers', 'pregame', 'DRIVERS', 'F1 DRIVERS', self.drivers))
                if self.teams:
                    pages.append(RacePage('teams', 'pregame', 'CONSTRUCTORS', 'F1 CONSTRUCTORS', self.teams))
            if options['show_results'] and self.result and not any(p.game_id == self.result.game_id for p in pages):
                pages.append(self.result)
            return tuple(pages)

    def frame_for_game(self, game, *, elapsed=0):
        options = self.options()
        pages = max(1, (len(game.rows)+3)//4)
        now = self.clock()
        map_time = now if game.demo else now-options['broadcast_delay']-MAP_PLAYBACK_DELAY
        if game.demo and game.map_view and game.map_data and game.map_data.cars:
            map_time = game.map_data.cars[0].samples[0][0]
        return render_page(game, elapsed, now=now, map_time=map_time, timezone=self.timezone_getter(),
                           favorites=tuple(options['favorite_teams']),
                           page_seconds=options['rotation_seconds']/pages)

    def alert_frame(self):
        with self.lock:
            if not self.options()['alerts']:
                self.alert_session = self.last_alert = None
                self.alert_until = 0
                return None
            page, signal = self._snapshot()
            if page is None:
                self.alert_session = None
                self.last_alert = None
                self.alert_until = 0
                return None
            if self.alert_session != page.game_id:
                self.alert_session = page.game_id
                self.last_alert = signal[0] if signal else None
                self.alert_until = 0
                if not page.demo:
                    return None
            if not signal:
                return None
            now = self.clock()
            if signal[0] != self.last_alert:
                self.last_alert = signal[0]
                event_time = timestamp(signal[0]) if not page.demo else None
                if not page.demo and (event_time is None or now - self.options()['broadcast_delay'] - event_time > LIVE_MAX_AGE):
                    self.alert_until = 0
                    return None
                self.alert_until = now + 4
            if now < self.alert_until:
                return render_alert(signal[1], signal[2], demo=page.demo)
        return None

    def has_games(self):
        return bool(self.rotation_games())

    def has_live_games(self):
        return any(page.status == 'live' for page in self.rotation_games())

    def game(self):
        return next(iter(self.rotation_games()), None)

    def frame(self):
        page = self.game()
        return self.frame_for_game(page) if page else render_page(RacePage('empty','pregame','WAITING','F1 DATA'))
