"""Plex client built on plexapi."""

from __future__ import annotations

import os
from typing import List, Optional
from urllib.parse import quote

from ..models import Library, MediaItem
from .base import MediaServerClient

_TYPE_MAP = {"movie": "movie", "show": "show", "season": "season",
             "artist": "artist", "album": "album"}
_LIB_TYPE = {"movie": "movie", "show": "show", "artist": "music"}


def _timestamp(value) -> Optional[float]:
    try:
        return value.timestamp() if value else None
    except (AttributeError, OSError, ValueError):
        return None


class PlexClient(MediaServerClient):
    name = "plex"

    def __init__(self, url: str, token: str):
        super().__init__(url, token)
        self._plex = None

    def connect(self) -> None:
        from plexapi.server import PlexServer
        self._plex = PlexServer(self._url, self._credential, session=self._session, timeout=10)

    def disconnect(self) -> None:
        self._plex = None

    @property
    def is_connected(self) -> bool:
        return self._plex is not None

    def supports_logos(self) -> bool:
        return True

    def supports_native_themes(self) -> bool:
        return True

    def auth_headers(self) -> dict:
        return {"X-Plex-Token": self._credential, "Accept": "image/*,*/*"}

    def thumbnail_path(self, item_id: str, image_path: str, width: int, height: int) -> str:
        return (f"/photo/:/transcode?width={width}&height={height}&minSize=1&upscale=1"
                f"&url={quote(image_path, safe='')}")

    # ------------------------------------------------------------------ items

    def _to_media_item(self, obj, library: str = "") -> MediaItem:
        # plexapi re-fetches a whole item from the server whenever an empty
        # attribute is read on a partial object (e.g. `theme` on most movies).
        # Listings already carry everything used here, so never reload.
        obj._autoReload = False
        ids: dict = {}
        for guid in getattr(obj, "guids", None) or []:
            gid = getattr(guid, "id", "") or ""
            for prefix, key in (("tmdb://", "tmdb_id"), ("imdb://", "imdb_id"), ("tvdb://", "tvdb_id")):
                if gid.startswith(prefix):
                    ids[key] = gid[len(prefix):]
        mtype = _TYPE_MAP.get(getattr(obj, "type", ""), getattr(obj, "type", "movie"))

        path = media_file = None
        locations = getattr(obj, "locations", None) or []
        if locations:
            if mtype == "movie":
                media_file = locations[0]
                path = os.path.dirname(locations[0])
            else:
                path = locations[0]

        logo_url = None
        if mtype in ("movie", "show"):
            images = getattr(obj, "images", None) or []
            if images:
                # Newer servers list every image; no clearLogo entry means none.
                logo_url = next((i.url for i in images if getattr(i, "type", "") == "clearLogo"), None)
            else:
                logo_url = f"/library/metadata/{obj.ratingKey}/clearLogo"

        rating = getattr(obj, "audienceRating", None) or getattr(obj, "rating", None)
        return MediaItem(
            item_id=str(obj.ratingKey),
            title=obj.title,
            media_type=mtype,
            year=getattr(obj, "year", None),
            library=library or getattr(obj, "librarySectionTitle", "") or "",
            poster_url=getattr(obj, "thumb", None),
            art_url=getattr(obj, "art", None),
            logo_url=logo_url,
            theme_url=getattr(obj, "theme", None),
            path=path,
            media_file=media_file,
            season_number=getattr(obj, "index", None) if mtype == "season" else None,
            added_at=_timestamp(getattr(obj, "addedAt", None)),
            summary=getattr(obj, "summary", "") or "",
            rating=float(rating) if rating else None,
            content_rating=getattr(obj, "contentRating", "") or "",
            duration_ms=getattr(obj, "duration", None),
            genres=[g.tag for g in (getattr(obj, "genres", None) or [])][:4],
            child_count=getattr(obj, "childCount", None),
            **ids,
        )

    # -------------------------------------------------------------- libraries

    def list_libraries(self) -> List[Library]:
        out = []
        for section in self._plex.library.sections():
            lib_type = _LIB_TYPE.get(section.type)
            if lib_type:
                out.append(Library(name=section.title, lib_type=lib_type,
                                   key=str(section.key), item_count=section.totalSize))
        return out

    def get_library(self, name: str) -> Library:
        section = self._plex.library.section(name)
        return Library(name=section.title, lib_type=_LIB_TYPE.get(section.type, section.type),
                       key=str(section.key), item_count=section.totalSize)

    def get_library_items(self, library: Library, item_type: Optional[str] = None) -> List[MediaItem]:
        section = self._plex.library.section(library.name)
        items = [self._to_media_item(obj, library.name) for obj in section.all()]
        self._fill_paths(items)
        return items

    def _fill_paths(self, items: List[MediaItem], batch: int = 100) -> None:
        """Section listings leave out a show's <Location>, so without this a
        show has no folder and scans skip it. Full metadata has it; fetch
        that a batch of items per request."""
        missing = {i.item_id: i for i in items if not i.path}
        keys = list(missing)
        for start in range(0, len(keys), batch):
            chunk = ",".join(keys[start:start + batch])
            for obj in self._plex.fetchItems(f"/library/metadata/{chunk}"):
                full = self._to_media_item(obj)
                item = missing.get(full.item_id)
                if item is not None:
                    item.path, item.media_file = full.path, full.media_file
                    item.child_count = item.child_count or full.child_count

    def recently_added(self, library: Library, limit: int = 30) -> List[MediaItem]:
        section = self._plex.library.section(library.name)
        if section.type != "show":
            return [self._to_media_item(o, library.name)
                    for o in section.recentlyAdded(maxresults=limit)]
        # Shows: order by their newest episode, the way Plex's home screen does.
        episodes = section.recentlyAdded(maxresults=limit * 6, libtype="episode")
        keys: list[str] = []
        for ep in episodes:
            key = str(getattr(ep, "grandparentRatingKey", "") or "")
            if key and key not in keys:
                keys.append(key)
            if len(keys) >= limit:
                break
        if not keys:
            return []
        shows = self._plex.fetchItems(f"/library/metadata/{','.join(keys)}")
        by_key = {str(s.ratingKey): s for s in shows}
        return [self._to_media_item(by_key[k], library.name) for k in keys if k in by_key]

    # ----------------------------------------------------------------- lookup

    def search(self, title: str) -> List[MediaItem]:
        results = self._plex.library.search(title=title, limit=30)
        return [self._to_media_item(obj) for obj in results
                if getattr(obj, "type", "") in ("movie", "show", "artist")]

    def fetch_item(self, item_id: str) -> MediaItem:
        return self._to_media_item(self._plex.fetchItem(int(item_id)))

    def get_seasons(self, show: MediaItem) -> List[MediaItem]:
        seasons = self._plex.fetchItems(f"/library/metadata/{show.item_id}/children")
        return [self._to_media_item(s, show.library) for s in seasons
                if getattr(s, "type", "") == "season"]

    def get_albums(self, artist: MediaItem) -> List[MediaItem]:
        albums = self._plex.fetchItems(f"/library/metadata/{artist.item_id}/children")
        return [self._to_media_item(a, artist.library) for a in albums]
