"""Artwork downloader: posters, backgrounds, clear logos, and season posters.

Images come straight from the media server (which already stores them) and are
written into the item's media folder using Plex's local-asset filenames.
"""

from __future__ import annotations

import io
import os
from typing import Callable, Optional

import requests

from . import fsutil
from .fileio import atomic_write
from .models import Library, MediaItem
from .parallel import run_parallel
from .pathmap import PathMapper
from .servers.base import MediaServerClient
from .store import MediaIndex

Log = Callable[..., None]

# Largest image accepted from a pasted link (TMDB originals are a few MB).
MAX_IMAGE_BYTES = 40 * 1024 * 1024

# Sites behind Cloudflare (ThePosterDB, …) answer python-requests' own user
# agent with 403, so pasted links are fetched like a browser would.
LINK_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
    "Accept": "image/avif,image/webp,image/png,image/jpeg,image/*;q=0.8,*/*;q=0.5",
}


class PosterDownloader:
    def __init__(self, server: Optional[MediaServerClient], cfg: dict, index: MediaIndex,
                 mapper: PathMapper, log: Optional[Log] = None):
        self.server = server
        self.settings = cfg.get("poster_settings", {})
        self.workers = cfg.get("performance", {}).get("workers", 6)
        self.index = index
        self.mapper = mapper
        self.log = log or (lambda msg, level="info": None)
        self._sweeping = False

    # ---------------------------------------------------------------- helpers

    def _dir(self, item: MediaItem) -> Optional[str]:
        if not item.path:
            self.log(f"{item.display}: server reported no file path", "warn")
            return None
        local = self.mapper.local_dir(item.path)
        if local is None:
            self.log(f"{item.display}: folder not found locally: "
                     f"{self.mapper.to_local(item.path)} (check path mapping)", "warn")
        return local

    def _overwrite(self, overwrite: Optional[bool]) -> bool:
        return self.settings.get("overwrite", False) if overwrite is None else overwrite

    def _format(self) -> str:
        return self.settings.get("output_format", "jpg")

    def _save_image(self, owner: MediaItem, asset_key: str, url: Optional[str],
                    directory: str, stem: str, ext: str, overwrite: bool,
                    keep_alpha: bool = False) -> bool:
        if not url:
            return False
        existing = fsutil.existing_image(directory, stem)
        # Any format counts: poster.png already satisfies a jpg preference, and
        # writing poster.jpg beside it would leave Plex two posters to choose from.
        if not overwrite and (existing or self.index.has_asset(owner.item_id, asset_key)):
            return False
        data = self.server.get_image_data(url)
        if not data:
            if asset_key == "logo":
                if not self._sweeping:
                    self.log(f"{owner.display}: the server has no clear logo for this title")
            else:
                self.log(f"{owner.display}: the server returned no {asset_key} image", "warn")
            return False
        return self._write_image(owner, asset_key, data, directory, stem, ext, keep_alpha)

    def _write_image(self, owner: MediaItem, asset_key: str, data: bytes, directory: str,
                     stem: str, ext: str, keep_alpha: bool = False, source_url: str = "") -> bool:
        target = os.path.join(directory, f"{stem}.{ext}")
        try:
            from PIL import Image
            img = Image.open(io.BytesIO(data))
            src_format = (img.format or "").upper()
            want_png = keep_alpha or ext == "png"
            if src_format == ("PNG" if want_png else "JPEG"):
                # Already the requested format — keep the server's bytes untouched.
                atomic_write(target, data)
            elif want_png:
                if img.mode == "P":
                    img = img.convert("RGBA")
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                atomic_write(target, buf.getvalue())
            else:
                if img.mode != "RGB":
                    img = img.convert("RGB")
                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=100, subsampling=0)
                atomic_write(target, buf.getvalue())
        except Exception as exc:
            self.log(f"{owner.display}: could not save {asset_key}: {exc}", "error")
            return False
        # A replaced asset in another format would otherwise shadow the new one.
        for other_ext in fsutil.IMAGE_EXTS:
            other = os.path.join(directory, stem + other_ext)
            if other_ext != f".{ext}" and os.path.exists(other):
                try:
                    os.remove(other)
                except OSError as exc:
                    self.log(f"{owner.display}: could not remove old {os.path.basename(other)}: {exc}", "warn")
        self.index.record_asset(owner, asset_key, target, url=source_url)
        self.log(f"{owner.display}: saved {os.path.basename(target)}", "ok")
        return True

    def _fetch_chosen(self, item: MediaItem, asset_key: str, url: str) -> Optional[bytes]:
        """Download a picked image. Plain request: the media server's
        credentials must never be sent to a third-party host."""
        label = "season poster" if asset_key.startswith("season") else asset_key
        try:
            # Closed on every path: an abandoned streamed response holds its connection.
            with requests.get(url, headers=LINK_HEADERS, timeout=60, stream=True) as resp:
                resp.raise_for_status()
                if int(resp.headers.get("Content-Length") or 0) > MAX_IMAGE_BYTES:
                    raise ValueError("too large")
                data = bytearray()
                for chunk in resp.iter_content(256 * 1024):
                    data += chunk
                    if len(data) > MAX_IMAGE_BYTES:
                        raise ValueError("too large")
        except requests.RequestException as exc:
            status = getattr(exc.response, "status_code", None)
            self.log(f"{item.display}: could not download the {label}"
                     + (f" (HTTP {status})" if status else ""), "error")
            return None
        except ValueError:
            self.log(f"{item.display}: that image is over {MAX_IMAGE_BYTES // 2**20} MB", "error")
            return None
        try:
            from PIL import Image
            Image.open(io.BytesIO(data)).verify()
        except Exception:
            kind = (resp.headers.get("Content-Type") or "").split(";")[0]
            hint = (" — it's a web page; right-click the image and copy the image address instead"
                    if kind == "text/html" else "")
            self.log(f"{item.display}: that link isn't an image{hint}", "error")
            return None
        return bytes(data)

    def save_chosen(self, item: MediaItem, asset_key: str, url: str,
                    season: Optional[int] = None) -> bool:
        """Save an image the user picked (from TMDB or a pasted link),
        replacing what's there.

        asset_key is poster | background | logo, or "season" with a season
        number.
        """
        directory = self._dir(item)
        if directory is None:
            return False
        if asset_key == "season":
            if season is None:
                return False
            asset_key = f"season{season:02d}"
        data = self._fetch_chosen(item, asset_key, url)
        if data is None:
            return False
        if asset_key == "logo":
            return self._write_image(item, "logo", data, directory, "logo", "png",
                                     keep_alpha=True, source_url=url)
        if season is not None:
            # Same place and name as season posters saved from the server.
            folder = fsutil.find_season_folder(directory, season) or directory
            return self._write_image(item, asset_key, data, folder, f"Season {season:02d}",
                                     self._format(), source_url=url)
        return self._write_image(item, asset_key, data, directory, asset_key,
                                 self._format(), source_url=url)

    # ------------------------------------------------------------ single item

    def save_item(self, item: MediaItem, poster: bool = True, art: bool = True,
                  logo: bool = True, overwrite: Optional[bool] = None) -> int:
        directory = self._dir(item)
        if directory is None:
            return 0
        overwrite = self._overwrite(overwrite)
        fmt = self._format()
        saved = 0
        if poster:
            saved += self._save_image(item, "poster", item.poster_url, directory, "poster", fmt, overwrite)
        if art:
            saved += self._save_image(item, "background", item.art_url, directory, "background", fmt, overwrite)
        if logo and self.settings.get("download_logos", True) and self.server.supports_logos():
            saved += self._save_image(item, "logo", item.logo_url, directory, "logo", "png",
                                      overwrite, keep_alpha=True)
        return saved

    def save_seasons(self, show: MediaItem, overwrite: Optional[bool] = None) -> int:
        root = self._dir(show)
        if root is None:
            return 0
        overwrite = self._overwrite(overwrite)
        fmt = self._format()
        saved = 0
        for season in self.server.get_seasons(show):
            n = season.season_number
            if n is None or not season.poster_url:
                continue
            folder = fsutil.find_season_folder(root, n) or root
            saved += self._save_image(show, f"season{n:02d}", season.poster_url,
                                      folder, f"Season {n:02d}", fmt, overwrite)
        return saved

    def save_show_with_seasons(self, show: MediaItem, poster: bool = True, art: bool = True,
                               logo: bool = True, seasons: bool = True,
                               overwrite: Optional[bool] = None) -> int:
        saved = self.save_item(show, poster, art, logo, overwrite)
        if seasons and show.media_type == "show":
            saved += self.save_seasons(show, overwrite)
        return saved

    # ---------------------------------------------------------------- batches

    def save_items(self, items: list[MediaItem], poster: bool = True, art: bool = True,
                   logo: bool = True, seasons: bool = True, overwrite: Optional[bool] = None,
                   progress: Optional[Callable[[int, int], None]] = None,
                   cancelled: Optional[Callable[[], bool]] = None) -> int:
        def one(item: MediaItem) -> int:
            if cancelled and cancelled():
                return 0
            if item.media_type == "show":
                return self.save_show_with_seasons(item, poster, art, logo, seasons, overwrite)
            return self.save_item(item, poster, art, logo, overwrite)

        self._sweeping = len(items) > 1
        try:
            results = run_parallel(items, one, self.workers, progress, cancelled,
                                   on_error=lambda item, exc: self.log(f"{item.display}: {exc}", "error"))
        finally:
            self._sweeping = False
        if cancelled and cancelled():
            self.log("Stopped. Finished items were kept.", "warn")
        return sum(results)

    def save_library(self, library: Library, poster: bool = True, art: bool = True,
                     logo: bool = True, seasons: bool = True, overwrite: Optional[bool] = None,
                     progress: Optional[Callable[[int, int], None]] = None,
                     cancelled: Optional[Callable[[], bool]] = None) -> int:
        items = self.server.get_library_items(library)
        self.log(f"Checking {len(items):,} title(s) in '{library.name}'…")
        return self.save_items(items, poster, art, logo, seasons, overwrite, progress, cancelled)

    def save_music_library(self, library: Library, overwrite: Optional[bool] = None,
                           progress: Optional[Callable[[int, int], None]] = None,
                           cancelled: Optional[Callable[[], bool]] = None) -> int:
        artists = self.server.get_library_items(library, "music")
        self.log(f"Checking {len(artists):,} artist(s) in '{library.name}'…")
        overwrite = self._overwrite(overwrite)
        fmt = self._format()

        def one(artist: MediaItem) -> int:
            saved = 0
            directory = self._dir(artist)
            if directory:
                saved += self._save_image(artist, "poster", artist.poster_url,
                                          directory, "poster", fmt, overwrite)
            for album in self.server.get_albums(artist):
                if cancelled and cancelled():
                    break
                album_dir = self._dir(album)
                if album_dir:
                    saved += self._save_image(album, "cover", album.poster_url,
                                              album_dir, "cover", fmt, overwrite)
            return saved

        results = run_parallel(artists, one, self.workers, progress, cancelled,
                               on_error=lambda a, exc: self.log(f"{a.display}: {exc}", "error"))
        return sum(results)
