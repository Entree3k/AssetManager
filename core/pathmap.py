"""Translate server-reported media paths into local folders.

When Plex/Jellyfin runs in a container or on another machine, the paths it
reports (e.g. /data/movies) differ from where this app sees the same files
(e.g. Z:\\Movies). The config stores {local_folder: server_folder} pairs.
"""

from __future__ import annotations

import os


def _norm(path: str) -> str:
    return path.replace("\\", "/")


class PathMapper:
    def __init__(self, folders: dict[str, str] | None):
        # Longest server prefix wins so nested mappings behave sensibly.
        self._pairs = sorted(
            (
                (_norm(server), local)
                for local, server in (folders or {}).items()
                if local and server
            ),
            key=lambda pair: len(pair[0]),
            reverse=True,
        )

    def to_local(self, server_path: str | None) -> str | None:
        if not server_path:
            return server_path
        p = _norm(server_path)
        for server_prefix, local in self._pairs:
            prefix = server_prefix.rstrip("/")
            if p.lower() == prefix.lower():
                return os.path.normpath(local)
            if p.lower().startswith(prefix.lower() + "/"):
                rest = p[len(prefix):]
                return os.path.normpath(local.rstrip("/\\") + rest)
        return os.path.normpath(server_path)

    def local_dir(self, server_path: str | None) -> str | None:
        """The mapped local folder, or None if it does not exist on this machine."""
        local = self.to_local(server_path)
        return local if local and os.path.isdir(local) else None
