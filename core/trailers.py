"""Trailer downloader: community DB first, then YouTube search.

Saved as '{media file stem}-trailer.mp4' beside a movie so Plex always matches
it, or '{Title} ({Year})-trailer.mp4' when the server reports no file.
"""

from __future__ import annotations

import os
from typing import Optional

from . import assetdb, fsutil, youtube
from .models import MediaItem
from .youtube_assets import AssetResult, PendingSelection, YouTubeAssetDownloader

__all__ = ["TrailerDownloader", "AssetResult", "PendingSelection"]


class TrailerDownloader(YouTubeAssetDownloader):
    kind = "trailer"
    settings_section = "trailer_settings"
    mode_key = "mode"

    def stem(self, item: MediaItem) -> str:
        if item.media_file:
            base = os.path.splitext(os.path.basename(item.media_file))[0]
        else:
            base = fsutil.sanitize_filename(item.display)
        return f"{base}-trailer"

    def _has_file(self, item: MediaItem, directory: str) -> bool:
        stem = os.path.join(directory, self.stem(item))
        return any(os.path.exists(stem + ext) for ext in youtube.VIDEO_EXTS)

    def query(self, item: MediaItem) -> str:
        return f"{item.title} {item.year or ''} official trailer".strip()

    def _direct_sources(self, item: MediaItem, directory: str) -> Optional[AssetResult]:
        url = (assetdb.lookup_tv_trailer(item) if item.media_type == "show"
               else assetdb.lookup_movie_trailer(item))
        if not url:
            return None
        result = self.download(item, directory, url, "community database")
        if result.status not in ("ok", "cancelled"):
            return AssetResult("failed", f"community link failed ({result.message})")
        return result

    def _youtube(self, item: MediaItem, directory: str, mode: str) -> AssetResult:
        results = self._search(self.query(item))
        if mode == "ask":
            return self._pending(item, directory, results)
        if not results:
            return AssetResult("failed", "no YouTube results")
        return self.download(item, directory, results[0].url, f"YouTube: {results[0].title}")

    def _fetch(self, item: MediaItem, directory: str, url: str):
        return youtube.download_youtube_video(url, os.path.join(directory, self.stem(item)),
                                              self.settings, cancelled=self.cancelled)

    # Backwards-compatible names
    def save_item_trailer(self, item, overwrite=None, force_picker=False):
        return self.save_item(item, overwrite, force_picker)
