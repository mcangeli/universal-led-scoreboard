import unittest
from types import SimpleNamespace
from universal_led.news_background import BackgroundNews


class NewsDiagnosticsTests(unittest.TestCase):
    def test_initial_diagnostics(self):
        worker = BackgroundNews('/unused', automatic=object())
        status = worker.diagnostics()
        self.assertFalse(status['running'])
        self.assertEqual(status['counts'], {})
        self.assertEqual(status['custom_errors'], {})
        self.assertIsNone(status['last_attempt'])
        self.assertIsNone(status['last_success'])
        self.assertIsNone(status['error'])

    def test_cached_counts_and_refresh_state(self):
        worker = BackgroundNews('/unused', automatic=object())
        worker._items = [SimpleNamespace(source='AP News')] * 28
        worker._custom_feed = SimpleNamespace(errors={'Other': 'timeout'})
        worker._last_attempt = 200
        worker._last_success = 100
        worker._error = 'refresh failed'
        status = worker.diagnostics()
        self.assertEqual(status['counts'], {'AP News': 28})
        self.assertEqual(status['custom_errors'], {'Other': 'timeout'})
        self.assertEqual(status['last_attempt'], 200)
        self.assertEqual(status['last_success'], 100)
        self.assertEqual(status['error'], 'refresh failed')
