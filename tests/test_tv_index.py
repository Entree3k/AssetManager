"""TV shows in the index: their folders are found, every asset name the
servers read is counted, and season posters are tracked per show."""

from __future__ import annotations

from types import SimpleNamespace

from core import indexer
from core.models import MediaItem
from core.servers.plex import PlexClient
from core.store import seasons_complete


def _plex_show(key, title, locations=(), child_count=None):
    return SimpleNamespace(ratingKey=key, title=title, type="show", locations=list(locations),
                           guids=[], images=[], childCount=child_count, _autoReload=True)


class _Section:
    def __init__(self, objs):
        self.objs = objs

    def all(self):
        return self.objs


def test_plex_listing_fills_show_folders_from_full_metadata():
    listing = [_plex_show(1, "A", child_count=3), _plex_show(2, "B"), _plex_show(3, "C", ["/tv/C"])]
    full = {1: _plex_show(1, "A", ["/tv/A"], 3), 2: _plex_show(2, "B", ["/tv/B"], 2)}
    requested = []

    def fetch_items(path):
        requested.append(path)
        keys = path.rsplit("/", 1)[1].split(",")
        return [full[int(k)] for k in keys]

    client = PlexClient("http://plex", "t")
    client._plex = SimpleNamespace(library=SimpleNamespace(section=lambda name: _Section(listing)),
                                   fetchItems=fetch_items)
    items = client.get_library_items(SimpleNamespace(name="TV Shows"))

    assert [i.path for i in items] == ["/tv/A", "/tv/B", "/tv/C"]
    assert [i.child_count for i in items] == [3, 2, None]
    assert requested == ["/library/metadata/1,2"]  # one request, only for the shows missing one


def test_listing_without_a_folder_keeps_the_known_one(db):
    db.upsert_item("plex", MediaItem("7", "Show", "show", path="/tv/Show"))
    db.upsert_item("plex", MediaItem("7", "Show", "show", path=None, child_count=4))
    item = db.get_item("plex", "7")
    assert item.path == "/tv/Show" and item.child_count == 4


def test_find_assets_reads_every_server_naming(tmp_path):
    show = tmp_path / "Show"
    for sub in ("Season 01", "Season 02", "Specials", "Trailers"):
        (show / sub).mkdir(parents=True)
    for name in ("folder.jpg", "fanart.jpg", "clearlogo.png", "theme.mp3"):
        (show / name).write_bytes(b"x")
    (show / "Trailers" / "Official.mp4").write_bytes(b"x")
    (show / "Season 01" / "poster.jpg").write_bytes(b"x")       # inside the season folder
    (show / "season02-poster.png").write_bytes(b"x")              # Plex's show-folder name
    (show / "season-specials-poster.jpg").write_bytes(b"x")

    found = indexer.find_assets(MediaItem("1", "Show", "show"), str(show))
    assert found == {
        "poster": str(show / "folder.jpg"),
        "background": str(show / "fanart.jpg"),
        "logo": str(show / "clearlogo.png"),
        "theme": str(show / "theme.mp3"),
        "trailer": str(show / "Trailers" / "Official.mp4"),
        "season01": str(show / "Season 01" / "poster.jpg"),
        "season02": str(show / "season02-poster.png"),
        "season00": str(show / "season-specials-poster.jpg"),
    }


def test_this_apps_names_win_over_alternatives(tmp_path):
    movie = tmp_path / "Movie"
    movie.mkdir()
    for name in ("folder.jpg", "poster.png", "fanart.jpg", "background.jpg", "trailer.mp4", "Movie-trailer.mkv"):
        (movie / name).write_bytes(b"x")
    found = indexer.find_assets(MediaItem("1", "Movie", "movie"), str(movie))
    assert found["poster"].endswith("poster.png")
    assert found["background"].endswith("background.jpg")
    assert found["trailer"].endswith("Movie-trailer.mkv")


def test_seasons_complete_against_the_server_count():
    assert seasons_complete(3, 3) and seasons_complete(4, 3)
    assert not seasons_complete(2, 3)
    assert seasons_complete(1, None) and not seasons_complete(0, None)


def test_summary_counts_shows_with_every_season_poster(db, index, tmp_path):
    full = MediaItem("1", "Full", "show", library="TV", child_count=2)
    part = MediaItem("2", "Part", "show", library="TV", child_count=3)
    db.replace_library("plex", "TV", [full, part])
    poster = tmp_path / "p.jpg"
    poster.write_bytes(b"x")
    for item, seasons in ((full, 2), (part, 1)):
        for n in range(1, seasons + 1):
            index.record_asset(item, f"season{n:02d}", str(poster))
    assert index.summary()["coverage"]["show"]["seasons"] == 1
