"""Non-blocking MLB feed worker and game selection for Preview 7."""
from __future__ import annotations
import threading
import time
import json
from dataclasses import replace
from urllib.request import urlopen
from .mlb_live_feed import parse_live_pitch_details
from .mlb_data import MLBFeed
from .mlb_classic import BaseballGame
from .score_freshness import snapshot_expired

def select_games(games: list[BaseballGame], team: str | list[str] | None = 'ATL',
                 mode: str = 'fallback') -> list[BaseballGame]:
    """favorite: team only; fallback: team if playing else all; all: every game."""
    if mode not in ('favorite', 'fallback', 'all'):
        raise ValueError('mode must be favorite, fallback, or all')
    if mode == 'all' or not team:
        return list(games)
    favorites = {item.upper() for item in ([team] if isinstance(team,str) else team)}
    matches = [g for g in games if g.away in favorites or g.home in favorites]
    return matches if matches or mode == 'favorite' else list(games)

class BackgroundMLBFeed:
    """Only the worker calls the network. Browser requests read cached snapshots."""
    def __init__(self, feed: MLBFeed, fetch_live=None, on_games=None, *, clock=time.monotonic):
        self.feed = feed
        self.on_games = on_games
        self.fetch_live = fetch_live or self._fetch_live
        self.live_error: str | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._games: list[BaseballGame] = []
        self.last_error: str | None = None
        self.last_attempt: float | None = None
        self.last_success: float | None = None
        self._poll_started = None
        self._clock = clock
        self._source_clock = getattr(feed, 'clock', clock) if hasattr(feed, 'last_success') else clock
        self._snapshot_time = None

    @staticmethod
    def _fetch_live(game_pk):
        with urlopen(f'https://statsapi.mlb.com/api/v1.1/game/{game_pk}/feed/live',timeout=5) as response:
            return json.load(response)

    def refresh_once(self):
        games = self.feed.games()
        if self.feed.last_error is not None:
            # The schedule is authoritative. Do not fetch pitch details or
            # announce scores from a failed/cached schedule refresh.
            with self._lock:
                self.last_error = self.feed.last_error
                self.last_attempt = time.time()
            return
        observed = getattr(self.feed, 'last_success', self._clock())
        live_errors=[]
        enriched=[]
        for game in games:
            if game.status != 'live' or not isinstance(game.game_pk,int):
                enriched.append(game)
                continue
            try:
                details=parse_live_pitch_details(self.fetch_live(game.game_pk))
                enriched.append(replace(game,pitch_count=details.pitch_count,
                                        pitch_speed_mph=details.pitch_speed_mph,
                                        previous_play=details.previous_play))
            except Exception as exc:
                live_errors.append(f'{game.game_pk}: {exc}')
                enriched.append(game)
        games=enriched
        if self.on_games is not None and not snapshot_expired(observed, self._source_clock(), self.feed.refresh_seconds):
            self.on_games(games)
        now = time.time()
        with self._lock:
            self._games = games
            self.live_error = '; '.join(live_errors) if live_errors else None
            self.last_error = self.feed.last_error
            self.last_attempt = now
            if self.last_error is None:
                if observed != self._snapshot_time:
                    self.last_success = now
                self._snapshot_time = observed

    def start(self):
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name='mlb-feed', daemon=True)
        self._thread.start()

    def _run(self):
        while not self._stop.is_set():
            self._poll_started = time.monotonic()
            try:
                self.refresh_once()
            except Exception as exc:
                with self._lock:
                    self.last_error = str(exc)
                    self.last_attempt = time.time()
            finally:
                self._poll_started = None
            self._stop.wait(self.feed.refresh_seconds)

    def games(self):
        with self._lock:
            return list(self._games)

    def display_games(self):
        with self._lock:
            if snapshot_expired(self._snapshot_time, self._source_clock(), self.feed.refresh_seconds):
                return []
            return list(self._games)

    def status(self):
        with self._lock:
            stale = snapshot_expired(self._snapshot_time, self._source_clock(), self.feed.refresh_seconds)
            state = ('starting' if self.last_attempt is None else
                     'error' if self.last_error else 'stale' if stale else 'running')
            return {'state':state,'error':self.last_error,'games':len(self._games),
                    'last_attempt':self.last_attempt,'last_success':self.last_success,'snapshot_expired':stale}

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=10)
            if not self._thread.is_alive():
                self._thread = None
