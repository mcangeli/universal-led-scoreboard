"""Multi-resolution emulator must not mutate the scheduler or physical frames."""
import hashlib
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import urlopen

from universal_led.configurator import make_handler as configurator_handler
from universal_led.display import Framebuffer, splash
from universal_led.display_layout import (
    CanvasSize, EMULATOR_PROFILES, LEGACY_SIZE, LayoutContext, Region, fit_frame, text_width,
)
from universal_led.frame_bridge import read_frame, write_frame
from universal_led.mlb_classic import BaseballGame
from universal_led.mlb_palette_v11 import MLBPaletteScreen
from universal_led.mlb_responsive import render_mlb_preview, detail_rows
from universal_led.web_preview import make_handler, frame_payload, requested_resolution


class ResponsiveTests(unittest.TestCase):
    def test_bounds_and_measurement(self):
        for width, height in [(0, 32), (64, -1), (257, 32), (64, 129), (True, 32), (64.0, 32)]:
            with self.subTest(width=width, height=height), self.assertRaises(ValueError):
                Framebuffer(width, height)
        self.assertEqual(text_width('ABC', 2), 34)
        self.assertEqual(Region(4, 6, 20, 12).anchor(5, 7, horizontal='right', vertical='bottom'), (19, 11))
        frame = Framebuffer()
        ctx = LayoutContext(LEGACY_SIZE)
        r = Region(10, 10, 17, 7)
        self.assertEqual(ctx.text(frame, 'AéBC VERY LONG', r, (255, 255, 255)), 'A B')
        self.assertTrue(any(any(p) for row in frame.pixels for p in row))
        for y, row in enumerate(frame.pixels):
            for x, pixel in enumerate(row):
                if any(pixel):
                    self.assertTrue(r.contains(Region(x, y, 1, 1)))
        with self.assertRaises(ValueError):
            ctx.text(frame, 'A', Region(63, 0, 2, 7), (1, 2, 3))

    def test_legacy_golden_frames(self):
        self.assertEqual(hashlib.sha256(splash().ppm()).hexdigest(),
                         '6cd9492384d4b153f2f8cd454a7f96c5cde6cf91ab43d610415da7134055a992')
        screen = MLBPaletteScreen()
        self.assertEqual(hashlib.sha256(render_mlb_preview(screen, LEGACY_SIZE).ppm()).hexdigest(),
                         '4e582eae8a83c5398cd0488e2ee83acd2442781396290e2d103d093a1e339eb7')

    def test_fallback_modes_and_pixel_exactness(self):
        source = Framebuffer()
        source.pixel(0, 0, (1, 2, 3))
        source.pixel(63, 31, (4, 5, 6))
        before = source.ppm()
        for key, mode, x, y, factor in [('64x32', 'native', 0, 0, 1),
                                       ('128x32', 'centered', 32, 0, 1),
                                       ('64x64', 'centered', 0, 16, 1),
                                       ('128x64', 'integer-scaled', 0, 0, 2)]:
            target, status = fit_frame(source, EMULATOR_PROFILES[key])
            self.assertEqual(status, mode)
            self.assertEqual(target.pixels[y][x], (1, 2, 3))
            self.assertEqual(target.pixels[y+32*factor-1][x+64*factor-1], (4, 5, 6))
            self.assertEqual(source.ppm(), before)
        with self.assertRaises(ValueError):
            fit_frame(source, CanvasSize(32, 32))

    def test_native_templates_and_game_states(self):
        for game in (BaseballGame(balls=3, strikes=2, batter='Long Player Name', pitcher='José Player'),
                     BaseballGame(inning_state='Middle', balls=3, strikes=2),
                     BaseballGame(status='pregame', away_record='100-62'),
                     BaseballGame(status='final'), BaseballGame(status='delayed'),
                     BaseballGame(status='postponed')):
            screen = MLBPaletteScreen(game)
            original = screen.render()
            for key, size in EMULATOR_PROFILES.items():
                with self.subTest(status=game.status, key=key):
                    result = render_mlb_preview(screen, size)
                    self.assertEqual((result.width, result.height), (size.width, size.height))
                    self.assertEqual([row[:64] for row in result.pixels[:32]], original.pixels)
                    if size != LEGACY_SIZE:
                        fallback, _ = fit_frame(original, size)
                        self.assertNotEqual(result.ppm(), fallback.ppm())
        self.assertEqual(detail_rows(BaseballGame(inning_state='Middle', balls=3, strikes=2)), ['MID 7', 'BREAK'])
        self.assertEqual(detail_rows(BaseballGame(status='final')), ['FINAL'])

    def test_transport_opt_in_and_guard(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'frame.ppm'
            for size in EMULATOR_PROFILES.values():
                f = Framebuffer(size.width, size.height)
                f.pixel(size.width-1, size.height-1, (0, 1, 255))
                write_frame(path, f)
                self.assertEqual(read_frame(path, expected_size=size).ppm(), f.ppm())
                self.assertEqual(read_frame(path, expected_size=None).ppm(), f.ppm())
                if size != LEGACY_SIZE:
                    with self.assertRaises(ValueError):
                        read_frame(path)
            for raw in (b'P6\n999 999\n255\n', b'P6\n64 32\n255\n', f.ppm()+b'x', b'x'*100000):
                path.write_bytes(raw)
                with self.assertRaises(ValueError):
                    read_frame(path, expected_size=None)

    def test_query_validation(self):
        self.assertIsNone(requested_resolution(''))
        for query in ('resolution=', 'resolution=999x999', 'resolution=64x32&resolution=128x32'):
            with self.assertRaises(ValueError):
                requested_resolution(query)

    def test_http_profiles_and_invalid_query_do_not_advance_provider(self):
        with tempfile.TemporaryDirectory() as root:
            frame = splash()
            for make in (lambda p: make_handler(p), lambda p: configurator_handler(root, 'token', board_provider=p)):
                provider = Mock(return_value=frame)
                handler = make(provider)
                with patch.object(handler, 'log_message'), ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
                    thread = threading.Thread(target=server.serve_forever, daemon=True)
                    thread.start()
                    try:
                        base = f'http://127.0.0.1:{server.server_port}/frame.json'
                        with urlopen(base, timeout=3) as response:
                            self.assertEqual(json.load(response), json.loads(json.dumps(frame_payload(frame))))
                        for key, size in EMULATOR_PROFILES.items():
                            with urlopen(base+'?resolution='+key, timeout=3) as response:
                                data = json.load(response)
                                self.assertEqual((data['width'], data['height']), (size.width, size.height))
                                self.assertEqual(len(data['pixels']), size.width*size.height)
                                self.assertEqual((data['source_width'], data['source_height']), (64, 32))
                        count = provider.call_count
                        for query in ('resolution=0x0', 'resolution=', 'resolution=64x32&resolution=128x32'):
                            with self.assertRaises(HTTPError) as err:
                                urlopen(base+'?'+query, timeout=3)
                            self.assertEqual(err.exception.code, 400)
                        self.assertEqual(provider.call_count, count)
                    finally:
                        server.shutdown()
                        thread.join(3)

    def test_authenticated_native_color_preview_does_not_save(self):
        from urllib.request import Request
        from universal_led.colors import load_palette
        teams, colors = load_palette()
        with tempfile.TemporaryDirectory() as root:
            game_provider = Mock(return_value=BaseballGame())
            handler = configurator_handler(root, 'token', frame_provider=game_provider)
            body = {'teams': teams, 'scoreboard': colors}
            with patch.object(handler, 'log_message'), ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    url = f'http://127.0.0.1:{server.server_port}/api/frame'
                    def request(data):
                        return urlopen(Request(url, data=json.dumps(data).encode(),
                            headers={'Content-Type': 'application/json', 'X-Configurator-Token': 'token'}), timeout=3)
                    with self.assertRaises(HTTPError) as err:
                        request(body)
                    self.assertEqual(err.exception.code, 401)
                    with patch.object(handler, 'authenticated', return_value=True):
                        before = {p.name: p.read_bytes() for p in Path(root).iterdir() if p.is_file()}
                        with request(body) as response:
                            old = json.load(response)
                            self.assertEqual((old['width'], old['height']), (64, 32))
                        for key, size in EMULATOR_PROFILES.items():
                            with request({**body, 'preview_resolution': key}) as response:
                                data = json.load(response)
                                self.assertEqual((data['width'], data['height']), (size.width, size.height))
                                if size == LEGACY_SIZE:
                                    self.assertEqual(data, old)
                        count = game_provider.call_count
                        with self.assertRaises(HTTPError) as err:
                            request({**body, 'preview_resolution': '512x512'})
                        self.assertEqual(err.exception.code, 400)
                        self.assertEqual(game_provider.call_count, count)
                        self.assertEqual({p.name: p.read_bytes() for p in Path(root).iterdir() if p.is_file()}, before)
                finally:
                    server.shutdown()
                    thread.join(3)
