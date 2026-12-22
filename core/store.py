"""SQLite store: cached library items, the per-server asset index, and the
inbox of YouTube picks waiting for the user.

One connection is shared across worker threads behind a lock. Writes inside
`batch()` are committed at most once a second and always on exit, so sweeps
and scans do not pay for a disk sync per asset.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from threading import RLock
from typing import Iterable, Optional

from .models import MediaItem, YouTubeResult

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS items (
    server TEXT NOT NULL,
    item_id TEXT NOT NULL,
    media_type TEXT NOT NULL,
    library TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    added_at REAL,
    in_library INTEGER NOT NULL DEFAULT 0,
    data TEXT NOT NULL,
    synced_at REAL,
    PRIMARY KEY (server, item_id)
);
CREATE INDEX IF NOT EXISTS items_by_type ON items (server, media_type, in_library);
CREATE TABLE IF NOT EXISTS assets (
    server TEXT NOT NULL,
    item_id TEXT NOT NULL,
    asset_type TEXT NOT NULL,
    none INTEGER NOT NULL DEFAULT 0,
    file_path TEXT,
    file_size INTEGER,
    url TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (server, item_id, asset_type)
);
CREATE TABLE IF NOT EXISTS pending (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server TEXT NOT NULL,
    kind TEXT NOT NULL,
    item_id TEXT NOT NULL,
    item TEXT NOT NULL,
    save_dir TEXT NOT NULL,
    candidates TEXT NOT NULL,
    created_at REAL NOT NULL,
    UNIQUE (server, kind, item_id)
);
"""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def seasons_complete(on_disk: int, total: Optional[int]) -> bool:
    """Every season of a show has a poster on disk. The server's season
    count (child_count) is the target; without one, any season poster counts.
    The UI mirrors this in lib/assets.ts."""
    return on_disk >= total if total else on_disk > 0


class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False,
                                     isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.executescript(SCHEMA)
        self._batch_depth = 0
        self._in_tx = False
        self._last_commit = 0.0

    def flush(self) -> None:
        """Commit any batched writes now."""
        with self._lock:
            self._commit()

    def close(self) -> None:
        with self._lock:
            self._commit()
            self._conn.close()

    # ------------------------------------------------------------ plumbing

    def _write(self, sql: str, args: Iterable = ()) -> sqlite3.Cursor:
        with self._lock:
            if not self._in_tx:
                self._conn.execute("BEGIN")
                self._in_tx = True
            cur = self._conn.execute(sql, tuple(args))
            if not self._batch_depth or time.monotonic() - self._last_commit > 1:
                self._commit()
            return cur

    def _commit(self) -> None:
        if self._in_tx:
            self._conn.execute("COMMIT")
            self._in_tx = False
        self._last_commit = time.monotonic()

    def query(self, sql: str, args: Iterable = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, tuple(args)).fetchall()

    @contextmanager
    def batch(self):
        with self._lock:
            self._batch_depth += 1
        try:
            yield self
        finally:
            with self._lock:
                self._batch_depth -= 1
                if not self._batch_depth:
                    self._commit()

    def meta(self, key: str) -> Optional[str]:
        rows = self.query("SELECT value FROM meta WHERE key=?", (key,))
        return rows[0]["value"] if rows else None

    def set_meta(self, key: str, value: str) -> None:
        self._write("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, value))

    # --------------------------------------------------------------- items

    def upsert_item(self, server: str, item: MediaItem, in_library: bool = True) -> None:
        if not item.path:
            # A listing that lacks the folder must not erase one learned
            # earlier (a title's page reads it) — scans need it.
            known = self.get_item(server, item.item_id)
            if known is not None and known.path:
                item.path, item.media_file = known.path, item.media_file or item.media_file
        self._write(
            """INSERT INTO items (server, item_id, media_type, library, title, added_at,
                                  in_library, data, synced_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (server, item_id) DO UPDATE SET
                 media_type=excluded.media_type, library=excluded.library,
                 title=excluded.title, added_at=COALESCE(excluded.added_at, items.added_at),
                 in_library=MAX(items.in_library, excluded.in_library),
                 data=excluded.data, synced_at=excluded.synced_at""",
            (server, str(item.item_id), item.media_type, item.library, item.title,
             item.added_at, int(in_library), json.dumps(item.to_dict()), time.time()))

    def _touch_item(self, server: str, item: MediaItem) -> None:
        """Make sure an asset record has an item row, without clobbering a synced one."""
        self._write(
            """INSERT OR IGNORE INTO items (server, item_id, media_type, library, title,
                                           added_at, in_library, data)
               VALUES (?, ?, ?, ?, ?, ?, 0, ?)""",
            (server, str(item.item_id), item.media_type, item.library, item.title,
             item.added_at, json.dumps(item.to_dict())))

    def replace_library(self, server: str, library: str, items: list[MediaItem]) -> int:
        """Store a full library listing; items no longer on the server leave the
        library view (their asset records are kept). Returns removed count."""
        with self.batch():
            for item in items:
                self.upsert_item(server, item)
            keep = {str(i.item_id) for i in items}
            rows = self.query("SELECT item_id FROM items WHERE server=? AND library=? AND in_library=1",
                              (server, library))
            gone = [r["item_id"] for r in rows if r["item_id"] not in keep]
            for item_id in gone:
                self._write("UPDATE items SET in_library=0 WHERE server=? AND item_id=?",
                            (server, item_id))
        return len(gone)

    def get_item(self, server: str, item_id: str) -> Optional[MediaItem]:
        rows = self.query("SELECT data FROM items WHERE server=? AND item_id=?", (server, str(item_id)))
        return MediaItem.from_dict(json.loads(rows[0]["data"])) if rows else None

    def list_items(self, server: str, media_type: str) -> list[dict]:
        rows = self.query(
            "SELECT data FROM items WHERE server=? AND media_type=? AND in_library=1",
            (server, media_type))
        flags = self.asset_flags(server)
        out = []
        for row in rows:
            data = json.loads(row["data"])
            data["assets"] = flags.get(str(data["item_id"]), {})
            out.append(data)
        return out

    def synced_count(self, server: str) -> int:
        return self.query("SELECT COUNT(*) AS n FROM items WHERE server=? AND in_library=1",
                          (server,))[0]["n"]

    # -------------------------------------------------------------- assets

    def asset_flags(self, server: str) -> dict[str, dict[str, str]]:
        """{item_id: {asset_type: "ok" | "none", "seasons": count}} from the index."""
        flags: dict[str, dict] = {}
        for row in self.query("SELECT item_id, asset_type, none FROM assets WHERE server=?", (server,)):
            entry = flags.setdefault(row["item_id"], {})
            if row["asset_type"].startswith("season"):
                if not row["none"]:
                    entry["seasons"] = entry.get("seasons", 0) + 1
            else:
                entry[row["asset_type"]] = "none" if row["none"] else "ok"
        return flags

    def item_assets(self, server: str, item_id: str) -> dict[str, dict]:
        rows = self.query("SELECT * FROM assets WHERE server=? AND item_id=?", (server, str(item_id)))
        return {r["asset_type"]: {"none": bool(r["none"]), "file_path": r["file_path"],
                                  "file_size": r["file_size"], "url": r["url"],
                                  "updated_at": r["updated_at"]} for r in rows}

    # ------------------------------------------------------------- pending

    def add_pending(self, server: str, kind: str, item: MediaItem, save_dir: str,
                    candidates: list[YouTubeResult]) -> int:
        cur = self._write(
            """INSERT INTO pending (server, kind, item_id, item, save_dir, candidates, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (server, kind, item_id) DO UPDATE SET
                 item=excluded.item, save_dir=excluded.save_dir,
                 candidates=excluded.candidates, created_at=excluded.created_at""",
            (server, kind, str(item.item_id), json.dumps(item.to_dict()), save_dir,
             json.dumps([c.to_dict() for c in candidates]), time.time()))
        rows = self.query("SELECT id FROM pending WHERE server=? AND kind=? AND item_id=?",
                          (server, kind, str(item.item_id)))
        return rows[0]["id"] if rows else cur.lastrowid

    def list_pending(self, server: str) -> list[dict]:
        rows = self.query("SELECT * FROM pending WHERE server=? ORDER BY created_at", (server,))
        return [self._pending_dict(r) for r in rows]

    def get_pending(self, pending_id: int) -> Optional[dict]:
        rows = self.query("SELECT * FROM pending WHERE id=?", (int(pending_id),))
        return self._pending_dict(rows[0]) if rows else None

    def delete_pending(self, pending_id: int) -> None:
        self._write("DELETE FROM pending WHERE id=?", (int(pending_id),))

    def pending_count(self, server: str) -> int:
        return self.query("SELECT COUNT(*) AS n FROM pending WHERE server=?", (server,))[0]["n"]

    @staticmethod
    def _pending_dict(row: sqlite3.Row) -> dict:
        return {"id": row["id"], "kind": row["kind"], "item": json.loads(row["item"]),
                "save_dir": row["save_dir"], "candidates": json.loads(row["candidates"]),
                "created_at": row["created_at"]}

    # -------------------------------------------------------------- legacy

    def import_legacy_index(self, server: str, path: Path) -> int:
        """Adopt a media_index_<server>.json from the PySide6 version, once."""
        key = f"legacy_index_imported:{server}"
        if self.meta(key) or not path.exists():
            return 0
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            return 0
        count = 0
        with self.batch():
            for item_id, entry in (data or {}).items():
                item = MediaItem(item_id=str(item_id), title=entry.get("title", ""),
                                 media_type=entry.get("media_type", "movie"),
                                 library=entry.get("library", ""))
                self._touch_item(server, item)
                for asset_type, asset in (entry.get("assets") or {}).items():
                    self._write(
                        """INSERT OR REPLACE INTO assets (server, item_id, asset_type, none,
                               file_path, file_size, url, updated_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                        (server, str(item_id), asset_type, int(bool(asset.get("none"))),
                         asset.get("file_path"), asset.get("file_size"), asset.get("url"),
                         asset.get("downloaded_at") or asset.get("marked_at") or _now()))
                    count += 1
            self.set_meta(key, _now())
        return count


class MediaIndex:
    """Per-server view of the asset index; the API the downloaders use."""

    def __init__(self, db: Database, server: str, enabled: bool = True,
                 store_file_paths: bool = True):
        self.db = db
        self.server = server
        self.enabled = enabled
        self.store_file_paths = store_file_paths

    def _asset(self, item_id: str, asset_type: str) -> Optional[sqlite3.Row]:
        rows = self.db.query("SELECT * FROM assets WHERE server=? AND item_id=? AND asset_type=?",
                             (self.server, str(item_id), asset_type))
        return rows[0] if rows else None

    def has_asset(self, item_id: str, asset_type: str) -> bool:
        if not self.enabled:
            return False
        asset = self._asset(item_id, asset_type)
        if asset is None:
            return False
        if asset["none"]:
            return True
        path = asset["file_path"]
        return os.path.isfile(path) if path else True

    def is_marked_none(self, item_id: str, asset_type: str) -> bool:
        if not self.enabled:
            return False
        asset = self._asset(item_id, asset_type)
        return bool(asset and asset["none"])

    def record_asset(self, item: MediaItem, asset_type: str, file_path: str,
                     url: str = "", save: bool = True, size: Optional[int] = None) -> None:
        if not self.enabled:
            return
        path = None
        if self.store_file_paths and file_path:
            path = str(file_path)
            if size is None:
                try:
                    size = os.path.getsize(file_path)
                except OSError:
                    pass
        else:
            size = None
        with self.db.batch() if not save else _null():
            self.db._touch_item(self.server, item)
            self.db._write(
                """INSERT OR REPLACE INTO assets (server, item_id, asset_type, none,
                       file_path, file_size, url, updated_at)
                   VALUES (?, ?, ?, 0, ?, ?, ?, ?)""",
                (self.server, str(item.item_id), asset_type, path, size, url or None, _now()))

    def observe_asset(self, item: MediaItem, asset_type: str, file_path: str, save: bool = True,
                      stat: Optional[os.stat_result] = None) -> bool:
        """Record an asset found on disk (a scan, not a download).

        An unchanged file keeps its record as is, so the source URL and
        updated_at of what was downloaded survive every rescan. Returns
        whether the record changed. `stat` is the file's os.stat when the
        caller already has it (a scan stats files on its worker threads).
        """
        if not self.enabled:
            return False
        if stat is None:
            try:
                stat = os.stat(file_path)
            except OSError:
                pass
        existing = self._asset(item.item_id, asset_type)
        if existing is not None and not existing["none"]:
            path = str(file_path) if self.store_file_paths and file_path else None
            try:
                if stat is None:
                    raise OSError(file_path)
                size = stat.st_size if path else None
                # updated_at has whole-second precision and is written after the file.
                modified = stat.st_mtime >= datetime.fromisoformat(existing["updated_at"]).timestamp() + 1
            except (OSError, TypeError, ValueError):
                size, modified = None, True
            if existing["file_path"] == path and existing["file_size"] == size and not modified:
                return False
        self.record_asset(item, asset_type, file_path, save=save,
                          size=stat.st_size if stat is not None else None)
        return True

    def mark_no_asset(self, item: MediaItem, asset_type: str) -> None:
        """Remember that this item has no such asset, so sweeps skip it.
        Cleared by any later successful download of that asset type."""
        if not self.enabled:
            return
        self.db._touch_item(self.server, item)
        self.db._write(
            """INSERT OR REPLACE INTO assets (server, item_id, asset_type, none, updated_at)
               VALUES (?, ?, ?, 1, ?)""",
            (self.server, str(item.item_id), asset_type, _now()))

    def clear_marker(self, item_id: str, asset_type: str) -> None:
        self.db._write("DELETE FROM assets WHERE server=? AND item_id=? AND asset_type=? AND none=1",
                       (self.server, str(item_id), asset_type))

    def prune_assets(self, item_id: str, keep, save: bool = True) -> int:
        """Drop recorded assets not in `keep` so the entry matches the disk.
        No-asset markers are kept (they have no file). Returns removed count."""
        if not self.enabled:
            return 0
        keep = set(keep)
        rows = self.db.query("SELECT asset_type FROM assets WHERE server=? AND item_id=? AND none=0",
                             (self.server, str(item_id)))
        stale = [r["asset_type"] for r in rows if r["asset_type"] not in keep]
        for asset_type in stale:
            self.db._write("DELETE FROM assets WHERE server=? AND item_id=? AND asset_type=?",
                           (self.server, str(item_id), asset_type))
        return len(stale)

    def item_count(self) -> int:
        return self.db.query("SELECT COUNT(DISTINCT item_id) AS n FROM assets WHERE server=?",
                             (self.server,))[0]["n"]

    def summary(self) -> dict:
        """Recorded asset counts plus coverage across the synced library."""
        db, server = self.db, self.server
        assets: dict[str, int] = {}
        marked_none = 0
        for row in db.query("SELECT asset_type, none, COUNT(*) AS n FROM assets WHERE server=? "
                            "GROUP BY asset_type, none", (server,)):
            if row["none"]:
                marked_none += row["n"]
                continue
            key = "seasons" if row["asset_type"].startswith("season") else row["asset_type"]
            assets[key] = assets.get(key, 0) + row["n"]
        types = {r["media_type"]: r["n"] for r in db.query(
            "SELECT media_type, COUNT(*) AS n FROM items WHERE server=? AND in_library=1 "
            "GROUP BY media_type", (server,))}
        coverage = {}
        for media_type in ("movie", "show"):
            total = types.get(media_type, 0)
            row = {"total": total}
            for asset_type in ("poster", "background", "logo", "theme", "trailer"):
                row[asset_type] = db.query(
                    """SELECT COUNT(*) AS n FROM items i JOIN assets a
                         ON a.server=i.server AND a.item_id=i.item_id
                       WHERE i.server=? AND i.media_type=? AND i.in_library=1
                         AND a.asset_type=? AND a.none=0""",
                    (server, media_type, asset_type))[0]["n"]
            coverage[media_type] = row
        flags = db.asset_flags(server)
        shows = db.query("SELECT item_id, json_extract(data, '$.child_count') AS seasons FROM items "
                         "WHERE server=? AND media_type='show' AND in_library=1", (server,))
        coverage["show"]["seasons"] = sum(
            1 for r in shows if seasons_complete(flags.get(r["item_id"], {}).get("seasons", 0), r["seasons"]))
        return {"items": self.item_count(), "movies": types.get("movie", 0),
                "shows": types.get("show", 0), "assets": assets,
                "total_assets": sum(assets.values()), "marked_none": marked_none,
                "coverage": coverage}

    def clear(self) -> None:
        self.db._write("DELETE FROM assets WHERE server=?", (self.server,))

    @contextmanager
    def batch(self):
        with self.db.batch():
            yield self

    def save(self, force: bool = False) -> None:
        """Compatibility no-op: writes commit on their own."""


@contextmanager
def _null():
    yield
