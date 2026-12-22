"""Where the app keeps its data, per platform.

Windows  %APPDATA%\\AssetManager
macOS    ~/Library/Application Support/AssetManager
Linux    $XDG_CONFIG_HOME/assetmanager (default ~/.config/assetmanager)

ASSETMANAGER_DATA overrides the location (tests and portable installs use it).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "AssetManager"

# The source checkout (or the PyInstaller bundle). Only read from — installed
# copies may live somewhere the user cannot write, like Program Files.
APP_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def data_dir() -> Path:
    override = os.environ.get("ASSETMANAGER_DATA")
    if override:
        path = Path(override).expanduser()
    elif sys.platform == "win32":
        path = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / APP_NAME
    elif sys.platform == "darwin":
        path = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
        path = Path(base) / APP_NAME.lower()
    path.mkdir(parents=True, exist_ok=True)
    return path


def resolve(value: str | os.PathLike | None) -> Path | None:
    """Resolve a user-entered path; relative paths are relative to the data dir."""
    if not value:
        return None
    path = Path(value).expanduser()
    return path if path.is_absolute() else data_dir() / path


def config_file() -> Path:
    return data_dir() / "config.json"


def database_file() -> Path:
    return data_dir() / "library.db"


def records_dir() -> Path:
    return data_dir() / "records"
