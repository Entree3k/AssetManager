"""The YouTube account signed in from inside the app.

The desktop shell opens Google's sign-in page in a private window, reads that
window's cookies once the account reaches YouTube, and hands them over here.
They are kept as a Netscape cookies.txt that yt-dlp reads (and writes back
refreshed values to) on every request. The private window is then closed, so
no browser keeps using the session and rotating these cookies away.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

from . import paths

FILE_NAME = "youtube-account.txt"

# Without these yt-dlp treats the cookies as signed out.
_LOGIN_COOKIE = "LOGIN_INFO"
_SID_COOKIES = ("SAPISID", "__Secure-1PAPISID", "__Secure-3PAPISID")
_DOMAINS = ("youtube.com", "google.com")


def cookie_file() -> Path:
    return paths.data_dir() / FILE_NAME


def _clean(value: object) -> str:
    # Tabs and newlines would break the line-based file format.
    return str(value or "").replace("\t", " ").replace("\r", "").replace("\n", "")


def _wanted(domain: str) -> bool:
    domain = domain.lstrip(".").lower()
    return any(domain == d or domain.endswith("." + d) for d in _DOMAINS)


def is_signed_in_set(cookies: list[dict]) -> bool:
    names = {c.get("name") for c in cookies if "youtube.com" in str(c.get("domain", ""))}
    return _LOGIN_COOKIE in names and any(n in names for n in _SID_COOKIES)


def save(cookies: list[dict]) -> dict:
    """Write cookies from the sign-in window; returns the account status."""
    kept = [c for c in cookies if c.get("name") and _wanted(str(c.get("domain", "")))]
    if not is_signed_in_set(kept):
        raise ValueError("The sign-in didn't finish — YouTube didn't receive an account session.")
    lines = ["# Netscape HTTP Cookie File",
             "# Written by Asset Manager from its YouTube sign-in window. Do not share this file."]
    for c in kept:
        domain = "." + _clean(c["domain"]).lstrip(".")
        if c.get("http_only"):
            domain = "#HttpOnly_" + domain
        expires = int(c.get("expires") or 0)
        lines.append("\t".join([
            domain, "TRUE", _clean(c.get("path") or "/"),
            "TRUE" if c.get("secure") else "FALSE", str(max(expires, 0)),
            _clean(c["name"]), _clean(c.get("value")),
        ]))
    target = cookie_file()
    tmp = target.with_suffix(".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, target)
    return status()


def sign_out() -> dict:
    try:
        cookie_file().unlink()
    except FileNotFoundError:
        pass
    return status()


def status() -> dict:
    path = cookie_file()
    if not path.is_file():
        return {"signed_in": False, "saved_at": None}
    names: set[str] = set()
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split("\t")
        if len(parts) == 7 and "youtube.com" in parts[0]:
            names.add(parts[5])
    signed_in = _LOGIN_COOKIE in names and any(n in names for n in _SID_COOKIES)
    return {"signed_in": signed_in, "saved_at": int(path.stat().st_mtime) if signed_in else None,
            "checked_at": int(time.time())}
