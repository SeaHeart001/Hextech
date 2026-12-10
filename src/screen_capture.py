"""Per-Monitor DPI v2 screen geometry, League window tracking, and mss capture."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from typing import Any

import mss
from PIL import Image

from src.config import AppConfig

user32 = ctypes.windll.user32
shcore = ctypes.windll.shcore


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


@dataclass(frozen=True)
class PixelRect:
    x: int
    y: int
    w: int
    h: int

    def clamped(self, bounds: "PixelRect") -> "PixelRect":
        x1 = max(bounds.x, self.x)
        y1 = max(bounds.y, self.y)
        x2 = min(bounds.x + bounds.w, self.x + self.w)
        y2 = min(bounds.y + bounds.h, self.y + self.h)
        w = max(16, x2 - x1)
        h = max(16, y2 - y1)
        return PixelRect(x=x1, y=y1, w=w, h=h)

    def as_mss(self) -> dict[str, int]:
        return {"left": self.x, "top": self.y, "width": self.w, "height": self.h}


def enable_dpi_awareness() -> None:
    """Enable Per-Monitor DPI Awareness v2 before Qt or mss queries screen geometry."""
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        # PROCESS_PER_MONITOR_DPI_AWARE = 2
        shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def get_primary_dpi_scale() -> float:
    """Return primary display DPI scale factor (e.g. 1.0, 1.25, 1.5)."""
    try:
        dpi = user32.GetDpiForSystem()
        if dpi:
            return round(dpi / 96.0, 2)
    except Exception:
        pass
    return 1.0


def get_virtual_desktop_bounds() -> PixelRect:
    with mss.mss() as sct:
        m0 = sct.monitors[0]
        return PixelRect(
            x=int(m0["left"]),
            y=int(m0["top"]),
            w=int(m0["width"]),
            h=int(m0["height"]),
        )


def get_primary_monitor_bounds() -> PixelRect:
    with mss.mss() as sct:
        m = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
        return PixelRect(
            x=int(m["left"]),
            y=int(m["top"]),
            w=int(m["width"]),
            h=int(m["height"]),
        )


def find_league_client_rect() -> PixelRect | None:
    """Find physical client-area rectangle of League of Legends game window."""
    hwnd = user32.FindWindowW(None, "League of Legends (TM) Client")
    if not hwnd:
        # Fallback: enumerate visible top-level windows matching League title
        matches: list[int] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _enum_cb(h: int, _lp: int) -> bool:
            if not user32.IsWindowVisible(h):
                return True
            length = user32.GetWindowTextLengthW(h)
            if length <= 0 or length > 128:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(h, buf, length + 1)
            title = buf.value
            if title == "League of Legends (TM) Client" or "League of Legends" in title:
                # Avoid matching our own helper or browser tabs
                if "Helper" not in title and "Chrome" not in title and "Edge" not in title:
                    matches.append(h)
                    return False
            return True

        user32.EnumWindows(_enum_cb, 0)
        if matches:
            hwnd = matches[0]

    if not hwnd or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return None

    rc = RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rc)):
        return None
    w = int(rc.right - rc.left)
    h = int(rc.bottom - rc.top)
    if w < 300 or h < 200:
        return None

    pt = POINT(0, 0)
    if not user32.ClientToScreen(hwnd, ctypes.byref(pt)):
        return None
    return PixelRect(x=int(pt.x), y=int(pt.y), w=w, h=h)


def resolve_band_rect(cfg: AppConfig) -> tuple[PixelRect, str, PixelRect | None]:
    """Resolve the physical screen rectangle of the wide augment selection strip."""
    vbounds = get_virtual_desktop_bounds()
    league_rect = find_league_client_rect()

    if cfg.capture_mode == "game_window" and league_rect is not None:
        rx, ry, rw, rh = cfg.band_ratio
        rect = PixelRect(
            x=int(round(league_rect.x + rx * league_rect.w)),
            y=int(round(league_rect.y + ry * league_rect.h)),
            w=max(64, int(round(rw * league_rect.w))),
            h=max(48, int(round(rh * league_rect.h))),
        ).clamped(vbounds)
        return rect, "游戏窗口自动跟踪", league_rect

    if cfg.capture_mode == "screen_absolute":
        ax, ay, aw, ah = cfg.band_rect_abs
        rect = PixelRect(x=int(ax), y=int(ay), w=max(64, int(aw)), h=max(48, int(ah))).clamped(
            vbounds
        )
        return rect, "屏幕绝对坐标", league_rect

    # Fallback when game_window mode is active but League isn't open yet:
    # map band_ratio onto the primary monitor so diagnostics & tests still work cleanly.
    mon = get_primary_monitor_bounds()
    rx, ry, rw, rh = cfg.band_ratio
    rect = PixelRect(
        x=int(round(mon.x + rx * mon.w)),
        y=int(round(mon.y + ry * mon.h)),
        w=max(64, int(round(rw * mon.w))),
        h=max(48, int(round(rh * mon.h))),
    ).clamped(vbounds)
    return rect, "未检测到游戏窗口（按主屏比例回退）", None


def ratio_from_physical_rect(rect: PixelRect, container: PixelRect) -> list[float]:
    """Convert a physical rect to normalized [x, y, w, h] ratios inside container."""
    cw = max(1, container.w)
    ch = max(1, container.h)
    return [
        round((rect.x - container.x) / cw, 5),
        round((rect.y - container.y) / ch, 5),
        round(rect.w / cw, 5),
        round(rect.h / ch, 5),
    ]


def capture_region(rect: PixelRect, sct: mss.mss | None = None) -> Image.Image:
    """Capture physical PixelRect and return RGB PIL.Image."""
    vbounds = get_virtual_desktop_bounds()
    safe = rect.clamped(vbounds)
    if sct is not None:
        raw = sct.grab(safe.as_mss())
        return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    with mss.mss() as local_sct:
        raw = local_sct.grab(safe.as_mss())
        return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")


def capture_virtual_desktop() -> tuple[Image.Image, PixelRect]:
    """Capture full virtual desktop for DPI-exact calibration freeze-frame."""
    vbounds = get_virtual_desktop_bounds()
    img = capture_region(vbounds)
    return img, vbounds


def get_cursor_pos() -> tuple[int, int]:
    """Read current physical cursor coordinates via Win32 GetCursorPos (read-only)."""
    pt = POINT()
    if user32.GetCursorPos(ctypes.byref(pt)):
        return int(pt.x), int(pt.y)
    return -1, -1


def get_foreground_pid() -> int:
    """Return PID of the current foreground window."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return 0
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)
