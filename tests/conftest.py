"""Test fixtures: an isolated data folder and an in-memory fake media server.

No test touches the network, a real media server, or the user's settings.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    folder = tmp_path / "appdata"
    monkeypatch.setenv("ASSETMANAGER_DATA", str(folder))
    # Never read or write the real keychain.
    from core import credentials
    monkeypatch.setattr(credentials, "_available", False)
    # Never adopt the developer's legacy config or index files.
    from core import config, paths
    monkeypatch.setattr(config, "LEGACY_CONFIG", tmp_path / "no-legacy" / "config.json")
    monkeypatch.setattr(paths, "APP_DIR", tmp_path / "no-legacy")
    return folder


@pytest.fixture
def db(tmp_path):
    from core.store import Database
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


@pytest.fixture
def index(db):
    from core.store import MediaIndex
    return MediaIndex(db, "plex")


class FakeServer:
    """Just enough of MediaServerClient for the downloaders."""

    name = "fake"

    def __init__(self, images=None, items=None, seasons=None, native_themes=False):
        self.images = images or {}
        self.items = items or []
        self.seasons = seasons or {}
        self.native_themes = native_themes
        self.requests: list[str] = []

    def get_image_data(self, url):
        self.requests.append(url)
        return self.images.get(url)

    def supports_logos(self):
        return True

    def supports_native_themes(self):
        return self.native_themes

    def get_library_items(self, library, item_type=None):
        return list(self.items)

    def get_seasons(self, show):
        return self.seasons.get(show.item_id, [])


@pytest.fixture
def fake_server():
    return FakeServer


def image_bytes(fmt="JPEG", size=(4, 6), mode="RGB"):
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new(mode, size, (200, 30, 30) if mode == "RGB" else (200, 30, 30, 128)).save(buf, format=fmt)
    return buf.getvalue()


@pytest.fixture
def make_image():
    return image_bytes


@pytest.fixture
def movie_dir(tmp_path):
    folder = tmp_path / "media" / "Movie (2020)"
    folder.mkdir(parents=True)
    (folder / "Movie (2020).mkv").write_bytes(b"x")
    return folder


def pytest_configure(config):
    os.environ.setdefault("PYTHONUTF8", "1")
