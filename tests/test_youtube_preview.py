"""In-app YouTube previews: fetched through yt-dlp (with the sign-in), cached on disk."""

from __future__ import annotations

import os

import pytest

from core import youtube
from tests.test_engine import engine  # noqa: F401  (fixture)


@pytest.fixture
def fake_download(monkeypatch):
    calls = []

    def staged(url, stem, settings, cancelled, media_opts, extensions):
        calls.append((url, media_opts["format"]))
        target = type(stem)(str(stem) + ".mp4")
        target.write_bytes(b"video")
        return target

    monkeypatch.setattr(youtube, "_staged_download", staged)
    return calls


def test_preview_is_cached_and_small(tmp_path, fake_download):
    first = youtube.download_preview("jNQXAC9IVRw", tmp_path)
    again = youtube.download_preview("jNQXAC9IVRw", tmp_path)
    assert first == again == tmp_path / "jNQXAC9IVRw.mp4"
    assert len(fake_download) == 1
    assert fake_download[0][0] == "https://www.youtube.com/watch?v=jNQXAC9IVRw"
    assert "480" in fake_download[0][1]


def test_old_previews_are_pruned(tmp_path, fake_download):
    for n in range(youtube.PREVIEW_KEEP + 3):
        path = youtube.download_preview(f"video{n:06d}", tmp_path)
        os.utime(path, (1000 + n, 1000 + n))
    kept = sorted(p.name for p in tmp_path.iterdir())
    assert len(kept) == youtube.PREVIEW_KEEP
    assert "video000000.mp4" not in kept


@pytest.mark.parametrize("bad", ["", "../../etc/pwd", "abc", "https://youtu.be/jNQXAC9IVRw"])
def test_preview_needs_a_video_id(tmp_path, fake_download, bad):
    with pytest.raises(ValueError):
        youtube.download_preview(bad, tmp_path)
    assert not fake_download


def test_api_preview_passes_sign_in_settings(engine, monkeypatch):  # noqa: F811
    api, _ = engine
    api.ctx.config.setdefault("youtube_settings", {})["auth_method"] = "account"
    seen = {}

    def fake(video_id, folder, settings):
        seen.update(settings)
        path = folder / f"{video_id}.mp4"
        return path

    monkeypatch.setattr(youtube, "download_preview", fake)
    result = api.call("youtube.preview", {"video_id": "jNQXAC9IVRw"})
    assert result["path"].endswith("jNQXAC9IVRw.mp4")
    assert seen["auth_method"] == "account"

    monkeypatch.setattr(youtube, "download_preview", lambda *a: (_ for _ in ()).throw(
        RuntimeError("YouTube wants a signed-in account for this video.")))
    with pytest.raises(Exception, match="signed-in account"):
        api.call("youtube.preview", {"video_id": "jNQXAC9IVRw"})
