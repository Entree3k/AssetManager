"""Jellyfin client — pure REST, no external library required."""

from __future__ import annotations

import os
from datetime import datetime
from typing import List, Optional

from ..models import Library, MediaItem
from .base import MediaServerClient

_TYPE_MAP = {"Movie": "movie", "Series": "show", "Season": "season",
             "MusicArtist": "artist", "MusicAlbum": "album"}
_LIB_TYPE = {"movies": "movie", "tvshows": "show", "music": "music"}
_INCLUDE_TYPES = {"movie": "Movie", "show": "Series", "music": "MusicArtist"}
_FIELDS = ("Path,ProviderIds,ProductionYear,DateCreated,Overview,Genres,"
           "OfficialRating,ChildCount")
_PAGE = 500


def _timestamp(value: Optional[str]) -> Optional[float]:
    if not value:
        return None
    try:
        # Jellyfin sends 7-digit fractions ("…:12.1234567Z"); trim to micros.
        head, _, frac = value.rstrip("Z").partition(".")
        stamp = head + ("." + frac[:6] if frac else "")
        return datetime.fromisoformat(stamp + "+00:00").timestamp()
    except ValueError:
        return None


class JellyfinClient(MediaServerClient):
    name = "jellyfin"

    def __init__(self, url: str, api_key: str):
        super().__init__(url, api_key)
        self._connected = False

    def _get(self, path: str, **params) -> dict:
        resp = self._session.get(f"{self._url}{path}", headers=self.auth_headers(),
                                 params=params, timeout=30)
        resp.raise_for_status()
        return resp.json()

    def _get_items(self, **params) -> list[dict]:
        """GET /Items, following pages so large libraries arrive complete."""
        out: list[dict] = []
        start = 0
        while True:
            data = self._get("/Items", StartIndex=start, Limit=_PAGE, **params)
            batch = data.get("Items", [])
            out.extend(batch)
            start += len(batch)
            if not batch or start >= data.get("TotalRecordCount", start):
                return out

    def connect(self) -> None:
        self._get("/System/Info")
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False

    @property
    def is_connected(self) -> bool:
        return self._connected

    def supports_logos(self) -> bool:
        return True

    def supports_native_themes(self) -> bool:
        return False

    def auth_headers(self) -> dict:
        return {"X-Emby-Token": self._credential}

    def thumbnail_path(self, item_id: str, image_path: str, width: int, height: int) -> str:
        sep = "&" if "?" in image_path else "?"
        return f"{image_path}{sep}fillWidth={width}&fillHeight={height}&quality=90"

    # ------------------------------------------------------------------ items

    def _to_media_item(self, data: dict, library: str = "") -> MediaItem:
        mtype = _TYPE_MAP.get(data.get("Type", ""), "movie")
        item_id = str(data.get("Id", ""))
        provider_ids = data.get("ProviderIds") or {}

        path = data.get("Path")
        media_file = None
        if mtype == "movie" and path:
            media_file = path
            path = os.path.dirname(path)

        image_tags = data.get("ImageTags") or {}
        poster_url = f"/Items/{item_id}/Images/Primary" if image_tags.get("Primary") else None
        art_url = f"/Items/{item_id}/Images/Backdrop/0" if data.get("BackdropImageTags") else None
        logo_url = f"/Items/{item_id}/Images/Logo" if image_tags.get("Logo") else None

        return MediaItem(
            item_id=item_id,
            title=data.get("Name", ""),
            media_type=mtype,
            year=data.get("ProductionYear"),
            library=library,
            tmdb_id=provider_ids.get("Tmdb"),
            imdb_id=provider_ids.get("Imdb"),
            tvdb_id=provider_ids.get("Tvdb"),
            poster_url=poster_url,
            art_url=art_url,
            logo_url=logo_url,
            path=path,
            media_file=media_file,
            season_number=data.get("IndexNumber") if mtype == "season" else None,
            added_at=_timestamp(data.get("DateCreated")),
            summary=data.get("Overview") or "",
            rating=data.get("CommunityRating"),
            content_rating=data.get("OfficialRating") or "",
            duration_ms=(data.get("RunTimeTicks") or 0) // 10_000 or None,
            genres=(data.get("Genres") or [])[:4],
            child_count=data.get("ChildCount"),
        )

    # -------------------------------------------------------------- libraries

    def list_libraries(self) -> List[Library]:
        out = []
        for item in self._get("/Library/MediaFolders").get("Items", []):
            lib_type = _LIB_TYPE.get(item.get("CollectionType", ""))
            if lib_type:
                out.append(Library(name=item.get("Name", ""), lib_type=lib_type,
                                   key=str(item.get("Id", ""))))
        return out

    def get_library(self, name: str) -> Library:
        for lib in self.list_libraries():
            if lib.name.lower() == name.lower():
                return lib
        raise LookupError(f"Jellyfin library not found: {name}")

    def get_library_items(self, library: Library, item_type: Optional[str] = None) -> List[MediaItem]:
        include = _INCLUDE_TYPES.get(item_type or library.lib_type, "Movie")
        items = self._get_items(ParentId=library.key, Recursive="true",
                                IncludeItemTypes=include, Fields=_FIELDS)
        return [self._to_media_item(i, library.name) for i in items]

    def recently_added(self, library: Library, limit: int = 30) -> List[MediaItem]:
        if library.lib_type != "show":
            data = self._get("/Items", ParentId=library.key, Recursive="true",
                             IncludeItemTypes=_INCLUDE_TYPES.get(library.lib_type, "Movie"),
                             SortBy="DateCreated", SortOrder="Descending",
                             Limit=limit, Fields=_FIELDS)
            return [self._to_media_item(i, library.name) for i in data.get("Items", [])]
        episodes = self._get("/Items", ParentId=library.key, Recursive="true",
                             IncludeItemTypes="Episode", SortBy="DateCreated",
                             SortOrder="Descending", Limit=limit * 6,
                             Fields="SeriesId").get("Items", [])
        ids: list[str] = []
        for ep in episodes:
            sid = ep.get("SeriesId")
            if sid and sid not in ids:
                ids.append(sid)
            if len(ids) >= limit:
                break
        if not ids:
            return []
        shows = self._get("/Items", Ids=",".join(ids), Fields=_FIELDS).get("Items", [])
        by_id = {s.get("Id"): s for s in shows}
        return [self._to_media_item(by_id[i], library.name) for i in ids if i in by_id]

    # ----------------------------------------------------------------- lookup

    def search(self, title: str) -> List[MediaItem]:
        data = self._get("/Items", SearchTerm=title, Recursive="true",
                         IncludeItemTypes="Movie,Series,MusicArtist",
                         Fields=_FIELDS, Limit=30)
        return [self._to_media_item(i) for i in data.get("Items", [])]

    def fetch_item(self, item_id: str) -> MediaItem:
        items = self._get("/Items", Ids=item_id, Fields=_FIELDS).get("Items", [])
        if not items:
            raise LookupError(f"Jellyfin item not found: {item_id}")
        return self._to_media_item(items[0])

    def get_seasons(self, show: MediaItem) -> List[MediaItem]:
        data = self._get(f"/Shows/{show.item_id}/Seasons", Fields=_FIELDS)
        return [self._to_media_item(i, show.library) for i in data.get("Items", [])]

    def get_albums(self, artist: MediaItem) -> List[MediaItem]:
        items = self._get_items(AlbumArtistIds=artist.item_id, Recursive="true",
                                IncludeItemTypes="MusicAlbum", Fields=_FIELDS)
        return [self._to_media_item(i, artist.library) for i in items]
