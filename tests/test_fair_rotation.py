import unittest
from universal_led.fair_rotation import FairRotation, Slot


class FairRotationTests(unittest.TestCase):
    def test_every_source_receives_time(self):
        scheduler = FairRotation(60)
        slots = [Slot(key, 5) for key in ('games', 'clock', 'weather', 'rss:AP', 'plugin')]
        seen = set()
        for now in range(0, 60, 5):
            seen.add(scheduler.select(slots, now, preferred='games'))
            scheduler.rendered(now)
        self.assertEqual(seen, {slot.key for slot in slots})

    def test_maximum_wait_is_not_a_delay_for_nonpreferred_content(self):
        scheduler = FairRotation(300)
        slots = [Slot(key, 5) for key in ('favorite', 'clock', 'rss:AP', 'plugin:santa', 'plugin:fish')]
        seen = []
        for now in range(0, 50, 5):
            seen.append(scheduler.select(slots, now, preferred='favorite'))
            scheduler.rendered(now)
        expected = [slot.key for slot in slots]
        self.assertEqual(seen, expected * 2)
        self.assertLess(scheduler.last_shown['plugin:santa'], 50)

    def test_duration_and_repeated_frames(self):
        scheduler = FairRotation(10)
        slots = [Slot('a', 5), Slot('b', 5)]
        self.assertEqual(scheduler.select(slots, 0), 'a')
        scheduler.rendered(0)
        for now in range(1, 5):
            self.assertEqual(scheduler.select(slots, now), 'a')
            scheduler.rendered(now)
        self.assertEqual(scheduler.last_shown['a'], 0)
        self.assertEqual(scheduler.select(slots, 5), 'b')

    def test_capacity_warning(self):
        scheduler = FairRotation(10)
        slots = [Slot('a', 6), Slot('b', 6)]
        self.assertTrue(scheduler.diagnostics(slots, 0)['capacity_exceeded'])

    def test_interrupt_releases_slot(self):
        scheduler = FairRotation()
        slots = [Slot('a', 5), Slot('b', 5)]
        scheduler.select(slots, 0)
        scheduler.rendered(0)
        scheduler.interrupt()
        self.assertIsNone(scheduler.active)
        self.assertEqual(scheduler.select(slots, 1), 'b')
