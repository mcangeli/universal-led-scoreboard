"""Boot-local brightness control, API authorization and physical-worker transition."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import threading

from universal_led import brightness_override as override, matrix_worker
from universal_led.brightness_schedule import BrightnessController, validate_schedule
from universal_led.configurator import HTML, make_handler
from universal_led.display import Framebuffer


class OverrideStateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "override.json"

    def test_expires_on_monotonic_deadline_and_can_cancel_or_replace(self):
        request = {"action": "start", "brightness": 25, "minutes": 15}
        self.assertEqual(override.set_override(request, self.path, now=100),
                         {"brightness": 25, "remaining_seconds": 900})
        self.assertEqual(override.read_override(self.path, now=999),
                         {"brightness": 25, "remaining_seconds": 1})
        self.assertIsNone(override.read_override(self.path, now=1000))
        self.assertIsNone(override.read_override(self.path, now=99))
        override.set_override(request | {"brightness": 12}, self.path, now=500)
        self.assertEqual(override.read_override(self.path, now=500)["brightness"], 12)
        override.set_override({"action": "cancel"}, self.path)
        self.assertFalse(self.path.exists())

    def test_invalid_requests_do_not_change_file(self):
        request = {"action": "start", "brightness": 25, "minutes": 15}
        override.set_override(request, self.path, now=100)
        original = self.path.read_bytes()
        for bad in [{"brightness": True}, {"brightness": 0}, {"brightness": 101},
                    {"minutes": 0}, {"minutes": 121}, {"minutes": 15.0}, {"extra": "field"}]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                override.set_override(request | bad, self.path, now=100)
            self.assertEqual(self.path.read_bytes(), original)

    def test_worker_ignores_bad_files_symlinks_fifos_and_future_or_long_deadlines(self):
        for raw in [b"x"*513, b"not-json", b"[]",
                    b'{"brightness":25,"started":101,"expires":200}',
                    b'{"brightness":25,"started":1,"expires":99999999}',
                    b'{"brightness":0,"started":1,"expires":200}',
                    b'{"brightness":25,"started":1,"expires":Infinity}']:
            self.path.write_bytes(raw)
            self.assertIsNone(override.read_override(self.path, now=100))
        self.path.unlink()
        target = self.root / "other"
        target.write_text('{"brightness":25,"started":1,"expires":200}')
        self.path.symlink_to(target)
        self.assertIsNone(override.read_override(self.path, now=100))
        self.path.unlink()
        os.mkfifo(self.path)
        self.assertIsNone(override.read_override(self.path, now=100))
        self.path.unlink()
        self.assertIsNone(override.read_override(self.path, now=100))

    def test_schedule_restored_based_on_current_time_not_initial_value(self):
        schedule = validate_schedule({"mode": "fixed", "timezone": "UTC"}, 40)
        time1 = datetime(2026, 12, 14, 21, 59, tzinfo=timezone.utc)
        time2 = datetime(2026, 12, 14, 22, 1, tzinfo=timezone.utc)
        ctrl = BrightnessController(40, schedule, time1)
        driver = Mock()
        self.assertTrue(ctrl.update(driver, time1, 25))
        self.assertEqual(driver.brightness, 25)
        self.assertFalse(ctrl.update(driver, time2, 25))
        self.assertTrue(ctrl.update(driver, time2))
        self.assertEqual(driver.brightness, 10)
        self.assertFalse(ctrl.update(driver, time2, 999))

    def test_worker_redraws_unchanged_frame_while_override_starts_and_expires(self):
        config = self.root / "matrix.json"
        config.write_text(json.dumps({"brightness": 40}))
        frame_path = self.root / "frame.ppm"
        frame_path.write_bytes(b"placeholder")
        frame = Framebuffer()
        driver = Mock(width=64, height=32)
        callbacks = {}
        sleeps = 0
        def capture(sig, callback):
            callbacks[sig] = callback
        def sleep(_):
            nonlocal sleeps
            sleeps += 1
            if sleeps == 3:
                callbacks[matrix_worker.signal.SIGTERM](None, None)
        with patch("sys.argv", ["matrix_worker","--config-file",str(config),"--frame-file",str(frame_path)]), \
             patch.object(matrix_worker, "create_matrix", return_value=driver) as create, \
             patch.object(matrix_worker, "draw_frame", return_value=driver.CreateFrameCanvas()) as draw, \
             patch.object(matrix_worker, "read_frame", return_value=frame) as read, \
             patch.object(matrix_worker, "read_status", return_value=None), \
             patch.object(matrix_worker, "read_override", side_effect=[None,None,{"brightness":25},None]), \
             patch.object(matrix_worker.signal, "signal", side_effect=capture), \
             patch.object(matrix_worker.time, "monotonic", side_effect=[0,31,31,32,33]), \
             patch.object(matrix_worker.time, "sleep", side_effect=sleep):
            matrix_worker.main()
        create.assert_called_once_with(gpio_mapping="adafruit-hat", brightness=40, gpio_slowdown=4)
        read.assert_called_once()
        self.assertEqual(draw.call_count, 4) # splash, first frame, override start, expiry
        self.assertIs(draw.call_args_list[-1].args[1], frame)
        self.assertEqual(driver.brightness, 40)

    def test_presets_change_form_only(self):
        script = HTML.split("function applyBrightnessPreset(){",1)[1].split("let brightnessOverrideBusy",1)[0]
        harness = """
const assert=require('node:assert/strict');
const fields=new Proxy({}, {get:(target,id)=>target[id]||(target[id]={value:'',textContent:''})});
const document={getElementById:id=>fields[id]};
fields['matrix-brightness-preset'].value='low';
fields['matrix-dim-mode'].value='solar';
fields['matrix-dim-at'].value='22:00';
function applyBrightnessPreset(){"""+script+"""
applyBrightnessPreset();
assert.equal(fields['matrix-brightness'].value,20);
assert.equal(fields['matrix-night-brightness'].value,5);
assert.equal(fields['matrix-dim-mode'].value,'solar');
assert.equal(fields['matrix-dim-at'].value,'22:00');
"""
        result = subprocess.run(["node","-"],input=harness,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)


class OverrideHTTPTests(unittest.TestCase):
    def test_auth_csrf_disable_and_no_config_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path, config = root/"override.json", root/"matrix.json"
            config.write_text('{"enabled":true,"brightness":40}')
            original = config.read_bytes()
            handler = make_handler(root, "csrf", brightness_override_path=path)
            with patch.object(handler,"authenticated", return_value=True) as auth, patch.object(handler,"log_message"):
                with ThreadingHTTPServer(("127.0.0.1",0),handler) as server:
                    thread=threading.Thread(target=server.serve_forever,daemon=True)
                    thread.start()
                    base=f"http://127.0.0.1:{server.server_port}/api/matrix-brightness-override"
                    def request(payload=None, token="csrf"):
                        data=json.dumps(payload).encode() if payload is not None else None
                        req=Request(base,data=data,headers={"Content-Type":"application/json","X-Configurator-Token":token})
                        with urlopen(req,timeout=3) as response:
                            return json.load(response)
                    payload={"action":"start","brightness":25,"minutes":15}
                    try:
                        self.assertFalse(request()["active"])
                        auth.return_value=False
                        for operation in [None,payload]:
                            with self.assertRaises(HTTPError) as error:
                                request(operation)
                            self.assertEqual(error.exception.code,401)
                        auth.return_value=True
                        with self.assertRaises(HTTPError) as error:
                            request(payload,token="bad")
                        self.assertEqual(error.exception.code,403)
                        self.assertFalse(path.exists())
                        self.assertTrue(request(payload)["active"])
                        self.assertEqual(request()["override"]["brightness"],25)
                        self.assertEqual(config.read_bytes(),original)
                        self.assertFalse(request({"action":"cancel"})["active"])
                        config.write_text('{"enabled":false}')
                        with self.assertRaises(HTTPError) as error:
                            request(payload)
                        self.assertEqual(error.exception.code,400)
                        self.assertFalse(request()["matrix_enabled"])
                        self.assertFalse(path.exists())
                    finally:
                        server.shutdown()
                        thread.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
