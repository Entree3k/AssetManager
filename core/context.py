"""AppContext: config + lazily-connected server client + the shared database."""

from __future__ import annotations

import time
from threading import RLock
from typing import Callable, Optional

from . import config, paths
from .pathmap import PathMapper
from .servers import MediaServerClient, create_client
from .store import Database, MediaIndex


def friendly_connection_error(cfg: dict, exc: Exception) -> str:
    """Turn a low-level connection failure into something a person can act on."""
    server = cfg.get("active_server", "plex")
    name = "Jellyfin" if server == "jellyfin" else "Plex"
    url = cfg.get("jellyfin_url" if server == "jellyfin" else "plex_url", "")
    text = f"{type(exc).__name__}: {exc}"
    if any(code in text for code in ("401", "Unauthorized", "403")):
        return f"{name} rejected the {'API key' if server == 'jellyfin' else 'token'} — update it in Settings."
    if any(s in text for s in ("NameResolution", "getaddrinfo", "Failed to resolve")):
        return f"Couldn't find {url} — check the {name} address in Settings."
    if any(s in text for s in ("ConnectTimeout", "ReadTimeout", "timed out")):
        return f"{name} at {url} didn't answer in time. Is the server running?"
    if any(s in text for s in ("ConnectionError", "Connection refused", "Max retries", "NewConnectionError")):
        return f"Couldn't connect to {name} at {url}. Is the server running and the address right?"
    return f"Couldn't connect to {name}: {exc}"


RETRY_AFTER = 15  # seconds


class AppContext:
    def __init__(self, db: Database | None = None):
        self.config = config.load()
        self.db = db or Database(paths.database_file())
        self._server: MediaServerClient | None = None
        self._lock = RLock()
        # A failed connection is reported again for a short while instead of
        # retried, so one page load never waits out the timeout twice.
        self._failure: Optional[tuple[float, str]] = None
        self.connection_error: Optional[str] = None
        self._reported: tuple[bool, Optional[str]] = (False, None)
        self.on_connection: Optional[Callable[[bool, Optional[str]], None]] = None
        # Adopt the PySide6 version's JSON indexes once.
        for server in ("plex", "jellyfin"):
            self.db.import_legacy_index(server, paths.APP_DIR / f"media_index_{server}.json")

    @property
    def active_server(self) -> str:
        return self.config.get("active_server", "plex")

    @property
    def configured(self) -> bool:
        return config.configured(self.config)

    @property
    def connected(self) -> bool:
        server = self._server
        return server is not None and server.is_connected

    def connect(self) -> MediaServerClient:
        """Connect on demand (call from worker threads — it hits the network)."""
        with self._lock:
            if self._server is None or not self._server.is_connected:
                if not self.configured:
                    raise RuntimeError("Connect a media server in Settings first.")
                if self._failure and time.monotonic() - self._failure[0] < RETRY_AFTER:
                    raise RuntimeError(self._failure[1])
                client = create_client(self.config)
                try:
                    client.connect()
                except Exception as exc:
                    message = friendly_connection_error(self.config, exc)
                    self._failure = (time.monotonic(), message)
                    self._notify(False, message)
                    raise RuntimeError(message) from exc
                self._server = client
                self._failure = None
                self._notify(True, None)
            return self._server

    def _notify(self, connected: bool, error: Optional[str]) -> None:
        changed = (connected, error) != self._reported
        self._reported = (connected, error)
        self.connection_error = error
        if changed and self.on_connection:
            self.on_connection(connected, error)

    @property
    def mapper(self) -> PathMapper:
        return PathMapper(self.config.get("mapped_folders", {}).get(self.active_server, {}))

    @property
    def index(self) -> MediaIndex:
        settings = self.config.get("index_settings", {})
        return MediaIndex(self.db, self.active_server, settings.get("enabled", True),
                          settings.get("store_file_paths", True))

    def library_name(self, kind: str) -> str:
        """kind: 'movies' | 'tv' | 'music' — mapped to the configured library name."""
        return self.config.get("library_names", {}).get(self.active_server, {}).get(kind, "")

    def apply_config(self, cfg: dict) -> None:
        """Save new settings and drop the cached connection."""
        config.save(cfg)
        with self._lock:
            if self._server is not None:
                try:
                    self._server.disconnect()
                except Exception:
                    pass
            self._server = None
            self._failure = None
            self.connection_error = None
            self._reported = (False, None)
            self.config = config.load()
