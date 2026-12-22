"""The asset index end to end: what a scan records is what the library grid shows."""

from __future__ import annotations

import pytest

from core import api as api_module
from core.models import MediaItem
from tests.test_engine import FakePlex, _job


@pytest.fixture
def library(tmp_path, monkeypatch, data_dir):
    root = tmp_path / "media"
    movie = root / "Movie (2001)"
    show = root / "Show (2010)"
    for folder in (movie, show / "Season 01", show / "Season 02", show / "Specials"):
        folder.mkdir(parents=True)
    for name in ("poster.jpg", "background.png", "logo.png", "theme.mp3", "Movie (2001)-trailer.mp4"):
        (movie / name).write_bytes(b"x")
    for name in ("poster.jpg", "theme.mp3"):
        (show / name).write_bytes(b"x")
    (show / "Season 01" / "Season 01.jpg").write_bytes(b"x")  # inside the season folder
    (show / "season02.png").write_bytes(b"x")                    # beside the seasons
    (show / "Specials" / "Season 00.jpg").write_bytes(b"x")

    items = [
        MediaItem("10", "Movie", "movie", library="Movies", path=str(movie), poster_url="/p/10"),
        MediaItem("20", "Show", "show", library="TV Shows", path=str(show), poster_url="/p/20"),
    ]
    fake = FakePlex(items, root)
    from core import context
    monkeypatch.setattr(api_module, "create_client", lambda cfg: fake)
    monkeypatch.setattr(context, "create_client", lambda cfg: fake)
    events = []
    api = api_module.Api(lambda e, d: events.append((e, d)))
    api.ctx.config["plex_token"] = "t"
    yield api, events, movie, show
    api.jobs.shutdown()
    api.ctx.db.close()


def _flags(api, kind, item_id):
    items = api.call("library.items", {"kind": kind})["items"]
    return next(i for i in items if i["item_id"] == item_id)["assets"]


def test_scan_records_movie_and_show_assets(library):
    api, *_ = library
    job = _job((api, None), api.call("library.scan", {"kinds": ["movies"]}))
    assert job.status == "done", list(job.logs)
    assert job.result["scanned"] == 2

    assert _flags(api, "movies", "10") == {
        "poster": "ok", "background": "ok", "logo": "ok", "theme": "ok", "trailer": "ok"}
    assert _flags(api, "tv", "20") == {"poster": "ok", "theme": "ok", "seasons": 3}


def test_scan_follows_the_disk_both_ways(library):
    api, _, movie, show = library
    _job((api, None), api.call("library.scan", {}))
    (movie / "theme.mp3").unlink()
    (show / "background.jpg").write_bytes(b"x")
    (show / "Season 02" / "Season 02.jpg").write_bytes(b"x")  # a second copy changes nothing
    _job((api, None), api.call("library.scan", {}))

    assert "theme" not in _flags(api, "movies", "10")
    flags = _flags(api, "tv", "20")
    assert flags["background"] == "ok" and flags["seasons"] == 3


def test_unreachable_folder_keeps_what_was_recorded(library, tmp_path):
    api, _, movie, _ = library
    _job((api, None), api.call("library.scan", {}))
    movie.rename(tmp_path / "unmounted")  # e.g. the network share isn't mounted yet
    job = _job((api, None), api.call("library.scan", {}))
    assert any("not found on this computer" in line["message"] for line in job.logs)
    assert _flags(api, "movies", "10")["poster"] == "ok"


def test_opening_a_title_fixes_the_index_and_tells_the_grid(library):
    api, events, movie, show = library
    _job((api, None), api.call("library.sync", {}))
    # Loaded but never scanned: the grid knows of no assets.
    assert _flags(api, "tv", "20") == {}
    events.clear()
    api.call("item.get", {"id": "20", "refresh": False})
    assert _flags(api, "tv", "20") == {"poster": "ok", "theme": "ok", "seasons": 3}
    assert ("library", {"server": "plex"}) in events

    # Opening it again with nothing changed doesn't refresh the grid again.
    events.clear()
    api.call("item.get", {"id": "20", "refresh": False})
    assert ("library", {"server": "plex"}) not in events
