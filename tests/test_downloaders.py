"""Downloader behavior with a fake server and mocked YouTube."""

from __future__ import annotations

import os

import pytest

from core import config, themes, trailers, youtube
from core.models import Library, MediaItem, YouTubeResult
from core.pathmap import PathMapper
from core.posters import PosterDownloader


def _movie(path, **kw):
    return MediaItem(item_id="1", title="Movie", media_type="movie", year=2020,
                     library="Movies", path=str(path), tmdb_id="55", **kw)


def _cfg(**overrides):
    cfg = config.load()
    for section, values in overrides.items():
        cfg[section].update(values)
    return cfg


# ----------------------------------------------------------------- artwork

def test_poster_saved_in_configured_format(movie_dir, index, fake_server, make_image):
    server = fake_server(images={"/p": make_image("PNG")})
    downloader = PosterDownloader(server, _cfg(), index, PathMapper({}))
    assert downloader.save_item(_movie(movie_dir, poster_url="/p"), art=False, logo=False) == 1
    assert (movie_dir / "poster.jpg").exists()
    assert index.has_asset("1", "poster")


def test_existing_poster_in_other_format_is_not_duplicated(movie_dir, index, fake_server, make_image):
    (movie_dir / "poster.png").write_bytes(make_image("PNG"))
    server = fake_server(images={"/p": make_image()})
    downloader = PosterDownloader(server, _cfg(), index, PathMapper({}))
    assert downloader.save_item(_movie(movie_dir, poster_url="/p"), art=False, logo=False) == 0
    assert not (movie_dir / "poster.jpg").exists()
    assert server.requests == [], "no download when the asset already exists"


def test_overwrite_replaces_other_format(movie_dir, index, fake_server, make_image):
    (movie_dir / "poster.png").write_bytes(make_image("PNG"))
    server = fake_server(images={"/p": make_image()})
    downloader = PosterDownloader(server, _cfg(), index, PathMapper({}))
    assert downloader.save_item(_movie(movie_dir, poster_url="/p"), art=False, logo=False,
                                overwrite=True) == 1
    assert (movie_dir / "poster.jpg").exists()
    assert not (movie_dir / "poster.png").exists()


def test_logo_keeps_transparency_and_missing_logo_is_quiet(movie_dir, index, fake_server, make_image):
    logs = []
    server = fake_server(images={"/logo": make_image("PNG", mode="RGBA")})
    downloader = PosterDownloader(server, _cfg(), index, PathMapper({}),
                                  log=lambda m, level="info": logs.append(level))
    assert downloader.save_item(_movie(movie_dir, logo_url="/logo"), poster=False, art=False) == 1
    from PIL import Image
    assert Image.open(movie_dir / "logo.png").mode == "RGBA"

    other = movie_dir.parent / "Other"
    other.mkdir()
    logs.clear()
    downloader.save_items([_movie(other, logo_url="/none"), _movie(other, logo_url="/none")],
                          poster=False, art=False)
    assert "warn" not in logs and "error" not in logs


def test_season_posters_go_into_season_folders(tmp_path, index, fake_server, make_image):
    show_dir = tmp_path / "Show"
    (show_dir / "Season 01").mkdir(parents=True)
    show = MediaItem(item_id="7", title="Show", media_type="show", path=str(show_dir))
    seasons = [MediaItem(item_id="8", title="S1", media_type="season", season_number=1, poster_url="/s1"),
               MediaItem(item_id="9", title="S2", media_type="season", season_number=2, poster_url="/s2")]
    server = fake_server(images={"/s1": make_image(), "/s2": make_image()}, seasons={"7": seasons})
    downloader = PosterDownloader(server, _cfg(), index, PathMapper({}))
    assert downloader.save_seasons(show) == 2
    assert (show_dir / "Season 01" / "Season 01.jpg").exists()
    assert (show_dir / "Season 02.jpg").exists()


def test_parallel_library_sweep(tmp_path, index, fake_server, make_image):
    items = []
    for n in range(12):
        folder = tmp_path / f"M{n}"
        folder.mkdir()
        items.append(MediaItem(item_id=str(n), title=f"M{n}", media_type="movie",
                               path=str(folder), poster_url="/p"))
    server = fake_server(images={"/p": make_image()}, items=items)
    downloader = PosterDownloader(server, _cfg(), index, PathMapper({}))
    progress = []
    saved = downloader.save_library(Library("Movies", "movie"), art=False, logo=False,
                                    progress=lambda d, t: progress.append(d))
    assert saved == 12
    assert progress[-1] == 12


# ------------------------------------------------------------------ themes

@pytest.fixture
def no_db(monkeypatch):
    from core import assetdb
    for name in ("lookup_movie_theme", "lookup_tv_theme", "lookup_movie_trailer", "lookup_tv_trailer"):
        monkeypatch.setattr(assetdb, name, lambda item: None)


@pytest.fixture
def fake_download(monkeypatch):
    calls = []

    def audio(url, stem, settings=None, cancelled=None):
        path = str(stem) + ".mp3"
        open(path, "wb").write(b"mp3")
        calls.append(url)
        return path

    def video(url, stem, settings=None, cancelled=None):
        path = str(stem) + ".mp4"
        open(path, "wb").write(b"mp4")
        calls.append(url)
        return path

    monkeypatch.setattr(youtube, "download_youtube_audio", audio)
    monkeypatch.setattr(youtube, "download_youtube_video", video)
    return calls


def _results(*titles):
    return [YouTubeResult(t, f"https://youtu.be/{i}", 120, "", str(i)) for i, t in enumerate(titles)]


@pytest.mark.parametrize("title,expected", [
    ("Movie Original Soundtrack", True), ("Movie OST - Main", True), ("Main Theme", True),
    ("Ghost Busters full movie", False), ("Hosting the premiere", False),
])
def test_is_soundtrack_matches_whole_words(title, expected):
    assert themes.is_soundtrack(title) is expected


def test_soundtrack_mode_skips_playlists_and_filters(movie_dir, index, fake_server, monkeypatch,
                                                     no_db, fake_download):
    monkeypatch.setattr(youtube, "search_youtube_playlist",
                        lambda *a, **k: pytest.fail("soundtrack mode must not use playlists"))
    monkeypatch.setattr(youtube, "search_youtube",
                        lambda *a, **k: _results("Movie review", "Movie - Official Soundtrack"))
    downloader = themes.ThemeDownloader(fake_server(), _cfg(theme_settings={"fallback_mode": "soundtrack"}),
                                        index, PathMapper({}))
    result = downloader.save_item(_movie(movie_dir))
    assert result.status == "ok"
    assert fake_download == ["https://youtu.be/1"]
    assert (movie_dir / "theme.mp3").exists()


def test_ask_mode_returns_pending(movie_dir, index, fake_server, monkeypatch, no_db):
    monkeypatch.setattr(youtube, "search_youtube", lambda *a, **k: _results("A", "B"))
    downloader = themes.ThemeDownloader(fake_server(), _cfg(), index, PathMapper({}))
    result = downloader.save_item(_movie(movie_dir))
    assert result.status == "pending"
    assert [c.title for c in result.pending.candidates] == ["A", "B"]
    assert result.pending.save_dir == str(movie_dir)


def test_marked_none_and_existing_are_skipped(movie_dir, index, fake_server, no_db):
    downloader = themes.ThemeDownloader(fake_server(), _cfg(), index, PathMapper({}))
    index.mark_no_asset(_movie(movie_dir), "theme")
    assert downloader.save_item(_movie(movie_dir)).status == "skipped"
    index.clear_marker("1", "theme")
    (movie_dir / "theme.mp3").write_bytes(b"x")
    assert downloader.save_item(_movie(movie_dir)).message == "theme already present"


def test_native_plex_theme_first(movie_dir, index, fake_server, no_db):
    server = fake_server(images={"/theme": b"ID3"}, native_themes=True)
    downloader = themes.ThemeDownloader(server, _cfg(), index, PathMapper({}))
    result = downloader.save_item(_movie(movie_dir, theme_url="/theme"))
    assert (result.status, result.message) == ("ok", "native server theme")


def test_failed_community_link_falls_back_to_youtube(movie_dir, index, fake_server, monkeypatch):
    from core import assetdb
    monkeypatch.setattr(assetdb, "lookup_movie_theme", lambda item: "https://dead/link")
    monkeypatch.setattr(youtube, "download_youtube_audio",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("404")))
    monkeypatch.setattr(youtube, "search_youtube", lambda *a, **k: _results("A"))
    downloader = themes.ThemeDownloader(fake_server(), _cfg(), index, PathMapper({}))
    assert downloader.save_item(_movie(movie_dir)).status == "pending"


def test_missing_folder_fails_cleanly(tmp_path, index, fake_server, no_db):
    downloader = themes.ThemeDownloader(fake_server(), _cfg(), index, PathMapper({}))
    result = downloader.save_item(_movie(tmp_path / "nope"))
    assert result.status == "failed" and "path mapping" in result.message


def test_selection_downloads_and_records(movie_dir, index, fake_server, no_db, fake_download, data_dir):
    downloader = themes.ThemeDownloader(fake_server(), _cfg(), index, PathMapper({}))
    result = downloader.process_selection(_movie(movie_dir), str(movie_dir), "https://youtu.be/x")
    assert result.status == "ok"
    assert index.has_asset("1", "theme")
    record = (data_dir / "records" / "movie_themes.csv").read_text()
    assert "55,Movie,2020,https://youtu.be/x" in record


# ---------------------------------------------------------------- trailers

def test_trailer_named_after_media_file(movie_dir, index, fake_server, monkeypatch, no_db, fake_download):
    monkeypatch.setattr(youtube, "search_youtube", lambda *a, **k: _results("Trailer"))
    downloader = trailers.TrailerDownloader(fake_server(), _cfg(trailer_settings={"mode": "auto"}),
                                            index, PathMapper({}))
    item = _movie(movie_dir, media_file=str(movie_dir / "Movie (2020).mkv"))
    assert downloader.save_item(item).status == "ok"
    assert (movie_dir / "Movie (2020)-trailer.mp4").exists()
    assert downloader.save_item(item).status == "skipped"


def test_trailer_sweep_collects_pendings(tmp_path, index, fake_server, monkeypatch, no_db):
    monkeypatch.setattr(youtube, "search_youtube", lambda *a, **k: _results("T"))
    items = []
    for n in range(5):
        folder = tmp_path / f"M{n}"
        folder.mkdir()
        items.append(MediaItem(item_id=str(n), title=f"M{n}", media_type="movie", path=str(folder)))
    downloader = trailers.TrailerDownloader(fake_server(items=items), _cfg(), index, PathMapper({}))
    counts, pendings = downloader.save_library(Library("Movies", "movie"))
    assert counts["pending"] == 5 and len(pendings) == 5


def test_youtube_result_thumbnail():
    result = youtube._to_result({"id": "abc", "title": "T", "duration": 61})
    assert result.thumbnail == "https://i.ytimg.com/vi/abc/mqdefault.jpg"
    assert result.to_dict()["duration_text"] == "1:01"


def test_ffmpeg_location_setting(tmp_path):
    exe = tmp_path / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    exe.write_bytes(b"")
    exe.chmod(0o755)
    assert youtube.ffmpeg_path({"ffmpeg_location": str(exe)}) == str(exe)
