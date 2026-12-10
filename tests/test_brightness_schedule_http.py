"""Exercise the real authenticated preview and save routes without network/GPIO."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from http.server import ThreadingHTTPServer
import threading
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from universal_led.configurator import make_handler
from universal_led.time_weather_settings import DEFAULT_TIME_WEATHER


class BrightnessHTTPTests(unittest.TestCase):
    def test_preview_does_not_save_and_solar_save_reuses_weather_zip(self):
        with TemporaryDirectory() as root:
            path=Path(root)/'matrix.json'
            (Path(root)/'time_weather.json').write_text(json.dumps({**DEFAULT_TIME_WEATHER,'location':'30303'}))
            handler=make_handler(root,'test-token')
            location={'latitude':33.75,'longitude':-84.39,'timezone':'America/New_York',
                      'weather_location':'30303','location_label':'Atlanta, Georgia'}
            with patch.object(handler,'authenticated',return_value=True), \
                 patch.object(handler,'log_message'), \
                 patch('universal_led.brightness_schedule.lookup_weather_location',return_value=location) as lookup:
                with ThreadingHTTPServer(('127.0.0.1',0),handler) as server:
                    thread=threading.Thread(target=server.serve_forever,daemon=True)
                    thread.start()
                    base=f'http://127.0.0.1:{server.server_port}'
                    def post(endpoint,data,token='test-token'):
                        req=Request(base+endpoint,data=json.dumps(data).encode(),method='POST',
                                    headers={'Content-Type':'application/json','X-Configurator-Token':token})
                        with urlopen(req,timeout=3) as response:
                            return json.load(response)
                    try:
                        settings={'brightness':40,'brightness_schedule':{'mode':'solar','night_brightness':7}}
                        result=post('/api/matrix-dimming-preview',{'settings':settings,'at':'2026-12-09T23:00'})
                        self.assertEqual(result['brightness'],7)
                        self.assertEqual(result['weather_location'],'30303')
                        self.assertFalse(path.exists())
                        self.assertTrue(post('/api/matrix-settings',settings)['saved'])
                        self.assertEqual(json.loads(path.read_text())['brightness_schedule']['latitude'],33.75)
                        lookup.assert_called()
                        lookup.reset_mock()
                        result=post('/api/matrix-dimming-preview',{'settings':settings,'at':'2026-12-09T12:00'})
                        self.assertEqual(result['brightness'],40)
                        lookup.assert_not_called()
                        before=path.read_bytes()
                        with self.assertRaises(HTTPError) as error:
                            post('/api/matrix-settings',{'brightness_schedule':{'mode':'fixed','night_brightness':99}})
                        self.assertEqual(error.exception.code,400)
                        self.assertEqual(path.read_bytes(),before)
                        with self.assertRaises(HTTPError) as error:
                            post('/api/matrix-dimming-preview',{'settings':settings,'at':None},token='bad')
                        self.assertEqual(error.exception.code,403)
                    finally:
                        server.shutdown()
                        thread.join(timeout=3)


if __name__=='__main__':
    unittest.main()
