"""Native NASCAR Cup sport. ESPN access is keyless, unofficial and experimental live.

All network work is confined to the background worker; no artificial positions
or race-control flags are used on a real race page.
"""
from collections import deque
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from math import cos, sin, pi
from threading import RLock
import time

from .f1_data import DriverRow, RacePage, UTC, number, timestamp
from .f1_map import CarTrace, MapData, point_along
from .f1_runtime import fetch_json
from .f1_screen import render_page, render_alert

SCOREBOARD = 'https://site.api.espn.com/apis/site/v2/sports/racing/nascar-premier/scoreboard'
STANDINGS = 'https://site.api.espn.com/apis/v2/sports/racing/nascar-premier/standings'
LIVE_INTERVAL = 15
LIVE_MAX_AGE = 90
WINDOW = 8 * 3600
DEFAULT_NASCAR = {
    'rotation_seconds': 24, 'refresh_seconds': 900, 'broadcast_delay': 0,
    'favorite_teams': [], 'show_countdown': True, 'show_standings': True,
    'show_results': True, 'experimental_live': True, 'replay': False,
    'show_demo_map': True,
}


@dataclass(frozen=True)
class CupRace:
    key: str
    name: str
    starts: float
    status: str = 'pregame'
    rows: tuple = ()
    lap: int = 0
    seed: bool = False


# Manually recorded published start times, only while ESPN has no 2027 events.
# Source: NASCAR's 2026-12-10 Speedweeks schedule. Never treated as live.
SEED_2027 = (
    CupRace('seed:clash', 'DAYTONA CLASH', timestamp('2027-02-14T01:00:00Z'), seed=True),
    CupRace('seed:daytona', 'DAYTONA 500', timestamp('2027-02-21T19:30:00Z'), seed=True),
)


def _driver_row(position, athlete, detail=''):
    full = athlete.get('displayName') or athlete.get('fullName') or athlete.get('name')
    short = athlete.get('shortName') or full
    if not isinstance(short, str) or not short.strip():
        return None
    # ESPN scoreboard has no car number, paint scheme, or live gaps.
    code = short.split()[-1].upper()[:6]
    return DriverRow(position, code, str(detail), team=str(full or short).upper())


def _ranked(competitors):
    rows = []
    for driver in competitors:
        if not isinstance(driver, dict):
            return ()
        if driver.get('order') is None:
            continue  # e.g. Daytona entrants who did not qualify
        position = number(driver['order'])
        row = _driver_row(position, driver.get('athlete') or {})
        if not row or not 1 <= position <= 60:
            return ()
        rows.append(row)
    rows.sort(key=lambda r: r.position)
    if len(rows) < 2 or [r.position for r in rows] != list(range(1, len(rows)+1)):
        return ()
    return tuple(rows)


def races(payload):
    result = {}
    for event in payload['events']:
        comps = event.get('competitions', [])
        if len(comps) != 1:
            continue
        comp = comps[0]
        key = str(comp.get('id') or '')
        name = event.get('shortName') or event.get('name')
        start = timestamp(comp.get('startDate') or comp.get('date') or event.get('date'))
        if not key or not isinstance(name, str) or not name.strip() or start is None:
            continue
        if comp.get('timeValid') is False:
            continue  # never show a precise countdown to an unknown start
        status = comp.get('status') or {}
        state = status.get('type') or {}
        phase = 'pregame'
        if state.get('state') == 'in' and state.get('completed') is False:
            phase = 'live'
        elif state.get('state') == 'post' and state.get('completed') is True and state.get('name') == 'STATUS_FINAL':
            phase = 'final'
        elif state.get('state') != 'pre':
            continue
        rows = _ranked(comp.get('competitors', [])) if phase != 'pregame' else ()
        lap = number(status.get('period'))
        result[key] = CupRace(key, name, start, phase, rows, lap if 0 < lap <= 1000 else 0)
    return tuple(sorted(result.values(), key=lambda r: r.starts))


def standings(payload, year):
    result = []
    for child in payload.get('children', []):
        table = child.get('standings') or {}
        if number(table.get('season')) != year:
            continue
        for entry in table.get('entries', []):
            stats = {s.get('name'): s for s in entry.get('stats', [])}
            rank = number(stats.get('rank', {}).get('value'))
            points = stats.get('championshipPts', {}).get('displayValue')
            if rank < 1 or not isinstance(points, str) or not points.strip():
                continue
            row = _driver_row(rank, entry.get('athlete') or {}, points)
            if row:
                result.append(row)
    result.sort(key=lambda r: r.position)
    return tuple(result) if result and len({r.position for r in result}) == len(result) else ()


class ESPNCup:
    def __init__(self, fetch=fetch_json):
        self.fetch = fetch

    def calendar(self, year):
        return races(self.fetch(SCOREBOARD + f'?dates={year}&limit=100'))

    def points(self, year):
        return standings(self.fetch(STANDINGS + f'?season={year}'), year)

    def live(self, event):
        # UTC and local race day can differ (e.g. an evening race).
        day = datetime.fromtimestamp(event.starts, UTC)
        days = (day - timedelta(days=1)).strftime('%Y%m%d') + '-' + (day + timedelta(days=1)).strftime('%Y%m%d')
        candidates = races(self.fetch(SCOREBOARD + '?dates=' + days + '&limit=100'))
        if event.seed:
            # Only match the specific named race, not another event on that day.
            phrase = 'CLASH' if event.key == 'seed:clash' else 'DAYTONA 500'
            matches = [r for r in candidates if phrase in r.name.upper() and abs(r.starts-event.starts) <= 3600]
        else:
            matches = [r for r in candidates if r.key == event.key]
        if len(matches) != 1:
            return None
        race = matches[0]
        if race.status not in ('live', 'final') or not race.rows:
            return None
        # Match the same scheduler identity if the temporary seed was used.
        return replace(race, key=event.key)


def _race_page(race):
    if race.status == 'live':
        title = f'CUP LAP {race.lap}' if race.lap else 'CUP LIVE ESPN'
    else:
        title = 'CUP FINAL'
    return RacePage(race.key, race.status, race.name, title, race.rows,
                    league='NASCAR', source='ESPN')


# Original illustrative oval, not Daytona's surveyed geometry.
OVAL = tuple((round(31.5+27*cos(i*pi/24)), round(17+8*sin(i*pi/24))) for i in range(49))


class NASCARRuntime:
    def __init__(self, settings_getter, *, provider=None, clock=time.time, timezone_getter=lambda: 'UTC'):
        self.settings_getter = settings_getter
        self.provider = provider or ESPNCup()
        self.clock = clock
        self.timezone_getter = timezone_getter
        self.lock = RLock()
        self.events = ()
        self.points = ()
        self.points_year = None
        self.result = None
        self.history = deque(maxlen=32)
        self.page = None
        self.updated = None
        self.last_success = None
        self.error = self.live_error = None
        self.next_calendar = self.next_live = 0
        self.demo_start = None
        self.finished_key = None
        self.last_demo_alert = None
        self.alert_until = 0

    def options(self):
        return self.settings_getter().get('nascar', DEFAULT_NASCAR)

    def enabled(self):
        return self.settings_getter().get('sports', {}).get('nascar', {}).get('enabled', False)

    def _clear_live(self):
        self.history.clear()
        self.page = self.updated = None
        self.finished_key = None

    def _calendar(self, now, options):
        year = datetime.fromtimestamp(now, UTC).year
        current = self.provider.calendar(year)
        records = list(current)
        if not any(r.status == 'final' and r.rows for r in current):
            try:
                records.extend(self.provider.calendar(year-1))
            except Exception:
                pass
        if not any(r.starts > now and r.status == 'pregame' for r in current):
            try:
                records.extend(self.provider.calendar(year+1))
            except Exception:
                pass
        # The known, published opening races bridge the offseason schedule gap.
        if not any(datetime.fromtimestamp(r.starts, UTC).year == 2027 for r in records):
            records.extend(r for r in SEED_2027 if r.starts + WINDOW >= now)
        final = max((r for r in records if r.status == 'final' and r.rows),
                    key=lambda r:r.starts, default=None)
        with self.lock:
            if records:
                self.events = tuple(sorted(records, key=lambda r:r.starts))
            # With a spoiler delay, a just-finished race must enter the
            # delayed snapshot buffer before becoming an idle results page.
            if final and (not options['experimental_live'] or not options['broadcast_delay'] or final.starts+WINDOW < now):
                self.result = _race_page(final)
            self.last_success = now
        points_year = datetime.fromtimestamp(final.starts, UTC).year if final else year
        points = self.provider.points(points_year)
        with self.lock:
            if points:
                self.points, self.points_year = points, points_year
            self.error = None

    def refresh_once(self):
        now, options = self.clock(), self.options()
        if not self.enabled():
            with self.lock:
                self._clear_live()
                self.demo_start = None
                self.last_demo_alert = None
                self.alert_until = 0
                self.next_calendar = self.next_live = 0
                self.error = self.live_error = None
            return 1
        if options['replay']:
            with self.lock:
                if self.demo_start is None:
                    self._clear_live()
                    self.demo_start = now
                    self.last_demo_alert = None
                    self.alert_until = 0
                self.last_success = now
                self.error = self.live_error = None
            return 1
        with self.lock:
            if self.demo_start is not None:
                self.demo_start = None
                self.last_demo_alert = None
                self.alert_until = 0
                self.next_calendar = self.next_live = 0
        if now >= self.next_calendar:
            self.next_calendar = now + options['refresh_seconds']
            try:
                self._calendar(now, options)
            except Exception as exc:
                with self.lock:
                    self.error = 'NASCAR schedule/points: ' + type(exc).__name__
                self.next_calendar = now + 60
        if now >= self.next_live:
            self.next_live = now + LIVE_INTERVAL
            with self.lock:
                candidates = [r for r in self.events if now >= r.starts and now <= r.starts+WINDOW]
            event = max(candidates, key=lambda r:r.starts, default=None)
            if not options['experimental_live'] or event is None:
                with self.lock:
                    self.history.append((now, None))
                    self.live_error = None
            elif event.key != self.finished_key:
                try:
                    race = self.provider.live(event)
                    page = _race_page(race) if race else None
                    with self.lock:
                        self.history.append((now, page))
                        self.last_success = now
                        self.live_error = None
                        if page and page.status == 'final':
                            self.finished_key = event.key
                except Exception as exc:
                    with self.lock:
                        self.live_error = 'ESPN NASCAR: ' + type(exc).__name__
                    self.next_live = now + 60
        return 1

    def run(self, stop):
        while not stop.is_set():
            try:
                delay = self.refresh_once()
            except Exception as exc:
                with self.lock:
                    self.error = 'NASCAR worker: ' + type(exc).__name__
                delay = 60
            stop.wait(delay)

    def _demo(self, now, options):
        if self.demo_start is None:
            return None
        elapsed = max(0, now-self.demo_start)
        t = int(elapsed) % 180
        if t >= 160:
            return None
        drivers = (
            DriverRow(1, '7', 'LEAD', (240, 60, 60)),
            DriverRow(2, '12', '+0.45', (235, 200, 50)),
            DriverRow(3, '24', '+1.32', (65, 150, 255)),
            DriverRow(4, '45', '+2.12', (65, 220, 145)),
            DriverRow(5, '99', '+3.8', (235, 235, 235)),
        )
        if t >= 25:
            drivers = (replace(drivers[1], position=1, detail='LEAD'),
                       replace(drivers[0], position=2, detail='+0.26'), *drivers[2:])
        phase = 'live' if t < 140 else 'final'
        data = None
        if phase == 'live' and options['show_demo_map']:
            # Slow under caution (40–55s); freeze at the red flag (70–80s).
            progress = min(t,40)+min(max(t-40,0),15)*0.3+min(max(t-55,0),15)+max(t-80,0)
            # Include sub-second progress for smooth observed-clock demo frames.
            if t < 70 or t >= 80:
                progress += (elapsed-int(elapsed))*(0.3 if 40 <= t < 55 else 1)
            data = MapData(OVAL, tuple(CarTrace(row, ((now, *point_along(OVAL, progress/14-i*0.085)),))
                                       for i,row in enumerate(drivers)))
        return RacePage('cup-demo', phase, 'DEMO CUP', f'CUP LAP {1+t//2}' if phase == 'live' else 'CUP FINAL',
                        drivers, demo=True, league='NASCAR', map_data=data)

    def _snapshot(self, now, options):
        if options['replay']:
            return self._demo(now, options)
        target = now-options['broadcast_delay']
        while self.history and self.history[0][0] <= target:
            self.updated, self.page = self.history.popleft()
            if options['experimental_live'] and self.page and self.page.status == 'final':
                self.result = self.page
        if not options['experimental_live'] or self.updated is None or self.updated > target or target-self.updated > LIVE_MAX_AGE:
            return None
        return self.page

    def rotation_games(self):
        with self.lock:
            if not self.enabled():
                return ()
            now, options = self.clock(), self.options()
            page = self._snapshot(now, options)
            if page is not None and page.status == 'live':
                if page.map_data:
                    return (page, replace(page, game_id=page.game_id+':map', rows=(),
                                          map_view=True, track=page.map_data.path))
                return (page,)
            if options['replay']:
                return (page,) if page else (RacePage('cup-demo-next','pregame','DEMO CUP','CUP NEXT',
                                                       starts=now+20,demo=True,league='NASCAR'),)
            pages = [page] if page else []
            upcoming = next((r for r in self.events if r.status == 'pregame' and r.starts > now), None)
            if options['show_countdown'] and upcoming:
                name = upcoming.name.removeprefix('NASCAR Cup Series at ')
                pages.append(RacePage('next:'+upcoming.key, 'pregame', name, 'NASCAR NEXT',
                                      starts=upcoming.starts, league='NASCAR'))
            if options['show_standings'] and self.points:
                pages.append(RacePage('cup-points','pregame','CUP POINTS', f'{self.points_year} CUP PTS',
                                      self.points, league='NASCAR'))
            if options['show_results'] and self.result and not any(p.game_id == self.result.game_id for p in pages):
                pages.append(self.result)
            return tuple(pages)

    def frame_for_game(self, game, *, elapsed=0):
        options = self.options()
        now = self.clock()
        map_time = game.map_data.cars[0].samples[0][0] if game.map_view and game.map_data and game.map_data.cars else now
        return render_page(game, elapsed, now=now, map_time=map_time, timezone=self.timezone_getter(),
                           favorites=tuple(options['favorite_teams']),
                           page_seconds=options['rotation_seconds']/max(1,(len(game.rows)+3)//4))

    def alert_frame(self):
        with self.lock:
            if not self.enabled() or not self.options()['replay'] or self.demo_start is None:
                return None
            now = self.clock()
            elapsed = max(0, now-self.demo_start)
            t, cycle = int(elapsed)%180, int(elapsed)//180
            flag = 'YELLOW FLAG' if 40 <= t < 55 else 'RED FLAG' if 70 <= t < 80 else None
            if not flag:
                return None
            if (cycle, flag) != self.last_demo_alert:
                self.last_demo_alert = (cycle, flag)
                self.alert_until = now+4
            return render_alert(flag, 'DEMO SESSION', demo=True, league='NASCAR') if now < self.alert_until else None

    def status(self):
        with self.lock:
            page = self._snapshot(self.clock(), self.options())
            return {'state':'error' if self.error else 'running' if self.last_success is not None else 'starting',
                    'games':len(self.events), 'last_success':self.last_success, 'error':self.error or self.live_error,
                    'live_source': 'DEMO' if page and page.demo else 'ESPN' if page else 'None',
                    'map_status':'DEMO oval' if page and page.map_data else 'No real car positions from ESPN'}

    def has_games(self):
        return bool(self.rotation_games())

    def has_live_games(self):
        return any(p.status == 'live' for p in self.rotation_games())

    def game(self):
        return next(iter(self.rotation_games()), None)

    def frame(self):
        page = self.game()
        return self.frame_for_game(page) if page else render_page(RacePage('cup-wait','pregame','WAITING','NASCAR DATA',league='NASCAR'))
