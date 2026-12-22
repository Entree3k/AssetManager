"""Theme music downloader.

Source priority: native Plex theme → AssetManagerDB → YouTube. Fallback modes:
  ask         show the top YouTube results for the user to pick
  auto        first track of a soundtrack playlist, else the first video result
  soundtrack  first video result that is explicitly a soundtrack/OST/score
"""

from __future__ import annotations

import os
import re
from typing import Optional

from . import assetdb, youtube
from .fileio import atomic_write
from .models import MediaItem
from .youtube_assets import AssetResult, PendingSelection, YouTubeAssetDownloader

__all__ = ["ThemeDownloader", "AssetResult", "PendingSelection", "is_soundtrack"]

# Whole words only: "ost" must not match "ghost" or "host".
_SOUNDTRACK = re.compile(r"\b(soundtrack|ost|score|theme)\b", re.IGNORECASE)


def is_soundtrack(title: str) -> bool:
    return bool(_SOUNDTRACK.search(title or ""))


class ThemeDownloader(YouTubeAssetDownloader):
    kind = "theme"
    settings_section = "theme_settings"
    mode_key = "fallback_mode"

    def _fallback_enabled(self) -> bool:
        return self.settings.get("fallback_enabled", True)

    def _has_file(self, item: MediaItem, directory: str) -> bool:
        return os.path.exists(os.path.join(directory, "theme.mp3"))

    def query(self, item: MediaItem) -> str:
        return f"{item.title} {item.year or ''} soundtrack".strip()

    def _direct_sources(self, item: MediaItem, directory: str) -> Optional[AssetResult]:
        # 1. Native server theme (Plex TV shows).
        if self.server.supports_native_themes() and item.theme_url:
            data = self.server.get_image_data(item.theme_url)
            if data:
                if self._is_cancelled():
                    return AssetResult("cancelled", "cancelled by user")
                target = os.path.join(directory, "theme.mp3")
                atomic_write(target, data)
                self.index.record_asset(item, "theme", target)
                return AssetResult("ok", "native server theme")
        # 2. Community database.
        url = (assetdb.lookup_tv_theme(item) if item.media_type == "show"
               else assetdb.lookup_movie_theme(item))
        if url:
            result = self.download(item, directory, url, "community database")
            if result.status != "ok" and result.status != "cancelled":
                return AssetResult("failed", f"community link failed ({result.message})")
            return result
        return None

    def _youtube(self, item: MediaItem, directory: str, mode: str) -> AssetResult:
        if mode == "ask":
            return self._pending(item, directory, self._search(self.query(item)))
        pick = None
        if mode == "auto":
            try:
                tracks = youtube.search_youtube_playlist(f"{item.title} soundtrack", 5, self.settings)
                tracks = youtube.filter_results(tracks, self.settings.get("ignore_keywords", []),
                                                self.settings.get("max_duration_minutes", 5))
                pick = tracks[0] if tracks else None
            except Exception:
                pick = None
        if pick is None:
            results = self._search(self.query(item))
            if mode == "soundtrack":
                pick = next((r for r in results if is_soundtrack(r.title)), None)
            elif results:
                pick = results[0]
        if pick is None:
            return AssetResult("failed", "no suitable YouTube result")
        return self.download(item, directory, pick.url, f"YouTube: {pick.title}")

    def _fetch(self, item: MediaItem, directory: str, url: str):
        return youtube.download_youtube_audio(url, os.path.join(directory, "theme"),
                                              self.settings, cancelled=self.cancelled)

    # Backwards-compatible names
    def save_item_theme(self, item, overwrite=None, force_picker=False):
        return self.save_item(item, overwrite, force_picker)
