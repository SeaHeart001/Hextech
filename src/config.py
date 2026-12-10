"""Configuration persistence for Hextech ARAM Helper CN."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from src.paths import get_config_path

# Default wide horizontal strip covering all 2/3/4+ augment card titles
# relative to the League of Legends client area (x, y, w, h in [0..1]).
DEFAULT_BAND_RATIO = [0.06, 0.24, 0.88, 0.30]
DEFAULT_SCREEN_BAND_ABS = [115, 259, 1690, 324]


@dataclass
class AppConfig:
    capture_mode: str = "game_window"  # "game_window" or "screen_absolute"
    band_ratio: list[float] = field(default_factory=lambda: list(DEFAULT_BAND_RATIO))
    band_rect_abs: list[int] = field(default_factory=lambda: list(DEFAULT_SCREEN_BAND_ABS))
    enable_live_client_2999: bool = True
    auto_check_updates: bool = True
    manual_hero_id: str = ""
    settle_delay_ms: int = 350
    poll_interval_ms: int = 250
    overlay_x: int = 260
    overlay_y: int = 36
    overlay_opacity: float = 0.92
    overlay_locked: bool = True
    auto_start_monitoring: bool = True
    auto_track_selected: bool = True

    @classmethod
    def load(cls, path: Path | None = None) -> "AppConfig":
        target = path or get_config_path()
        if not target.exists():
            cfg = cls()
            cfg.save(target)
            return cfg
        try:
            raw: dict[str, Any] = json.loads(target.read_text(encoding="utf-8"))
        except Exception:
            cfg = cls()
            cfg.save(target)
            return cfg

        defaults = asdict(cls())
        merged: dict[str, Any] = {}
        for k, v in defaults.items():
            val = raw.get(k, v)
            if k == "band_ratio" and (not isinstance(val, list) or len(val) != 4):
                val = list(DEFAULT_BAND_RATIO)
            elif k == "band_rect_abs" and (not isinstance(val, list) or len(val) != 4):
                val = list(DEFAULT_SCREEN_BAND_ABS)
            merged[k] = val
        return cls(**merged)

    def save(self, path: Path | None = None) -> None:
        target = path or get_config_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def reset_default_region(self) -> None:
        self.band_ratio = list(DEFAULT_BAND_RATIO)
        self.band_rect_abs = list(DEFAULT_SCREEN_BAND_ABS)
