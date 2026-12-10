"""Path resolution for both development and frozen PyInstaller builds."""

from __future__ import annotations

import os
import sys
from pathlib import Path


APP_DIR_NAME = "HextechAramHelper"


def get_bundle_root() -> Path:
    """Return the root directory containing read-only bundled assets."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def get_bundled_data_path() -> Path:
    """Return path to the bundled offline data/bundle.json."""
    return get_bundle_root() / "data" / "bundle.json"


def get_user_data_dir() -> Path:
    """Return writable user configuration/data directory in %APPDATA%."""
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    path = Path(base) / APP_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_config_path() -> Path:
    """Return path to user settings JSON."""
    return get_user_data_dir() / "config.json"


def get_user_bundle_path() -> Path:
    """Return path to user-updated bundle.json if synced after build."""
    return get_user_data_dir() / "bundle.json"
