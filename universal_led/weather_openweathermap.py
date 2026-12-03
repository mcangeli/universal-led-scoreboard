"""Optional OpenWeatherMap adapter with normalized weather snapshots."""
from urllib.parse import urlencode, parse_qsl
import re
from datetime import datetime, timezone, timedelta
from .weather_feed import ForecastDay, WeatherSnapshot, _get_json


_STATE_CODES = dict(zip(
    ('Alabama','Alaska','Arizona','Arkansas','California','Colorado','Connecticut','Delaware','Florida','Georgia','Hawaii','Idaho','Illinois','Indiana','Iowa','Kansas','Kentucky','Louisiana','Maine','Maryland','Massachusetts','Michigan','Minnesota','Mississippi','Missouri','Montana','Nebraska','Nevada','New Hampshire','New Jersey','New Mexico','New York','North Carolina','North Dakota','Ohio','Oklahoma','Oregon','Pennsylvania','Rhode Island','South Carolina','South Dakota','Tennessee','Texas','Utah','Vermont','Virginia','Washington','West Virginia','Wisconsin','Wyoming','District of Columbia'),
    ('AL','AK','AZ','AR','CA','CO','CT','DE','FL','GA','HI','ID','IL','IN','IA','KS','KY','LA','ME','MD','MA','MI','MN','MS','MO','MT','NE','NV','NH','NJ','NM','NY','NC','ND','OH','OK','OR','PA','RI','SC','SD','TN','TX','UT','VT','VA','WA','WV','WI','WY','DC')))


def fetch_openweathermap(location, unit='fahrenheit', api_key='', *, get_json=None):
    if not isinstance(location, str) or not location.strip():
        raise ValueError('Weather location is required')
    if unit not in ('fahrenheit', 'celsius'):
        raise ValueError('Invalid temperature unit')
    if not isinstance(api_key, str) or not api_key.strip():
        raise ValueError('OpenWeatherMap API key required')
    get_json = get_json or _get_json
    units = 'imperial' if unit == 'fahrenheit' else 'metric'
    query = location.strip()
    zip_match = re.fullmatch(r'(\d{5})(?:-\d{4})?(?:,\s*US)?', query, re.IGNORECASE)
    display_location = None
    if zip_match:
        zip_args = urlencode({'zip': zip_match.group(1) + ',US', 'appid': api_key.strip()})
        place = get_json('https://api.openweathermap.org/geo/1.0/zip?' + zip_args)
        display_location = str(place.get('name') or '').strip() or None
        args = urlencode({'lat': place['lat'], 'lon': place['lon'], 'appid': api_key.strip(), 'units': units})
    else:
        args = urlencode({'q': query, 'appid': api_key.strip(), 'units': units})
    data = get_json('https://api.openweathermap.org/data/2.5/weather?' + args)
    if zip_match:
        # Reverse geocoding supplies the state, which the ZIP endpoint omits.
        try:
            reverse_args = urlencode({'lat': place['lat'], 'lon': place['lon'], 'limit': 1, 'appid': api_key.strip()})
            matches = get_json('https://api.openweathermap.org/geo/1.0/reverse?' + reverse_args)
            if matches and isinstance(matches[0], dict):
                match = matches[0]
                city = str(match.get('name') or display_location or '').strip()
                state = str(match.get('state') or '').strip()
                state = _STATE_CODES.get(state, state)
                display_location = ', '.join(part for part in (city, state) if part)
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            pass
    main = data['main']
    high = float(main.get('temp_max', main['temp']))
    low = float(main.get('temp_min', main['temp']))
    # The free 5-day / 3-hour forecast is a better daily H/L estimate than
    # current-weather temp_min/temp_max. Group by the location's local day.
    outlook = []
    try:
        forecast_args = dict(parse_qsl(args))
        forecast = get_json('https://api.openweathermap.org/data/2.5/forecast?' + urlencode(forecast_args))
        offset = int(forecast.get('city', {}).get('timezone', data.get('timezone', 0)))
        local_zone = timezone(timedelta(seconds=offset))
        reference = int(data.get('dt') or datetime.now(timezone.utc).timestamp())
        today = datetime.fromtimestamp(reference, local_zone).date()
        periods_by_day = {}
        for entry in forecast.get('list', []):
            local_time = datetime.fromtimestamp(int(entry['dt']), local_zone)
            periods_by_day.setdefault(local_time.date(), []).append((local_time, entry))
        for days_ahead in range(4):
            day = today + timedelta(days=days_ahead)
            periods = periods_by_day.get(day, ())
            if not periods:
                continue
            day_high = max(float(entry['main'].get('temp_max', entry['main']['temp']))
                           for _, entry in periods)
            day_low = min(float(entry['main'].get('temp_min', entry['main']['temp']))
                          for _, entry in periods)
            if days_ahead == 0:
                high, low = day_high, day_low
                continue
            _, midday = min(periods, key=lambda period: abs(
                period[0].hour * 60 + period[0].minute - 12 * 60))
            if midday.get('weather'):
                outlook.append(ForecastDay(day, day_high, day_low, _condition_code(midday)))
    except (OSError, ValueError, KeyError, TypeError, IndexError, OverflowError):
        pass

    return WeatherSnapshot(
        location=display_location or str(data.get('name') or location.strip()),
        temperature=float(main['temp']),
        high=high,
        low=low,
        weather_code=_condition_code(data),
        observed_at=str(data.get('dt', '')),
        is_day=(int(data['sys']['sunrise']) <= int(data['dt']) < int(data['sys']['sunset'])
                if all(key in data.get('sys', {}) for key in ('sunrise', 'sunset')) and 'dt' in data
                else True),
        forecast=tuple(outlook))


def _condition_code(data):
    conditions = data.get('weather') or []
    code = int(conditions[0].get('id', 800)) if conditions else 800
    if 200 <= code < 300:
        wmo = 95
    elif 300 <= code < 600:
        wmo = 61
    elif 600 <= code < 700:
        wmo = 71
    elif 700 <= code < 800:
        wmo = 45
    elif code == 800:
        wmo = 0
    elif code == 801:
        wmo = 1
    elif code == 802:
        wmo = 2
    else:
        wmo = 3
    return wmo
