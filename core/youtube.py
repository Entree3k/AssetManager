"""YouTube utilities: search and download via yt-dlp.

MP3 extraction and MP4 merging require ffmpeg on the PATH.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import sys
import tempfile
import urllib.parse
from pathlib import Path
from typing import Callable, Iterable, Optional

from . import youtube_account
from .models import YouTubeResult

log = logging.getLogger(__name__)

AUDIO_EXTS = (".mp3", ".m4a", ".opus", ".ogg", ".aac", ".webm")
VIDEO_EXTS = (".mp4", ".mkv", ".webm", ".m4v")


class DownloadCancelledError(Exception):
    """Raised when the user cancels a download in progress."""


def _ydl():
    try:
        import yt_dlp
    except ImportError as exc:
        raise RuntimeError("yt-dlp is not installed — run: pip install yt-dlp") from exc
    return yt_dlp


def ffmpeg_path(settings: dict | None = None) -> Optional[str]:
    """The ffmpeg executable: the configured location (file or folder), else PATH."""
    configured = (settings or {}).get("ffmpeg_location")
    if configured:
        path = Path(configured)
        if path.is_dir():
            found = shutil.which("ffmpeg", path=str(path))
            if found:
                return found
        elif path.is_file():
            return str(path)
    return shutil.which("ffmpeg")


def check_ffmpeg(settings: dict | None = None) -> bool:
    return ffmpeg_path(settings) is not None


def ytdlp_version() -> str:
    try:
        from yt_dlp.version import __version__
        return __version__
    except ImportError:
        return ""


# yt-dlp needs a JavaScript runtime to solve YouTube's player challenges. The
# clients it uses for signed-in requests can't work without one, and YouTube
# answers those with vague errors such as "The page needs to be reloaded".
# In yt-dlp's priority order; the first one found is used.
JS_RUNTIMES = ("deno", "node", "bun", "quickjs")
_RUNTIME_EXES = {"deno": ("deno",), "node": ("node",), "bun": ("bun",), "quickjs": ("qjs", "quickjs")}


def _bundled_dirs() -> list[Path]:
    """Folders that may hold a runtime shipped with the app."""
    dirs = []
    if getattr(sys, "frozen", False):
        dirs.append(Path(sys.executable).resolve().parent)  # beside the engine / app exe
    dirs.append(Path(__file__).resolve().parent.parent / "bin")  # source checkout
    return dirs


def js_runtimes(settings: dict | None = None) -> dict:
    """{runtime: {"path": exe}} for every JS runtime found, best first."""
    found: dict[str, dict] = {}
    configured = (settings or {}).get("js_runtime_path")
    if configured and Path(configured).is_file():
        stem = Path(configured).stem.lower()
        name = next((rt for rt, exes in _RUNTIME_EXES.items() if stem in exes), "node")
        found[name] = {"path": str(configured)}
    for runtime in JS_RUNTIMES:
        if runtime in found:
            continue
        for exe in _RUNTIME_EXES[runtime]:
            path = next((p for d in _bundled_dirs() if (p := shutil.which(exe, path=str(d)))), None)
            path = path or shutil.which(exe)
            if path:
                found[runtime] = {"path": path}
                break
    return found


def js_runtime_name(settings: dict | None = None) -> str:
    """The runtime yt-dlp will use, e.g. "deno" or "node", or "" if none."""
    return next(iter(js_runtimes(settings)), "")


def has_auth(settings: dict | None) -> bool:
    """True when the settings send YouTube account cookies with requests."""
    settings = settings or {}
    method = settings.get("auth_method", "none")
    if method == "account":
        return youtube_account.cookie_file().is_file()
    if method == "cookies":
        cookie_file = settings.get("cookie_file")
        return bool(cookie_file and os.path.exists(cookie_file))
    return method == "browser"


class _Logger:
    """Keeps yt-dlp's warnings (quietly) so failures can explain themselves."""

    def __init__(self):
        self.warnings: list[str] = []

    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        self.warnings.append(str(msg))
        log.info("yt-dlp: %s", msg)

    def error(self, msg):
        log.info("yt-dlp: %s", msg)


def _base_opts(settings: dict | None, auth: bool = True) -> dict:
    settings = settings or {}
    opts = {
        "quiet": True,
        "noprogress": True,
        "socket_timeout": 20,
        "retries": 3,
        "logger": _Logger(),
        "js_runtimes": js_runtimes(settings) or {"deno": {}},
        # Challenge solver scripts ship in the yt-dlp-ejs package; a matching
        # copy is fetched from GitHub only if the bundled one is out of date.
        "remote_components": ["ejs:github"],
    }
    cache = settings.get("yt_dlp_cache_dir")
    if cache:
        opts["cachedir"] = str(cache)
    ffmpeg = ffmpeg_path(settings)
    if ffmpeg:
        opts["ffmpeg_location"] = ffmpeg
    if not auth:
        return opts
    method = settings.get("auth_method", "none")
    if method == "account":
        cookie_file = youtube_account.cookie_file()
        if cookie_file.is_file():
            opts["cookiefile"] = str(cookie_file)
    elif method == "cookies":
        cookie_file = settings.get("cookie_file")
        if cookie_file and os.path.exists(cookie_file):
            opts["cookiefile"] = cookie_file
    elif method == "browser":
        opts["cookiesfrombrowser"] = (settings.get("browser_for_cookies", "firefox"),)
    return opts


def friendly_error(exc: Exception, settings: dict | None = None, warnings: Iterable[str] = ()) -> str:
    """Turn a yt-dlp failure into something a person can act on."""
    text = str(exc).replace("ERROR: ", "").strip()
    seen = " ".join([text, *warnings]).lower()
    method = (settings or {}).get("auth_method", "none")
    resign = ("Sign in to YouTube again in Settings → YouTube." if method == "account"
              else "Use “Sign in to YouTube” in Settings → YouTube.")
    if "no longer valid" in seen or "rotated" in seen:
        return f"YouTube no longer accepts these sign-in cookies (they were rotated). {resign}"
    if "page needs to be reloaded" in seen:
        if not js_runtime_name(settings):
            return ("YouTube rejected the request (“The page needs to be reloaded”): no JavaScript "
                    "runtime was found, which yt-dlp needs for signed-in downloads. Install Deno or "
                    "Node.js, or set its location in Settings → YouTube.")
        return f"YouTube rejected the signed-in session (“The page needs to be reloaded”). {resign}"
    if "dpapi" in seen or "app-bound" in seen or ("could not copy" in seen and "cookie" in seen):
        return ("Couldn't read cookies from that browser — Chrome, Edge and Brave lock them while "
                f"open and encrypt them on Windows. {resign}")
    if "sign in to confirm" in seen or "not a bot" in seen:
        return f"YouTube wants a signed-in account for this video. {resign}"
    if ("age" in seen and "restrict" in seen) or "inappropriate for some users" in seen:
        return f"This video is age-restricted and needs a signed-in account. {resign}"
    if "login with oauth" in seen:
        return f"yt-dlp no longer supports OAuth sign-in. {resign}"
    return text


def _with_auth_fallback(settings: dict | None, run: Callable[[dict], object],
                        cancelled=None) -> object:
    """Run with the configured sign-in; if that fails, try once anonymously.

    Most videos don't need an account, and anonymous requests use a different
    YouTube client — so stale or rejected cookies don't block everything.
    """
    first = _base_opts(settings)
    try:
        return run(first)
    except DownloadCancelledError:
        raise
    except Exception as exc:
        if cancelled is not None and cancelled():
            raise DownloadCancelledError("cancelled by user") from None
        message = friendly_error(exc, settings, first["logger"].warnings)
        if not has_auth(settings):
            raise RuntimeError(message) from exc
        log.info("signed-in request failed (%s); retrying without sign-in", message)
        try:
            return run(_base_opts(settings, auth=False))
        except DownloadCancelledError:
            raise
        except Exception as anon_exc:
            if cancelled is not None and cancelled():
                raise DownloadCancelledError("cancelled by user") from None
            raise RuntimeError(message) from anon_exc


def filter_results(
    results: Iterable[YouTubeResult],
    ignore_keywords: Iterable[str] = (),
    max_duration_minutes: float = 0,
) -> list[YouTubeResult]:
    keywords = [k.strip().lower() for k in (ignore_keywords or []) if k.strip()]
    max_seconds = (max_duration_minutes or 0) * 60
    out = []
    for r in results:
        title = r.title.lower()
        if any(k in title for k in keywords):
            continue
        if max_seconds and r.duration and r.duration > max_seconds:
            continue
        out.append(r)
    return out


def _to_result(entry: dict) -> Optional[YouTubeResult]:
    if not entry:
        return None
    vid = entry.get("id") or ""
    url = entry.get("url") or entry.get("webpage_url")
    if not url:
        if not vid:
            return None
        url = f"https://www.youtube.com/watch?v={vid}"
    return YouTubeResult(
        title=entry.get("title") or "(untitled)",
        url=url,
        duration=entry.get("duration"),
        uploader=entry.get("uploader") or entry.get("channel") or "",
        video_id=vid,
        thumbnail=f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg" if vid else "",
    )


def search_youtube(
    query: str,
    max_results: int = 5,
    settings: dict | None = None,
    ignore_keywords: Iterable[str] = (),
    max_duration_minutes: float = 0,
) -> list[YouTubeResult]:
    yt_dlp = _ydl()
    fetch = max(max_results * 3, 10)  # over-fetch so filtering still leaves enough

    def run(opts):
        opts.update({"extract_flat": True, "skip_download": True})
        with yt_dlp.YoutubeDL(opts) as ydl:
            return ydl.extract_info(f"ytsearch{fetch}:{query}", download=False)

    info = _with_auth_fallback(settings, run)
    results = [r for e in (info.get("entries") or []) if (r := _to_result(e))]
    return filter_results(results, ignore_keywords, max_duration_minutes)[:max_results]


def search_youtube_playlist(
    query: str,
    max_tracks: int = 5,
    settings: dict | None = None,
) -> list[YouTubeResult]:
    """Search YouTube for a playlist and return its first N tracks."""
    yt_dlp = _ydl()
    # sp=EgIQAw== is YouTube's "playlists only" search filter.
    search_url = (
        "https://www.youtube.com/results?"
        + urllib.parse.urlencode({"search_query": query, "sp": "EgIQAw=="})
    )

    def run(opts):
        opts.update({"extract_flat": True, "skip_download": True, "playlistend": max(max_tracks, 1)})
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(search_url, download=False)
            playlist_url = None
            for entry in info.get("entries") or []:
                url = (entry or {}).get("url") or ""
                if "list=" in url or entry.get("_type") == "playlist":
                    playlist_url = url
                    break
            if not playlist_url:
                return None
            return ydl.extract_info(playlist_url, download=False)

    playlist = _with_auth_fallback(settings, run)
    if not playlist:
        return []
    results = [r for e in (playlist.get("entries") or []) if (r := _to_result(e))]
    return results[:max_tracks]


def _find_output(stem: Path, extensions: Iterable[str]) -> Path:
    """yt-dlp may save with a different extension than requested — find it."""
    for ext in extensions:
        candidate = Path(str(stem) + ext)
        if candidate.is_file() and candidate.stat().st_size:
            return candidate
    raise FileNotFoundError(f"yt-dlp produced no output for {stem}")


def _cleanup_partials(stem: Path) -> None:
    """Remove leftover .part/.ytdl files after a cancelled download."""
    folder = stem.parent
    if not folder.is_dir():
        return
    for entry in folder.iterdir():
        name = entry.name
        if name.startswith(stem.name) and (
                ".part" in name or name.endswith(".ytdl") or name.endswith(".tmp")):
            try:
                entry.unlink()
            except OSError:
                pass


def _download_opts(opts: dict, cancelled) -> dict:
    """Options shared by both download paths: speed + mid-download cancel."""
    opts.update({
        "noplaylist": True,
        # Parallel fragment downloads make a big difference on DASH/HLS video.
        "concurrent_fragment_downloads": 8,
    })
    if cancelled is not None:
        def hook(_status):
            if cancelled():
                raise DownloadCancelledError("cancelled by user")
        opts["progress_hooks"] = [hook]
    return opts


def _run_download(yt_dlp, opts: dict, url: str, stem: Path, cancelled) -> None:
    if cancelled is not None and cancelled():
        raise DownloadCancelledError("cancelled by user")
    with yt_dlp.YoutubeDL(opts) as ydl:
        try:
            ydl.download([url])
        except DownloadCancelledError:
            _cleanup_partials(stem)
            raise
        except Exception:
            # yt-dlp wraps progress-hook exceptions in DownloadError.
            if cancelled is not None and cancelled():
                _cleanup_partials(stem)
                raise DownloadCancelledError("cancelled by user") from None
            raise


def _staged_download(url, output_stem, settings, cancelled, media_opts, extensions):
    """Finish in a sibling staging folder, then atomically replace the asset.

    A failed replacement leaves the previous asset intact. A fresh staging
    path also prevents yt-dlp from silently reusing an old download.
    """
    if cancelled is not None and cancelled():
        raise DownloadCancelledError("cancelled by user")
    if not check_ffmpeg(settings):
        raise RuntimeError("ffmpeg was not found. Install it, or set its location in "
                           "Settings → YouTube.")
    stem = Path(output_stem)
    yt_dlp = _ydl()
    with tempfile.TemporaryDirectory(prefix=".assetmanager-", dir=stem.parent) as folder:
        staged = Path(folder) / "asset"

        def run(opts):
            opts = _download_opts(opts, cancelled)
            opts.update(media_opts)
            opts["outtmpl"] = str(staged) + ".%(ext)s"
            _cleanup_partials(staged)  # leftovers of a failed signed-in attempt
            _run_download(yt_dlp, opts, url, staged, cancelled)

        _with_auth_fallback(settings, run, cancelled)
        if cancelled is not None and cancelled():
            raise DownloadCancelledError("cancelled by user")
        output = _find_output(staged, extensions)
        target = Path(str(stem) + output.suffix)
        os.replace(output, target)
        return target


def download_youtube_audio(url: str, output_stem: str | Path, settings: dict | None = None,
                           cancelled=None) -> Path:
    """Download audio and convert to MP3. `output_stem` has no extension."""
    return _staged_download(url, output_stem, settings, cancelled, {
        "format": "bestaudio/best",
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "0",
        }],
    }, (".mp3",))


def download_youtube_video(url: str, output_stem: str | Path, settings: dict | None = None,
                           cancelled=None) -> Path:
    """Download video+audio (capped at 1080p) merged into MP4."""
    return _staged_download(url, output_stem, settings, cancelled, {
        # 1080p cap: trailers are often published in 4K, which is slow to
        # download and overkill for an inline trailer.
        "format": "bv*[height<=1080]+ba/b[height<=1080]/b",
        "merge_output_format": "mp4",
    }, VIDEO_EXTS)


PREVIEW_KEEP = 12  # previews kept on disk (most recent)
_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def download_preview(video_id: str, folder: str | Path, settings: dict | None = None) -> Path:
    """A small (≤480p) copy of a video for previewing in the app.

    Fetched like a real download — with the YouTube sign-in, through yt-dlp —
    so previews work where YouTube's embedded player asks to sign in, and the
    sign-in cookies are only ever used (and rotated) by yt-dlp.
    """
    if not _VIDEO_ID.match(video_id or ""):
        raise ValueError("Not a YouTube video ID.")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for ext in VIDEO_EXTS:
        cached = folder / f"{video_id}{ext}"
        if cached.is_file() and cached.stat().st_size:
            os.utime(cached)  # most recently used
            return cached
    target = _staged_download(f"https://www.youtube.com/watch?v={video_id}", folder / video_id, settings, None, {
        "format": "18/b[height<=480][ext=mp4]/b[height<=480]/bv*[height<=480]+ba/b",
        "merge_output_format": "mp4",
        "max_filesize": 300 * 1024 * 1024,
    }, VIDEO_EXTS)
    previews = sorted((f for f in folder.iterdir() if f.is_file()), key=lambda f: f.stat().st_mtime, reverse=True)
    for old in previews[PREVIEW_KEEP:]:
        try:
            old.unlink()
        except OSError:
            pass
    return target


TEST_VIDEO = "https://www.youtube.com/watch?v=jNQXAC9IVRw"  # "Me at the zoo", 19 s


def test_access(settings: dict | None = None) -> dict:
    """Check that YouTube answers with the current sign-in, without downloading."""
    yt_dlp = _ydl()
    opts = _base_opts(settings)
    opts.update({"skip_download": True, "noplaylist": True})
    runtime = js_runtime_name(settings)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(TEST_VIDEO, download=False)
            # Cookies that YouTube rotated or revoked lose LOGIN_INFO.
            signed_in = has_auth(settings) and any(
                c.name == "LOGIN_INFO" and "youtube.com" in c.domain for c in ydl.cookiejar)
    except Exception as exc:
        return {"ok": False, "signed_in": False, "runtime": runtime,
                "message": friendly_error(exc, settings, opts["logger"].warnings)}
    message = f"YouTube answered · {len(info.get('formats') or [])} formats"
    if has_auth(settings):
        message += " · signed in" if signed_in else " · the sign-in was not accepted"
    rotated = next((w for w in opts["logger"].warnings if "no longer valid" in w), None)
    if rotated:
        message = friendly_error(RuntimeError(rotated), settings)
    return {"ok": True, "signed_in": signed_in and not rotated, "runtime": runtime, "message": message}
