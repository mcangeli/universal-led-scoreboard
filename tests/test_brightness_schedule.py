"""Headless policy, persisted weather ZIP, and physical-worker integration."""
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

from universal_led.brightness_schedule import (
    BrightnessController, evaluate, lookup_weather_location, prepare_settings,
    preview, validate_schedule,
)
from universal_led.matrix_settings import load_matrix_settings, validate_matrix_settings
from universal_led.time_weather_settings import DEFAULT_TIME_WEATHER
from universal_led import matrix_worker
from universal_led.display import Framebuffer


def moment(value, zone='UTC'):
    return datetime.fromisoformat(value).replace(tzinfo=ZoneInfo(zone))


class BrightnessPolicyTests(unittest.TestCase):
    def test_old_settings_remain_manual_and_normal_brightness_is_unchanged(self):
        settings = validate_matrix_settings({'brightness': 5})
        self.assertEqual(evaluate(5, settings['brightness_schedule'], moment('2026-12-09T23:00')),
                         {'brightness': 5, 'phase': 'manual'})

    def test_overnight_inclusive_start_and_exclusive_end(self):
        schedule = validate_schedule({'mode': 'fixed', 'timezone':'America/New_York'}, 40)
        for time, expected in [('21:59', 40), ('22:00', 10), ('23:59', 10),
                               ('00:00', 10), ('06:59', 10), ('07:00', 40)]:
            self.assertEqual(evaluate(40, schedule, moment('2026-12-09T'+time, 'America/New_York'))['brightness'], expected)

    def test_same_day_window(self):
        schedule = validate_schedule({'mode':'fixed','dim_at':'09:00','restore_at':'17:00','timezone':'UTC'}, 40)
        for time, expected in [('08:59',40),('09:00',10),('16:59',10),('17:00',40)]:
            self.assertEqual(evaluate(40,schedule,moment('2026-12-09T'+time))['brightness'],expected)

    def test_fixed_timezone_follows_daylight_saving(self):
        schedule = validate_schedule({'mode':'fixed','timezone':'America/New_York'},40)
        # 22:00 ET is 03:00 UTC in winter and 02:00 UTC in summer.
        for day, time, expected in [('2026-01-15','02:59',40),('2026-01-15','03:00',10),
                                    ('2026-07-15','01:59',40),('2026-07-15','02:00',10)]:
            self.assertEqual(evaluate(40,schedule,moment(day+'T'+time))['brightness'],expected)

    def test_solar_local_seasons_and_polar_day_night(self):
        schedule = validate_schedule({'mode':'solar','latitude':33.75,'longitude':-84.39,
                                      'timezone':'America/New_York'},40)
        for day, time, expected in [('2026-06-21','12:00',40),('2026-06-21','20:00',40),
                                    ('2026-12-21','20:00',10),('2026-12-21','12:00',40),
                                    ('2026-06-21','00:00',10),('2026-12-21','00:00',10)]:
            self.assertEqual(evaluate(40,schedule,moment(day+'T'+time,'America/New_York'))['brightness'],expected)
        polar = validate_schedule({'mode':'solar','latitude':80,'longitude':0,'timezone':'UTC'},40)
        for time in ('00:00','12:00'):
            self.assertEqual(evaluate(40,polar,moment('2026-06-21T'+time))['brightness'],40)
            self.assertEqual(evaluate(40,polar,moment('2026-12-21T'+time))['brightness'],10)

    def test_solar_east_longitude_and_utc_date_rollover(self):
        schedule = validate_schedule({'mode':'solar','latitude':35.68,'longitude':139.69,
                                      'timezone':'Asia/Tokyo'}, 40)
        for local, expected in [('2026-06-21T12:00',40),('2026-06-21T00:00',10)]:
            when = moment(local,'Asia/Tokyo')
            self.assertEqual(evaluate(40,schedule,when.astimezone(timezone.utc))['brightness'],expected)

    def test_invalid_schedule_rejected(self):
        for invalid in ({'mode':'oops'},{'mode':'fixed','dim_at':'25:00'},
                        {'mode':'fixed','restore_at':'22:00'},
                        {'mode':'fixed','night_brightness':41},
                        {'night_brightness':0},{'night_brightness':True},
                        {'timezone':'No/Such_Zone'},{'mode':'solar'},
                        {'mode':'solar','latitude':float('nan'),'longitude':0},
                        {'mode':'solar','latitude':90,'longitude':181},
                        {'extra':'wrong'}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate_schedule(invalid,40)

    def test_preview_uses_proposed_values_and_rejects_nonexistent_wall_time(self):
        settings={'brightness':60,'brightness_schedule':{'mode':'fixed','night_brightness':8}}
        self.assertEqual(preview(settings,'2026-12-09T23:00')['brightness'],8)
        self.assertEqual(preview(settings,'2026-12-09T12:00')['brightness'],60)
        with self.assertRaises(ValueError):
            preview(settings,'2026-03-08T02:30')

    def test_driver_only_changes_brightness_on_transition(self):
        schedule=validate_schedule({'mode':'fixed','timezone':'UTC'},40)
        driver=Mock()
        controller=BrightnessController(40,schedule,moment('2026-12-09T22:00'))
        self.assertEqual(controller.current,10)  # Correct even on first boot overnight.
        self.assertFalse(controller.update(driver,moment('2026-12-09T23:00')))
        self.assertTrue(controller.update(driver,moment('2026-12-10T07:00')))
        self.assertEqual(driver.brightness,40)
        self.assertFalse(controller.update(driver,moment('2026-12-10T07:01')))
        self.assertTrue(controller.update(driver,moment('2026-12-10T22:00')))
        self.assertEqual(driver.brightness,10)


class WeatherZipTests(unittest.TestCase):
    def set_weather(self, root, location):
        (Path(root)/'time_weather.json').write_text(json.dumps({**DEFAULT_TIME_WEATHER,
                                                               'location':location}))

    def lookup(self, root):
        return lookup_weather_location(root,get_json=lambda url:{
            'results':[{'name':'Atlanta','admin1':'Georgia','country':'United States',
                        'latitude':33.75,'longitude':-84.39,'timezone':'America/New_York'}]})

    def test_saved_zip_resolves_and_is_persisted_then_works_offline(self):
        with TemporaryDirectory() as root:
            self.set_weather(root,'30303')
            requested={'brightness_schedule':{'mode':'solar','latitude':0,'longitude':0}}
            result=prepare_settings(root,requested,lookup=self.lookup)
            schedule=result['brightness_schedule']
            self.assertEqual(schedule['weather_location'],'30303')
            self.assertEqual(schedule['latitude'],33.75)
            self.assertEqual(schedule['longitude'],-84.39)
            self.assertIn('Atlanta',schedule['location_label'])
            path=Path(root)/'matrix.json'
            path.write_text(json.dumps(result))
            never=Mock(side_effect=AssertionError('must reuse saved coordinates'))
            self.assertEqual(prepare_settings(root,requested,lookup=never),result)
            self.assertEqual(load_matrix_settings(path),result)
            never.assert_not_called()

    def test_zip_change_requires_new_resolution(self):
        with TemporaryDirectory() as root:
            self.set_weather(root,'30303')
            settings={'brightness_schedule':{'mode':'solar'}}
            original=prepare_settings(root,settings,lookup=self.lookup)
            (Path(root)/'matrix.json').write_text(json.dumps(original))
            self.set_weather(root,'10001')
            lookup=Mock(return_value={'latitude':40.75,'longitude':-74,
                'timezone':'America/New_York','weather_location':'10001','location_label':'New York'})
            updated=prepare_settings(root,settings,lookup=lookup)
            self.assertEqual(updated['brightness_schedule']['weather_location'],'10001')
            self.assertEqual(updated['brightness_schedule']['latitude'],40.75)
            lookup.assert_called_once()

    def test_missing_location_and_bad_lookup_fail_without_overwriting_settings(self):
        with TemporaryDirectory() as root:
            settings={'brightness_schedule':{'mode':'solar'}}
            lookup=Mock(side_effect=OSError('offline'))
            with self.assertRaisesRegex(ValueError,'ZIP code'):
                prepare_settings(root,settings,lookup=lookup)
            lookup.assert_not_called()
            self.set_weather(root,'30303')
            with self.assertRaisesRegex(ValueError,'offline'):
                prepare_settings(root,settings,lookup=lookup)
            self.assertFalse((Path(root)/'matrix.json').exists())

    def test_fixed_mode_does_not_need_weather(self):
        with TemporaryDirectory() as root:
            lookup=Mock(side_effect=AssertionError('no geocoding'))
            result=prepare_settings(root,{'brightness_schedule':{'mode':'fixed'}},lookup=lookup)
            self.assertEqual(result['brightness_schedule']['mode'],'fixed')
            lookup.assert_not_called()


class MatrixDimmingIntegrationTests(unittest.TestCase):
    def test_unchanged_frame_redrawn_at_transition_without_driver_restart(self):
        with TemporaryDirectory() as root:
            config=Path(root)/'matrix.json'
            config.write_text(json.dumps({'brightness':40,'brightness_schedule':
                {'mode':'fixed','timezone':'UTC'}}))
            frame_path=Path(root)/'frame.ppm'
            frame_path.write_text('placeholder')
            normal=Framebuffer()
            normal.pixel(2,2,(255,0,0))
            driver=Mock(width=64,height=32)
            handlers={}
            def capture(sig,callback):
                handlers[sig]=callback
            sleeps=0
            def sleep(_):
                nonlocal sleeps
                sleeps+=1
                if sleeps==2:
                    handlers[matrix_worker.signal.SIGTERM](None,None)
            with patch('sys.argv',['matrix_worker','--config-file',str(config),'--frame-file',str(frame_path)]), \
                 patch.object(matrix_worker,'create_matrix',return_value=driver) as create, \
                 patch.object(matrix_worker,'draw_frame',return_value=driver.CreateFrameCanvas()) as draw, \
                 patch.object(matrix_worker,'read_frame',return_value=normal) as read, \
                 patch.object(matrix_worker,'read_status',return_value=None), \
                 patch.object(matrix_worker,'datetime') as clock, \
                 patch.object(matrix_worker.signal,'signal',side_effect=capture), \
                 patch.object(matrix_worker.time,'monotonic',side_effect=[0,31,31,32]), \
                 patch.object(matrix_worker.time,'sleep',side_effect=sleep):
                clock.now.side_effect=[moment('2026-12-09T21:59'),moment('2026-12-09T21:59'),moment('2026-12-09T22:00')]
                matrix_worker.main()
            create.assert_called_once_with(gpio_mapping='adafruit-hat',brightness=40,gpio_slowdown=4)
            read.assert_called_once()
            self.assertEqual(driver.brightness,10)
            self.assertEqual(draw.call_count,3)
            self.assertIs(draw.call_args_list[-1].args[1],normal)
            driver.Clear.assert_called_once()


if __name__ == '__main__':
    unittest.main()
