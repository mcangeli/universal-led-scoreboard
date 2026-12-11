import unittest
from universal_led.news_screen import headline_page, NewsHeadlineScreen
from universal_led.mlb_previous_play import wrap_play


class NewsHeadlinePagingTests(unittest.TestCase):
    def test_long_headline_advances_and_wraps(self):
        text='THE ATLANTA BRAVES WIN ANOTHER IMPORTANT BASEBALL GAME IN EXTRA INNINGS'
        lines=wrap_play(text,16)
        self.assertGreater(len(lines),3)
        self.assertEqual(headline_page(text,0),lines[:2])
        self.assertEqual(headline_page(text,16),lines[1:3])
        self.assertEqual(headline_page(text,16*(len(lines)-1)),lines[:2])

    def test_short_headline_stays_put(self):
        self.assertEqual(headline_page('BRAVES WIN',1000),['BRAVES WIN',''])

    def test_render_changes_on_page_boundary(self):
        text='THE ATLANTA BRAVES WIN ANOTHER IMPORTANT BASEBALL GAME IN EXTRA INNINGS'
        self.assertNotEqual(NewsHeadlineScreen(text,offset=0).render().pixels,
                            NewsHeadlineScreen(text,offset=16).render().pixels)

    def test_horizontal_ticker_keeps_moving_and_repeats(self):
        title = 'THE BRAVES WIN ANOTHER GAME'
        width = len(title) * 4 - 1
        def frame(offset):
            return NewsHeadlineScreen(title, 'AP', offset=offset, horizontal=True).render().pixels
        tail = width - 63
        self.assertNotEqual(frame(tail), frame(tail + 4))
        self.assertNotEqual(frame(tail + 4), frame(tail + 8))
        self.assertEqual(frame(0), frame(width + 13))
        self.assertEqual(frame(7), frame(width + 20))
        self.assertEqual(frame(0)[:9], frame(tail + 8)[:9])

    def test_single_scroll_does_not_repeat_beginning_alongside_tail(self):
        title = 'THE BRAVES WIN ANOTHER GAME'
        offset = (len(title) * 4 - 1) - 63 + 20
        repeating = NewsHeadlineScreen(title, offset=offset, horizontal=True).render()
        single = NewsHeadlineScreen(title, offset=offset, horizontal=True, repeat=False).render()
        self.assertNotEqual(repeating.pixels, single.pixels)
        self.assertEqual(repeating.pixels[:9], single.pixels[:9])

    def test_horizontal_short_headline_stays_centered(self):
        self.assertEqual(
            NewsHeadlineScreen('BRAVES WIN', horizontal=True).render().pixels,
            NewsHeadlineScreen('BRAVES WIN', offset=1000, horizontal=True).render().pixels)


if __name__=='__main__':
    unittest.main()
