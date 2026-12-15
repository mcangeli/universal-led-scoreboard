"""Shared frame routing for the production board and standalone previews."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable
import threading
import math
import time
from pathlib import Path
from .clock_screen import ClockScreen
from .weather_screen import ForecastScreen, WeatherScreen
from .time_weather_settings import load_time_weather
from .news_screen import HeadlineSequence, NewsHeadlineScreen
from .display import Framebuffer, splash
from .fair_rotation import FairRotation, Slot, validate_maximum_wait
from .soccer_rotation import FINAL_STATES, LIVE_STATES
from .scoring_alert_screen import render_scoring_alert
from .season_countdown_settings import current as current_countdown
from .season_countdown_screen import SeasonCountdownScreen


@dataclass(frozen=True)
class Content:
    seconds: float
    render: Callable[[float], Framebuffer | None]
    sport: str | None = None
    game: object = None
    cadence: int = 0


class MultiSportRenderer:
    """Route cached frames without network access; retain legacy single-sport mode."""

    def __init__(self, mlb_renderer, nhl_renderer, active_sport="mlb", clock=time.monotonic, news=None, settings_getter=None, nba_renderer=None, wnba_renderer=None, nfl_renderer=None, mls_renderer=None, nwsl_renderer=None, english_renderer=None, scoring_alerts=None, alert_renderer=None, standings_rotation=None, final_handoff=None, timezone_getter=None, soccer_standings_caches=None, *, maximum_wait=None, wall_clock=time.time, frame_overlay=None, f1_renderer=None, nascar_renderer=None, cfb_renderer=None):
        self.mlb = mlb_renderer
        self.nhl = nhl_renderer
        self.nba = nba_renderer
        self.wnba = wnba_renderer
        self.nfl = nfl_renderer
        self.cfb = cfb_renderer
        self.mls = mls_renderer
        self.nwsl = nwsl_renderer
        self.english = english_renderer
        self.f1 = f1_renderer
        self.nascar = nascar_renderer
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
        self.wall_clock = wall_clock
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
        self._fair = (FairRotation(maximum_wait, wall_clock=wall_clock)
                      if maximum_wait is not None else None)
        self._live_rotation = FairRotation(wall_clock=wall_clock)
        self._override_rotation = FairRotation(wall_clock=wall_clock)
        self._idle_slots = ()
        self._current_content = None
        self._current_entry = None
        self._published_frame = splash()
        self._frame_overlay = frame_overlay
        self._priority = 'normal'
        self._live_sources = ()
        self._provider_errors = {}
        self._retry_at = {}
        self._news_cursors = {}
        self._headline = None
        self._headline_sequence = None
        self._headline_slot = None
        self._regular_pages = 0
        self._active_idle_entry = None
        self._observed_live = set()
        self._pending_finals = {}
        self._game_selection_options = {}
        self._cadence_pages = {}
        self.set_active_sport(active_sport)

    def set_bullpen_slots(self, slots):
        """Configure ordered, opt-in supplemental slots for every sport."""
        with self._lock:
            new_slots = tuple(slots)
            previous = ({self._plugin_key(i, plugin): i
                         for i, plugin in enumerate(self.bullpen_slots)}
                        if self._fair is not None else {})
            for health in ('_bullpen_failures', '_bullpen_error_types', '_bullpen_retry_at'):
                old_values = getattr(self, health)
                setattr(self, health, {i: old_values[previous[key]] for i, plugin in enumerate(new_slots)
                                      if (key := self._plugin_key(i, plugin)) in previous
                                      and previous[key] in old_values})
            self.bullpen_slots = new_slots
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
        return ("mlb", "nhl") + (("nba",) if self.nba is not None else ()) + (("wnba",) if self.wnba is not None else ()) + (("nfl",) if self.nfl is not None else ()) + (("cfb",) if self.cfb is not None else ()) + (("mls",) if self.mls is not None else ()) + (("nwsl",) if self.nwsl is not None else ()) + (("english",) if self.english is not None else ()) + (("f1",) if self.f1 is not None else ()) + (("nascar",) if self.nascar is not None else ())

    def configure_rotation(self, enabled_sports, interval=12, preferred="mlb", *, maximum_wait=None):
        supported = self._supported()
        enabled = tuple(s for s in supported if s in enabled_sports)
        if not enabled or preferred not in supported:
            raise ValueError("Invalid sport rotation")
        if type(interval) not in (int, float) or not 1 <= interval <= 3600:
            raise ValueError("Invalid sport rotation interval")
        with self._lock:
            if maximum_wait is not None:
                self._fair.maximum_wait = validate_maximum_wait(maximum_wait)
            self._enabled = enabled
            self._auto_rotation = len(enabled) > 1
            self._active = preferred if preferred in enabled else enabled[0]
            self._interval = interval
            self._started = self.clock()

    def _renderer(self, sport):
        return {"mlb": self.mlb, "nhl": self.nhl, "nba": self.nba,
                "wnba": self.wnba, "nfl": self.nfl, "cfb": self.cfb, "mls": self.mls, "nwsl": self.nwsl, "english": self.english, "f1": self.f1, "nascar": self.nascar}.get(sport)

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

    def _rotation_games(self, settings):
        idle, live = {}, {}
        for sport in self._enabled:
            adapter = self._renderer(sport)
            if adapter is None:
                continue
            try:
                games = adapter.rotation_games()
            except Exception as exc:
                self._provider_errors[f'games:{sport}'] = type(exc).__name__
                continue
            seconds = settings.get(sport, {}).get('rotation_seconds', self._interval)
            for game in games:
                game_id = next((str(value) for name in ('game_id', 'game_pk', 'match_id')
                                if (value := getattr(game, name, None)) is not None), None)
                if game_id is None:
                    continue
                league = getattr(game, 'league', sport)
                game_live = game.status.strip().lower() in LIVE_STATES
                key = f'game:{sport}:{league}:{game_id}'
                draw = adapter.frame_for_game
                if sport in ('mlb', 'f1', 'nascar'):
                    render = lambda elapsed, draw=draw, game=game: draw(game, elapsed=elapsed)
                else:
                    render = lambda elapsed, draw=draw, game=game: draw(game)
                (live if game_live else idle)[key] = Content(
                    seconds, render, sport=sport, game=game)
        return idle, live

    def _retain_final_scores(self, idle, live, settings):
        options = {
            sport: (entry.get('mode'), tuple(entry.get('favorite_teams', ())),
                    tuple(entry.get('enabled_leagues', ())))
            for sport in self._enabled for entry in (settings.get(sport, {}),)
        }
        changed = {sport for sport, selection in self._game_selection_options.items()
                   if options.get(sport) != selection}
        self._game_selection_options = options
        for key, entry in tuple(self._pending_finals.items()):
            current = idle.get(key)
            if (entry.sport in changed or key in live or
                    (current and current.game.status.strip().lower() not in FINAL_STATES)):
                del self._pending_finals[key]
        for key, entry in idle.items():
            if (key in self._observed_live and entry.sport not in changed
                    and entry.game.status.strip().lower() in FINAL_STATES):
                self._pending_finals[key] = entry
        self._observed_live = set(live)
        for key, entry in self._pending_finals.items():
            idle.setdefault(key, entry)

    def _supplemental_content(self, idle, settings, now, plugins):
        directory = getattr(self.mlb, 'directory', None)
        if directory is not None:
            self._time_content(idle, directory)
        if self.standings_rotation is not None:
            standings = self.standings_rotation
            def unavailable(league, exc):
                self._provider_errors[f'standings:{league}'] = type(exc).__name__

            pages = standings.rotation_pages(on_error=unavailable)
            for (league, group), sections in pages.items():
                idle[f'standings:{league}:{group}'] = Content(
                    standings.page_seconds,
                    lambda elapsed, sections=sections: standings.render_pages(sections, elapsed))
        if self.news is not None:
            self._news_content(idle, settings.get('news', {}))
        for index, (plugin, eligible, _, seconds, cadence) in plugins.items():
            if not eligible:
                continue
            key = self._plugin_key(index, plugin)
            idle[key] = Content(
                seconds,
                lambda elapsed, index=index, plugin=plugin: self._draw_plugin(index, plugin, elapsed, ("idle", self._fair.turn)),
                cadence=cadence)

    def _time_content(self, idle, directory):
        try:
            preferences = load_time_weather(directory)
        except Exception as exc:
            self._provider_errors['time-weather'] = type(exc).__name__
            preferences = {}
        if preferences.get('clock_enabled') and (Path(directory) / 'time_weather.json').exists():
            idle['clock'] = Content(self._interval, lambda elapsed: ClockScreen(
                preferences['timezone'], preferences['time_format']).render(),
                cadence=preferences['rotation_interval'])
        weather = getattr(self.mlb, 'weather', None)
        if weather is not None and (preferences.get('weather_enabled') or preferences.get('forecast_enabled')):
            try:
                snapshot = weather.snapshot()
            except Exception as exc:
                self._provider_errors['weather'] = type(exc).__name__
            else:
                if snapshot is not None and preferences.get('weather_enabled'):
                    idle['weather'] = Content(self._interval, lambda elapsed: WeatherScreen(
                        snapshot, preferences['temperature_unit']).render(),
                        cadence=preferences['rotation_interval'])
                if preferences.get('forecast_enabled') and getattr(snapshot, 'forecast', ()):
                    idle['weather-forecast'] = Content(15, lambda elapsed: ForecastScreen(
                        snapshot.forecast, preferences['temperature_unit']).render(),
                        cadence=preferences['rotation_interval'])
        try:
            opening = current_countdown(
                directory, provider=getattr(self.mlb, 'opening_feed', None),
                season_active=False, live_game=False)
        except Exception as exc:
            self._provider_errors['countdown'] = type(exc).__name__
        else:
            if opening is not None:
                idle['countdown'] = Content(self._interval,
                                            lambda elapsed: SeasonCountdownScreen(opening).render())

    def _news_content(self, idle, timing):
        try:
            items = self.news.items()
        except Exception as exc:
            self._provider_errors['news'] = type(exc).__name__
            return
        grouped = {}
        for item in items:
            key = item.source_id or f'news:{item.source.casefold()}'
            grouped.setdefault(key, []).append(item)
        self._news_cursors = {key: text for key, text in self._news_cursors.items()
                              if key in grouped}
        horizontal = timing.get('headline_mode') == 'horizontal'
        speed = timing.get('scroll_chars_per_second', 3)
        for key, headlines in grouped.items():
            strings = [item.text for item in headlines]
            previous = self._news_cursors.get(key)
            index = (strings.index(previous) + 1) % len(strings) if previous in strings else 0
            active = self._fair.active == key and self._headline_slot == self._fair.turn
            sequence = (self._headline_sequence if active and self._headline_sequence is not None
                        else None)
            ordered = headlines[index:] + headlines[:index]
            item = sequence.items[0] if sequence is not None else ordered[0]

            def render(elapsed, ordered=ordered):
                if self._headline_sequence is None:
                    self._headline_sequence = HeadlineSequence(ordered, speed, horizontal)
                sequence = self._headline_sequence
                shown, offset = sequence.at(elapsed if self._fair.confirmed else 0)
                self._headline = shown
                if sequence.horizontal:
                    return NewsHeadlineScreen(shown.text, shown.source, offset=offset,
                                              horizontal=True, repeat=False).render()
                return NewsHeadlineScreen(shown.text, shown.source, offset=offset).render()

            duration = timing.get('headline_seconds', 12)
            if sequence is not None and self._fair.confirmed:
                duration = self._active_idle_entry.seconds
            elif horizontal:
                duration = max(duration, 1 + NewsHeadlineScreen.ticker_seconds(item.text, speed))
            idle[key] = Content(duration, render, cadence=timing.get('rotation_interval', 5))

    @staticmethod
    def _plugin_key(index, plugin):
        return 'plugin:' + str(getattr(plugin, 'plugin_id', index))

    def _plugin_schedule_policy(self, plugin):
        policy = getattr(plugin, 'scheduling', None)
        return policy(self.wall_clock()) if callable(policy) else (True, False)

    def _plugin_candidates(self, now):
        """A broken schedule or duration must not abort the entire frame."""
        candidates = {}
        for index, plugin in enumerate(self.bullpen_slots):
            if now < self._bullpen_retry_at.get(index, 0):
                continue
            try:
                eligible, override = self._plugin_schedule_policy(plugin)
                if type(eligible) is not bool or type(override) is not bool:
                    raise ValueError('Invalid plugin scheduling policy')
                seconds = getattr(plugin, 'display_seconds', self._interval)
                if type(seconds) not in (int, float) or not math.isfinite(seconds):
                    raise ValueError('Invalid plugin display duration')
                seconds = max(1, min(3600, seconds))
                cadence = max(1, int(getattr(plugin, 'appearance_every_pages', 1)))
                candidates[index] = (plugin, eligible, override, seconds, cadence)
            except Exception as exc:
                self._record_plugin_failure(index, exc, retry=5)
                self._provider_errors[self._plugin_key(index, plugin)] = type(exc).__name__
        return candidates

    def _scheduled_override(self, now, plugins=None):
        candidates = {}
        if plugins is None:
            plugins = self._plugin_candidates(now)
        for index, (plugin, eligible, override, seconds, _) in plugins.items():
            if eligible and override:
                candidates[self._plugin_key(index, plugin)] = (index, plugin, seconds)
        rotation = self._override_rotation
        rotation.sync((Slot(key, seconds)
                       for key, (_, _, seconds) in candidates.items()), now)
        unavailable = set()
        while (key := rotation.select_current(now, unavailable=unavailable)) is not None:
            index, plugin, _ = candidates[key]
            try:
                frame = self._draw_plugin(index, plugin, rotation.elapsed(now), ("override", rotation.turn))
            except Exception:
                frame = None
            if frame is not None:
                rotation.rendered(self.clock())
                return key, frame
            unavailable.add(key)
            rotation.interrupt()
        return None

    def _record_plugin_failure(self, index, exc, retry=0):
        self._bullpen_error_types[index] = type(exc).__name__
        failures = self._bullpen_failures.get(index, 0) + 1
        self._bullpen_failures[index] = failures
        if failures >= 3:
            self._bullpen_retry_at[index] = self.clock() + 300
        elif retry:
            self._bullpen_retry_at[index] = self.clock() + retry

    def _draw_plugin(self, index, plugin, elapsed=None, turn=None):
        try:
            scheduled = getattr(plugin, 'scheduled_frame', None)
            frame = (scheduled(elapsed, turn) if callable(scheduled) and turn is not None
                     else plugin.frame(live_games=False, selected=True, now=self.clock()))
        except Exception as exc:
            self._record_plugin_failure(index, exc)
            raise
        if frame is not None:
            self._bullpen_failures.pop(index, None)
            self._bullpen_error_types.pop(index, None)
            self._bullpen_retry_at.pop(index, None)
        return frame

    def _draw_rotation(self, rotation, content, now, publish, *, preferred=None):
        is_idle = rotation is self._fair
        unavailable = {key for key in content if now < self._retry_at.get(key, 0)}
        deferred = {key for key, entry in content.items() if entry.cadence and
                    self._regular_pages - self._cadence_pages.get(key, 0) < entry.cadence}
        while (key := rotation.select_current(now, preferred=preferred, deferred=deferred,
                                      unavailable=unavailable)) is not None:
            entry = content[key]
            if is_idle and self._headline_slot != rotation.turn:
                self._headline = None
                self._headline_sequence = None
                self._headline_slot = rotation.turn
            try:
                frame = entry.render(rotation.elapsed(now))
            except Exception as exc:
                self._provider_errors[key] = type(exc).__name__
                frame = None
            if frame is not None:
                first_frame = not rotation.confirmed
                frame = self._publish(frame, publish, key, entry=entry,
                                      priority='normal' if is_idle else 'live')
                rotation.rendered(self.clock())
                if is_idle:
                    self._active_idle_entry = entry
                    if first_frame and entry.cadence:
                        self._cadence_pages[key] = self._regular_pages
                    if self._headline is not None:
                        self._news_cursors[key] = self._headline.text
                return frame
            self._provider_errors.setdefault(key, 'Unavailable')
            self._retry_at[key] = now + 5
            unavailable.add(key)
            rotation.interrupt()
        return None

    def _finish_idle_slot(self, now):
        key = self._fair.finish_due(now)
        if key is not None:
            if self._active_idle_entry.cadence == 0:
                self._regular_pages += 1
            self._pending_finals.pop(key, None)
            self._active_idle_entry = None

    def _publish(self, frame, publish, key, *, entry=None, priority='normal'):
        if self._frame_overlay is not None:
            frame = self._frame_overlay(frame)
        if publish is not None:
            publish(frame)
        self._published_frame = frame
        self._current_content = key
        self._current_entry = entry
        self._priority = priority
        return frame

    def _fair_frame(self, publish):
        now = self.clock()
        settings = self.settings_getter() if self.settings_getter is not None else {}
        self._provider_errors = {}
        idle, live = self._rotation_games(settings)
        self._live_sources = tuple(dict.fromkeys(entry.sport for entry in live.values()))
        for sport in self._enabled:
            adapter = self._renderer(sport)
            if hasattr(adapter, 'external_live_games'):
                adapter.external_live_games = bool(live)
        self._finish_idle_slot(now)
        self._retain_final_scores(idle, live, settings)
        plugins = self._plugin_candidates(now)
        self._supplemental_content(idle, settings, now, plugins)
        self._idle_slots = tuple(Slot(key, entry.seconds) for key, entry in idle.items())
        self._fair.sync(self._idle_slots, now)
        self._retry_at = {key: end for key, end in self._retry_at.items()
                          if end > now and (key in idle or key in live)}
        self._cadence_pages = {key: page for key, page in self._cadence_pages.items()
                               if key in idle}
        if settings.get('f1', {}).get('exclusive') and any(entry.sport == 'f1' for entry in live.values()):
            live = {key: entry for key, entry in live.items() if entry.sport == 'f1'}
        self._live_rotation.sync((Slot(key, entry.seconds) for key, entry in live.items()), now)
        override = self._scheduled_override(now, plugins)
        if override is not None:
            self._fair.pause(now)
            self._live_rotation.pause(now)
            return self._publish(override[1], publish, override[0], priority='plugin_override')
        if self.scoring_alerts is not None and self.alert_renderer is not None:
            event = self.scoring_alerts.next_alert(now, defer_start=True)
            if event is not None:
                self._fair.pause(now)
                self._live_rotation.pause(now)
                try:
                    frame = self.alert_renderer(event)
                    if frame is None:
                        raise ValueError('Scoring alert returned no frame')
                    frame = self._publish(frame, publish, f'alert:{event.sport}', priority='scoring_alert')
                except Exception:
                    self.scoring_alerts.render_failed(event)
                    raise
                self.scoring_alerts.rendered(event, self.clock())
                return frame
        for sport in ('f1', 'nascar'):
            if sport == 'nascar' and live and not any(entry.sport == sport for entry in live.values()):
                continue  # honor dedicated F1 live priority
            adapter = self._renderer(sport)
            if sport in self._enabled and adapter is not None:
                race_alert = adapter.alert_frame()
                if race_alert is not None:
                    self._fair.pause(now)
                    self._live_rotation.pause(now)
                    return self._publish(race_alert, publish, 'alert:'+sport, priority='race_alert')
        if live:
            self._fair.pause(now)
            frame = self._draw_rotation(self._live_rotation, live, now, publish)
            if frame is not None:
                return frame
            frame = Framebuffer(64, 32)
            return self._publish(frame, publish, None, priority='live')
        self._live_rotation.interrupt()
        preferred = list(self._pending_finals) or [
            key for key, entry in idle.items() if entry.sport == self._active]
        preferred = min(preferred, key=lambda key: self._fair.last_shown.get(key, float('-inf')),
                        default=None)
        frame = self._draw_rotation(self._fair, idle, now, publish, preferred=preferred)
        if frame is not None:
            return frame
        frame = splash()
        return self._publish(frame, publish, 'splash')

    def published_frame(self):
        with self._lock:
            return self._published_frame

    def rotation_diagnostics(self):
        with self._lock:
            data = self._fair.diagnostics(self._idle_slots, self.clock())
            data.update(
                current_source=self._current_content,
                selected_sport=self._current_entry.sport if self._current_entry else None,
                live_sports=list(self._live_sources),
                priority=self._priority,
                interruption=self._priority if self._priority != 'normal' else None,
                pending_finals=list(self._pending_finals),
                live_sources=list(self._live_rotation.eligible_since),
                live_last_displayed_at=dict(self._live_rotation.last_displayed_at),
                override_last_displayed_at=dict(self._override_rotation.last_displayed_at),
                provider_errors=dict(self._provider_errors),
                retrying_sources=list(self._retry_at),
            )
            return data

    def frame(self, *, publish=None):
        if self._fair is not None:
            with self._lock:
                self._sync_soccer_timezone()
                return self._fair_frame(publish)
        return self._legacy_frame()

    def _legacy_frame(self):
        self._sync_soccer_timezone()
        override = self._scheduled_override(self.clock())
        if override is not None:
            return override[1]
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
            if plugin_index >= 0 and self._plugin_schedule_policy(plugin_slots[plugin_index])[0]:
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
        if self._fair is not None:
            with self._lock:
                return self._current_entry.game if self._current_entry is not None else None
        sport = self._selected()
        renderer = self._renderer(sport)
        return renderer.game() if renderer is not None else None
