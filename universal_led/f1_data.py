"""Normalized motorsport data. No network access in the renderer."""
from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite

UTC = timezone.utc
SESSION_TYPES = (
    ('FirstPractice', 'FP1', 'practice'),
    ('SecondPractice', 'FP2', 'practice'),
    ('ThirdPractice', 'FP3', 'practice'),
    ('SprintQualifying', 'SPRINT QUAL', 'qualifying'),
    ('Sprint', 'SPRINT', 'sprint'),
    ('Qualifying', 'QUALIFYING', 'qualifying'),
)


def timestamp(value):
    try:
        dt = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return dt.astimezone(UTC).timestamp() if dt.tzinfo is not None else None
    except (ValueError, TypeError, OverflowError):
        return None


def number(value, default=0):
    try:
        return int(value)
    except (ValueError, TypeError, OverflowError):
        return default


def gap(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value):
        return f'+{value:.2f}' if value else 'LEAD'
    return str(value or '-').upper()[:8]


@dataclass(frozen=True)
class Session:
    key: str
    event: str
    circuit: str
    label: str
    kind: str
    starts: float
    season: int
    round: int
    latitude: float | None = None
    longitude: float | None = None


@dataclass(frozen=True)
class DriverRow:
    position: int
    code: str
    detail: str
    color: tuple = (225, 225, 225)
    team: str = ''
    tyre: str = ''
    driver_number: int = 0


@dataclass(frozen=True)
class RacePage:
    game_id: str
    status: str
    title: str
    subtitle: str = ''
    rows: tuple = ()
    starts: float | None = None
    tyre: bool = False
    demo: bool = False
    league: str = 'F1'
    track: tuple = ()
    length_m: int | None = None
    map_data: object | None = None
    map_view: bool = False
    source: str = ''

    @property
    def away(self):
        return 'F1'

    @property
    def home(self):
        return self.title


def races(payload):
    return payload['MRData']['RaceTable']['Races']


def schedule(payload):
    result = []
    for race in races(payload):
        season, round_ = number(race.get('season')), number(race.get('round'))
        circuit = race.get('Circuit', {}).get('circuitName', '')
        name = race.get('raceName', 'Grand Prix')
        location = race.get('Circuit', {}).get('Location', {})
        try:
            latitude, longitude = float(location['lat']), float(location['long'])
        except (ValueError, TypeError, KeyError):
            latitude = longitude = None
        for field, label, kind in (*SESSION_TYPES, ('Race', 'RACE', 'race')):
            entry = race if field == 'Race' else race.get(field, {})
            if not entry.get('date') or not entry.get('time'):
                continue  # A TBD start time is not midnight.
            start = timestamp(f"{entry['date']}T{entry['time']}")
            if start is not None and season > 0 and round_ > 0:
                result.append(Session(f'{season}:{round_}:{field}', name, circuit, label,
                                      kind, start, season, round_, latitude, longitude))
    return tuple(sorted(result, key=lambda item: item.starts))


def standings(payload, *, constructors=False):
    lists = payload['MRData']['StandingsTable']['StandingsLists']
    rows = []
    for entry in (lists[0].get('ConstructorStandings' if constructors else 'DriverStandings', [])
                  if lists else []):
        driver = entry.get('Driver', {})
        team = entry.get('Constructor', {}) if constructors else next(iter(entry.get('Constructors', [])), {})
        code = (team.get('name', '') if constructors else driver.get('code') or driver.get('familyName', ''))
        position = number(entry.get('position'))
        if position > 0 and code:
            rows.append(DriverRow(position, str(code).upper(), str(entry.get('points', '-')),
                                  team=str(team.get('constructorId', ''))))
    return tuple(sorted(rows, key=lambda row: row.position))


def results(payload):
    entries = races(payload)
    if not entries:
        return None
    race = entries[-1]
    rows = []
    for item in race.get('Results', ()):
        driver, team = item.get('Driver', {}), item.get('Constructor', {})
        pos = number(item.get('position'))
        if pos > 0:
            rows.append(DriverRow(pos, driver.get('code') or driver.get('familyName', '?'),
                                  str(item.get('Time', {}).get('time') or item.get('status', '-')),
                                  team=team.get('constructorId', '')))
    if not rows:
        return None
    return RacePage(f"{race['season']}:{race['round']}:Race", 'final',
                    race.get('raceName', 'RACE RESULT'), 'RESULT', tuple(rows))


def team_color(value):
    try:
        value = str(value).lstrip('#')
        if len(value) == 6:
            return tuple(int(value[i:i+2], 16) for i in (0, 2, 4))
    except ValueError:
        pass
    return (225, 225, 225)


def latest_by_driver(items):
    result = {}
    for row in sorted(items, key=lambda row: str(row.get('date') or row.get('date_start') or '')):
        driver = number(row.get('driver_number'))
        if driver:
            result[driver] = row
    return result


def live_rows(drivers, positions, intervals, laps, stints, *, race=True):
    """Position and gap are provider observations, not estimates."""
    by_driver = latest_by_driver(drivers)
    gaps = latest_by_driver(intervals)
    tyres = latest_by_driver(stints)
    best = {}
    for lap in laps:
        driver = number(lap.get('driver_number'))
        seconds = lap.get('lap_duration')
        if isinstance(seconds, (int, float)) and not isinstance(seconds, bool) and isfinite(seconds) and seconds > 0:
            best[driver] = min(best.get(driver, seconds), seconds)
    rows = []
    position_rows = latest_by_driver(positions)
    if not race and best:
        # Practice/qualifying may omit running-order observations; best timed
        # laps define the rank for the currently collected session.
        if not position_rows:
            position_rows = {driver: {'position': rank} for rank, (driver, _) in
                             enumerate(sorted(best.items(), key=lambda item: item[1]), 1)}
    for driver, entry in position_rows.items():
        pos = number(entry.get('position'))
        if pos <= 0:
            continue
        profile = by_driver.get(driver, {})
        detail = gap(gaps.get(driver, {}).get('gap_to_leader')) if race else (
            f'{best[driver]:.3f}' if driver in best else '-')
        if race and pos == 1:
            detail = 'LEAD'
        rows.append(DriverRow(pos, profile.get('name_acronym') or str(driver),
                              detail, team_color(profile.get('team_colour')),
                              profile.get('team_name', ''),
                              str(tyres.get(driver, {}).get('compound') or '')[:1],
                              driver))
    return tuple(sorted(rows, key=lambda row: row.position))
