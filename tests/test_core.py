"""Unit tests for the engine's building blocks."""

from __future__ import annotations

import json
import threading
import time

import pytest

from core import config, fsutil, indexer, titlecards
from core.models import MediaItem, YouTubeResult
from core.parallel import run_parallel
from core.pathmap import PathMapper


# ------------------------------------------------------------------ fsutil

@pytest.mark.parametrize("text,expected", [
    ("Show - S01E05 - Pilot", (1, 5)),
    ("show.s1.e12.mkv", (1, 12)),
    ("Daily S2024E103", (2024, 103)),
    ("Show 1x05 Title", (1, 5)),
    ("Show 2x105", (2, 105)),
    ("Movie 1920x1080 remux", None),
    ("x264 release", None),
    ("No episode here", None),
])
def test_parse_se(text, expected):
    assert fsutil.parse_se(text) == expected


def test_existing_image_any_extension(tmp_path):
    assert fsutil.existing_image(str(tmp_path), "poster") is None
    (tmp_path / "poster.webp").write_bytes(b"x")
    assert fsutil.existing_image(str(tmp_path), "poster").endswith("poster.webp")


def test_find_season_folder_and_video(tmp_path):
    (tmp_path / "Season 02").mkdir()
    (tmp_path / "Specials").mkdir()
    (tmp_path / "Season 02" / "Show S02E03.mkv").write_bytes(b"x")
    assert fsutil.find_season_folder(str(tmp_path), 2).endswith("Season 02")
    assert fsutil.find_season_folder(str(tmp_path), 0).endswith("Specials")
    assert fsutil.find_video_for_episode(str(tmp_path / "Season 02"), 2, 3).endswith(".mkv")


# ----------------------------------------------------------------- pathmap

def test_pathmap_longest_prefix_wins(tmp_path):
    local = tmp_path / "movies"
    local.mkdir()
    mapper = PathMapper({str(tmp_path / "other"): "/data", str(local): "/data/movies"})
    assert mapper.to_local("/data/movies/A (2020)") == str(local / "A (2020)")
    assert mapper.local_dir("/data/movies") == str(local)
    assert mapper.local_dir("/data/movies/missing") is None
    assert mapper.to_local(None) is None


# ------------------------------------------------------------------ config

def test_config_defaults_and_flavor_migration(data_dir):
    (data_dir).mkdir(parents=True, exist_ok=True)
    (data_dir / "config.json").write_text(json.dumps({
        "ui_settings": {"theme": "light"},
        "theme_settings": {"auth_method": "browser", "cookie_file": "./cookies.txt"},
        "index_settings": {"index_file": "./media_index.json"},
    }))
    cfg = config.load()
    assert cfg["ui_settings"]["flavor"] == "latte"
    assert "theme" not in cfg["ui_settings"]
    assert cfg["youtube_settings"]["auth_method"] == "browser"
    assert "auth_method" not in cfg["theme_settings"]
    assert "index_file" not in cfg["index_settings"]
    assert cfg["performance"]["workers"] == 6


def test_config_corrupt_file_is_backed_up(data_dir):
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "config.json").write_text("{not json")
    cfg = config.load()
    assert cfg["active_server"] == "plex"
    assert list(data_dir.glob("config.json.bak-*")), "broken config should be kept"


def test_config_save_round_trip_without_keychain(data_dir):
    cfg = config.load()
    cfg["plex_token"] = "abc"
    config.save(cfg)
    assert config.load()["plex_token"] == "abc"


def test_config_save_moves_tokens_to_keychain(data_dir, monkeypatch):
    from core import credentials
    vault = {}
    monkeypatch.setattr(credentials, "set", lambda k, v: vault.__setitem__(k, v) or True)
    monkeypatch.setattr(credentials, "get", lambda k: vault.get(k))
    cfg = config.load()
    cfg["plex_token"] = "secret-token"
    config.save(cfg)
    assert "secret-token" not in (data_dir / "config.json").read_text()
    assert config.load()["plex_token"] == "secret-token"


def test_youtube_opts_resolve_relative_to_data_dir(data_dir):
    cfg = config.load()
    opts = config.youtube_opts(cfg, "theme_settings")
    assert opts["cookie_file"].startswith(str(data_dir))
    assert opts["fallback_mode"] == "ask"


# ------------------------------------------------------------------- store

def _item(item_id="1", media_type="movie", **kw):
    return MediaItem(item_id=item_id, title=f"Title {item_id}", media_type=media_type,
                     library="Movies", **kw)


def test_index_record_has_prune(index, tmp_path):
    poster = tmp_path / "poster.jpg"
    poster.write_bytes(b"x")
    item = _item()
    index.record_asset(item, "poster", str(poster))
    index.record_asset(item, "theme", str(tmp_path / "theme.mp3"))
    assert index.has_asset("1", "poster")
    assert not index.has_asset("1", "theme"), "a recorded file that is gone is not present"
    assert index.prune_assets("1", ["poster"]) == 1
    assert index.item_count() == 1


def test_index_mark_none_survives_prune_and_download_clears(index, tmp_path):
    item = _item()
    index.mark_no_asset(item, "trailer")
    assert index.is_marked_none("1", "trailer") and index.has_asset("1", "trailer")
    index.prune_assets("1", [])
    assert index.is_marked_none("1", "trailer")
    trailer = tmp_path / "t.mp4"
    trailer.write_bytes(b"x")
    index.record_asset(item, "trailer", str(trailer))
    assert not index.is_marked_none("1", "trailer")


def test_index_disabled_records_nothing(db):
    from core.store import MediaIndex
    off = MediaIndex(db, "plex", enabled=False)
    off.record_asset(_item(), "poster", "x")
    assert not off.has_asset("1", "poster")
    assert off.item_count() == 0


def test_store_library_listing_and_summary(db, index, tmp_path):
    items = [_item("1"), _item("2"), _item("3")]
    db.replace_library("plex", "Movies", items)
    poster = tmp_path / "p.jpg"
    poster.write_bytes(b"x")
    index.record_asset(items[0], "poster", str(poster))
    index.mark_no_asset(items[1], "theme")
    listed = {d["item_id"]: d for d in db.list_items("plex", "movie")}
    assert listed["1"]["assets"] == {"poster": "ok"}
    assert listed["2"]["assets"] == {"theme": "none"}
    assert db.replace_library("plex", "Movies", items[:2]) == 1
    assert len(db.list_items("plex", "movie")) == 2
    summary = index.summary()
    assert summary["coverage"]["movie"] == {"total": 2, "poster": 1, "background": 0,
                                            "logo": 0, "theme": 0, "trailer": 0}
    assert summary["marked_none"] == 1


def test_store_upsert_keeps_library_membership(db):
    db.replace_library("plex", "Movies", [_item("1")])
    db.upsert_item("plex", _item("1", summary="new"), in_library=False)
    assert db.list_items("plex", "movie")[0]["summary"] == "new"


def test_store_pending_inbox(db):
    cand = [YouTubeResult("A", "https://y/a", 60, "u", "a", "thumb")]
    pid = db.add_pending("plex", "theme", _item(), "/dir", cand)
    again = db.add_pending("plex", "theme", _item(), "/dir2", cand)
    assert pid == again, "one pick per title and kind"
    entry = db.get_pending(pid)
    assert entry["save_dir"] == "/dir2"
    assert entry["candidates"][0]["video_id"] == "a"
    assert db.pending_count("plex") == 1
    db.delete_pending(pid)
    assert db.list_pending("plex") == []


def test_store_imports_legacy_json_once(db, tmp_path):
    legacy = tmp_path / "media_index_plex.json"
    legacy.write_text(json.dumps({"9": {"title": "Old", "media_type": "show", "library": "TV",
                                        "assets": {"poster": {"file_path": "/x/poster.jpg"},
                                                   "theme": {"none": True}}}}))
    assert db.import_legacy_index("plex", legacy) == 2
    assert db.import_legacy_index("plex", legacy) == 0
    assets = db.item_assets("plex", "9")
    assert assets["theme"]["none"] and assets["poster"]["file_path"] == "/x/poster.jpg"


def test_store_batch_is_thread_safe(db, index):
    def write(start):
        with index.batch():
            for n in range(start, start + 50):
                index.mark_no_asset(_item(str(n)), "theme")
    threads = [threading.Thread(target=write, args=(i * 100,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert index.item_count() == 200


# ---------------------------------------------------------------- parallel

def test_run_parallel_collects_results_and_errors():
    errors = []
    progress = []
    out = run_parallel(range(10), lambda n: 1 / (n - 3), workers=3,
                       progress=lambda d, t: progress.append((d, t)),
                       on_error=lambda item, exc: errors.append(item))
    assert errors == [3]
    assert len(out) == 9
    assert progress[-1] == (10, 10)


def test_run_parallel_stops_submitting_when_cancelled():
    started = []
    stop = threading.Event()

    def work(n):
        started.append(n)
        if n == 2:
            stop.set()
        time.sleep(0.01)
        return n

    run_parallel(range(200), work, workers=2, cancelled=stop.is_set)
    assert len(started) < 20


# ----------------------------------------------------------------- indexer

def test_find_assets_counts_every_format(tmp_path):
    show = tmp_path / "Show"
    (show / "Season 01").mkdir(parents=True)
    (show / "poster.webp").write_bytes(b"x")
    (show / "background.JPG").write_bytes(b"x")
    (show / "logo.png").write_bytes(b"x")
    (show / "theme.mp3").write_bytes(b"x")
    (show / "Show-trailer.mp4").write_bytes(b"x")
    (show / "Season 01" / "Season 01.webp").write_bytes(b"x")
    (show / "season2.jpg").write_bytes(b"x")
    found = indexer.find_assets(_item(media_type="show"), str(show))
    assert set(found) == {"poster", "background", "logo", "theme", "trailer", "season01", "season02"}


def test_scan_items_records_and_reports_missing(tmp_path, index):
    folder = tmp_path / "A"
    folder.mkdir()
    (folder / "poster.jpg").write_bytes(b"x")
    items = [_item("1", path="/srv/A"), _item("2", path="/srv/missing")]
    logs = []
    scanned, found, removed = indexer.scan_items(
        items, index, PathMapper({str(tmp_path): "/srv"}), workers=2,
        log=lambda m, level="info": logs.append((level, m)))
    assert (scanned, found, removed) == (1, 1, 0)
    assert index.has_asset("1", "poster")
    assert any(level == "warn" for level, _ in logs)


# ------------------------------------------------------------- title cards

def test_title_card_coverage(tmp_path):
    season = tmp_path / "Season 01"
    season.mkdir()
    (season / "Show S01E01.mkv").write_bytes(b"x")
    (season / "Show S01E01.jpg").write_bytes(b"x")
    (season / "Show S01E02.mkv").write_bytes(b"x")
    assert titlecards.coverage(str(tmp_path)) == {"episodes": 2, "with_cards": 1}


def _card(card_id, ext="jpg"):
    return {"id": card_id, "extension": ext}


def test_title_card_sets_from_mediux():
    bodies = [
        {"id": 7, "title": "Set #7", "creator": {"username": "ann"},
         "show": {"title": "Show", "year": 2008, "seasons": [
             {"seasonNumber": 2, "episodes": [{"episodeNumber": 1, "titlecard": _card("c21")}]},
             {"seasonNumber": 1, "episodes": [{"episodeNumber": 2, "titlecard": _card("c12", "png")},
                                              {"episodeNumber": 1, "titlecard": _card("c11")},
                                              {"episodeNumber": 3, "titlecard": None},
                                              {"episodeNumber": 4, "titlecard": _card("v", "svg")}]}]}},
        {"id": 8, "title": "Posters only", "show": {"seasons": [{"seasonNumber": 1, "poster": _card("p")}]}},
    ]
    sets = titlecards.sets_from_bodies(bodies)
    assert len(sets) == 1  # sets without cards are left out
    assert sets[0]["name"] == "Show (2008) Set" and sets[0]["creator"] == "ann"
    cards = sets[0]["cards"]
    assert [(c["season"], c["episode"]) for c in cards] == [(1, 1), (1, 2), (2, 1)]
    assert cards[1]["original"] == "https://img.mediux.io/assets/original/c12.png"
    assert cards[1]["url"] == "https://img.mediux.io/assets/jpg/c12.jpg"


def test_title_card_set_keeps_its_own_name():
    assert titlecards.set_name({"id": 3, "title": "Nobbs Edition", "show": {"title": "X"}}) == "Nobbs Edition"
    assert titlecards.set_name({"id": 3, "title": "Set #3", "show": {"title": "X"}}) == "X Set"


def test_title_card_download_saves_beside_episode(tmp_path, monkeypatch):
    season = tmp_path / "Season 01"
    season.mkdir()
    (season / "Show S01E01.mkv").write_bytes(b"x")
    fetched = []

    class Resp:
        ok, status_code, content = True, 200, b"png-bytes"
        headers = {"Content-Type": "image/png"}

    monkeypatch.setattr(titlecards.requests, "get", lambda url, **kw: fetched.append(url) or Resp())
    card = {"id": "c", "season": 1, "episode": 1, "url": "thumb", "original": "https://img/c.png"}
    missing = {**card, "episode": 9}
    assert titlecards.download_set({"cards": [card, missing]}, str(tmp_path)) == 1
    assert fetched == ["https://img/c.png"]
    assert (season / "Show S01E01.png").read_bytes() == b"png-bytes"
