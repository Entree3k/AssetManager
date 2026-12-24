"""web.py (the Docker/Unraid server): auth, the cross-site guard, and file serving."""

from __future__ import annotations

import base64
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

import web


class FakeApp:
    def __init__(self):
        self.events = web.Events()
        self.calls = []

    def call(self, method, params):
        self.calls.append((method, params))
        return {"echo": method}


@pytest.fixture
def server(tmp_path, monkeypatch):
    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / "index.html").write_text("<html>ui</html>")
    monkeypatch.setattr(web, "UI_DIR", ui.resolve())
    monkeypatch.setattr(web, "PASSWORD", "")
    monkeypatch.setattr(web, "USERNAME", "")
    app = FakeApp()
    handler = type("H", (web.Handler,), {"app": app})
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", app
    httpd.shutdown()
    httpd.server_close()


def _req(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, resp.read(), resp.headers
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), exc.headers


def test_parse_range():
    assert web.parse_range("bytes=0-9", 100) == (0, 9)
    assert web.parse_range("bytes=90-", 100) == (90, 99)
    assert web.parse_range("bytes=-10", 100) == (90, 99)
    assert web.parse_range("bytes=50-500", 100) == (50, 99)
    assert web.parse_range("bytes=200-", 100) is None
    assert web.parse_range("bytes=x-", 100) is None
    assert web.parse_range(None, 100) is None


def test_api_call_needs_json(server):
    base, app = server
    body = json.dumps({"method": "app.info"}).encode()
    # A cross-site form post arrives as text/plain or form data: refused.
    assert _req(base + "/api/call", body, {"Content-Type": "text/plain"})[0] == 415
    assert app.calls == []
    status, out, _ = _req(base + "/api/call", body, {"Content-Type": "application/json"})
    assert status == 200 and json.loads(out) == {"result": {"echo": "app.info"}}


def test_password_required(server, monkeypatch):
    base, _ = server
    monkeypatch.setattr(web, "PASSWORD", "s3cret")
    assert _req(base + "/")[0] == 401
    bad = base64.b64encode(b"x:wrong").decode()
    assert _req(base + "/", headers={"Authorization": f"Basic {bad}"})[0] == 401
    good = base64.b64encode(b"anyone:s3cret").decode()
    assert _req(base + "/", headers={"Authorization": f"Basic {good}"})[0] == 200


def test_username_required_when_set(server, monkeypatch):
    base, _ = server
    monkeypatch.setattr(web, "PASSWORD", "s3cret")
    monkeypatch.setattr(web, "USERNAME", "admin")
    other = base64.b64encode(b"anyone:s3cret").decode()
    assert _req(base + "/", headers={"Authorization": f"Basic {other}"})[0] == 401
    good = base64.b64encode(b"admin:s3cret").decode()
    assert _req(base + "/", headers={"Authorization": f"Basic {good}"})[0] == 200


def test_static_never_leaves_ui_folder(server, tmp_path):
    base, _ = server
    (tmp_path / "secret.txt").write_text("nope")
    status, body, _ = _req(base + "/..%2Fsecret.txt")
    assert status == 200 and b"nope" not in body  # falls back to the UI


def test_thumb_serves_only_media_files(server, tmp_path):
    base, _ = server
    song = tmp_path / "theme.mp3"
    song.write_bytes(b"ID3" + bytes(range(97)))
    (tmp_path / "config.json").write_text('{"plex_token": "x"}')
    url = base + "/thumb/" + urllib.request.quote(f"file:{song}", safe="")
    status, body, headers = _req(url, headers={"Range": "bytes=0-9"})
    assert status == 206 and len(body) == 10 and headers["Content-Range"] == "bytes 0-9/100"
    status, body, _ = _req(url)
    assert status == 200 and len(body) == 100
    secret = base + "/thumb/" + urllib.request.quote(f"file:{tmp_path / 'config.json'}", safe="")
    assert _req(secret)[0] == 404
