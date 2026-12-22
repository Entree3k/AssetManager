"""Theme trimming with the real ffmpeg (skipped where it isn't installed)."""

from __future__ import annotations

import os
import shutil
import subprocess

import pytest

from core import audiotrim
from tests.test_engine import _job, engine  # noqa: F401  (fixture)

FFMPEG = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(not FFMPEG, reason="ffmpeg is not installed")


def _tone(path, seconds):
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
                    "-i", f"sine=frequency=440:duration={seconds}", "-c:a", "libmp3lame", "-q:a", "4",
                    str(path)], check=True)


def _length(path):
    out = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path), "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    stamp = [line for line in out.splitlines() if "time=" in line][-1].split("time=")[1].split()[0]
    h, m, s = stamp.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def test_trim_keeps_original_and_retrims_from_it(data_dir, tmp_path):
    theme = tmp_path / "theme.mp3"
    _tone(theme, 10)
    original_bytes = theme.read_bytes()

    audiotrim.trim(FFMPEG, "plex", "7", str(theme), 2, 5, fade_out=1)
    assert abs(_length(theme) - 3) < 0.15
    kept = audiotrim.original("plex", "7", str(theme))
    assert kept["start"] == 2 and kept["end"] == 5 and kept["fade_out"] == 1
    assert open(kept["path"], "rb").read() == original_bytes
    assert not (tmp_path / ".theme.trim.mp3").exists()

    # A second trim works from the full song, so it can reach past the first cut.
    audiotrim.trim(FFMPEG, "plex", "7", str(theme), 1, 9)
    assert abs(_length(theme) - 8) < 0.15

    audiotrim.restore("plex", "7", str(theme))
    assert theme.read_bytes() == original_bytes
    assert audiotrim.original("plex", "7", str(theme)) is None


def test_replaced_theme_makes_the_kept_original_stale(data_dir, tmp_path):
    theme = tmp_path / "theme.mp3"
    _tone(theme, 6)
    audiotrim.trim(FFMPEG, "plex", "7", str(theme), 0, 3)
    _tone(theme, 8)  # a new theme was downloaded
    assert audiotrim.original("plex", "7", str(theme)) is None
    with pytest.raises(audiotrim.TrimError):
        audiotrim.restore("plex", "7", str(theme))
    audiotrim.trim(FFMPEG, "plex", "7", str(theme), 0, 7)  # trims the new song, not the old one
    assert abs(_length(theme) - 7) < 0.15


@pytest.mark.parametrize("start,end,fade_out,message", [
    (4, 4.5, 0, "at least one second"),
    (0, 3, 5, "fades are longer"),
])
def test_trim_rejects_bad_ranges(data_dir, tmp_path, start, end, fade_out, message):
    theme = tmp_path / "theme.mp3"
    _tone(theme, 5)
    before = theme.read_bytes()
    with pytest.raises(audiotrim.TrimError, match=message):
        audiotrim.trim(FFMPEG, "plex", "7", str(theme), start, end, fade_out=fade_out)
    assert theme.read_bytes() == before


def test_api_trim_keeps_the_theme_source(engine, monkeypatch):  # noqa: F811
    api, events = engine
    monkeypatch.setattr("core.youtube.ffmpeg_path", lambda settings=None: FFMPEG)
    item = api._item("0")
    theme = os.path.join(item.path, "theme.mp3")
    _tone(theme, 8)
    source = "https://www.youtube.com/watch?v=abc"
    api.ctx.index.record_asset(item, "theme", theme, url=source)

    job = _job(engine, api.call("theme.trim", {"id": "0", "start": 1, "end": 4, "fade_in": 0.5}))
    assert job.status == "done", list(job.logs)
    detail = api.call("item.get", {"id": "0", "refresh": False})
    assert detail["theme_trim"]["end"] == 4
    assert detail["records"]["theme"]["url"] == source
    assert ("library", {"server": "plex"}) in events

    api.call("theme.restore", {"id": "0"})
    detail = api.call("item.get", {"id": "0", "refresh": False})
    assert detail["theme_trim"] is None and detail["records"]["theme"]["url"] == source


def test_api_trim_needs_a_theme(engine):  # noqa: F811
    api, _ = engine
    with pytest.raises(Exception, match="no theme.mp3"):
        api.call("theme.trim", {"id": "1", "start": 0, "end": 5})
