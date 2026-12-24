"""Engine-level tests: jobs, the stdio protocol, and the API with a fake server."""

from __future__ import annotations

import io
import json
import os
import threading
import time

import pytest

from core import api as api_module
from core.jobs import JobManager, redact
from core.models import Library, MediaItem
from core.rpc import RpcServer


def _wait(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


# -------------------------------------------------------------------- jobs

def test_job_runs_and_reports():
    events = []
    jobs = JobManager(lambda e, d: events.append((e, d)))

    def work(job):
        job.log("hello", "ok")
        job.progress(1, 1)
        return {"n": 1}

    job = jobs.submit("x", "Test", work)
    assert _wait(lambda: job.status == "done")
    assert job.result == {"n": 1}
    assert any(e == "log" and d["message"] == "hello" for e, d in events)
    jobs.shutdown()


def test_job_cancel_and_failure():
    jobs = JobManager(lambda e, d: None)
    started = threading.Event()

    def slow(job):
        started.set()
        while not job.cancelled():
            time.sleep(0.01)

    job = jobs.submit("x", "Slow", slow)
    queued = jobs.submit("x", "Queued", lambda job: None)
    assert started.wait(2)
    assert jobs.cancel(queued.id) and queued.status == "cancelled"
    jobs.cancel(job.id)
    assert _wait(lambda: job.status == "cancelled")

    bad = jobs.submit("x", "Bad", lambda job: 1 / 0, lane="quick")
    assert _wait(lambda: bad.status == "failed")
    assert "division" in bad.error
    jobs.shutdown()


def test_quick_lane_is_not_blocked_by_library_lane():
    jobs = JobManager(lambda e, d: None)
    release = threading.Event()
    long_job = jobs.submit("x", "Long", lambda job: release.wait(5))
    quick = jobs.submit("x", "Quick", lambda job: "ok", lane="quick")
    assert _wait(lambda: quick.status == "done")
    assert long_job.status == "running"
    release.set()
    jobs.shutdown()


def test_redact_tokens():
    assert redact("http://h/x?X-Plex-Token=abc123&y=1") == "http://h/x?X-Plex-Token=[redacted]&y=1"
    assert "secret" not in redact("api_key=secret")


# --------------------------------------------------------------------- rpc

def test_rpc_round_trip():
    requests = "\n".join(json.dumps(r) for r in [
        {"id": 1, "method": "echo", "params": {"v": 2}},
        {"id": 2, "method": "boom"},
    ]) + "\n"
    out = io.StringIO()
    server = RpcServer(io.StringIO(requests), out)

    def call(method, params):
        if method == "boom":
            raise ValueError("bad thing")
        return params["v"] * 2

    server.serve(call)
    server._pool.shutdown(wait=True)
    lines = [json.loads(line) for line in out.getvalue().splitlines()]
    assert lines[0] == {"event": "ready", "data": None}
    by_id = {line.get("id"): line for line in lines[1:]}
    assert by_id[1]["result"] == 4
    assert by_id[2]["error"]["message"] == "bad thing"


# --------------------------------------------------------------------- api

class FakePlex:
    name = "plex"
    base_url = "http://plex"

    def __init__(self, items, root):
        self.items = items
        self.root = root
        self.is_connected = False

    def connect(self):
        self.is_connected = True

    def disconnect(self):
        self.is_connected = False

    def auth_headers(self):
        return {"X-Plex-Token": "t"}

    def thumbnail_path(self, item_id, path, w, h):
        return f"/photo?w={w}&url={path}"

    def get_library(self, name):
        return Library(name, "movie")

    def get_library_items(self, library, item_type=None):
        return list(self.items)

    def recently_added(self, library, limit=30):
        return sorted(self.items, key=lambda i: -(i.added_at or 0))[:limit]

    def fetch_item(self, item_id):
        return next(i for i in self.items if i.item_id == item_id)

    def get_seasons(self, show):
        return []

    def get_image_data(self, url):
        return None

    def supports_logos(self):
        return True

    def supports_native_themes(self):
        return False

    def list_libraries(self):
        return [Library("Movies", "movie")]


@pytest.fixture
def engine(tmp_path, monkeypatch, data_dir):
    root = tmp_path / "media"
    items = []
    for n in range(3):
        folder = root / f"Movie {n}"
        folder.mkdir(parents=True)
        items.append(MediaItem(item_id=str(n), title=f"Movie {n}", media_type="movie",
                               library="Movies", path=str(folder), poster_url=f"/thumb/{n}",
                               added_at=1000 + n, tmdb_id=str(n)))
    (root / "Movie 0" / "poster.jpg").write_bytes(b"x")
    fake = FakePlex(items, root)
    monkeypatch.setattr(api_module, "create_client", lambda cfg: fake)
    from core import context
    monkeypatch.setattr(context, "create_client", lambda cfg: fake)
    events = []
    instance = api_module.Api(lambda e, d: events.append((e, d)))
    instance.ctx.config["plex_token"] = "t"
    yield instance, events
    instance.jobs.shutdown()
    instance.ctx.db.close()


def _job(engine, result):
    api, _ = engine
    job = api.jobs.get(result["job"]["id"])
    assert _wait(lambda: job.status not in ("queued", "running"))
    return job


def test_api_info_and_unknown_command(engine):
    api, _ = engine
    info = api.call("app.info", {})
    assert info["server"] == "plex" and info["configured"]
    with pytest.raises(api_module.ApiError):
        api.call("nope", {})


def test_api_fs_list(engine, tmp_path):
    api, _ = engine
    (tmp_path / "media" / ".hidden").mkdir()
    listed = api.call("fs.list", {"path": str(tmp_path / "media")})
    assert [os.path.basename(d) for d in listed["dirs"]] == ["Movie 0", "Movie 1", "Movie 2"]
    assert listed["parent"] == str(tmp_path)
    assert api.call("fs.list", {})["dirs"]  # the mounts, or "/" when there are none
    with pytest.raises(api_module.ApiError):
        api.call("fs.list", {"path": str(tmp_path / "missing")})


def test_api_recent_items_are_presented(engine):
    api, _ = engine
    recent = api.call("library.recent", {"kind": "movies", "limit": 2})
    assert [i["item_id"] for i in recent["items"]] == ["2", "1"]
    assert recent["items"][0]["images"]["poster"].startswith("/photo?w=360")


def test_api_scan_then_items_show_asset_flags(engine):
    api, events = engine
    job = _job(engine, api.call("library.scan", {"kinds": ["movies"]}))
    assert job.status == "done", job.error
    assert job.result["found"] == 1
    items = {i["item_id"]: i for i in api.call("library.items", {"kind": "movies"})["items"]}
    assert items["0"]["assets"] == {"poster": "ok"}
    assert any(e == "library" for e, _ in events)


def test_api_item_detail_self_heals_index(engine):
    api, _ = engine
    detail = api.call("item.get", {"id": "0"})
    assert "poster" in detail["files"]
    assert api.ctx.index.has_asset("0", "poster")


def test_api_pending_flow(engine, monkeypatch):
    api, events = engine
    from core import youtube
    from core.models import YouTubeResult
    monkeypatch.setattr(youtube, "search_youtube",
                        lambda *a, **k: [YouTubeResult("Pick me", "https://youtu.be/1", 90, "", "1")])
    from core import assetdb
    monkeypatch.setattr(assetdb, "lookup_movie_theme", lambda item: None)
    job = _job(engine, api.call("assets.download", {"library": "movies", "types": ["theme"]}))
    assert job.status == "done", job.error
    pending = api.call("pending.list", {})["items"]
    assert len(pending) == 3
    assert pending[0]["candidates"][0]["title"] == "Pick me"

    def fake_audio(url, stem, settings=None, cancelled=None):
        open(str(stem) + ".mp3", "wb").write(b"x")
        return str(stem) + ".mp3"
    monkeypatch.setattr(youtube, "download_youtube_audio", fake_audio)
    job = _job(engine, api.call("pending.resolve", {"id": pending[0]["id"], "url": "https://youtu.be/1"}))
    assert job.status == "done", job.error
    api.call("pending.mark_none", {"id": pending[1]["id"]})
    api.call("pending.dismiss", {"id": pending[2]["id"]})
    assert api.call("pending.list", {})["items"] == []
    assert api.ctx.index.is_marked_none(pending[1]["item"]["item_id"], "theme")


def test_api_rejects_bad_manual_url(engine):
    api, _ = engine
    with pytest.raises(api_module.ApiError):
        api.call("assets.use_url", {"id": "0", "kind": "theme", "url": "not a url"})


def test_api_config_save_persists_flavor(engine, data_dir):
    api, events = engine
    info = api.call("config.save", {"config": {"ui_settings": {"flavor": "frappe"}}})
    assert info["flavor"] == "frappe"
    saved = json.loads((data_dir / "config.json").read_text())
    assert saved["ui_settings"]["flavor"] == "frappe"
    assert any(e == "config" for e, _ in events)


@pytest.mark.parametrize("error,expect", [
    ("HTTPConnectionPool: Failed to resolve 'server-ip' ([Errno 11001] getaddrinfo failed)", "check the Plex address"),
    ("(401) unauthorized", "rejected the token"),
    ("ConnectTimeoutError: timed out", "didn't answer in time"),
    ("Max retries exceeded (Connection refused)", "Is the server running"),
])
def test_friendly_connection_errors(error, expect):
    from core.context import friendly_connection_error
    message = friendly_connection_error({"active_server": "plex", "plex_url": "http://x:32400"}, Exception(error))
    assert expect in message
    assert "HTTPConnectionPool" not in message


def test_api_config_save_keeps_rose_pine_flavors(engine, data_dir):
    api, _ = engine
    for flavor in ("rosepine", "rosepine-moon", "rosepine-dawn"):
        assert api.call("config.save", {"config": {"ui_settings": {"flavor": flavor}}})["flavor"] == flavor
    assert json.loads((data_dir / "config.json").read_text())["ui_settings"]["flavor"] == "rosepine-dawn"
