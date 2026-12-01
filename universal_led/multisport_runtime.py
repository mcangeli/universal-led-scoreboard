"""Shared MLB/NHL/NBA frame rotation, preserving the MLB supplemental rotation."""
from __future__ import annotations

import threading
import time
from pathlib import Path
from .clock_screen import ClockScreen
from .weather_screen import WeatherScreen
from .time_weather_settings import load_time_weather
from .news_screen import NewsHeadlineScreen
from .display import Framebuffer
from .scoring_alert_screen import render_scoring_alert
from .season_countdown_settings import current as current_countdown
from .season_countdown_screen import SeasonCountdownScreen


class MultiSportRenderer:
    """Route cached frames without network access; retain legacy single-sport mode."""

    def __init__(self, mlb_renderer, nhl_renderer, active_sport="mlb", clock=time.monotonic, news=None, settings_getter=None, nba_renderer=None, wnba_renderer=None, nfl_renderer=None, mls_renderer=None, nwsl_renderer=None, english_renderer=None, scoring_alerts=None, alert_renderer=None, standings_rotation=None, final_handoff=None, timezone_getter=None, soccer_standings_caches=None):
        self.mlb = mlb_renderer
        self.nhl = nhl_renderer
        self.nba = nba_renderer
        self.wnba = wnba_renderer
        self.nfl = nfl_renderer
        self.mls = mls_renderer
        self.nwsl = nwsl_renderer
        self.english = english_renderer
        self.scoring_alerts = scoring_alerts
        if scoring_alerts is not None:
            set_clock = getattr(scoring_alerts, 'set_clock', None)
            if callable(set_clock):
                set_clock(clock)
        self.standings_rotation = standings_rotation
        self.soccer_standings_caches = (dict(soccer_standings_caches) if soccer_standings_caches is not None else
                                        dict(getattr(standings_rotation, 'caches', {}) or {}))
        self.timezone_getter = timezone_getter
        self._connect_soccer_standings()
        self.final_handoff = final_handoff
        self._final_slot = None
        self.alert_renderer = (alert_renderer if alert_renderer is not None
                               else render_scoring_alert if scoring_alerts is not None
                               else None)
        self.clock = clock
        self.news = news
        self.bullpen_slots = ()  # Explicitly registered global supplemental screens
        self._bullpen_failures = {}  # Consecutive errors per registered slot
        self._bullpen_error_types = {}  # Exception class only; never expose plugin secrets
        self._bullpen_retry_at = {}  # Monotonic retry deadlines for quarantined slots
        self.settings_getter = settings_getter
        self._news_started = clock()
        self._lock = threading.Lock()
        self._active = "mlb"
        self._enabled = ("mlb",)
        self._interval = 12
        self._auto_rotation = False
        self._started = clock()
        self._plugin_schedule_key = None
        self._plugin_schedule = None
        self.set_active_sport(active_sport)

    def set_bullpen_slots(self, slots):
        """Configure ordered, opt-in supplemental slots for every sport."""
        with self._lock:
            self.bullpen_slots = tuple(slots)
            self._bullpen_failures = {}
            self._bullpen_error_types = {}
            self._bullpen_retry_at = {}
            self._plugin_schedule_key = None
            self._plugin_schedule = None

    def bullpen_health(self):
        """Return a read-only snapshot suitable for future dashboard reporting."""
        with self._lock:
            return tuple({
                "slot": index,
                "failures": self._bullpen_failures.get(index, 0),
                "status": ("quarantined" if self._bullpen_failures.get(index, 0) >= 3
                           else "degraded" if self._bullpen_failures.get(index, 0)
                           else "healthy"),
            } for index in range(len(self.bullpen_slots)))

    def bullpen_diagnostics(self):
        """Safe plugin failure details without exception messages or private data."""
        with self._lock:
            return tuple({
                "slot": index,
                "plugin_id": getattr(plugin, "plugin_id", None),
                "failures": self._bullpen_failures.get(index, 0),
                "status": ("quarantined" if self._bullpen_failures.get(index, 0) >= 3
                           else "degraded" if self._bullpen_failures.get(index, 0)
                           else "healthy"),
                "last_error_type": self._bullpen_error_types.get(index),
                "retry_in_seconds": max(0, round(self._bullpen_retry_at[index] - self.clock())) if index in self._bullpen_retry_at else None,
            } for index, plugin in enumerate(self.bullpen_slots))

    def _connect_soccer_standings(self):
        """Reuse the exact caches already owned by the idle standings rotation."""
        caches = self.soccer_standings_caches
        if not caches:
            return
        if self.english is not None:
            attach = getattr(self.english, 'set_standings_caches', None)
            if callable(attach):
                attach(caches)
        for league, adapter in (('MLS', self.mls), ('NWSL', self.nwsl)):
            attach = getattr(adapter, 'set_standings_cache', None)
            if callable(attach) and league in caches:
                attach(caches[league])

    def set_soccer_standings_caches(self, caches):
        """Attach independently refreshed caches even with standings pages off."""
        self.soccer_standings_caches = dict(caches or {})
        self._connect_soccer_standings()

    def soccer_pregame_diagnostics(self):
        """Explain absent records without fetching during frame rendering."""
        caches = self.soccer_standings_caches
        result = {}
        for league in ('EPL', 'CHAMPIONSHIP', 'LEAGUE_ONE', 'LEAGUE_TWO', 'MLS', 'NWSL'):
            cache = caches.get(league)
            if cache is None:
                result[league] = {'state': 'no_cache', 'teams': 0}
                continue
            rows = cache.rows()
            status = cache.status() if callable(getattr(cache, 'status', None)) else {}
            result[league] = {
                'state': 'ready' if rows else ('error' if status.get('error') else 'empty'),
                'teams': len(rows),
                'error': status.get('error'),
            }
        return result

    def _sync_soccer_timezone(self):
        """Apply the configured timezone to all soccer pregame screens."""
        if self.timezone_getter is None:
            return
        timezone = self.timezone_getter()
        for adapter in (self.english, self.mls, self.nwsl):
            display = getattr(adapter, 'display', None)
            if display is not None:
                display.timezone = timezone

    @property
    def active_sport(self):
        with self._lock:
            return self._active

    def set_active_sport(self, sport):
        if sport not in self._supported():
            raise ValueError("Unsupported active sport")
        with self._lock:
            self._active = sport
            self._enabled = (sport,)
            self._auto_rotation = False
            self._started = self.clock()

    def _supported(self):
        return ("mlb", "nhl") + (("nba",) if self.nba is not None else ()) + (("wnba",) if self.wnba is not None else ()) + (("nfl",) if self.nfl is not None else ()) + (("mls",) if self.mls is not None else ()) + (("nwsl",) if self.nwsl is not None else ()) + (("english",) if self.english is not None else ())

    def configure_rotation(self, enabled_sports, interval=12, preferred="mlb"):
        supported = self._supported()
        enabled = tuple(s for s in supported if s in enabled_sports)
        if not enabled or preferred not in supported:
            raise ValueError("Invalid sport rotation")
        if type(interval) not in (int, float) or not 1 <= interval <= 3600:
            raise ValueError("Invalid sport rotation interval")
        with self._lock:
            self._enabled = enabled
            self._auto_rotation = len(enabled) > 1
            self._active = preferred if preferred in enabled else enabled[0]
            self._interval = interval
            self._started = self.clock()

    def _renderer(self, sport):
        return {"mlb": self.mlb, "nhl": self.nhl, "nba": self.nba,
                "wnba": self.wnba, "nfl": self.nfl, "mls": self.mls, "nwsl": self.nwsl, "english": self.english}.get(sport)

    def _available(self):
        """Skip score pages with no games; cached feeds decide today's games."""
        with self._lock:
            enabled = self._enabled
        available = []
        for sport in enabled:
            renderer = self._renderer(sport)
            if renderer is None:
                continue
            # Only renderers with an explicit availability contract can be
            # skipped. Legacy renderers and test doubles remain eligible.
            checker = getattr(renderer, "has_games", None)
            if not callable(checker):
                available.append(sport)
                continue
            try:
                if checker():
                    available.append(sport)
            except Exception:
                # Feed errors must not remove a sport from rotation.
                available.append(sport)
        return tuple(available)

    def _live_sports(self):
        """Return enabled sports with a currently live cached game.

        A renderer may expose has_live_games() for multi-game feeds. Otherwise
        game().status is used. Unknown or failed feed checks are not treated
        as proof of a live game.
        """
        with self._lock:
            enabled = self._enabled
        live = []
        for sport in enabled:
            renderer = self._renderer(sport)
            if renderer is None:
                continue
            checker = getattr(renderer, "has_live_games", None)
            try:
                if callable(checker):
                    active = bool(checker())
                else:
                    getter = getattr(renderer, "game", None)
                    game = getter() if callable(getter) else None
                    active = getattr(game, "status", None) == "live"
                if active:
                    live.append(sport)
            except Exception:
                continue
        return tuple(live)

    def _selected(self):
        with self._lock:
            if not self._auto_rotation:
                return self._active
        live = self._live_sports()
        # Share global live state with interruption-aware sport adapters.
        for sport in self._enabled:
            adapter = self._renderer(sport)
            if adapter is not None and hasattr(adapter, "external_live_games"):
                adapter.external_live_games = bool(live)
        available = live or self._available()
        if not available:
            return None
        with self._lock:
            interval = self._interval
            started = self._started
        slot = int(max(0, self.clock() - started) // interval)
        return available[slot % len(available)]

    def frame(self):
        self._sync_soccer_timezone()
        # Optional scoring interruptions precede game/news rotation. A missing
        # adapter or disabled alerts leave the existing behavior unchanged.
        if self.scoring_alerts is not None and self.alert_renderer is not None:
            event = self.scoring_alerts.next_alert(self.clock(), defer_start=True)
            if event is not None:
                try:
                    frame = self.alert_renderer(event)
                    self.scoring_alerts.rendered(event, self.clock())
                    return frame
                except Exception:
                    # A failed render must not consume an unseen alert slot.
                    self.scoring_alerts.render_failed(event)
                    raise
        # Final handoffs use a dedicated game renderer contract. Never render
        # an unrelated live game as a final or count repeated frame refreshes
        # as separate display slots.
        if self.final_handoff is not None:
            handoff = self.final_handoff.next()
            if handoff is not None:
                (final_sport, _), final_game = handoff
                with self._lock:
                    eligible = final_sport in self._enabled
                    duration = self._interval
                adapter = self._renderer(final_sport) if eligible else None
                draw = getattr(adapter, "frame_for_game", None)
                if callable(draw):
                    now = self.clock()
                    if self._final_slot is None or self._final_slot[0] != (final_sport, str(getattr(final_game, "game_id", ""))):
                        self._final_slot = ((final_sport, str(getattr(final_game, "game_id", ""))), now)
                    if now - self._final_slot[1] >= duration:
                        self.final_handoff.displayed()
                        self._final_slot = None
                    else:
                        return draw(final_game)
        sport = self._selected()
        renderer = self._renderer(sport)
        # Clock and weather belong to the global idle rotation, not only MLB.
        # Reserve regular slots for games, standings, news and plugins.
        # Do this before standings' early returns so idle pages cannot starve
        # time/weather. Live games and final handoffs still take precedence.
        mlb = self.mlb
        directory = getattr(mlb, "directory", None)
        if directory is not None and not self._live_sports():
            preferences = load_time_weather(directory)
            idle_pages = ["regular", "regular"]
            if (preferences["clock_enabled"] and
                    (Path(directory) / "time_weather.json").exists()):
                idle_pages.append("clock")
            snapshot = None
            weather = getattr(mlb, "weather", None)
            if preferences["weather_enabled"] and weather is not None:
                try:
                    snapshot = weather.snapshot()
                except Exception:
                    snapshot = None
            if snapshot is not None:
                idle_pages.append("weather")
            # Reserve an independent idle slot, just like clock and weather.
            # The provider returns cached data and refreshes asynchronously.
            opening = current_countdown(
                directory, provider=getattr(mlb, "opening_feed", None),
                season_active=False, live_game=False)
            if opening is not None:
                idle_pages.append("countdown")
            with self._lock:
                idle_interval = self._interval
                idle_started = self._started
            idle_elapsed = max(0, self.clock() - idle_started)
            idle_slot = int(idle_elapsed // idle_interval)
            # Insert RSS slots into the base cycle instead of competing with
            # its modulo clock. Count base pages, not rendered frames.
            headlines = ()
            if self.news is not None and self.settings_getter is not None:
                headlines = self.news.items()
            if headlines:
                timing = self.settings_getter()["news"]
                frequency = max(1, int(timing["rotation_interval"]))
                # At frequency 1, alternate RSS with base pages so neither
                # can starve. Otherwise retain one RSS slot per N slots.
                base_count = max(1, frequency - 1)
                cycle, position = divmod(idle_slot, base_count + 1)
                if position == base_count:
                    grouped = {}
                    for item in headlines:
                        grouped.setdefault(item.source, []).append(item)
                    ordered = [items[i] for i in range(max(map(len, grouped.values())))
                               for items in grouped.values() if i < len(items)]
                    item = ordered[cycle % len(ordered)]
                    offset = int((idle_elapsed % idle_interval) *
                                 timing["scroll_chars_per_second"])
                    return NewsHeadlineScreen(item.text, item.source, offset=offset).render()
                idle_slot = cycle * base_count + position
            idle_index = idle_slot % len(idle_pages)
            if idle_pages[idle_index] == "clock":
                return ClockScreen(preferences["timezone"],
                                   preferences["time_format"]).render()
            if idle_pages[idle_index] == "weather":
                return WeatherScreen(snapshot,
                                     preferences["temperature_unit"]).render()
            if idle_pages[idle_index] == "countdown":
                return SeasonCountdownScreen(opening).render()
        # Global eligibility: no supplemental Bullpen screen may interrupt
        # any live game, including a game from a different sport.
        with self._lock:
            plugin_slots = self.bullpen_slots
            interval = self._interval
            started = self._started
        if plugin_slots and not self._live_sports():
            # Preserve the original cadence exactly for legacy plugins.
            # Frequency-controlled plugins use a separate, bounded idle cycle.
            # Cache the schedule across frame renders. Rebuild on changes to
            # enabled slots, appearance frequency, display duration or timing.
            schedule_key = (interval, tuple(
                (id(p), max(1, min(100, int(getattr(p, 'appearance_every_pages', 1)))),
                 max(1, min(3600, getattr(p, 'display_seconds', interval))))
                for p in plugin_slots))
            with self._lock:
                if schedule_key != self._plugin_schedule_key:
                    intervals = [max(1, min(100, int(getattr(p, 'appearance_every_pages', 1))))
                                 for p in plugin_slots]
                    durations = []
                    slot_ids = []
                    if all(value == 1 for value in intervals):
                        for index, plugin in enumerate(plugin_slots):
                            durations.extend((interval, max(1, min(3600, getattr(plugin, 'display_seconds', interval)))))
                            slot_ids.extend((-1, index))
                    else:
                        # Count completed regular pages, never rendered frames.
                        # A bounded schedule avoids work proportional to uptime.
                        last_shown = [0 for _ in intervals]
                        for base_page in range(1000):
                            durations.append(interval)
                            slot_ids.append(-1)
                            # The regular page above has now completed. Count it
                            # before deciding whether a plugin can follow it.
                            completed_pages = base_page + 1
                            eligible = [i for i, value in enumerate(intervals)
                                        if completed_pages - last_shown[i] >= value]
                            if eligible:
                                selected = max(eligible, key=lambda i: (completed_pages - last_shown[i]) / intervals[i])
                                last_shown[selected] = completed_pages
                                durations.append(max(1, min(3600, getattr(plugin_slots[selected], 'display_seconds', interval))))
                                slot_ids.append(selected)
                    cycle_length = sum(durations)
                    self._plugin_schedule = (tuple(durations), tuple(slot_ids), cycle_length)
                    self._plugin_schedule_key = schedule_key
                durations, slot_ids, cycle_length = self._plugin_schedule
            elapsed = max(0.0, self.clock() - started) % cycle_length
            plugin_index = -1
            for index, duration in enumerate(durations):
                if elapsed < duration:
                    plugin_index = slot_ids[index]
                    break
                elapsed -= duration
            if plugin_index >= 0:
                plugin = plugin_slots[plugin_index]
                with self._lock:
                    failures = self._bullpen_failures.get(plugin_index, 0)
                    retry_at = self._bullpen_retry_at.get(plugin_index, float('inf'))
                    disabled = failures >= 3 and self.clock() < retry_at
                if not disabled:
                    try:
                        candidate = plugin.frame(
                            live_games=False, selected=True, now=self.clock())
                    except Exception as exc:
                        with self._lock:
                            self._bullpen_error_types[plugin_index] = type(exc).__name__
                            self._bullpen_failures[plugin_index] = (
                                self._bullpen_failures.get(plugin_index, 0) + 1)
                            if self._bullpen_failures[plugin_index] >= 3:
                                self._bullpen_retry_at[plugin_index] = self.clock() + 300
                        candidate = None
                    else:
                        with self._lock:
                            self._bullpen_failures.pop(plugin_index, None)
                            self._bullpen_error_types.pop(plugin_index, None)
                            self._bullpen_retry_at.pop(plugin_index, None)
                    if candidate is not None:
                        return candidate
        # Live games suppress standings; scheduled pregame games do not.
        # Alternate standings with pregame/news content when both exist.
        idle_news_slot = False
        if (self.standings_rotation is not None
                and not self._live_sports()
                and self.standings_rotation.has_pages()):
            available_games = bool(self._available())
            has_news = (self.news is not None and
                        self.settings_getter is not None and
                        bool(self.news.items()))
            if not available_games and not has_news:
                return self.standings_rotation.frame()
            duration = getattr(self.standings_rotation, 'page_seconds', self._interval)
            idle_slot = int(max(0, self.clock() - getattr(self.standings_rotation, 'started', self._started)) // duration)
            if idle_slot % 2 == 0:
                logical_frame = getattr(self.standings_rotation, 'frame_for_slot', None)
                return (logical_frame(idle_slot // 2) if callable(logical_frame)
                        else self.standings_rotation.frame())
            idle_news_slot = not available_games and has_news
        if directory is None and self.news is not None and self.settings_getter is not None:
            headlines = self.news.items()
            if headlines and self._live_sports():
                headlines = []
            game_getter = getattr(renderer, 'game', None) if renderer is not None else None
            game = game_getter() if headlines and callable(game_getter) else None
            if headlines and (game is None or game.status != "live"):
                grouped = {}
                for item in headlines:
                    grouped.setdefault(item.source, []).append(item)
                sources = list(grouped)
                ordered = []
                for i in range(max(map(len, grouped.values()))):
                    for source in sources:
                        if i < len(grouped[source]):
                            ordered.append(grouped[source][i])
                timing = self.settings_getter()["news"]
                elapsed = max(0.0, self.clock() - self._news_started)
                interval = self._interval
                frequency = timing["rotation_interval"]
                if idle_news_slot or int(elapsed // interval) % frequency == frequency - 1:
                    page = int(elapsed // (frequency * interval)) % len(ordered)
                    item = ordered[page]
                    offset = int((elapsed % interval) * timing["scroll_chars_per_second"])
                    return NewsHeadlineScreen(item.text, item.source, offset=offset).render()
        return renderer.frame() if renderer is not None else Framebuffer(64, 32)

    def game(self):
        sport = self._selected()
        renderer = self._renderer(sport)
        return renderer.game() if renderer is not None else None
