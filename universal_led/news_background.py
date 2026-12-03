"""Non-blocking background headline cache for the display renderer."""
import threading
import logging

_LOG = logging.getLogger(__name__)
import time
from dataclasses import replace

from .automatic_news import AutomaticSportsNews
from .news_feeds import MultiSourceNewsFeed, NewsSource
from .news_settings import load_news_settings
from .ticker import normalize_items


def _cache_headlines(custom, automatic):
    """Bound each feed's cache independently and retain its display identity."""
    sources = {}
    for kind, items in (('rss', custom), ('sports-news', automatic)):
        for item in items:
            key = f'{kind}:{item.source.casefold()}'
            sources.setdefault(key, []).append(replace(item, source_id=key))
    return [item for source in sources.values()
            for item in normalize_items(source, max_items=30)]


class BackgroundNews:
    def __init__(self, directory, *, automatic=None, clock=None):
        self.directory = directory
        self.automatic = automatic if automatic is not None else AutomaticSportsNews()
        self.clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._items = []
        self._next = 0.0
        self._running = False
        self._thread = None
        self._custom_feed = None
        self._custom_sources = None
        self._last_success = None
        self._last_attempt = None
        self._error = None

    def start(self, settings_getter):
        if self._running and self._thread is not None and self._thread.is_alive():
            return
        self._running = True
        def worker():
            while self._running:
                if self.clock() >= self._next:
                    self._next = self.clock() + 60
                    with self._lock:
                        self._last_attempt = time.time()
                    try:
                        settings = settings_getter()
                        configured = load_news_settings(self.directory)
                        sources = [NewsSource(**source) for source in configured['sources']]
                        signature = tuple(sources)
                        if signature != self._custom_sources:
                            self._custom_feed = MultiSourceNewsFeed(sources) if sources else None
                            self._custom_sources = signature
                        custom = self._custom_feed.items() if self._custom_feed else []
                        automatic = self.automatic.items(settings)
                        items = _cache_headlines(custom, automatic)
                        with self._lock:
                            self._items = items
                            self._last_success = time.time()
                            self._error = None
                    except Exception as exc:
                        with self._lock:
                            self._error = str(exc)
                        # Preserve cached headlines; do not let one bad source kill polling.
                        _LOG.exception('Background news refresh failed')
                time.sleep(1)
        self._thread = threading.Thread(target=worker, daemon=True, name='scoreboard-news')
        self._thread.start()

    def items(self):
        with self._lock:
            return list(self._items)

    def diagnostics(self):
        with self._lock:
            counts = {}
            for item in self._items:
                counts[item.source] = counts.get(item.source, 0) + 1
            errors = dict(self._custom_feed.errors) if self._custom_feed else {}
            return {'counts': counts, 'custom_errors': errors,
                    'running': bool(self._thread and self._thread.is_alive()),
                    'last_attempt': self._last_attempt,
                    'last_success': self._last_success, 'error': self._error}

    def stop(self):
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=2)
