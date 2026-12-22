"""Publish complete assets without damaging an existing file on failure."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path


def atomic_write(target: str | Path, data: bytes) -> None:
    path = Path(target)
    fd, staging = tempfile.mkstemp(prefix=".assetmanager-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        os.replace(staging, path)
    finally:
        if os.path.exists(staging):
            os.unlink(staging)
