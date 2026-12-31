from unittest.mock import Mock, call

import src.book as Book
import src.slideshow as Slideshow
from src.display import MockDisplay, WaveshareDisplay

COVERS = [
    "books/media/ideogram_1.jpeg",
    "books/media/ideogram_2.jpeg",
    "books/media/ideogram_3.jpeg",
]


def make_books():
    return [Book.Book(f"title{i}", "author", cover, "2024-01-01") for i, cover in enumerate(COVERS)]


def test_run_shows_next_book_and_wraps_around():
    display = MockDisplay()
    show = Slideshow.slideshow(600, make_books(), display)

    for cover in COVERS + [COVERS[0]]:
        show.run()
        assert display.last_image_path == cover


def test_run_wakes_display():
    display = MockDisplay()
    show = Slideshow.slideshow(600, make_books(), display)

    show.run()

    assert display.woke is True


def test_interrupt_update_fires_after_interval(monkeypatch):
    display = MockDisplay()
    show = Slideshow.slideshow(600, make_books(), display)
    assert show.interrupt_update is False

    future = Slideshow.time.time() + Slideshow.UPDATE_INTERVAL + 1
    monkeypatch.setattr(Slideshow.time, "time", lambda: future)
    show.run()

    assert show.interrupt_update is True


def test_run_with_empty_book_list_does_not_crash():
    display = MockDisplay()
    show = Slideshow.slideshow(600, [], display)

    show.run()

    assert display.last_image_path is None


def test_update_done_resets_state():
    display = MockDisplay()
    show = Slideshow.slideshow(600, make_books(), display)
    show.interrupt_update = True

    show.update_done(make_books())

    assert show.interrupt_update is False


def test_empty_refresh_keeps_display_by_default():
    display = MockDisplay()
    show = Slideshow.slideshow(600, make_books(), display)
    show.run()
    show.update_done([])
    assert display.cleared is False


def test_empty_filtered_refresh_clears_old_cover_only_once():
    display = MockDisplay()
    show = Slideshow.slideshow(600, make_books(), display)
    show.run()
    show.update_done([], clear_when_empty=True)
    assert display.cleared is True

    display.cleared = False
    show.update_done([], clear_when_empty=True)
    assert display.cleared is False

    show.update_done(make_books()[1:], clear_when_empty=True)
    show.run()
    assert display.last_image_path == COVERS[1]


def test_filtered_refresh_wakes_clears_and_sleeps_once(monkeypatch):
    driver = Mock()
    monkeypatch.setattr(WaveshareDisplay, "_init_epd", lambda self: setattr(self, "_epd", driver))
    display = WaveshareDisplay("epd7in5_V2", 800, 480, "BW", False)
    # The standalone clear command already has an awake display.
    display.display_clear()
    assert driver.mock_calls == [call.Clear(), call.sleep()]

    show = Slideshow.slideshow(600, make_books(), display)
    show.run()
    driver.reset_mock()

    show.update_done([], clear_when_empty=True)
    show.update_done([], clear_when_empty=True)

    assert driver.mock_calls == [call.init(), call.Clear(), call.sleep()]


def test_failed_clear_is_retried_at_the_next_empty_refresh():
    display = MockDisplay()
    display.display_clear = Mock(side_effect=[OSError("display busy"), None])
    show = Slideshow.slideshow(600, make_books(), display)

    show.update_done([], clear_when_empty=True)
    show.run()
    assert display.last_image_path is None
    show.update_done([], clear_when_empty=True)
    show.update_done([], clear_when_empty=True)
    assert display.display_clear.call_count == 2
