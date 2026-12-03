"""Global RSS slots must coexist with other idle screens."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from universal_led.display import Framebuffer
from universal_led.multisport_runtime import MultiSportRenderer


class Adapter:
    def __init__(self, directory):
        self.directory = directory
        self.live = False
        self.weather = SimpleNamespace(snapshot=lambda: object())

    def has_live_games(self):
        return self.live

    def frame(self):
        return "game"


class GlobalNewsRotationTests(unittest.TestCase):
    def test_news_and_idle_pages_share_cycle_and_live_games_win(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "time_weather.json").touch()
            adapter = Adapter(directory)
            now = [0.]
            items = [
                SimpleNamespace(source="A", text="A1"),
                SimpleNamespace(source="A", text="A2"),
                SimpleNamespace(source="B", text="B1"),
            ]
            news = SimpleNamespace(items=lambda: items)
            settings = {"news": {"rotation_interval": 2,
                                 "scroll_chars_per_second": 4}}
            board = MultiSportRenderer(adapter, adapter, clock=lambda: now[0],
                                       news=news, settings_getter=lambda: settings)
            board.configure_rotation(("mlb",), interval=5)
            prefs = {"clock_enabled": True, "weather_enabled": True,
                     "timezone": "UTC", "time_format": "12h",
                     "temperature_unit": "F"}
            with (
                patch("universal_led.multisport_runtime.load_time_weather", return_value=prefs),
                patch("universal_led.multisport_runtime.current_countdown", return_value=object()),
                patch("universal_led.multisport_runtime.ClockScreen") as clock,
                patch("universal_led.multisport_runtime.WeatherScreen") as weather,
                patch("universal_led.multisport_runtime.SeasonCountdownScreen") as countdown,
                patch("universal_led.multisport_runtime.NewsHeadlineScreen") as headline,
            ):
                clock.return_value.render.return_value = "clock"
                weather.return_value.render.return_value = "weather"
                countdown.return_value.render.return_value = "countdown"
                headline.return_value.render.return_value = "news"
                frames = []
                for slot in range(10):
                    now[0] = slot * 5
                    frames.append(board.frame())
                self.assertEqual(frames[1::2], ["news"] * 5)
                self.assertEqual(frames[4::2], ["clock", "weather", "countdown"])
                self.assertEqual([call.args[0] for call in headline.call_args_list],
                                 ["A1", "B1", "A2", "A1", "B1"])
                now[0] = 46
                board.frame()
                self.assertEqual(headline.call_args.kwargs["offset"], 4)
                adapter.live = True
                self.assertEqual(board.frame(), "game")
                adapter.live = False
                self.assertEqual(board.frame(), "news")
                items.clear()
                self.assertNotEqual(board.frame(), "news")
