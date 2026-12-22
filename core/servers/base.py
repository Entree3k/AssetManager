"""MediaServerClient: the interface every server implementation satisfies."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List, Optional

import requests

from ..models import Library, MediaItem


class MediaServerClient(ABC):
    name = "server"

    def __init__(self, url: str, credential: str):
        self._url = (url or "").rstrip("/")
        self._credential = credential or ""
        self._session = requests.Session()

    # ------------------------------------------------------------ connection

    @abstractmethod
    def connect(self) -> None:
        """Establish the connection; raises on failure."""

    @abstractmethod
    def disconnect(self) -> None:
        """Clean up the connection."""

    @property
    @abstractmethod
    def is_connected(self) -> bool: ...

    # -------------------------------------------------------------- browsing

    @abstractmethod
    def list_libraries(self) -> List[Library]: ...

    @abstractmethod
    def get_library(self, name: str) -> Library: ...

    @abstractmethod
    def get_library_items(self, library: Library, item_type: Optional[str] = None) -> List[MediaItem]: ...

    @abstractmethod
    def recently_added(self, library: Library, limit: int = 30) -> List[MediaItem]:
        """Newest movies, or shows ordered by their newest episode."""

    @abstractmethod
    def search(self, title: str) -> List[MediaItem]: ...

    @abstractmethod
    def fetch_item(self, item_id: str) -> MediaItem: ...

    @abstractmethod
    def get_seasons(self, show: MediaItem) -> List[MediaItem]: ...

    @abstractmethod
    def get_albums(self, artist: MediaItem) -> List[MediaItem]: ...

    @abstractmethod
    def supports_logos(self) -> bool: ...

    @abstractmethod
    def supports_native_themes(self) -> bool: ...

    # ----------------------------------------------------------------- images

    @abstractmethod
    def auth_headers(self) -> dict:
        """Headers that authenticate a request to this server."""

    @abstractmethod
    def thumbnail_path(self, item_id: str, image_path: str, width: int, height: int) -> str:
        """Server-relative path that returns the image resized server-side."""

    @property
    def base_url(self) -> str:
        return self._url

    def absolute(self, path: str) -> str:
        return path if path.startswith(("http://", "https://")) else f"{self._url}{path}"

    def get_image_data(self, url: str) -> Optional[bytes]:
        """Download raw bytes from a server path or URL (images, theme audio).
        Returns None when the server has no such image (404) or on error."""
        try:
            resp = self._session.get(self.absolute(url), headers=self.auth_headers(), timeout=60)
        except requests.RequestException:
            return None
        return resp.content if resp.ok and resp.content else None
