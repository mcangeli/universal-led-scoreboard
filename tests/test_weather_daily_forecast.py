import unittest
from datetime import date, datetime, timezone
from universal_led.weather_feed import ForecastDay, fetch_weather
from universal_led.weather_openweathermap import fetch_openweathermap
from universal_led.weather_screen import ForecastScreen


class DailyForecastTests(unittest.TestCase):
    def test_open_meteo_normalizes_the_next_three_days_and_renders(self):
        def get_json(url):
            if '/search?' in url:
                return {'results': [{'name': 'Test City', 'latitude': 35, 'longitude': -80}]}
            self.assertIn('forecast_days=4', url)
            return {
                'current': {'temperature_2m': 50, 'weather_code': 0},
                'daily': {
                    'time': ['2026-12-03', '2026-12-04', '2026-12-05', '2026-12-06'],
                    'temperature_2m_max': [58, 102, 46, 45],
                    'temperature_2m_min': [40, -10, 30, 31],
                    'weather_code': [0, 1, 61, 71],
                },
            }
        snapshot = fetch_weather('Test City', get_json=get_json)
        self.assertEqual((snapshot.high, snapshot.low), (58, 40))
        self.assertEqual(snapshot.forecast, (
            ForecastDay(date(2026, 12, 4), 102, -10, 1),
            ForecastDay(date(2026, 12, 5), 46, 30, 61),
            ForecastDay(date(2026, 12, 6), 45, 31, 71),
        ))
        frame = ForecastScreen(snapshot.forecast).render()
        self.assertEqual((frame.width, frame.height), (64, 32))
        for column in range(3):
            start = 21 * column
            self.assertIn((255, 176, 81), [pixel for row in frame.pixels[20:25]
                                          for pixel in row[start:start + 21]])
            self.assertIn((112, 182, 240), [pixel for row in frame.pixels[26:31]
                                          for pixel in row[start:start + 21]])

    def test_local_day_forecast_replaces_current_period_extremes(self):
        # UTC 01:00 is still the previous day at UTC-5.
        now=int(datetime(2026,10,16,1,tzinfo=timezone.utc).timestamp())
        previous=int(datetime(2026,10,15,19,tzinfo=timezone.utc).timestamp())
        same_day=int(datetime(2026,10,16,3,tzinfo=timezone.utc).timestamp())
        tomorrow=int(datetime(2026,10,16,8,tzinfo=timezone.utc).timestamp())
        def get_json(url):
            if '/forecast?' in url:
                return {'city':{'timezone':-18000},'list':[
                    {'dt':previous,'main':{'temp':70,'temp_min':62,'temp_max':83}},
                    {'dt':same_day,'main':{'temp':65,'temp_min':60,'temp_max':75}},
                    {'dt':tomorrow,'main':{'temp':80,'temp_min':40,'temp_max':99},
                     'weather':[{'id':803}]}]}
            return {'name':'Atlanta','dt':now,'timezone':-18000,
                    'main':{'temp':70,'temp_min':69,'temp_max':71},
                    'weather':[{'id':800}]}
        result=fetch_openweathermap('Atlanta','fahrenheit','key',get_json=get_json)
        self.assertEqual((result.temperature,result.high,result.low),(70,83,60))
        self.assertEqual(result.forecast, (ForecastDay(date(2026, 10, 16), 99, 40, 3),))

    def test_forecast_failure_preserves_current_conditions(self):
        def get_json(url):
            if '/forecast?' in url:
                raise OSError('forecast unavailable')
            return {'name':'Atlanta','dt':1792100000,
                    'main':{'temp':70,'temp_min':66,'temp_max':74},
                    'weather':[{'id':800}]}
        result=fetch_openweathermap('Atlanta','fahrenheit','key',get_json=get_json)
        self.assertEqual((result.temperature,result.high,result.low),(70,74,66))


if __name__=='__main__':
    unittest.main()
