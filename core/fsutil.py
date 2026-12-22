"""Filesystem helpers shared by the downloaders and the scanner."""

from __future__ import annotations

import os
import re
from typing import Optional

VIDEO_EXTS = {".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts", ".m2ts", ".webm"}
# Every extension an image asset may already exist under. Downloads, the
# scanner, and title cards all use this one list so they agree on what counts.
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")
TRAILER_EXTS = (".mp4", ".mkv", ".webm", ".m4v")

_INVALID = re.compile(r'[<>:"/\\|?*]')
# S01E05, S1 E5, S2024E05 (daily shows), s01.e05 ...
_SE = re.compile(r"S(\d{1,4})\s*[._\- ]?\s*E(\d{1,3})", re.IGNORECASE)
# 1x05 — bounded so resolutions like 1920x1080 never match.
_X = re.compile(r"(?<![\dA-Za-z])(\d{1,2})x(\d{2,3})(?![\dA-Za-z])")
SEASON_DIR = re.compile(r"^season[ ._-]?(\d+)$", re.IGNORECASE)


def sanitize_filename(name: str) -> str:
    """Strip characters Windows refuses in filenames."""
    return _INVALID.sub("", name).strip().rstrip(".")


def parse_se(text: str) -> Optional[tuple[int, int]]:
    """Extract (season, episode) from strings like 'S01E05' or '1x05'."""
    m = _SE.search(text or "") or _X.search(text or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def existing_image(directory: str, stem: str) -> Optional[str]:
    """Path of `stem.<any image ext>` in directory, if one exists."""
    for ext in IMAGE_EXTS:
        path = os.path.join(directory, stem + ext)
        if os.path.exists(path):
            return path
    return None


def find_season_folder(show_root: str, season: int) -> Optional[str]:
    """Find the 'Season NN' (or 'Specials' for 0) subfolder of a show."""
    if not show_root or not os.path.isdir(show_root):
        return None
    for entry in sorted(os.listdir(show_root)):
        full = os.path.join(show_root, entry)
        if not os.path.isdir(full):
            continue
        if season == 0 and entry.lower() == "specials":
            return full
        m = SEASON_DIR.match(entry)
        if m and int(m.group(1)) == season:
            return full
    return None


def find_video_for_episode(folder: str, season: int, episode: int) -> Optional[str]:
    """Find the video file in `folder` matching a season/episode number."""
    if not folder or not os.path.isdir(folder):
        return None
    for entry in sorted(os.listdir(folder)):
        stem, ext = os.path.splitext(entry)
        if ext.lower() in VIDEO_EXTS and parse_se(stem) == (season, episode):
            return os.path.join(folder, entry)
    return None
