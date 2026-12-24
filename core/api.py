"""Engine API: the commands the desktop app calls, by name.

Every handler takes a params dict and returns JSON-serializable data. Long
work is submitted as a job and returns {"job": snapshot} immediately; the app
follows progress through "job" and "log" events.
"""

from __future__ import annotations

import copy
import logging
import os
import time
from typing import Any, Callable, Optional

from . import audiotrim, config, credentials, indexer, mediux, paths, titlecards, tmdb, youtube, youtube_account
from .context import AppContext
from .jobs import Job, JobManager
from .models import Library, MediaItem, YouTubeResult
from .posters import PosterDownloader
from .servers import create_client
from .themes import ThemeDownloader
from .trailers import TrailerDownloader

VERSION = "2.0.0"
log = logging.getLogger(__name__)

POSTER_SIZE = (360, 540)
ART_SIZE = (1600, 900)
SEASON_SIZE = (240, 360)

KINDS = {"movies": "movie", "tv": "show"}
STAGE_WEIGHTS = {"artwork": 1, "theme": 3, "trailer": 4}


class ApiError(Exception):
    """An error with a message meant for the user."""


class Api:
    def __init__(self, emit: Callable[[str, Any], None], ctx: Optional[AppContext] = None):
        self.emit = emit
        self.ctx = ctx or AppContext()
        self.ctx.on_connection = lambda connected, error: emit(
            "connection", {"connected": connected, "error": error})
        self.jobs = JobManager(emit)
        self._sets_cache: dict[str, list] = {}
        self._tmdb_cache: dict[str, dict] = {}
        self._mediux_cache: dict[str, list] = {}  # "show:1396" -> MediUX set bodies
        self._tmdb_ids: dict[str, str] = {}   # item_id -> TMDB ID found by lookup
        self._image_client = None
        self.handlers: dict[str, Callable[[dict], Any]] = {
            "app.info": self.app_info,
            "server.connect": self.server_connect,
            "image.auth": self.image_auth,
            "config.get": self.config_get,
            "config.save": self.config_save,
            "config.test": self.config_test,
            "fs.check": self.fs_check,
            "fs.list": self.fs_list,
            "library.recent": self.library_recent,
            "library.items": self.library_items,
            "library.summary": self.library_summary,
            "library.sync": self.library_sync,
            "library.scan": self.library_scan,
            "item.get": self.item_get,
            "assets.download": self.assets_download,
            "assets.candidates": self.assets_candidates,
            "assets.use_url": self.assets_use_url,
            "assets.use_image": self.assets_use_image,
            "theme.trim": self.theme_trim,
            "youtube.preview": self.youtube_preview,
            "theme.restore": self.theme_restore,
            "assets.mark_none": self.assets_mark_none,
            "assets.unmark": self.assets_unmark,
            "pending.list": self.pending_list,
            "pending.resolve": self.pending_resolve,
            "pending.mark_none": self.pending_mark_none,
            "pending.dismiss": self.pending_dismiss,
            "tmdb.images": self.tmdb_images,
            "tmdb.test": self.tmdb_test,
            "titlecards.sets": self.titlecards_sets,
            "titlecards.download": self.titlecards_download,
            "jobs.list": self.jobs_list,
            "jobs.get": self.jobs_get,
            "jobs.cancel": self.jobs_cancel,
            "jobs.clear": self.jobs_clear,
            "youtube.account": self.youtube_account,
            "youtube.account_save": self.youtube_account_save,
            "youtube.sign_out": self.youtube_sign_out,
            "youtube.test": self.youtube_test,
        }

    def call(self, method: str, params: Optional[dict]) -> Any:
        handler = self.handlers.get(method)
        if handler is None:
            raise ApiError(f"Unknown command: {method}")
        return handler(params or {})

    def shutdown(self) -> None:
        self.jobs.shutdown()
        # Requests may still be finishing on other threads as the process
        # exits; commit what is batched instead of closing under them.
        self.ctx.db.flush()

    # ------------------------------------------------------------- helpers

    @property
    def server(self) -> str:
        return self.ctx.active_server

    def _images(self) -> Any:
        """A client used only to build image paths (no connection needed)."""
        key = (self.server, self.ctx.config.get("plex_url"), self.ctx.config.get("jellyfin_url"))
        if self._image_client is None or self._image_client[0] != key:
            self._image_client = (key, create_client(self.ctx.config))
        return self._image_client[1]

    def _present(self, data: dict) -> dict:
        """Item dict for the UI: adds resized image paths."""
        client = self._images()
        item_id = str(data.get("item_id"))
        images = {}
        if data.get("poster_url"):
            images["poster"] = client.thumbnail_path(item_id, data["poster_url"], *POSTER_SIZE)
        if data.get("art_url"):
            images["art"] = client.thumbnail_path(item_id, data["art_url"], *ART_SIZE)
        if data.get("logo_url"):
            images["logo"] = data["logo_url"]
        data["images"] = images
        return data

    def _item(self, item_id: str) -> MediaItem:
        item = self.ctx.db.get_item(self.server, str(item_id))
        if item is None:
            item = self.ctx.connect().fetch_item(str(item_id))
            self.ctx.db.upsert_item(self.server, item, in_library=False)
        return item

    def _library(self, kind: str) -> Library:
        name = self.ctx.library_name(kind)
        if not name:
            raise ApiError(f"Set your {'TV' if kind == 'tv' else kind} library name in Settings first.")
        try:
            return self.ctx.connect().get_library(name)
        except ApiError:
            raise
        except Exception as exc:
            raise ApiError(f"Library '{name}' was not found on the server ({exc}).") from exc

    def _submit(self, kind: str, title: str, fn: Callable[[Job], Any], lane: str = "library") -> dict:
        return {"job": self.jobs.submit(kind, title, fn, lane).snapshot()}

    def _changed(self, what: str = "library") -> None:
        self.emit(what, {"server": self.server})

    # ------------------------------------------------------------------ app

    def app_info(self, _params: dict) -> dict:
        cfg = self.ctx.config
        yt = config.youtube_opts(cfg, "theme_settings")
        return {
            "version": VERSION,
            "server": self.server,
            "configured": self.ctx.configured,
            "connected": self.ctx.connected,
            "connection_error": self.ctx.connection_error,
            "flavor": cfg.get("ui_settings", {}).get("flavor", "mocha"),
            "data_dir": str(paths.data_dir()),
            "ffmpeg": youtube.ffmpeg_path(yt),
            "ytdlp": youtube.ytdlp_version(),
            "js_runtime": youtube.js_runtime_name(yt),
            "youtube_account": youtube_account.status()["signed_in"],
            "tmdb": bool(cfg.get("tmdb_api_key")),
            "keychain": credentials.available(),
            "pending": self.ctx.db.pending_count(self.server),
            "synced_items": self.ctx.db.synced_count(self.server),
        }

    def server_connect(self, _params: dict) -> dict:
        """Connect now (the app calls this at startup so the status is real)."""
        if self.ctx.configured:
            try:
                self.ctx.connect()
            except RuntimeError:
                pass  # reported through connection_error and the "connection" event
        return {"connected": self.ctx.connected, "error": self.ctx.connection_error}

    def image_auth(self, _params: dict) -> dict:
        client = self._images()
        return {"server": self.server, "base_url": client.base_url, "headers": client.auth_headers()}

    # --------------------------------------------------------------- config

    def config_get(self, _params: dict) -> dict:
        return copy.deepcopy(self.ctx.config)

    def config_save(self, params: dict) -> dict:
        if any(j.lane == "library" and j.status == "running" for j in self.jobs.active()):
            if params.get("config", {}).get("active_server") != self.server:
                raise ApiError("Finish or stop the running library task before switching servers.")
        cfg = config._merge(self.ctx.config, params.get("config") or {})
        cfg.get("ui_settings", {}).setdefault("flavor", "mocha")
        self.ctx.apply_config(cfg)
        self._image_client = None
        self._sets_cache.clear()
        self._tmdb_cache.clear()
        self._mediux_cache.clear()
        info = self.app_info({})
        self.emit("config", info)
        return info

    def config_test(self, params: dict) -> dict:
        cfg = config._merge(self.ctx.config, params.get("config") or {})
        client = create_client(cfg)
        started = time.monotonic()
        try:
            client.connect()
            libraries = [lib.to_dict() for lib in client.list_libraries()]
        except Exception as exc:
            from .context import friendly_connection_error
            raise ApiError(friendly_connection_error(cfg, exc)) from exc
        finally:
            client.disconnect()
        return {"libraries": libraries, "ms": int((time.monotonic() - started) * 1000)}

    def fs_check(self, params: dict) -> dict:
        path = params.get("path") or ""
        return {"exists": bool(path) and os.path.exists(path), "is_dir": bool(path) and os.path.isdir(path)}

    def fs_list(self, params: dict) -> dict:
        """Subfolders of a path, for the web UI's folder browser. With no path:
        the folders mounted into the container (Unraid's /movies, /tv, …)."""
        path = params.get("path") or ""
        if not path:
            data = os.path.realpath(paths.data_dir())
            roots = [p for p in (os.path.join("/", e) for e in sorted(os.listdir("/")))
                     if os.path.isdir(p) and os.path.ismount(p) and p not in ("/proc", "/sys", "/dev") and p != data]
            return {"path": "", "parent": None, "dirs": roots or ["/"]}
        try:
            entries = sorted(os.listdir(path), key=str.lower)
        except OSError as exc:
            raise ApiError(f"Can't open {path}: {exc.strerror or exc}") from None
        dirs = [os.path.join(path, e) for e in entries
                if not e.startswith(".") and os.path.isdir(os.path.join(path, e))]
        here = os.path.normpath(path)
        parent = os.path.dirname(here)
        return {"path": path, "parent": None if parent == here else parent, "dirs": dirs}

    # -------------------------------------------------------------- library

    def library_recent(self, params: dict) -> dict:
        kind = params.get("kind", "movies")
        limit = int(params.get("limit", 30))
        try:
            server = self.ctx.connect()
            items = server.recently_added(self._library(kind), limit)
            for item in items:
                self.ctx.db.upsert_item(self.server, item)
            source = "server"
        except Exception as exc:
            # Offline: newest items from the local cache.
            log.info("recently added from cache: %s", exc)
            cached = self.ctx.db.list_items(self.server, KINDS.get(kind, "movie"))
            cached.sort(key=lambda d: d.get("added_at") or 0, reverse=True)
            items = [MediaItem.from_dict(d) for d in cached[:limit]]
            source = "cache"
            if not items:
                raise ApiError(str(exc)) from exc
        flags = self.ctx.db.asset_flags(self.server)
        out = []
        for item in items:
            data = self._present(item.to_dict())
            data["assets"] = flags.get(str(item.item_id), {})
            out.append(data)
        return {"items": out, "source": source}

    def library_items(self, params: dict) -> dict:
        kind = params.get("kind", "movies")
        items = [self._present(d) for d in self.ctx.db.list_items(self.server, KINDS.get(kind, "movie"))]
        return {"items": items, "synced": self.ctx.db.synced_count(self.server)}

    def library_summary(self, _params: dict) -> dict:
        return self.ctx.index.summary()

    def _sync(self, job: Job, kinds: list[str]) -> list[MediaItem]:
        server = self.ctx.connect()
        everything: list[MediaItem] = []
        kinds = [k for k in kinds if self.ctx.library_name(k)]
        for n, kind in enumerate(kinds):
            if job.cancelled():
                break
            job.progress(n, len(kinds))
            library = self._library(kind)
            job.set_detail(f"Reading '{library.name}'…")
            items = server.get_library_items(library)
            removed = self.ctx.db.replace_library(self.server, library.name, items)
            job.log(f"'{library.name}': {len(items):,} title(s)"
                    + (f", {removed} no longer on the server" if removed else ""), "ok")
            everything.extend(items)
            job.progress(n + 1, len(kinds))
        self._changed()
        return everything

    def library_sync(self, params: dict) -> dict:
        kinds = params.get("kinds") or ["movies", "tv"]
        return self._submit("sync", "Refreshing library", lambda job: {"items": len(self._sync(job, kinds))})

    def library_scan(self, params: dict) -> dict:
        kinds = params.get("kinds") or ["movies", "tv"]
        if not self.ctx.index.enabled:
            raise ApiError("Asset tracking is off. Turn it on in Settings → Library index.")

        def run(job: Job):
            job.stages(1, 3)  # reading the server, then checking every folder
            items = self._sync(job, kinds)
            job.stage(1, "Checking folders on disk…")
            job.log("Scanning for existing assets. Your media files are not changed.")
            scanned, found, removed = indexer.scan_items(
                items, self.ctx.index, self.ctx.mapper,
                workers=max(8, self.ctx.config.get("performance", {}).get("workers", 6)),
                log=job.log, progress=job.progress, cancelled=job.cancelled)
            job.log(f"Scan complete: {scanned:,} titles, {found:,} assets"
                    + (f", {removed:,} stale records removed" if removed else "") + ".", "ok")
            self._changed()
            return {"scanned": scanned, "found": found, "removed": removed}

        return self._submit("scan", "Scanning local assets", run)

    # ----------------------------------------------------------------- item

    def item_get(self, params: dict) -> dict:
        item_id = str(params["id"])
        live = bool(params.get("refresh", True))
        item = self._item(item_id)
        if live:
            try:
                fresh = self.ctx.connect().fetch_item(item_id)
                fresh.library = fresh.library or item.library
                # in_library=False keeps a synced item synced (the store takes the max).
                self.ctx.db.upsert_item(self.server, fresh, in_library=False)
                item = fresh
            except Exception as exc:
                log.info("item refresh failed: %s", exc)
        data = self._present(item.to_dict())
        directory = self.ctx.mapper.local_dir(item.path) if item.path else None
        data["local_dir"] = directory
        data["mapped_dir"] = self.ctx.mapper.to_local(item.path) if item.path else None
        files: dict[str, str] = {}
        if directory:
            files = indexer.find_assets(item, directory)
            # Self-heal the index from what is really on disk.
            index = self.ctx.index
            with index.batch():
                changed = [index.observe_asset(item, key, path, save=False) for key, path in files.items()]
                changed.append(index.prune_assets(item.item_id, files.keys(), save=False) > 0)
            if any(changed):
                self._changed()  # the library grid's asset flags are out of date
        data["files"] = files
        data["records"] = self.ctx.db.item_assets(self.server, item_id)
        data["theme_trim"] = audiotrim.original(self.server, item_id, files["theme"]) if "theme" in files else None
        data["has_logo_on_server"] = bool(item.logo_url)
        data["seasons"] = []
        if item.media_type == "show":
            try:
                client = self._images()
                for season in self.ctx.connect().get_seasons(item):
                    n = season.season_number
                    if n is None:
                        continue
                    data["seasons"].append({
                        "number": n, "title": season.title,
                        "poster": client.thumbnail_path(season.item_id, season.poster_url, *SEASON_SIZE)
                        if season.poster_url else None,
                        "on_disk": f"season{n:02d}" in files,
                    })
            except Exception as exc:
                log.info("seasons unavailable: %s", exc)
            data["title_cards"] = titlecards.coverage(directory) if directory else None
        return data

    # --------------------------------------------------------------- assets

    def _downloader(self, kind: str, job: Job):
        cls = {"theme": ThemeDownloader, "trailer": TrailerDownloader}[kind]
        return cls(self.ctx.connect(), self.ctx.config, self.ctx.index, self.ctx.mapper,
                   log=job.log, cancelled=job.cancelled)

    def _store_pendings(self, kind: str, pendings) -> None:
        for p in pendings:
            self.ctx.db.add_pending(self.server, kind, p.item, p.save_dir, p.candidates)
        if pendings:
            self.emit("pending", {"count": self.ctx.db.pending_count(self.server)})

    def assets_download(self, params: dict) -> dict:
        """Download assets for chosen titles, or a whole library.

        params: ids [..] or library "movies"|"tv"|"music"; types subset of
        artwork|theme|trailer; artwork {poster, background, logo, seasons};
        overwrite bool|null; force_picker bool (single title only).
        """
        ids = [str(i) for i in params.get("ids") or []]
        library_kind = params.get("library")
        types = params.get("types") or ["artwork"]
        art = {"poster": True, "background": True, "logo": True, "seasons": True,
               **(params.get("artwork") or {})}
        overwrite = params.get("overwrite")
        force_picker = bool(params.get("force_picker"))
        if not ids and not library_kind:
            raise ApiError("Choose at least one title.")
        single = len(ids) == 1
        names = {"artwork": "artwork", "theme": "themes", "trailer": "trailers"}
        what = " + ".join(names[t] for t in types)
        if single:
            title = f"{what.capitalize()} · {self._item(ids[0]).title}"
        elif ids:
            title = f"{what.capitalize()} · {len(ids):,} titles"
        else:
            title = f"{what.capitalize()} · {self.ctx.library_name(library_kind) or library_kind}"

        def run(job: Job):
            server = self.ctx.connect()
            if ids:
                items = [self._item(i) for i in ids]
            else:
                job.set_detail("Reading library…")
                library = self._library(library_kind)
                items = server.get_library_items(library, "music" if library_kind == "music" else None)
                if library_kind != "music":
                    self.ctx.db.replace_library(self.server, library.name, items)
            summary: dict[str, Any] = {}
            # Artwork is a few quick requests per title; themes and trailers search and download.
            job.stages(*(STAGE_WEIGHTS.get(kind, 1) for kind in types))
            with self.ctx.index.batch():
                for n, kind in enumerate(types):
                    if job.cancelled():
                        break
                    job.stage(n)
                    if kind == "artwork":
                        job.set_detail("Saving artwork…")
                        downloader = PosterDownloader(server, self.ctx.config, self.ctx.index,
                                                      self.ctx.mapper, log=job.log)
                        if library_kind == "music":
                            saved = downloader.save_music_library(
                                self._library("music"), overwrite, job.progress, job.cancelled)
                        else:
                            saved = downloader.save_items(
                                items, art["poster"], art["background"], art["logo"], art["seasons"],
                                overwrite, job.progress, job.cancelled)
                        summary["artwork"] = saved
                        job.log(f"Artwork: {saved:,} file(s) saved.", "ok")
                    elif library_kind == "music":
                        continue
                    else:
                        job.set_detail(f"Finding {names[kind]}…")
                        downloader = self._downloader(kind, job)
                        if single:
                            result = downloader.save_item(items[0], overwrite, force_picker)
                            counts = {result.status: 1}
                            pendings = [result.pending] if result.pending else []
                            level = {"ok": "ok", "failed": "error", "pending": "info"}.get(result.status, "info")
                            job.log(f"{items[0].display}: {result.status} — {result.message}", level)
                        else:
                            counts, pendings = downloader.save_items(items, overwrite, job.progress,
                                                                    job.cancelled)
                        self._store_pendings(kind, pendings)
                        summary[kind] = counts
                        done = ", ".join(f"{v:,} {k}" for k, v in counts.items() if v)
                        job.log(f"{names[kind].capitalize()}: {done or 'nothing to do'}.", "ok")
                        if pendings:
                            job.log(f"{len(pendings):,} title(s) are waiting in Your picks.", "warn")
            self._changed()
            return summary

        return self._submit("download", title, run, "quick" if single else "library")

    def assets_candidates(self, params: dict) -> dict:
        """YouTube results for one title, for the manual source picker."""
        kind = params["kind"]
        item = self._item(str(params["id"]))
        cls = {"theme": ThemeDownloader, "trailer": TrailerDownloader}[kind]
        downloader = cls(self.ctx.connect(), self.ctx.config, self.ctx.index, self.ctx.mapper)
        query = params.get("query") or downloader.query(item)
        try:
            results = downloader._search(query)
        except Exception as exc:
            raise ApiError(f"YouTube search failed: {exc}") from exc
        return {"query": query, "candidates": [r.to_dict() for r in results]}

    def assets_use_url(self, params: dict) -> dict:
        kind = params["kind"]
        url = (params.get("url") or "").strip()
        if not url.lower().startswith(("http://", "https://")):
            raise ApiError("Enter a full http:// or https:// video link.")
        item = self._item(str(params["id"]))

        def run(job: Job):
            downloader = self._downloader(kind, job)
            directory = downloader.local_dir(item)
            if directory is None:
                raise ApiError("This title's folder was not found on this computer — check path mapping.")
            job.set_detail("Downloading…")
            result = downloader.process_selection(item, directory, url)
            job.log(f"{item.display}: {result.status} — {result.message}",
                    "ok" if result.status == "ok" else "error")
            if result.status == "ok" and params.get("pending_id"):
                self.ctx.db.delete_pending(params["pending_id"])
                self.emit("pending", {"count": self.ctx.db.pending_count(self.server)})
            self._changed()
            if result.status == "failed":
                raise ApiError(result.message)
            return {"status": result.status}

        return self._submit("download", f"{kind.capitalize()} · {item.title}", run, "quick")

    def assets_use_image(self, params: dict) -> dict:
        """Save a chosen poster/background/logo for one title, from a MediUX
        or TMDB image or any image link the user pasted."""
        kind = params.get("kind")
        if kind not in ("poster", "background", "logo", "season"):
            raise ApiError("Choose a poster, background, logo or season poster.")
        season = params.get("season")
        if kind == "season" and not isinstance(season, int):
            raise ApiError("Choose which season the poster is for.")
        url = (params.get("url") or "").strip()
        if not url.lower().startswith(("https://", "http://")):
            raise ApiError("Paste an image link that starts with http:// or https://.")
        item = self._item(str(params["id"]))
        label = {"poster": "Poster", "background": "Background", "logo": "Clear logo",
                 "season": f"Season {season} poster"}[kind]

        def run(job: Job):
            job.set_detail("Downloading…")
            downloader = PosterDownloader(None, self.ctx.config, self.ctx.index, self.ctx.mapper, log=job.log)
            if not downloader.save_chosen(item, kind, url, season if kind == "season" else None):
                reason = job.logs[-1]["message"] if job.logs else f"The {label.lower()} could not be saved."
                raise ApiError(reason)
            self._changed()
            return {"saved": True}

        return self._submit("download", f"{label} · {item.title}", run, "quick")

    def _theme_file(self, item: MediaItem) -> str:
        directory = self.ctx.mapper.local_dir(item.path) if item.path else None
        path = os.path.join(directory, "theme.mp3") if directory else None
        if not path or not os.path.isfile(path):
            raise ApiError("This title has no theme.mp3 to trim.")
        return path

    def _rerecord_theme(self, item: MediaItem, path: str) -> None:
        """The theme file changed but is still the same song: keep its source link."""
        source = (self.ctx.db.item_assets(self.server, item.item_id).get("theme") or {}).get("url")
        self.ctx.index.record_asset(item, "theme", path, url=source or "")

    def theme_trim(self, params: dict) -> dict:
        """Keep part of a title's theme. params: id, start, end (seconds), fade_in, fade_out."""
        item = self._item(str(params["id"]))
        path = self._theme_file(item)
        ffmpeg = youtube.ffmpeg_path(config.youtube_opts(self.ctx.config, "theme_settings"))
        if not ffmpeg:
            raise ApiError("ffmpeg was not found. Install it, or set its location in "
                           "Settings → YouTube & ffmpeg.")
        try:
            start, end = float(params["start"]), float(params["end"])
            fades = float(params.get("fade_in") or 0), float(params.get("fade_out") or 0)
        except (KeyError, TypeError, ValueError):
            raise ApiError("Choose where the theme should start and end.") from None

        def run(job: Job):
            job.set_detail("Trimming…")
            try:
                audiotrim.trim(ffmpeg, self.server, item.item_id, path, start, end, *fades)
            except audiotrim.TrimError as exc:
                job.log(f"{item.display}: {exc}", "error")
                raise ApiError(str(exc)) from None
            self._rerecord_theme(item, path)
            job.log(f"{item.display}: trimmed theme.mp3 to {end - start:.1f}s", "ok")
            self._changed()
            return {"length": round(end - start, 3)}

        return self._submit("download", f"Trim theme · {item.title}", run, "quick")

    def youtube_preview(self, params: dict) -> dict:
        """Download a small copy of a video to play in the app. Returns {path}."""
        settings = config.youtube_opts(self.ctx.config, "trailer_settings")
        try:
            path = youtube.download_preview(str(params.get("video_id") or ""),
                                            paths.data_dir() / "previews", settings)
        except ValueError as exc:
            raise ApiError(str(exc)) from None
        except FileNotFoundError:
            raise ApiError("This video is too large to preview here — open it on YouTube instead.") from None
        except RuntimeError as exc:  # already a readable yt-dlp message
            raise ApiError(str(exc)) from None
        return {"path": str(path)}

    def theme_restore(self, params: dict) -> dict:
        item = self._item(str(params["id"]))
        path = self._theme_file(item)
        try:
            audiotrim.restore(self.server, item.item_id, path)
        except audiotrim.TrimError as exc:
            raise ApiError(str(exc)) from None
        self._rerecord_theme(item, path)
        self._changed()
        return {"ok": True}

    def assets_mark_none(self, params: dict) -> dict:
        item = self._item(str(params["id"]))
        self.ctx.index.mark_no_asset(item, params["kind"])
        self._changed()
        return {"ok": True}

    def assets_unmark(self, params: dict) -> dict:
        self.ctx.index.clear_marker(str(params["id"]), params["kind"])
        self._changed()
        return {"ok": True}

    # -------------------------------------------------------------- pending

    def pending_list(self, _params: dict) -> dict:
        items = self.ctx.db.list_pending(self.server)
        for entry in items:
            entry["item"] = self._present(entry["item"])
        return {"items": items}

    def pending_resolve(self, params: dict) -> dict:
        entry = self.ctx.db.get_pending(params["id"])
        if entry is None:
            raise ApiError("That pick was already handled.")
        return self.assets_use_url({"id": entry["item"]["item_id"], "kind": entry["kind"],
                                    "url": params.get("url"), "pending_id": entry["id"]})

    def pending_mark_none(self, params: dict) -> dict:
        entry = self.ctx.db.get_pending(params["id"])
        if entry is not None:
            self.ctx.index.mark_no_asset(MediaItem.from_dict(entry["item"]), entry["kind"])
            self.ctx.db.delete_pending(entry["id"])
        self.emit("pending", {"count": self.ctx.db.pending_count(self.server)})
        self._changed()
        return {"ok": True}

    def pending_dismiss(self, params: dict) -> dict:
        ids = params.get("ids") or [params.get("id")]
        for pending_id in ids:
            if pending_id is not None:
                self.ctx.db.delete_pending(pending_id)
        self.emit("pending", {"count": self.ctx.db.pending_count(self.server)})
        return {"ok": True}

    # ----------------------------------------------------------------- tmdb

    def tmdb_images(self, params: dict) -> dict:
        """Every MediUX and TMDB poster, background and logo for one title, or
        with "season": n, the posters for that season of a show. MediUX's come
        first and need no TMDB key; either source failing leaves the other's."""
        item = self._item(str(params["id"]))
        if item.media_type not in ("movie", "show"):
            raise ApiError("Artwork can be chosen for movies and shows.")
        season = params.get("season")
        if season is not None and item.media_type != "show":
            raise ApiError("Only shows have season posters.")
        key = item.item_id if season is None else f"{item.item_id}:s{season}"
        cached = self._tmdb_cache.get(key)
        if cached is None or params.get("refresh"):
            cfg = self.ctx.config
            language = cfg.get("tmdb_language", "en")
            client = tmdb.TmdbClient(cfg.get("tmdb_api_key", ""), language)
            errors: list[str] = []
            tmdb_id = self._tmdb_ids.get(item.item_id) or item.tmdb_id
            if not tmdb_id and client.key:
                try:
                    tmdb_id = client.resolve_id(item)
                except tmdb.TmdbError as exc:
                    errors.append(str(exc))
            if tmdb_id:
                self._tmdb_ids[item.item_id] = str(tmdb_id)

            images: dict[str, list] = {"poster": [], "background": [], "logo": []}
            found_mediux = found_tmdb = False
            if tmdb_id:
                try:
                    sets = self._mediux_sets(item.media_type, str(tmdb_id), bool(params.get("refresh")))
                    source = mediux.MediuxClient(language)
                    found = (source.images(sets, item.media_type) if season is None
                             else source.season_images(sets, int(season)))
                    for kind, imgs in found.items():
                        images[kind].extend(imgs)
                    found_mediux = True
                except mediux.MediuxError as exc:
                    errors.append(str(exc))
            if client.key and tmdb_id:
                try:
                    found = (client.images(item.media_type, str(tmdb_id)) if season is None
                             else client.season_images(str(tmdb_id), int(season)))
                    for kind, imgs in found.items():
                        images[kind].extend({**img, "source": "tmdb"} for img in imgs)
                    found_tmdb = True
                except tmdb.TmdbError as exc:
                    errors.append(str(exc))
            if not tmdb_id and not errors:
                errors.append(f"No TMDB ID is known for {item.display}, so artwork can't be looked up"
                              + ("." if client.key else " — add a TMDB API key in Settings → Artwork."))
            if errors and not (found_mediux or found_tmdb):
                raise ApiError(" ".join(errors))
            cached = {"tmdb_id": tmdb_id, "images": images}
            if not errors:  # a source that failed is asked again next time
                self._tmdb_cache[key] = cached
        return cached

    def _mediux_sets(self, media_type: str, tmdb_id: str, refresh: bool = False) -> list[dict]:
        """A title's MediUX sets, read once for its artwork and every season."""
        key = f"{media_type}:{tmdb_id}"
        if refresh or key not in self._mediux_cache:
            self._mediux_cache[key] = mediux.MediuxClient().sets(media_type, tmdb_id)
        return self._mediux_cache[key]

    def tmdb_test(self, params: dict) -> dict:
        cfg = config._merge(self.ctx.config, params.get("config") or {})
        try:
            tmdb.TmdbClient(cfg.get("tmdb_api_key", "")).test()
        except tmdb.TmdbError as exc:
            raise ApiError(str(exc)) from exc
        return {"ok": True}

    # ---------------------------------------------------------- title cards

    def titlecards_sets(self, params: dict) -> dict:
        item = self._item(str(params["id"]))
        if not item.tmdb_id:
            raise ApiError("The server has no TMDB ID for this show, so MediUX can't be searched.")
        if params.get("refresh") or item.tmdb_id not in self._sets_cache:
            try:
                # The same sets the artwork picker reads, so a show is fetched once.
                bodies = self._mediux_sets("show", str(item.tmdb_id), bool(params.get("refresh")))
                self._sets_cache[item.tmdb_id] = titlecards.sets_from_bodies(bodies)
            except Exception as exc:
                raise ApiError(f"Could not load MediUX sets: {exc}") from exc
        return {"sets": self._sets_cache[item.tmdb_id]}

    def titlecards_download(self, params: dict) -> dict:
        item = self._item(str(params["id"]))
        sets = self._sets_cache.get(item.tmdb_id or "", [])
        chosen = next((s for s in sets if str(s["id"]) == str(params["set_id"])), None)
        if chosen is None:
            raise ApiError("That set is no longer loaded — open the set list again.")
        root = self.ctx.mapper.local_dir(item.path) if item.path else None
        if not root:
            raise ApiError("This show's folder was not found on this computer — check path mapping.")
        overwrite = bool(params.get("overwrite"))

        def run(job: Job):
            job.log(f"Downloading '{chosen['name']}' ({len(chosen['cards'])} cards)…")
            saved = titlecards.download_set(chosen, root, overwrite, log=job.log,
                                            progress=job.progress, cancelled=job.cancelled)
            job.log(f"{saved:,} title card(s) saved.", "ok")
            self._changed()
            return {"saved": saved}

        return self._submit("titlecards", f"Title cards · {item.title}", run, "quick")

    # -------------------------------------------------------------- youtube

    def youtube_account(self, _params: dict) -> dict:
        return youtube_account.status()

    def youtube_account_save(self, params: dict) -> dict:
        """Cookies from the shell's sign-in window; switches sign-in to the account."""
        try:
            status = youtube_account.save(params.get("cookies") or [])
        except ValueError as exc:
            raise ApiError(str(exc)) from exc
        if self.ctx.config.get("youtube_settings", {}).get("auth_method") != "account":
            self.config_save({"config": {"youtube_settings": {"auth_method": "account"}}})
        else:
            self.emit("config", self.app_info({}))
        return status

    def youtube_sign_out(self, _params: dict) -> dict:
        status = youtube_account.sign_out()
        self.emit("config", self.app_info({}))
        return status

    def youtube_test(self, params: dict) -> dict:
        cfg = config._merge(self.ctx.config, params.get("config") or {})
        return youtube.test_access(config.youtube_opts(cfg, "trailer_settings"))

    # ----------------------------------------------------------------- jobs

    def jobs_list(self, _params: dict) -> dict:
        return {"jobs": self.jobs.list()}

    def jobs_get(self, params: dict) -> dict:
        job = self.jobs.get(params["id"])
        if job is None:
            raise ApiError("That task is no longer available.")
        return job.snapshot(with_logs=True)

    def jobs_cancel(self, params: dict) -> dict:
        return {"ok": self.jobs.cancel(params["id"])}

    def jobs_clear(self, _params: dict) -> dict:
        self.jobs.clear_finished()
        return {"ok": True}
