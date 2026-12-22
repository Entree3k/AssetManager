"""Connection status: reported to the app as it changes; failures aren't retried at once."""

from __future__ import annotations

from core import api as api_module, context
from core.models import MediaItem
from tests.test_engine import FakePlex


class DownPlex(FakePlex):
    attempts = 0

    def connect(self):
        DownPlex.attempts += 1
        raise ConnectionError("Max retries exceeded")


def _api(monkeypatch, client):
    monkeypatch.setattr(api_module, "create_client", lambda cfg: client)
    monkeypatch.setattr(context, "create_client", lambda cfg: client)
    events = []
    api = api_module.Api(lambda e, d: events.append((e, d)))
    api.ctx.config["plex_token"] = "t"
    return api, events


def test_connect_reports_status(data_dir, monkeypatch, tmp_path):
    api, events = _api(monkeypatch, FakePlex([], tmp_path))
    assert api.call("app.info", {})["connected"] is False
    assert api.call("server.connect", {}) == {"connected": True, "error": None}
    assert ("connection", {"connected": True, "error": None}) in events
    assert api.call("app.info", {})["connected"] is True
    events.clear()
    api.call("server.connect", {})
    assert not [e for e in events if e[0] == "connection"]  # only changes are sent
    api.jobs.shutdown()


def test_failed_connection_is_not_retried_by_every_call(data_dir, monkeypatch, tmp_path):
    DownPlex.attempts = 0
    api, events = _api(monkeypatch, DownPlex([], tmp_path))
    api.ctx.db.upsert_item("plex", MediaItem("1", "Show", "show", path=str(tmp_path)), in_library=True)

    result = api.call("server.connect", {})
    assert result["connected"] is False and "Couldn't connect to Plex" in result["error"]
    assert [d for e, d in events if e == "connection"] == [{"connected": False, "error": result["error"]}]
    assert api.call("app.info", {})["connection_error"] == result["error"]

    # A show page needs the server twice (item + seasons); it still opens, from the cache.
    detail = api.call("item.get", {"id": "1"})
    assert detail["title"] == "Show"
    assert DownPlex.attempts == 1

    # New settings clear the failure so the next call really tries again.
    api.ctx.apply_config(api.ctx.config)
    api.call("server.connect", {})
    assert DownPlex.attempts == 2
    api.jobs.shutdown()
