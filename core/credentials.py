"""Server credentials in the OS keychain (Windows Credential Manager, macOS
Keychain, Secret Service on Linux) when `keyring` is available.

Falls back to storing them in config.json when no keychain backend works, so
the app never loses a token just because a keychain is missing.
"""

from __future__ import annotations

import logging

SERVICE = "AssetManager"
SECRET_KEYS = ("plex_token", "jellyfin_api_key", "tmdb_api_key")

log = logging.getLogger(__name__)
_available: bool | None = None


def _keyring():
    try:
        import keyring
        from keyring.backends import fail
    except ImportError:
        return None
    if isinstance(keyring.get_keyring(), fail.Keyring):
        return None
    return keyring


def available() -> bool:
    global _available
    if _available is None:
        _available = _keyring() is not None
    return _available


def get(key: str) -> str | None:
    kr = _keyring() if available() else None
    if kr is None:
        return None
    try:
        return kr.get_password(SERVICE, key)
    except Exception as exc:  # backend errors must never break config loading
        log.warning("keychain read failed for %s: %s", key, exc)
        return None


def set(key: str, value: str) -> bool:
    """Store (or clear, when empty) a secret. Returns False if not stored."""
    kr = _keyring() if available() else None
    if kr is None:
        return False
    try:
        if value:
            kr.set_password(SERVICE, key, value)
        else:
            try:
                kr.delete_password(SERVICE, key)
            except Exception:
                pass
        return True
    except Exception as exc:
        log.warning("keychain write failed for %s: %s", key, exc)
        return False
