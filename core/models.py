"""Shared data types: libraries, media items, and YouTube search results."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional


@dataclass
class Library:
    name: str
    lib_type: str          # "movie" | "show" | "music"
    key: str = ""          # server-internal id (Jellyfin needs it; Plex uses the name)
    item_count: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class MediaItem:
    item_id: str
    title: str
    media_type: str        # "movie" | "show" | "season" | "artist" | "album"
    year: Optional[int] = None
    library: str = ""
    tmdb_id: Optional[str] = None
    imdb_id: Optional[str] = None
    tvdb_id: Optional[str] = None
    # Server-relative image/audio paths (no credentials embedded). The server
    # client turns these into authenticated requests.
    poster_url: Optional[str] = None
    art_url: Optional[str] = None
    logo_url: Optional[str] = None
    theme_url: Optional[str] = None
    path: Optional[str] = None         # server-side directory holding the media
    media_file: Optional[str] = None   # server-side path of the primary video file (movies)
    season_number: Optional[int] = None
    added_at: Optional[float] = None   # unix timestamp
    summary: str = ""
    rating: Optional[float] = None
    content_rating: str = ""
    duration_ms: Optional[int] = None
    genres: list[str] = field(default_factory=list)
    child_count: Optional[int] = None  # seasons for shows

    @property
    def display(self) -> str:
        return f"{self.title} ({self.year})" if self.year else self.title

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "MediaItem":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class YouTubeResult:
    title: str
    url: str
    duration: Optional[float] = None   # seconds
    uploader: str = ""
    video_id: str = ""
    thumbnail: str = ""

    @property
    def duration_text(self) -> str:
        if not self.duration:
            return "?:??"
        minutes, seconds = divmod(int(self.duration), 60)
        return f"{minutes}:{seconds:02d}"

    def to_dict(self) -> dict:
        return {**asdict(self), "duration_text": self.duration_text}

    @classmethod
    def from_dict(cls, data: dict) -> "YouTubeResult":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})
