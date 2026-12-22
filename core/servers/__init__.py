"""Server client factory."""

from __future__ import annotations

from .base import MediaServerClient
from .jellyfin import JellyfinClient
from .plex import PlexClient


def create_client(cfg: dict) -> MediaServerClient:
    if cfg.get("active_server") == "jellyfin":
        return JellyfinClient(cfg.get("jellyfin_url", ""), cfg.get("jellyfin_api_key", ""))
    return PlexClient(cfg.get("plex_url", ""), cfg.get("plex_token", ""))
