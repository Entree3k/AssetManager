"""Title card downloader — MediUX (mediux.io) integration.

A show's sets come from MediUX's public API (see mediux.py); each set lists
its title cards by season and episode number.
"""

from __future__ import annotations

import os
from typing import Callable, List, Optional

import requests

from . import mediux
from .fsutil import IMAGE_EXTS, VIDEO_EXTS, find_season_folder, find_video_for_episode, parse_se
from .fileio import atomic_write

USER_AGENT = mediux.HEADERS["User-Agent"]


def set_name(body: dict) -> str:
    """A set's title; untitled sets ("Set #123") are named after the show, like MediUX's site."""
    title = str(body.get("title") or f"Set #{body.get('id')}")
    show = body.get("show") if isinstance(body.get("show"), dict) else {}
    if title != f"Set #{body.get('id')}" or not show.get("title"):
        return title
    return f"{show['title']} ({show['year']}) Set" if show.get("year") else f"{show['title']} Set"


def cards_from_set(body: dict) -> List[dict]:
    """A show set's title cards: [{"id", "season", "episode", "url", "original"}]."""
    cards = []
    show = body.get("show") if isinstance(body.get("show"), dict) else {}
    for season in show.get("seasons") or []:
        if not isinstance(season, dict) or season.get("seasonNumber") is None:
            continue
        for episode in season.get("episodes") or []:
            card = episode.get("titlecard") if isinstance(episode, dict) else None
            if not isinstance(card, dict) or episode.get("episodeNumber") is None:
                continue
            extension = str(card.get("extension") or "").lower()
            if not card.get("id") or extension not in mediux.SAVABLE:
                continue
            cards.append({"id": str(card["id"]), "season": int(season["seasonNumber"]),
                          "episode": int(episode["episodeNumber"]),
                          "url": mediux.preview_url(card["id"]),
                          "original": mediux.original_url(card["id"], extension)})
    cards.sort(key=lambda c: (c["season"], c["episode"]))
    return cards


def sets_from_bodies(bodies: List[dict]) -> List[dict]:
    """Title card sets from a show's MediUX sets, leaving out sets without cards.

    Returns [{"id", "name", "creator", "cards": [...]}].
    """
    sets: List[dict] = []
    for body in bodies:
        cards = cards_from_set(body)
        if not cards:
            continue
        creator = body.get("creator")
        sets.append({"id": str(body.get("id")), "name": set_name(body),
                     "creator": creator.get("username", "") if isinstance(creator, dict) else "",
                     "cards": cards})
    return sets


def fetch_mediux_sets(tmdb_id: str, log=None) -> List[dict]:
    """Fetch available title card sets for a show from MediUX."""
    log = log or (lambda msg, level="info": None)
    sets = sets_from_bodies(mediux.MediuxClient().sets("show", str(tmdb_id)))
    log(f"Found {len(sets)} title card set(s).")
    return sets


# ------------------------------------------------------------------ download

_CT_EXT = {"image/png": ".png", "image/webp": ".webp", "image/jpeg": ".jpg"}


def download_set(set_data: dict, show_root: str, overwrite: bool = False, log=None,
                 progress: Optional[Callable[[int, int], None]] = None,
                 cancelled: Optional[Callable[[], bool]] = None) -> int:
    """Download every card in a set next to the matching episode video."""
    log = log or (lambda msg, level="info": None)
    cards = set_data.get("cards", [])
    saved = 0
    for i, card in enumerate(cards):
        if cancelled and cancelled():
            log("Download cancelled.", "warn")
            break
        if progress:
            progress(i, len(cards))
        label = f"S{card['season']:02d}E{card['episode']:02d}"

        season_dir = find_season_folder(show_root, card["season"]) or show_root
        video = find_video_for_episode(season_dir, card["season"], card["episode"])
        if not video:
            log(f"{label}: no matching episode video file", "warn")
            continue
        stem = os.path.splitext(video)[0]
        if not overwrite and any(os.path.exists(stem + ext) for ext in IMAGE_EXTS):
            log(f"{label}: title card already present, skipping")
            continue

        try:
            resp = requests.get(card["original"],
                                headers={"User-Agent": USER_AGENT}, timeout=60)
        except requests.RequestException as exc:
            log(f"{label}: download error: {exc}", "error")
            continue
        if not resp.ok or not resp.content:
            log(f"{label}: download failed (HTTP {resp.status_code})", "error")
            continue
        content_type = resp.headers.get("Content-Type", "").split(";")[0].strip()
        ext = _CT_EXT.get(content_type, ".jpg")
        if cancelled and cancelled():
            break
        try:
            atomic_write(stem + ext, resp.content)
        except OSError as exc:
            log(f"{label}: could not save title card: {exc}", "error")
            continue
        saved += 1
        log(f"{label}: saved {os.path.basename(stem + ext)}", "ok")
    if progress:
        progress(len(cards), len(cards))
    return saved


def coverage(show_root: str) -> dict:
    """How many episode files under a show already have a title card beside them."""
    episodes = with_cards = 0
    if not show_root or not os.path.isdir(show_root):
        return {"episodes": 0, "with_cards": 0}
    folders = [show_root] + [os.path.join(show_root, e) for e in os.listdir(show_root)
                             if os.path.isdir(os.path.join(show_root, e))]
    for folder in folders:
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        lower = {n.lower() for n in names}
        for name in names:
            stem, ext = os.path.splitext(name)
            if ext.lower() in VIDEO_EXTS and parse_se(stem):
                episodes += 1
                if any((stem + e).lower() in lower for e in IMAGE_EXTS):
                    with_cards += 1
    return {"episodes": episodes, "with_cards": with_cards}
