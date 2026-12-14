"""Offline, timezone-aware physical matrix brightness policy.

Solar mode uses the NOAA fractional-year solar-position approximation
(https://gml.noaa.gov/grad/solcalc/solareqns.PDF) with the standard
sunrise/sunset zenith (90.833 degrees), including polar day and night.
No provider requests or GPIO are required to evaluate a schedule.
"""
from __future__ import annotations

from datetime import datetime, timezone
import calendar
import math
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_SCHEDULE = {
    'mode': 'off',
    'night_brightness': 10,
    'dim_at': '22:00',
    'restore_at': '07:00',
    'timezone': 'America/New_York',
    'latitude': None,
    'longitude': None,
    'weather_location': '',
    'location_label': '',
}


def validate_schedule(value, daytime):
    if not isinstance(value, dict) or set(value) - set(DEFAULT_SCHEDULE):
        raise ValueError('Invalid brightness schedule fields')
    result = {**DEFAULT_SCHEDULE, **value}
    if result['mode'] not in ('off', 'fixed', 'solar'):
        raise ValueError('Brightness schedule mode must be off, fixed or solar')
    night = result['night_brightness']
    if type(night) is not int or not 1 <= night <= 100:
        raise ValueError('Night brightness must be an integer from 1 to 100')
    if result['mode'] != 'off' and night > daytime:
        raise ValueError('Night brightness cannot exceed normal brightness')
    for name in ('dim_at', 'restore_at'):
        value = result[name]
        if not isinstance(value, str) or not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', value):
            raise ValueError('Schedule times must use HH:MM (24-hour)')
    if result['mode'] == 'fixed' and result['dim_at'] == result['restore_at']:
        raise ValueError('Dim and restore times must be different')
    tz = result['timezone']
    if not isinstance(tz, str) or not tz or len(tz) > 100:
        raise ValueError('Invalid brightness schedule timezone')
    try:
        ZoneInfo(tz)
    except (ValueError, ZoneInfoNotFoundError, OSError) as exc:
        raise ValueError('Unknown brightness schedule timezone') from exc
    for name, limit in (('latitude', 90), ('longitude', 180)):
        number = result[name]
        if number is None and result['mode'] != 'solar':
            continue
        if type(number) not in (int, float) or not -limit <= number <= limit:
            raise ValueError(f'{name.capitalize()} must be between {-limit} and {limit} for solar scheduling')
    for name, limit in (('weather_location', 120), ('location_label', 200)):
        if not isinstance(result[name], str) or len(result[name]) > limit:
            raise ValueError('Invalid saved weather location')
    return result


def solar_elevation(instant, latitude, longitude):
    """Approximate apparent day/night boundary using the fractional-year formula.

    UTC fractional day avoids timezone/DST discontinuities. Longitude is
    east-positive. The small timing approximation is appropriate for lighting,
    not navigation or precise astronomical event prediction.
    """
    utc = instant.astimezone(timezone.utc)
    minutes = utc.hour * 60 + utc.minute + utc.second / 60
    days = 366 if calendar.isleap(utc.year) else 365
    gamma = 2 * math.pi / days * (utc.timetuple().tm_yday - 1 + (minutes / 60 - 12) / 24)
    equation = 229.18 * (0.000075 + 0.001868*math.cos(gamma) - 0.032077*math.sin(gamma)
                         - 0.014615*math.cos(2*gamma) - 0.040849*math.sin(2*gamma))
    decl = (0.006918 - 0.399912*math.cos(gamma) + 0.070257*math.sin(gamma)
            - 0.006758*math.cos(2*gamma) + 0.000907*math.sin(2*gamma)
            - 0.002697*math.cos(3*gamma) + 0.00148*math.sin(3*gamma))
    solar_minutes = (minutes + equation + 4 * longitude) % 1440
    hour_angle = math.radians(solar_minutes / 4 - 180)
    lat = math.radians(latitude)
    sin_elevation = math.sin(lat)*math.sin(decl) + math.cos(lat)*math.cos(decl)*math.cos(hour_angle)
    return math.degrees(math.asin(max(-1, min(1, sin_elevation))))


def evaluate(daytime, schedule, instant):
    """Return brightness and phase at an aware instant; same logic for preview and hardware."""
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError('Brightness evaluation requires a timezone-aware time')
    mode = schedule['mode']
    if mode == 'off':
        return {'brightness': daytime, 'phase': 'manual'}
    if mode == 'fixed':
        local = instant.astimezone(ZoneInfo(schedule['timezone']))
        now = local.strftime('%H:%M')
        start, end = schedule['dim_at'], schedule['restore_at']
        night = start <= now < end if start < end else now >= start or now < end
    else:
        night = solar_elevation(instant, schedule['latitude'], schedule['longitude']) < -0.833
    return {'brightness': schedule['night_brightness'] if night else daytime,
            'phase': 'night' if night else 'day'}


def preview(settings, at=None):
    """Preview the saved or proposed schedule at now or a chosen local wall time."""
    from .matrix_settings import validate_matrix_settings
    settings = validate_matrix_settings(settings)
    schedule = settings['brightness_schedule']
    tz = ZoneInfo(schedule['timezone'])
    if at is None or at == '':
        instant = datetime.now(timezone.utc)
    else:
        if not isinstance(at, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}', at):
            raise ValueError('Preview time must be a local date and time')
        instant = datetime.fromisoformat(at).replace(tzinfo=tz)
        if not 1900 <= instant.year <= 9998:
            raise ValueError('Preview year must be between 1900 and 9998')
        # Reject nonexistent spring-forward wall times rather than guessing.
        if instant.astimezone(timezone.utc).astimezone(tz).replace(tzinfo=None) != instant.replace(tzinfo=None):
            raise ValueError('Preview time does not exist in this timezone')
    result = evaluate(settings['brightness'], schedule, instant)
    local = instant.astimezone(tz)
    return {**result, 'mode': schedule['mode'], 'timezone': schedule['timezone'],
            'local_time': local.isoformat(timespec='minutes'), 'matrix_enabled': settings['enabled'],
            'weather_location': schedule['weather_location'], 'location_label': schedule['location_label']}


class BrightnessController:
    """Apply only transitions; caller redraws the currently visible content."""
    def __init__(self, daytime, schedule, instant, override=None):
        self.daytime = daytime
        self.schedule = schedule
        self.current = self._desired(instant, override)

    def _desired(self, instant, override):
        if type(override) is int and 1 <= override <= 100:
            return override
        return evaluate(self.daytime, self.schedule, instant)['brightness']

    def update(self, matrix, instant, override=None):
        desired = self._desired(instant, override)
        if desired == self.current:
            return False
        matrix.brightness = desired
        self.current = desired
        return True


def lookup_weather_location(directory, *, get_json=None):
    """Resolve the saved weather location once, on explicit operator request."""
    from .time_weather_settings import load_time_weather
    from .weather_feed import _get_json
    from urllib.parse import urlencode

    config = load_time_weather(directory)
    location = config['location'].strip()
    if not location:
        raise ValueError('Set a weather ZIP code or location under Display first')
    get_json = get_json or _get_json
    response = get_json('https://geocoding-api.open-meteo.com/v1/search?' +
                        urlencode({'name': location, 'count': 1, 'language': 'en', 'format': 'json'}))
    places = response.get('results') or []
    if not places:
        raise ValueError('Weather ZIP code or location not found; check the saved Weather settings')
    place = places[0]
    result = validate_schedule({'mode': 'solar', 'latitude': place.get('latitude'),
                                'longitude': place.get('longitude'),
                                'timezone': place.get('timezone') or config['timezone']}, 40)
    label = ', '.join(str(place[key]) for key in ('name', 'admin1', 'country') if place.get(key))
    return {'latitude': result['latitude'], 'longitude': result['longitude'],
            'timezone': result['timezone'], 'weather_location': location, 'location_label': label}


def prepare_settings(directory, settings, *, lookup=None):
    """Resolve the configured weather ZIP and validate the resulting settings.

    Reuse cached coordinates from persisted matrix settings only when the
    weather location still matches. Ignore client-supplied solar coordinates.
    """
    from pathlib import Path
    from .matrix_settings import load_matrix_settings, validate_matrix_settings
    from .time_weather_settings import load_time_weather

    if not isinstance(settings, dict):
        raise ValueError('Matrix settings must be an object')
    requested = settings.get('brightness_schedule', {})
    if not isinstance(requested, dict):
        raise ValueError('Invalid brightness schedule fields')
    if requested.get('mode') != 'solar':
        return validate_matrix_settings(settings)
    # Validate all user-set fields before making any network request.
    preliminary = validate_matrix_settings({**settings, 'brightness_schedule': {
        **requested, 'latitude': 0, 'longitude': 0,
        'timezone': DEFAULT_SCHEDULE['timezone'],
        'weather_location': '', 'location_label': '',
    }})
    config = load_time_weather(directory)
    location = config['location'].strip()
    if not location:
        raise ValueError('Set a weather ZIP code or location under Display first')
    try:
        saved = load_matrix_settings(Path(directory)/'matrix.json')['brightness_schedule']
    except (OSError, ValueError):
        saved = {}
    if (saved.get('weather_location') == location
            and saved.get('latitude') is not None and saved.get('longitude') is not None):
        resolved = {name: saved[name] for name in ('latitude', 'longitude', 'timezone',
                    'weather_location', 'location_label')}
    else:
        lookup = lookup or lookup_weather_location
        try:
            resolved = lookup(directory)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
            raise ValueError('Unable to resolve saved weather location: ' + str(exc)) from exc
        if resolved['weather_location'] != location:
            raise ValueError('Weather location changed; retry the brightness settings')
    preliminary['brightness_schedule'].update(resolved)
    return validate_matrix_settings(preliminary)
