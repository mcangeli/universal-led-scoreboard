import subprocess
import unittest
from unittest.mock import Mock, patch

from universal_led.display import Framebuffer
from universal_led.multisport_runtime import MultiSportRenderer
from universal_led.update_indicator import (
    CHECK_INTERVAL, RETRY_INTERVAL, UPDATE_PIXEL, UpdateIndicator, check_update_status,
)


class UpdateIndicatorTests(unittest.TestCase):
    def test_offline_retry_keeps_last_status_then_clears_on_current_branch(self):
        check = Mock(side_effect=[
            {'branch': 'feature/test', 'installed': 'old', 'remote': 'new'},
            subprocess.TimeoutExpired('check', 20),
            {'branch': 'other-feature', 'installed': 'new', 'remote': 'new'},
        ])
        indicator = UpdateIndicator(check=check, clock=lambda: 123)
        frame = Framebuffer()
        self.assertIs(indicator.overlay(frame), frame)
        self.assertEqual(indicator.refresh(), CHECK_INTERVAL)
        previous = indicator.status
        self.assertEqual(previous.branch, 'feature/test')
        self.assertEqual(previous.checked_at, 123)
        self.assertEqual(indicator.refresh(), RETRY_INTERVAL)
        self.assertIs(indicator.status, previous)
        self.assertEqual(indicator.overlay(frame).pixels[31][63], UPDATE_PIXEL)
        self.assertEqual(indicator.refresh(), CHECK_INTERVAL)
        self.assertEqual(indicator.status.branch, 'other-feature')
        self.assertIs(indicator.overlay(frame), frame)

    def test_publisher_and_preview_share_the_overlay_without_mutating_source(self):
        check = Mock(return_value={'branch': 'feature/test', 'installed': 'old', 'remote': 'new'})
        indicator = UpdateIndicator(check=check)
        indicator.refresh()
        board = MultiSportRenderer(None, None, maximum_wait=300, frame_overlay=indicator.overlay)
        original = Framebuffer()
        original.pixel(0, 0, (255, 255, 255))
        output = []
        published = board._publish(original, output.append, 'example', priority='scoring_alert')
        self.assertIs(output[0], board.published_frame())
        self.assertIs(published, output[0])
        self.assertEqual(published.pixels[31][63], UPDATE_PIXEL)
        self.assertEqual(published.pixels[0][0], (255, 255, 255))
        self.assertEqual(original.pixels[31][63], (0, 0, 0))
        check.assert_called_once_with()

    @patch('universal_led.update_indicator.subprocess.run')
    def test_check_uses_existing_read_only_branch_helper_with_timeout(self, run):
        run.return_value.stdout = '{"branch":"feature/test","installed":"old","remote":"new"}'
        self.assertEqual(check_update_status()['branch'], 'feature/test')
        run.assert_called_once_with(['sudo', '-n', '/usr/local/libexec/uls-update-status'],
                                    capture_output=True, text=True, timeout=20, check=True)
