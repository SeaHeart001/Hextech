"""Windows 11 native WinRT zh-Hans-CN OCR engine (color-preserving)."""

from __future__ import annotations

import asyncio
import statistics
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from PIL import Image, ImageOps
from winrt.windows.globalization import Language
from winrt.windows.graphics.imaging import (
    BitmapAlphaMode,
    BitmapPixelFormat,
    SoftwareBitmap,
)
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.storage.streams import DataWriter


@dataclass
class OcrSegment:
    text: str
    x: int
    y: int
    w: int
    h: int

    @property
    def cx(self) -> float:
        return self.x + self.w / 2.0

    @property
    def cy(self) -> float:
        return self.y + self.h / 2.0


@dataclass
class OcrResult:
    segments: list[OcrSegment] = field(default_factory=list)
    raw_lines: list[str] = field(default_factory=list)
    elapsed_ms: float = 0.0
    scale_used: float = 1.0
    pad_px: int = 0
    error: str = ""


class WindowsOcrEngine:
    """Thread-safe wrapper around Windows 11 native zh-Hans-CN OcrEngine."""

    def __init__(self, lang_tag: str = "zh-Hans-CN") -> None:
        self.lang_tag = lang_tag
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        self._engine: OcrEngine | None = None
        self._init_error: str = ""
        self._init_sync()

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def _init_sync(self) -> None:
        async def _create() -> OcrEngine | None:
            lang = Language(self.lang_tag)
            eng = OcrEngine.try_create_from_language(lang)
            if eng is None:
                eng = OcrEngine.try_create_from_user_profile_languages()
            return eng

        fut = asyncio.run_coroutine_threadsafe(_create(), self._loop)
        try:
            self._engine = fut.result(timeout=5.0)
            if self._engine is None:
                self._init_error = f"未能初始化 Windows OCR ({self.lang_tag})，请确认系统已安装简体中文语言包"
        except Exception as exc:
            self._init_error = f"Windows OCR 初始化异常: {exc}"

    @property
    def available(self) -> bool:
        return self._engine is not None

    def _prepare_image(self, image: Image.Image) -> tuple[Image.Image, float, int]:
        """Keep original color (no binarization/contrast distortion), light upscale + dark border."""
        rgb = image.convert("RGB") if image.mode != "RGB" else image
        scale = 1.0
        if rgb.height < 280 and rgb.width * 1.5 <= 2800:
            scale = 1.5
        elif rgb.height < 120 and rgb.width * 2.0 <= 2800:
            scale = 2.0

        if scale != 1.0:
            new_w = max(16, int(round(rgb.width * scale)))
            new_h = max(16, int(round(rgb.height * scale)))
            rgb = rgb.resize((new_w, new_h), Image.Resampling.LANCZOS)

        pad = 12
        padded = ImageOps.expand(rgb, border=pad, fill=(10, 16, 28)).convert("RGBA")
        return padded, scale, pad

    async def _recognize_async(self, rgba_img: Image.Image) -> Any:
        assert self._engine is not None
        r, g, b, a = rgba_img.split()
        bgra_bytes = Image.merge("RGBA", (b, g, r, a)).tobytes()
        writer = DataWriter()
        writer.write_bytes(bgra_bytes)
        buf = writer.detach_buffer()
        bitmap = SoftwareBitmap.create_copy_from_buffer(
            buf,
            BitmapPixelFormat.BGRA8,
            rgba_img.width,
            rgba_img.height,
            BitmapAlphaMode.PREMULTIPLIED,
        )
        return await self._engine.recognize_async(bitmap)

    def recognize(self, image: Image.Image) -> OcrResult:
        if self._engine is None:
            return OcrResult(error=self._init_error or "Windows OCR 未就绪")

        t0 = time.perf_counter()
        prepared, scale, pad = self._prepare_image(image)
        fut = asyncio.run_coroutine_threadsafe(self._recognize_async(prepared), self._loop)
        try:
            win_res = fut.result(timeout=6.0)
        except Exception as exc:
            return OcrResult(error=f"OCR 识别超时或异常: {exc}")

        segments: list[OcrSegment] = []
        raw_lines: list[str] = []

        for line in win_res.lines:
            line_text = str(line.text or "").strip()
            if line_text:
                raw_lines.append(line_text)
            words = list(line.words)
            if not words:
                continue

            heights = [float(w.bounding_rect.height) for w in words if w.bounding_rect.height > 0]
            med_h = statistics.median(heights) if heights else 24.0
            gap_threshold = max(26.0, med_h * 1.85)

            # Split horizontal gaps inside the same OcrLine so adjacent cards on one row stay separate
            groups: list[list[Any]] = [[words[0]]]
            for prev_w, cur_w in zip(words, words[1:]):
                prev_r = prev_w.bounding_rect
                cur_r = cur_w.bounding_rect
                gap = float(cur_r.x) - float(prev_r.x + prev_r.width)
                if gap > gap_threshold:
                    groups.append([cur_w])
                else:
                    groups[-1].append(cur_w)

            for grp in groups:
                text = "".join(str(w.text or "") for w in grp).strip()
                if not text:
                    continue
                x1 = min(float(w.bounding_rect.x) for w in grp)
                y1 = min(float(w.bounding_rect.y) for w in grp)
                x2 = max(float(w.bounding_rect.x + w.bounding_rect.width) for w in grp)
                y2 = max(float(w.bounding_rect.y + w.bounding_rect.height) for w in grp)

                ox1 = max(0, int(round((x1 - pad) / scale)))
                oy1 = max(0, int(round((y1 - pad) / scale)))
                ox2 = min(image.width, int(round((x2 - pad) / scale)))
                oy2 = min(image.height, int(round((y2 - pad) / scale)))
                segments.append(
                    OcrSegment(
                        text=text,
                        x=ox1,
                        y=oy1,
                        w=max(4, ox2 - ox1),
                        h=max(4, oy2 - oy1),
                    )
                )

        elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
        return OcrResult(
            segments=segments,
            raw_lines=raw_lines,
            elapsed_ms=elapsed,
            scale_used=scale,
            pad_px=pad,
        )
