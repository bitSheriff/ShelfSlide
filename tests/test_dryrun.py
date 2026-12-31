import json
import sys
from unittest.mock import MagicMock

import pytest
import requests

import shelfslide


@pytest.fixture
def library(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    books = tmp_path / "my books"
    books.mkdir()
    (tmp_path / "config.yaml").write_text("books:\n  dir: my books\n")
    get = MagicMock()
    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(shelfslide.Display, "create_display", lambda *args: pytest.fail("display opened"))
    monkeypatch.setattr(shelfslide.subprocess, "run", lambda *args: pytest.fail("git invoked"))
    return books / "books.json", get


def run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["shelfslide.py", *args])
    with pytest.raises(SystemExit) as exit_info:
        shelfslide.main()
    return exit_info.value.code


def link(title, url):
    return {"title": title, "cover": {"urlType": "link", "url": url}}


def response(status=200, chunks=(b"cover",)):
    result = MagicMock(status_code=status)
    result.__enter__.return_value = result
    result.iter_content.return_value = chunks
    return result


def test_dryrun_checks_cached_links_without_updating_or_cleaning(library, monkeypatch, capsys):
    path, get = library
    (path.parents[1] / "config.yaml").write_text(
        "books:\n  dir: my books\n  simpleMode: true\n  git: true\n  clean: true\n"
    )
    cached = path.parent / "media/cache/author_title.jpg"
    cached.parent.mkdir(parents=True)
    cached.write_bytes(b"old cover")
    book = link("Title", "https://example.org/cover")
    book["author"] = "Author"
    data = json.dumps({"read": [book, {"cover": {"urlType": "local", "url": "local.jpg"}}]})
    path.write_text(data)
    get.return_value = response()

    assert run(monkeypatch, "--dryrun", "--update", "--clear") == 0
    get.assert_called_once_with(book["cover"]["url"], stream=True, timeout=10)
    assert "1 passed, 0 failed, 1 local" in capsys.readouterr().out
    assert path.read_text() == data
    assert cached.read_bytes() == b"old cover"


def test_dryrun_reports_each_failure_and_continues(library, monkeypatch, capsys):
    path, get = library
    books = [link(title, f"https://example.org/{title}") for title in ("Missing", "Slow", "Empty", "Good")]
    books.insert(1, link("Blank", None))
    path.write_text(json.dumps({"read": books}))
    get.side_effect = [response(404), requests.Timeout(), response(chunks=()), response()]

    assert run(monkeypatch, "-d") == 1
    output = capsys.readouterr()
    assert "1 passed, 4 failed" in output.out
    assert "Missing" in output.err and "404" in output.err
    assert "Blank" in output.err and "URL" in output.err
    assert "Slow" in output.err and "timed out" in output.err
    assert "Empty" in output.err and "empty" in output.err
    assert get.call_count == 4


def test_dryrun_detects_interrupted_download(library, monkeypatch, capsys):
    def interrupted():
        yield b"first chunk"
        raise requests.exceptions.ChunkedEncodingError()

    path, get = library
    path.write_text(json.dumps({"read": [link("Broken", "https://example.org/broken")]}))
    get.return_value = response(chunks=interrupted())

    assert run(monkeypatch, "-d") == 1
    assert "incomplete download" in capsys.readouterr().err
    get.return_value.__exit__.assert_called_once()


def test_dryrun_empty_list(library, monkeypatch, capsys):
    path, get = library
    path.write_text('{"read": []}')
    assert run(monkeypatch, "-d") == 0
    assert "0 passed, 0 failed" in capsys.readouterr().out
    get.assert_not_called()


def test_dryrun_refuses_offline_mode(library, monkeypatch, capsys):
    _, get = library
    assert run(monkeypatch, "-d", "-o") == 2
    assert "--offline" in capsys.readouterr().err
    get.assert_not_called()


@pytest.mark.parametrize("data", [None, "{", '{"read": null}', '{}'])
def test_dryrun_reports_unreadable_book_list(library, monkeypatch, capsys, data):
    path, get = library
    if data is not None:
        path.write_text(data)
    assert run(monkeypatch, "--dryrun") == 1
    assert "books.json" in capsys.readouterr().err
    get.assert_not_called()
