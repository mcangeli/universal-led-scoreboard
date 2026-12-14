"""Shared live settings snapshot for native configurator and MLB preview."""
import threading
import time
from pathlib import Path
from .sport_settings import load_settings, validate_settings
from .mlb_runtime import select_games
from .game_interruptions import InterruptionPolicy, filter_interrupted_games
from .mlb_palette_v11 import MLBPaletteScreen
from .mlb_live_details import MLBLiveDetailsScreen
from .mlb_previous_play import MLBPreviousPlayScreen
from .mlb_classic import BaseballGame
from .display import splash
from .news_screen import NewsHeadlineScreen
from .clock_screen import ClockScreen
from .weather_screen import WeatherScreen
from .time_weather_settings import load_time_weather
from .config_store import read_config
from .screen_rotation import choose_screen
from .season_countdown_settings import current as current_countdown
from .season_countdown_screen import SeasonCountdownScreen
from .mlb_opening_feed import MLBOpeningDayFeed

from .score_freshness import display_games

class ConfiguredMLBRenderer:
    def __init__(self,directory,feed,news=None,weather=None):
        self.directory=directory
        self.feed=feed
        self.news=news
        self.weather=weather
        self.opening_feed=MLBOpeningDayFeed()
        self.external_live_games = False
        self._lock=threading.Lock()
        self._started=time.monotonic()
        self._supplemental_stride=1
        self._settings=load_settings(directory)

    def settings(self):
        with self._lock:
            return self._settings

    def apply(self,settings):
        with self._lock:
            # Some older callers overlay favorite_team onto a default settings dict.
            # Honor that explicit legacy override when both spellings are present.
            if 'favorite_team' in settings.get('mlb',{}):
                settings={**settings,'mlb':{**settings['mlb']}}
                settings['mlb']['favorite_teams']=[settings['mlb'].pop('favorite_team')]
            self._settings=validate_settings(settings)
            self._started=time.monotonic()

    def set_supplemental_stride(self, stride):
        """Advance supplemental slots once per MLB appearance in multisport mode."""
        if not isinstance(stride, int) or stride < 1:
            raise ValueError('stride must be a positive integer')
        with self._lock:
            self._supplemental_stride=stride
            self._started=time.monotonic()

    def _eligible_games(self, *, pool=None, games=None):
        """Return the provider snapshots eligible under the MLB selection policy."""
        current=self.settings()
        settings=current['mlb']
        all_games=display_games(self.feed) if games is None else games
        policy=InterruptionPolicy(**current.get('game_interruptions', {}))
        all_games=filter_interrupted_games(all_games, has_live_games=getattr(self, 'external_live_games', False),
                                           policy=policy)
        if pool is not None:
            all_games = [game for game in all_games if (game.status == 'live') == pool]
        favorites=set(settings.get('favorite_teams',settings.get('favorite_team',['ATL'])))
        selected=select_games(all_games,list(favorites),settings['mode'])
        favorite_live=[g for g in all_games if g.status=='live' and (g.away in favorites or g.home in favorites)]
        all_live=[g for g in all_games if g.status=='live']
        mode=settings['mode']
        if mode=='favorite':
            games=favorite_live or selected
        elif mode=='fallback':
            games=favorite_live or all_live or selected
        else:
            games=all_live or selected
        return games

    def rotation_games(self):
        games = tuple(display_games(self.feed))
        return self._eligible_games(pool=True, games=games) + self._eligible_games(pool=False, games=games)

    def _selection(self):
        games = self._eligible_games()
        if not games:
            return None, 0
        with self._lock:
            elapsed = max(0.0, time.monotonic() - self._started)
        slot = self.settings()['mlb']['rotation_seconds']
        game = games[int(elapsed // slot) % len(games)]
        return game, self._game_page(game, elapsed % slot, slot)

    def _game_page(self, game, within, slot):
        settings = self.settings()['mlb']
        # Three pages per selected game's own slot, regardless of how many
        # other games are in rotation. Live/final games have one stable page.
        page=min(2,int(within*3/slot)) if game.status=='pregame' else 0
        if game.status=='live':
            classic=settings.get('live_classic_percent',50)
            matchup=settings.get('live_matchup_percent',25)
            play=100-classic-matchup
            has_matchup=any(value is not None for value in (
                game.pitcher,game.batter,game.balls,game.strikes,
                game.pitch_count,game.pitch_speed_mph))
            weights=[(0,classic)]
            if matchup>0 and has_matchup:
                weights.append((3,matchup))
            if play>0 and (game.previous_play or '').strip():
                weights.append((4,play))
            total=sum(weight for _,weight in weights)
            position=within/slot*total
            cumulative=0
            for selected,weight in weights:
                cumulative+=weight
                if position<cumulative:
                    page=selected
                    break
        return page

    def has_games(self):
        policy=InterruptionPolicy(**self.settings().get('game_interruptions', {}))
        return bool(filter_interrupted_games(display_games(self.feed),
                    has_live_games=getattr(self, 'external_live_games', False), policy=policy))

    def has_live_games(self):
        """Check the cached MLB schedule, not just the current rotation slot.

        Favorite-only mode limits eligibility to configured teams; fallback and
        all-games modes allow any live matchup to take precedence.
        """
        games = display_games(self.feed)
        settings = self.settings()['mlb']
        if settings['mode'] == 'favorite':
            favorites = set(settings.get('favorite_teams',
                                         settings.get('favorite_team', ['ATL'])))
            return any(game.status == 'live' and
                       (game.away in favorites or game.home in favorites)
                       for game in games)
        return any(game.status == 'live' for game in games)

    def game(self):
        return self._selection()[0]

    def frame(self):
        game,page=self._selection()
        # Supplemental pages must not interrupt any eligible live MLB game,
        # even if the currently selected game is not live.
        if (game is None or game.status!='live') and not self.has_live_games():
            preferences=load_time_weather(self.directory)
            clock_enabled=preferences['clock_enabled'] and (Path(self.directory)/'time_weather.json').exists()
            snapshot=self.weather.snapshot() if preferences['weather_enabled'] and self.weather is not None else None
            headlines=self.news.items() if self.news is not None else []
            with self._lock:
                elapsed=max(0.0,time.monotonic()-self._started)
            slot=self.settings()['mlb']['rotation_seconds']
            opening = current_countdown(self.directory, season_active=game is not None,
                                        provider=self.opening_feed)
            selected=choose_screen(int(elapsed//(slot*self._supplemental_stride)),has_game=game is not None,
                                   clock=clock_enabled,weather=snapshot is not None,
                                   news=bool(headlines),countdown=opening is not None)
            if selected=='countdown':
                return SeasonCountdownScreen(opening).render()
            if selected=='clock':
                return ClockScreen(preferences['timezone'],preferences['time_format']).render()
            if selected=='weather':
                return WeatherScreen(snapshot,preferences['temperature_unit']).render()
            if selected=='news':
                options=self.settings()['news']
                duration=options['headline_seconds']
                local=elapsed%slot
                index=int(elapsed//slot)%len(headlines)
                offset=int((local%duration)*options['scroll_chars_per_second'])
                item=headlines[index]
                return NewsHeadlineScreen(item.text,item.source,offset=offset).render()
            if selected=='splash':
                return splash()
        if not game:
            return splash()
        within = 0
        slot = 1
        if page in (3, 4):
            with self._lock:
                elapsed = max(0.0, time.monotonic() - self._started)
            slot = self.settings()['mlb']['rotation_seconds']
            within = elapsed % slot
        return ConfiguredMLBRenderer._render_game(self, game, page, within, slot)

    def frame_for_game(self, game, *, elapsed=0):
        slot = self.settings()['mlb']['rotation_seconds']
        return self._render_game(game, self._game_page(game, elapsed, slot), elapsed, slot)

    def _render_game(self, game, page, within, slot):
        palette = read_config(self.directory)
        if page==3:
            # About three glyphs per second; short surnames remain stationary.
            offset=int(within*3)
            return MLBLiveDetailsScreen(game,palette['scoreboard'],offset=offset).render()
        if page==4:
            mlb=self.settings()['mlb']
            classic=mlb.get('live_classic_percent',50)
            matchup=mlb.get('live_matchup_percent',25)
            play=100-classic-matchup
            has_matchup=any(value is not None for value in (
                game.pitcher,game.batter,game.balls,game.strikes,
                game.pitch_count,game.pitch_speed_mph))
            total=classic+(matchup if has_matchup else 0)+play
            play_start=slot*(total-play)/total
            offset=int(max(0,within-play_start)*5)
            return MLBPreviousPlayScreen(game,offset,palette['scoreboard']).render()
        return MLBPaletteScreen(game,palette['teams'],palette['scoreboard'],pregame_page=page).render()
