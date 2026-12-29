import json
from datetime import date
from unittest.mock import MagicMock

import pytest

# import the code to be tested
import sys
sys.path.append("..")
import shelfslide
import src.book as Book

def test_load_simple_bookLibrary():

    list = shelfslide.load_simple_bookLibrary(".")

    # list must be empty
    assert len(list) == 0

    pass


def test_generate_coverfilename():
    assert shelfslide.generate_coverfilename("J.R.R. Tolkien", "The Hobbit") == "j.r.r.-tolkien_the-hobbit.jpg"


def test_file_is_media_accepts_known_extensions():
    assert shelfslide.file_is_media("doc/logo.jpeg")
    assert shelfslide.file_is_media("books/media/ideogram_1.jpeg")


def test_file_is_media_rejects_unknown_extension():
    assert not shelfslide.file_is_media("README.md")


def test_file_is_media_rejects_missing_file():
    assert not shelfslide.file_is_media("books/media/does-not-exist.jpg")


def test_sort_books_asc_orders_by_date():
    books = [
        Book.Book("B", "x", "c", "2024-03-01"),
        Book.Book("A", "x", "c", "2024-01-01"),
    ]
    result = shelfslide.sort_books(books, "asc")
    assert [b.title for b in result] == ["A", "B"]


def test_sort_books_desc_orders_by_date():
    books = [
        Book.Book("A", "x", "c", "2024-01-01"),
        Book.Book("B", "x", "c", "2024-03-01"),
    ]
    result = shelfslide.sort_books(books, "desc")
    assert [b.title for b in result] == ["B", "A"]


def test_sort_books_unknown_mode_returns_unchanged():
    books = [Book.Book("A", "x", "c", "1"), Book.Book("B", "x", "c", "2")]
    assert shelfslide.sort_books(books, "unknown") == books


@pytest.mark.parametrize("read_filter, expected", [
    ("this_year", ["2025-01-01", "2025-01-02"]),
    ("last_365_days", ["2024-01-04", "2024-02-29", "2024-12-31", "2025-01-01", "2025-01-02"]),
])
def test_read_filter_boundaries_across_leap_year(read_filter, expected):
    dates = ["2024-01-03", "2024-01-04", "2024-02-29", "2024-12-31",
             "2025-01-01", "2025-01-02", "2025-01-03"]
    entries = [{"date": value} for value in dates]
    selected = shelfslide.filter_read_dates(entries, read_filter, date(2025, 1, 2))
    assert [book["date"] for book in selected] == expected


def test_invalid_read_filter():
    with pytest.raises(ValueError, match="books.readFilter"):
        shelfslide.filter_read_dates([], "unknown", date(2025, 1, 2))


def test_read_filter_skips_unusable_dates(caplog):
    entries = [{"title": "No date"}, {"title": "Invalid", "date": "2025-02-29"},
               {"title": "Valid", "date": "2025-03-01"}]
    assert shelfslide.filter_read_dates(entries, "this_year", date(2025, 3, 2)) == [entries[2]]
    assert "No date" in caplog.text
    assert "Invalid" in caplog.text


def test_library_refresh_uses_current_date_before_downloading(tmp_path, monkeypatch):
    clock = MagicMock(wraps=date)
    monkeypatch.setattr(shelfslide, "date", clock)
    download = MagicMock(return_value=True)
    monkeypatch.setattr(shelfslide, "download_covers", download)
    config = {
        "books": {"dir": str(tmp_path), "git": False, "clean": False, "simpleMode": False},
        "slideshow": {"mode": "asc"},
    }
    entries = [
        {"title": day, "author": "A", "date": day, "cover": {"urlType": "link", "url": day}}
        for day in ["2025-01-02", "2024-12-31"]
    ]
    (tmp_path / "books.json").write_text(json.dumps({"read": entries}))

    clock.today.return_value = date(2024, 12, 31)
    # An existing config with no filter keeps all books in the chosen order.
    books = shelfslide.load_configured_books(config, offlineOnly=False)
    assert [book.date for book in books] == ["2024-12-31", "2025-01-02"]
    download.reset_mock()

    config["books"]["readFilter"] = "this_year"
    books = shelfslide.load_configured_books(config, offlineOnly=False)
    assert [book.date for book in books] == ["2024-12-31"]
    assert download.call_count == 1

    clock.today.return_value = date(2025, 1, 1)
    assert shelfslide.load_configured_books(config, offlineOnly=False) == []
    assert download.call_count == 1

    clock.today.return_value = date(2025, 1, 2)
    books = shelfslide.load_configured_books(config, offlineOnly=False)
    assert [book.date for book in books] == ["2025-01-02"]
    assert download.call_count == 2


def test_simple_mode_ignores_read_filter(tmp_path):
    cover = tmp_path / "book.jpg"
    cover.touch()
    books = shelfslide.update_bookLibrary(
        str(tmp_path), str(tmp_path), is_git=False, slide_mode="asc", offlineOnly=True,
        clean=False, simpleMode=True, read_filter="last_365_days",
    )
    assert [book.get_cover() for book in books] == [str(cover)]


def test_filtered_iso_dates_use_the_same_format_for_sorting():
    entries = [{"date": "20250102"}, {"date": "2025-02-01"}]
    selected = shelfslide.filter_read_dates(entries, "this_year", date(2025, 3, 1))
    assert sorted(book["date"] for book in selected) == ["2025-01-02", "2025-02-01"]
    assert entries[0]["date"] == "20250102"
