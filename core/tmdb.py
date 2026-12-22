"""The Movie Database (TMDB): alternative posters, backgrounds and clear logos.

Optional — used only when an API key is set in Settings → Artwork. Both kinds
of TMDB credential work: a v3 "API key" (sent as ?api_key=) or a v4 "API Read
Access Token" (a long JWT, sent as a Bearer header).

Errors never include request URLs, which would carry a v3 key.
"""

from __future__ import annotations

from typing import Optional

import requests

from .models import MediaItem

API = "https://api.themoviedb.org/3"
IMAGE_BASE = "https://image.tmdb.org/t/p/"
TIMEOUT = 20

# TMDB's names for the three images -> this app's asset keys, and the size
# each is previewed at in the picker.
KINDS = {"posters": "poster", "backdrops": "background", "logos": "logo"}
THUMB_SIZE = {"poster": "w342", "background": "w780", "logo": "w500"}
# Logos are sometimes uploaded as SVG, which can't be saved as logo.png.
SAVABLE = (".jpg", ".jpeg", ".png", ".webp")


class TmdbError(Exception):
    """A failure with a message meant for the user."""


def image_url(file_path: str, size: str = "original") -> str:
    return f"{IMAGE_BASE}{size}{file_path}"


def is_image_url(url: str) -> bool:
    return (url or "").startswith(IMAGE_BASE)


class TmdbClient:
    def __init__(self, key: str, language: str = "en"):
        self.key = (key or "").strip()
        self.language = (language or "en").strip().lower()
        self._session = requests.Session()
        if self._is_token:
            self._session.headers["Authorization"] = f"Bearer {self.key}"

    @property
    def _is_token(self) -> bool:
        return self.key.startswith("eyJ")  # v4 read access tokens are JWTs

    def _get(self, path: str, **params) -> dict:
        if not self.key:
            raise TmdbError("Add a TMDB API key in Settings → Artwork first.")
        if not self._is_token:
            params["api_key"] = self.key
        try:
            resp = self._session.get(f"{API}{path}", params=params, timeout=TIMEOUT)
        except requests.Timeout:
            raise TmdbError("TMDB didn't answer in time.") from None
        except requests.RequestException:
            raise TmdbError("Couldn't reach TMDB — check your internet connection.") from None
        if resp.status_code == 401:
            raise TmdbError("TMDB rejected the API key — check it in Settings → Artwork.")
        if resp.status_code == 404:
            raise TmdbError("TMDB has no entry with that ID.")
        if resp.status_code == 429:
            raise TmdbError("TMDB is rate-limiting requests — try again in a moment.")
        if not resp.ok:
            raise TmdbError(f"TMDB returned HTTP {resp.status_code}.")
        try:
            return resp.json()
        except ValueError:
            raise TmdbError("TMDB sent an unreadable response.") from None

    def test(self) -> None:
        """Raises TmdbError unless the key is accepted."""
        self._get("/authentication")

    # ------------------------------------------------------------------- ids

    def resolve_id(self, item: MediaItem) -> Optional[str]:
        """The item's TMDB ID: from the server, else via IMDb/TVDB, else a title search."""
        if item.tmdb_id:
            return str(item.tmdb_id)
        results_key = "tv_results" if item.media_type == "show" else "movie_results"
        for source, external in (("imdb_id", item.imdb_id), ("tvdb_id", item.tvdb_id)):
            if external:
                found = self._get(f"/find/{external}", external_source=source).get(results_key) or []
                if found:
                    return str(found[0]["id"])
        if item.media_type == "show":
            params = {"query": item.title, **({"first_air_date_year": item.year} if item.year else {})}
            results = self._get("/search/tv", **params).get("results") or []
        else:
            params = {"query": item.title, **({"year": item.year} if item.year else {})}
            results = self._get("/search/movie", **params).get("results") or []
        return str(results[0]["id"]) if results else None

    # ---------------------------------------------------------------- images

    def images(self, media_type: str, tmdb_id: str) -> dict[str, list[dict]]:
        """Every poster, background and logo for a title, best first.

        Returns {"poster": [...], "background": [...], "logo": [...]}.
        """
        kind = "tv" if media_type == "show" else "movie"
        data = self._get(f"/{kind}/{tmdb_id}/images")
        return {key: self._sorted(key, data.get(name) or []) for name, key in KINDS.items()}

    def season_images(self, tmdb_id: str, season: int) -> dict[str, list[dict]]:
        """Posters for one season of a show (same shape as images())."""
        data = self._get(f"/tv/{tmdb_id}/season/{season}/images")
        return {"poster": self._sorted("poster", data.get("posters") or []), "background": [], "logo": []}

    def _sorted(self, key: str, raw: list[dict]) -> list[dict]:
        out = []
        for img in raw:
            path = img.get("file_path") or ""
            if not path.lower().endswith(SAVABLE):
                continue
            out.append({
                "url": image_url(path),
                "thumb": image_url(path, THUMB_SIZE[key]),
                "width": img.get("width") or 0,
                "height": img.get("height") or 0,
                "language": img.get("iso_639_1") or None,
                "votes": round(float(img.get("vote_average") or 0), 2),
                "vote_count": img.get("vote_count") or 0,
            })

        # Backgrounds look best without text; posters and logos in your language.
        order = [None, self.language] if key == "background" else [self.language, None]

        def rank(img: dict):
            lang = img["language"]
            return (order.index(lang) if lang in order else len(order),
                    -img["votes"], -img["vote_count"], -img["width"])

        return sorted(out, key=rank)
