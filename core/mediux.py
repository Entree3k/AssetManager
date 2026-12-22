"""MediUX (mediux.io): community posters, backgrounds, clear logos and season
posters, offered beside TMDB's when choosing artwork.

Uses MediUX's public JSON API, which needs no account: a title's sets come
from /shows/{tmdb}/sets or /movies/{tmdb}/sets, and each set's images from
/show-set/{id} or /movie-set/{id}. Images are served from img.mediux.io —
the original file to save, a JPG rendition to preview.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Optional

import requests

API = "https://api.mediux.io"
IMAGES = "https://img.mediux.io"
TIMEOUT = 30
# Sets are read a few at a time, the most downloaded first; past this many a
# title has more than anyone will scroll through.
READS_AT_ONCE = 6
MAX_SETS = 60
# Logos are sometimes uploaded as SVG, which can't be saved as logo.png.
SAVABLE = ("jpg", "jpeg", "png", "webp")
TEXTLESS = "xx"  # MediUX's language code for images without text

HEADERS = {
    "Accept": "application/json",
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
}


class MediuxError(Exception):
    """A failure with a message meant for the user."""


def original_url(image_id: str, extension: str) -> str:
    return f"{IMAGES}/assets/original/{image_id}.{extension}"


def preview_url(image_id: str) -> str:
    """A JPG rendition, light enough for the picker grid."""
    return f"{IMAGES}/assets/jpg/{image_id}.jpg"


class MediuxClient:
    def __init__(self, language: str = "en"):
        self.language = (language or "en").strip().lower()
        self._session = requests.Session()
        self._session.headers.update(HEADERS)

    def _get(self, path: str) -> Optional[object]:
        """The response's data, or None when MediUX doesn't have it."""
        try:
            resp = self._session.get(f"{API}{path}", timeout=TIMEOUT)
        except requests.Timeout:
            raise MediuxError("MediUX didn't answer in time.") from None
        except requests.RequestException:
            raise MediuxError("Couldn't reach MediUX — check your internet connection.") from None
        if resp.status_code in (404, 410):
            return None
        if resp.status_code in (429, 503):
            raise MediuxError("MediUX is busy or rate-limiting requests — try again in a moment.")
        if not resp.ok:
            raise MediuxError(f"MediUX returned HTTP {resp.status_code}.")
        try:
            return resp.json().get("data")
        except (ValueError, AttributeError):
            raise MediuxError("MediUX sent an unreadable response.") from None

    # ---------------------------------------------------------------- sets

    def sets(self, media_type: str, tmdb_id: str) -> list[dict]:
        """Every set for a show or movie, most downloaded first."""
        if not str(tmdb_id).isdigit():
            return []
        family, kind = ("shows", "show-set") if media_type == "show" else ("movies", "movie-set")
        summaries = self._get(f"/{family}/{tmdb_id}/sets") or []
        summaries = sorted((s for s in summaries if isinstance(s, dict) and s.get("id")),
                           key=lambda s: -(s.get("downloadCount") or 0))[:MAX_SETS]

        def read(summary: dict) -> Optional[dict]:
            try:
                return self._get(f"/{kind}/{summary['id']}")
            except MediuxError:
                return None  # one unreadable set shouldn't hide the rest

        with ThreadPoolExecutor(READS_AT_ONCE) as pool:
            bodies = list(pool.map(read, summaries))
        return [b for b in bodies if isinstance(b, dict)]

    # -------------------------------------------------------------- images

    def images(self, sets: list[dict], media_type: str) -> dict[str, list[dict]]:
        """A title's posters, backgrounds and logos from its sets.

        Returns {"poster": [...], "background": [...], "logo": [...]}, each
        image shaped like tmdb.TmdbClient's.
        """
        out: dict[str, list[dict]] = {"poster": [], "background": [], "logo": []}
        seen: set[str] = set()
        for body in sets:
            title = body.get("show" if media_type == "show" else "movie")
            if not isinstance(title, dict):
                continue
            for slot, key in (("poster", "poster"), ("backdrop", "background"), ("logo", "logo")):
                self._add(out[key], seen, title.get(slot), body, key)
        return {key: self._sorted(key, imgs) for key, imgs in out.items()}

    def season_images(self, sets: list[dict], season: int) -> dict[str, list[dict]]:
        """Posters for one season of a show (same shape as images())."""
        posters: list[dict] = []
        seen: set[str] = set()
        for body in sets:
            show = body.get("show")
            for entry in (show.get("seasons") or []) if isinstance(show, dict) else []:
                if isinstance(entry, dict) and entry.get("seasonNumber") == season:
                    self._add(posters, seen, entry.get("poster"), body, "poster")
        return {"poster": self._sorted("poster", posters), "background": [], "logo": []}

    @staticmethod
    def _add(out: list[dict], seen: set[str], image, body: dict, key: str) -> None:
        if not isinstance(image, dict):
            return
        image_id = str(image.get("id") or "")
        extension = str(image.get("extension") or "").lower()
        if not image_id or image_id in seen or extension not in SAVABLE:
            return
        seen.add(image_id)
        url = original_url(image_id, extension)
        language = image.get("language") or None
        creator = body.get("creator")
        out.append({
            "url": url,
            # The JPG rendition flattens transparency, so logos preview as the original.
            "thumb": url if key == "logo" else preview_url(image_id),
            "width": image.get("width") or 0,
            "height": image.get("height") or 0,
            "language": None if language == TEXTLESS else language,
            "votes": 0,
            "vote_count": 0,
            "source": "mediux",
            "creator": creator.get("username", "") if isinstance(creator, dict) else "",
            "downloads": body.get("downloadCount") or 0,
        })

    def _sorted(self, key: str, images: list[dict]) -> list[dict]:
        # Same preference as TMDB: backgrounds without text, the rest in your language.
        order = [None, self.language] if key == "background" else [self.language, None]

        def rank(img: dict):
            lang = img["language"]
            return order.index(lang) if lang in order else len(order), -img["downloads"]

        return sorted(images, key=rank)
