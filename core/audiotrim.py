"""Trim theme music: keep part of theme.mp3, optionally fading in and out.

The untouched original is kept in the app's data folder (never beside the
media, where the server might pick it up), so a theme can be trimmed again
from the full song, without re-encoding losses piling up, or restored.
A kept original only counts while theme.mp3 is still the file this app
trimmed: replacing the theme (a new download) makes it stale.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

from . import paths

MIN_SECONDS = 1.0
MAX_FADE = 10.0


class TrimError(Exception):
    """A failure with a message meant for the user."""


def _store(server: str, item_id: str) -> Path:
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(item_id))
    return paths.data_dir() / "theme-originals" / server / safe


def _fingerprint(path: str) -> list:
    st = os.stat(path)
    return [st.st_size, int(st.st_mtime)]


def original(server: str, item_id: str, theme_path: str) -> Optional[dict]:
    """The kept original and the last trim, if theme.mp3 is still that trim.

    Returns {"path", "start", "end", "fade_in", "fade_out"} or None.
    """
    store = _store(server, item_id)
    try:
        meta = json.loads((store / "trim.json").read_text(encoding="utf-8"))
        if meta.get("trimmed") != _fingerprint(theme_path) or not (store / "theme.mp3").is_file():
            return None
    except (OSError, ValueError):
        return None
    return {"path": str(store / "theme.mp3"),
            **{k: meta.get(k, 0) for k in ("start", "end", "fade_in", "fade_out")}}


def _no_window() -> dict:
    # The engine has no console; don't flash one for ffmpeg.
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


def trim(ffmpeg: str, server: str, item_id: str, theme_path: str, start: float, end: float,
         fade_in: float = 0.0, fade_out: float = 0.0) -> None:
    """Replace theme_path with [start, end] of the original song (seconds)."""
    start, end = max(0.0, float(start)), float(end)
    fade_in = min(max(0.0, float(fade_in)), MAX_FADE)
    fade_out = min(max(0.0, float(fade_out)), MAX_FADE)
    length = end - start
    if length < MIN_SECONDS:
        raise TrimError("Keep at least one second of the theme.")
    if fade_in + fade_out > length:
        raise TrimError("The fades are longer than the part you're keeping.")

    store = _store(server, item_id)
    kept = original(server, item_id, theme_path)
    if kept is None:
        # First trim of this theme (or it was replaced since): keep it as the original.
        store.mkdir(parents=True, exist_ok=True)
        shutil.copy2(theme_path, store / "theme.mp3")
    source = str(store / "theme.mp3")

    filters = []
    if fade_in:
        filters.append(f"afade=t=in:st=0:d={fade_in:.3f}")
    if fade_out:
        filters.append(f"afade=t=out:st={length - fade_out:.3f}:d={fade_out:.3f}")
    temp = os.path.join(os.path.dirname(theme_path), ".theme.trim.mp3")
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
           "-ss", f"{start:.3f}", "-i", source, "-t", f"{length:.3f}",
           "-map", "0:a:0", "-map_metadata", "0",
           *(["-af", ",".join(filters)] if filters else []),
           "-c:a", "libmp3lame", "-q:a", "0", "-f", "mp3", temp]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300, **_no_window())
        if result.returncode != 0 or not os.path.getsize(temp):
            detail = (result.stderr or "").strip().splitlines()
            raise TrimError("ffmpeg could not trim the theme" + (f": {detail[-1]}" if detail else "."))
        os.replace(temp, theme_path)
    except subprocess.TimeoutExpired:
        raise TrimError("ffmpeg took too long to trim the theme.") from None
    except OSError as exc:
        raise TrimError(f"Could not save the trimmed theme: {exc.strerror or exc}") from None
    finally:
        if os.path.exists(temp):
            try:
                os.remove(temp)
            except OSError:
                pass
    meta = {"start": round(start, 3), "end": round(end, 3), "fade_in": fade_in, "fade_out": fade_out,
            "trimmed": _fingerprint(theme_path)}
    (store / "trim.json").write_text(json.dumps(meta), encoding="utf-8")


def restore(server: str, item_id: str, theme_path: str) -> None:
    """Put the original song back as theme.mp3 and forget the trim."""
    kept = original(server, item_id, theme_path)
    if kept is None:
        raise TrimError("The original of this theme isn't available any more.")
    try:
        shutil.copyfile(kept["path"], theme_path)
    except OSError as exc:
        raise TrimError(f"Could not restore the theme: {exc.strerror or exc}") from None
    forget(server, item_id)


def forget(server: str, item_id: str) -> None:
    shutil.rmtree(_store(server, item_id), ignore_errors=True)
