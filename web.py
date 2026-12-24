"""Asset Manager web server: the same engine, served to a browser (Docker / Unraid).

  GET  /                the built UI (app/dist, built with VITE_TARGET=web)
  POST /api/call        {"method", "params"} -> {"result": ...} | {"error": {"message": ...}}
  GET  /api/events      Server-Sent Events: every engine event, as {"event", "data"}
  GET  /thumb/<source>  images and audio for the UI — the desktop's thumb:// protocol
                        (see app/src-tauri/src/thumbs.rs for the source formats)

Environment:
  ASSETMANAGER_PORT      listen port (default 8745)
  ASSETMANAGER_PASSWORD  turns on HTTP Basic auth. Set it whenever the port is
                         reachable by anyone but you: the UI can read your server
                         token and write into your media folders.
  ASSETMANAGER_USERNAME  optional user name the password goes with (any name if unset)
  ASSETMANAGER_UI        folder of the built UI (default app/dist)
  ASSETMANAGER_DATA      data folder (settings, database, cookies, image cache)
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import mimetypes
import os
import queue
import shutil
import signal
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import requests

from engine import setup_logging

log = logging.getLogger("web")

ROOT = Path(__file__).resolve().parent
UI_DIR = Path(os.environ.get("ASSETMANAGER_UI") or ROOT / "app" / "dist").resolve()
PASSWORD = os.environ.get("ASSETMANAGER_PASSWORD", "")
USERNAME = os.environ.get("ASSETMANAGER_USERNAME", "")
MAX_BODY = 8 * 1024 * 1024
MAX_REMOTE = 40 * 1024 * 1024
CHUNK = 256 * 1024
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AssetManager/2.0"

# Same as the desktop shell: only media files, never arbitrary files.
LOCAL_MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
              ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".mp4": "video/mp4", ".m4v": "video/mp4",
              ".webm": "video/webm"}
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("text/javascript", ".js")

CSP = ("default-src 'self'; img-src 'self' data: blob: https://i.ytimg.com; media-src 'self'; "
       "style-src 'self' 'unsafe-inline'; font-src 'self' data:; connect-src 'self'; "
       "frame-src https://www.youtube-nocookie.com https://www.youtube.com; frame-ancestors 'none'")


def sniff(data: bytes) -> str:
    """Content type from the first bytes; servers are not always truthful."""
    if data[:2] == b"\xff\xd8":
        return "image/jpeg"
    if data[:4] == b"\x89PNG":
        return "image/png"
    if data[:3] == b"GIF":
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:3] == b"ID3" or data[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "audio/mpeg"
    return "application/octet-stream"


def parse_range(header: str | None, total: int) -> tuple[int, int] | None:
    """(start, end) inclusive for a single "bytes=a-b" range, or None to send it all."""
    if not header or not header.startswith("bytes=") or total == 0:
        return None
    start_s, _, end_s = header[6:].split(",")[0].strip().partition("-")
    try:
        if start_s:
            start = int(start_s)
            end = min(int(end_s), total - 1) if end_s else total - 1
        else:  # "bytes=-500": the last 500 bytes
            start, end = max(total - int(end_s), 0), total - 1
    except ValueError:
        return None
    return (start, end) if 0 <= start <= end else None


class Events:
    """Fans engine events out to every open /api/events stream."""

    def __init__(self):
        self._clients: list[queue.Queue] = []
        self._lock = threading.Lock()

    def emit(self, event: str, data) -> None:
        line = json.dumps({"event": event, "data": data}, default=str, separators=(",", ":"))
        with self._lock:
            for q in list(self._clients):
                try:
                    q.put_nowait(line)
                except queue.Full:  # a stalled tab: drop it, it reconnects
                    self._clients.remove(q)

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=2000)
        with self._lock:
            self._clients.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._clients:
                self._clients.remove(q)


class Thumbs:
    """Remote images through a disk cache; the media server's auth stays server-side."""

    def __init__(self, api):
        self.api = api
        self.limit = threading.Semaphore(12)
        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT

    @staticmethod
    def cache_dir() -> Path:
        from core import paths
        return paths.data_dir() / "thumbs"

    def size(self) -> int:
        return sum(f.stat().st_size for f in self.cache_dir().rglob("*") if f.is_file())

    def clear(self) -> None:
        shutil.rmtree(self.cache_dir(), ignore_errors=True)

    def fetch(self, source: str) -> bytes | None:
        headers: dict = {}
        if source.startswith("srv:"):
            auth = self.api.image_auth({})
            if not auth.get("base_url"):
                return None
            url, headers = auth["base_url"] + source[4:], auth.get("headers") or {}
        elif source.startswith(("https://", "http://")):
            url = source
        else:
            return None
        key = hashlib.sha256(url.encode()).hexdigest()
        file = self.cache_dir() / key[:2] / key
        if file.is_file():
            return file.read_bytes()
        with self.limit:
            if file.is_file():  # filled while this request waited
                return file.read_bytes()
            try:
                with self.session.get(url, headers=headers, timeout=30, stream=True) as resp:
                    if not resp.ok:
                        return None
                    data = bytearray()
                    for chunk in resp.iter_content(CHUNK):
                        data += chunk
                        if len(data) > MAX_REMOTE:
                            return None
            except requests.RequestException:
                return None
        if not data:
            return None
        file.parent.mkdir(parents=True, exist_ok=True)
        tmp = file.with_suffix(".part")
        tmp.write_bytes(data)
        os.replace(tmp, file)
        return bytes(data)


class Handler(BaseHTTPRequestHandler):
    server_version = "AssetManager"
    protocol_version = "HTTP/1.1"
    app: "WebApp"

    def log_message(self, fmt, *args):
        log.debug("%s %s", self.address_string(), fmt % args)

    # ---------------------------------------------------------------- helpers

    def _authorized(self) -> bool:
        if not PASSWORD:
            return True
        header = self.headers.get("Authorization", "")
        if header.startswith("Basic "):
            try:
                user, _, given = base64.b64decode(header[6:]).decode("utf-8").partition(":")
            except (ValueError, UnicodeDecodeError):
                return False
            user_ok = not USERNAME or hmac.compare_digest(user.encode(), USERNAME.encode())
            return hmac.compare_digest(given.encode(), PASSWORD.encode()) and user_ok
        return False

    def _send(self, status: int, body: bytes, mime: str, headers: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, payload) -> None:
        self._send(status, json.dumps(payload, default=str).encode(), "application/json",
                   {"Cache-Control": "no-store"})

    def _not_found(self) -> None:
        self._send(404, b"not found", "text/plain")

    def _gate(self) -> bool:
        if self._authorized():
            return True
        self._send(401, b"Sign in required", "text/plain",
                   {"WWW-Authenticate": 'Basic realm="Asset Manager", charset="UTF-8"'})
        return False

    # ------------------------------------------------------------------ verbs

    def do_GET(self):
        if not self._gate():
            return
        path = urlsplit(self.path).path
        if path == "/api/events":
            return self._events()
        if path.startswith("/thumb/"):
            return self._thumb(unquote(path[len("/thumb/"):]))
        if path.startswith("/api/"):
            return self._not_found()
        return self._static(path)

    do_HEAD = do_GET

    def do_POST(self):
        if not self._gate():
            return
        if urlsplit(self.path).path != "/api/call":
            return self._not_found()
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not 0 < length <= MAX_BODY:
            self.close_connection = True  # the unread body would corrupt the next request
            return self._json(413, {"error": {"message": "Bad request size"}})
        body = self.rfile.read(length)
        # A cross-site form or fetch can't send JSON without a CORS preflight,
        # which this server never approves — so other sites can't drive the API.
        if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
            return self._json(415, {"error": {"message": "Expected application/json"}})
        try:
            request = json.loads(body)
            method, params = str(request.get("method") or ""), request.get("params") or {}
        except (ValueError, AttributeError):
            return self._json(400, {"error": {"message": "Malformed request"}})
        try:
            self._json(200, {"result": self.app.call(method, params)})
        except Exception as exc:
            from core.api import ApiError
            from core.jobs import redact
            if not isinstance(exc, ApiError):
                log.exception("command %s failed", method)
            self._json(200, {"error": {"message": redact(str(exc)) or type(exc).__name__,
                                       "type": type(exc).__name__}})

    # --------------------------------------------------------------- handlers

    def _events(self) -> None:
        q = self.app.events.subscribe()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")  # nginx / Unraid reverse proxies
        self.end_headers()
        self.close_connection = True
        try:
            self.wfile.write(b'data: {"event":"ready","data":null}\n\n')
            self.wfile.flush()
            while True:
                try:
                    line = q.get(timeout=15)
                    self.wfile.write(f"data: {line}\n\n".encode())
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")  # finds closed tabs
                self.wfile.flush()
        except (OSError, ValueError):
            pass
        finally:
            self.app.events.unsubscribe(q)

    def _thumb(self, source: str) -> None:
        if source.startswith("file:"):
            return self._file(source[5:])
        data = self.app.thumbs.fetch(source)
        if not data:
            return self._not_found()
        self._send(200, data, sniff(data), {"Cache-Control": "max-age=86400"})

    def _file(self, raw: str) -> None:
        # shortcut: any media-typed file the container can see is served (same as the
        # desktop shell); limit to mapped folders if the container ever mounts more than media.
        path = Path(raw)
        mime = LOCAL_MIME.get(path.suffix.lower())
        if mime is None or not path.is_absolute() or not path.is_file():
            return self._not_found()
        total = path.stat().st_size
        span = parse_range(self.headers.get("Range"), total)
        start, end = span or (0, total - 1)
        self.send_response(206 if span else 200)
        self.send_header("Content-Type", mime)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(max(end - start + 1, 0)))
        if span:
            self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
        self.end_headers()
        if self.command == "HEAD":
            return
        try:
            with path.open("rb") as fh:
                fh.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = fh.read(min(CHUNK, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except OSError:
            self.close_connection = True

    def _static(self, path: str) -> None:
        target = (UI_DIR / unquote(path).lstrip("/")).resolve()
        if not target.is_relative_to(UI_DIR) or not target.is_file():
            target = UI_DIR / "index.html"  # single-page app: every route is the UI
        if not target.is_file():
            return self._send(503, b"The UI is not built (npm run build in app/).", "text/plain")
        mime = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        cache = "no-cache" if target.name == "index.html" else "max-age=31536000, immutable"
        self._send(200, target.read_bytes(), mime, {"Cache-Control": cache, "Content-Security-Policy": CSP,
                                                    "Referrer-Policy": "no-referrer"})


class WebApp:
    def __init__(self):
        from core.api import Api
        self.events = Events()
        self.api = Api(self.events.emit)
        self.thumbs = Thumbs(self.api)

    def call(self, method: str, params: dict):
        # The desktop shell's own commands (lib/engine.ts `shell`).
        if method == "image_cache_size":
            return self.thumbs.size()
        if method == "image_cache_clear":
            return self.thumbs.clear()
        if method == "youtube_sign_in":
            from core.api import ApiError
            raise ApiError("Signing in needs the desktop app. Here, use a cookies.txt file instead.")
        return self.api.call(method, params)


def main() -> None:
    setup_logging()
    port = int(os.environ.get("ASSETMANAGER_PORT") or 8745)
    app = WebApp()
    Handler.app = app
    httpd = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    httpd.daemon_threads = True
    # `docker stop` sends SIGTERM: stop serving, then flush the database below.
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=httpd.shutdown).start())
    if not PASSWORD:
        log.warning("ASSETMANAGER_PASSWORD is not set: anyone who can reach port %s can use the app "
                    "and read your media server token.", port)
    # The container's own address means nothing to a browser; say what to open.
    log.info("Asset Manager is running: open http://<this machine's IP>:%s "
             "(the port you published with -p, if different)", port)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        app.api.shutdown()


if __name__ == "__main__":
    main()
