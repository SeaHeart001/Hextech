"""Background screen-change state machine supporting 2/3/4+ cards & consecutive selection."""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

import mss
import numpy as np
from PIL import Image
from PySide6.QtCore import QThread, Signal

from src.config import AppConfig
from src.database import Database
from src.live_client import LiveGameState, poll_live_client
from src.matcher import AugmentMatcher, normalize_cn
from src.ocr_engine import OcrResult, WindowsOcrEngine
from src.scoring import ScoredCard, score_matched_cards
from src.screen_capture import (
    PixelRect,
    capture_region,
    get_cursor_pos,
    get_foreground_pid,
    get_primary_dpi_scale,
    resolve_band_rect,
)


@dataclass
class DiagnosticSnapshot:
    image: Image.Image
    rect: PixelRect
    source_label: str
    dpi_scale: float
    league_rect: PixelRect | None
    ocr_result: OcrResult
    scored_cards: list[ScoredCard]
    hero_id: str
    hero_label: str


def compute_grid_signature(img: Image.Image) -> np.ndarray:
    """Downsample wide band into 64x16 RGB float array for fast 8x2 block MAD comparison."""
    small = img.resize((64, 16), Image.Resampling.BILINEAR)
    return np.asarray(small, dtype=np.float32)


def max_block_mad(a: np.ndarray, b: np.ndarray) -> float:
    """Return maximum MAD across an 8x2 grid of blocks (detects even 1-card reroll cleanly)."""
    if a.shape != b.shape:
        return 255.0
    diff = np.abs(a - b)
    # Reshape (16, 64, 3) -> (2, 8, 8, 8, 3) -> mean per (2, 8) cell
    blocks = diff.reshape(2, 8, 8, 8, 3).mean(axis=(1, 3, 4))
    return float(blocks.max())


class MonitorStateMachine:
    """Testable state machine: IDLE -> SETTLING(0.35s) -> OCR -> ACTIVE (reroll & back-to-back)."""

    def __init__(
        self,
        settle_delay_s: float = 0.35,
        max_settle_s: float = 0.90,
        follow_up_s: float = 0.50,
    ) -> None:
        self.settle_delay_s = settle_delay_s
        self.max_settle_s = max_settle_s
        self.follow_up_s = follow_up_s

        self.state: str = "IDLE"  # IDLE | SETTLING | ACTIVE
        self.prev_grid: np.ndarray | None = None
        self.active_grid: np.ndarray | None = None
        self.active_ids: tuple[str, ...] = ()

        self.change_ts: float = 0.0
        self.stable_since: float | None = None
        self.retries: int = 0
        self.from_active: bool = False
        self.next_retry_at: float = 0.0
        self.follow_up_at: float | None = None

    def step(
        self,
        img: Image.Image,
        now: float,
        scan_fn: Callable[[Image.Image], list[ScoredCard]],
    ) -> tuple[str, list[ScoredCard] | None]:
        """Advance state machine by one frame.

        Returns (event, cards):
          - ("detected", cards) when cards appear or update (reroll / consecutive selection)
          - ("cleared", None) when selection screen disappears
          - ("noop", None) otherwise
        """
        grid = compute_grid_signature(img)
        if self.prev_grid is None:
            self.prev_grid = grid
            return "noop", None

        frame_mad = max_block_mad(grid, self.prev_grid)
        self.prev_grid = grid

        if self.state == "IDLE":
            if frame_mad > 8.0:
                self.state = "SETTLING"
                self.change_ts = now
                self.stable_since = None
                self.retries = 0
                self.from_active = False
                self.next_retry_at = 0.0
            return "noop", None

        if self.state == "SETTLING":
            if self.next_retry_at and now < self.next_retry_at:
                return "noop", None

            if frame_mad < 3.5:
                if self.stable_since is None:
                    self.stable_since = now
            else:
                self.stable_since = None

            settled = (
                self.stable_since is not None and (now - self.stable_since) >= self.settle_delay_s
            ) or ((now - self.change_ts) >= self.max_settle_s) or (self.next_retry_at > 0 and now >= self.next_retry_at)

            if not settled:
                return "noop", None

            cards = scan_fn(img)
            if cards:
                new_ids = tuple(c.aug_id for c in cards)
                self.state = "ACTIVE"
                self.active_grid = grid
                self.active_ids = new_ids
                self.retries = 0
                self.next_retry_at = 0.0
                self.follow_up_at = now + self.follow_up_s
                return "detected", cards

            max_retries = 1 if self.from_active else 2
            if self.retries < max_retries:
                self.retries += 1
                self.next_retry_at = now + 0.35
                return "noop", None

            was_active = self.from_active
            self.state = "IDLE"
            self.active_grid = None
            self.active_ids = ()
            self.next_retry_at = 0.0
            self.follow_up_at = None
            return ("cleared", None) if was_active else ("noop", None)

        if self.state == "ACTIVE":
            # Detect reroll, consecutive round switch (e.g. 3->4 cards), or overlay closing
            assert self.active_grid is not None
            drift_mad = max_block_mad(grid, self.active_grid)
            if drift_mad > 9.0:
                self.state = "SETTLING"
                self.change_ts = now
                self.stable_since = None
                self.retries = 0
                self.from_active = True
                self.next_retry_at = 0.0
                self.follow_up_at = None
                return "noop", None

            # Silent follow-up confirmation scan for late-fading consecutive rounds
            if self.follow_up_at is not None and now >= self.follow_up_at:
                self.follow_up_at = None
                cards = scan_fn(img)
                if cards:
                    new_ids = tuple(c.aug_id for c in cards)
                    if new_ids != self.active_ids:
                        self.active_grid = grid
                        self.active_ids = new_ids
                        return "detected", cards
                else:
                    self.state = "IDLE"
                    self.active_grid = None
                    self.active_ids = ()
                    return "cleared", None

        return "noop", None


def is_valid_auto_detection(cards: list[ScoredCard]) -> bool:
    """Prevent single weak/placeholder hits from falsely popping up the overlay."""
    if len(cards) >= 2:
        return True
    if len(cards) == 1:
        c = cards[0]
        return bool(c.has_any_stats and c.confidence >= 94.0 and len(normalize_cn(c.name)) >= 3)
    return False


def infer_picked_card(
    cards: list[ScoredCard],
    band_rect: PixelRect,
    cursor_pos: tuple[int, int],
) -> ScoredCard | None:
    """Infer which card the player clicked using read-only cursor coordinates."""
    if not cards:
        return None
    cx, cy = cursor_pos
    if cx < band_rect.x - 40 or cx > band_rect.x + band_rect.w + 40:
        return None
    if cy < band_rect.y - 80 or cy > band_rect.y + band_rect.h + 280:
        return None

    rel_x = cx - band_rect.x
    max_dist = max(170.0, band_rect.w * 0.22)
    best_card: ScoredCard | None = None
    best_dist = float("inf")
    for card in cards:
        bx, _, bw, _ = card.bbox
        center_x = bx + bw / 2.0
        dist = abs(rel_x - center_x)
        if dist < best_dist and dist <= max_dist:
            best_dist = dist
            best_card = card
    return best_card


class MonitorWorker(QThread):
    """Qt background monitor polling screen + optional 2999 Live Client API."""

    cards_detected = Signal(object, object)  # list[ScoredCard], LiveGameState
    cards_cleared = Signal()
    live_state_updated = Signal(object)  # LiveGameState
    manual_snapshot_ready = Signal(object)  # DiagnosticSnapshot
    selected_augments_changed = Signal(object)  # list[str]
    status_message = Signal(str)

    def __init__(
        self,
        cfg: AppConfig,
        db: Database,
        ocr: WindowsOcrEngine,
        matcher: AugmentMatcher,
    ) -> None:
        super().__init__()
        self.cfg = cfg
        self.db = db
        self.ocr = ocr
        self.matcher = matcher

        self._running = False
        self._manual_requested = False
        self._live_state = LiveGameState()
        self._last_live_poll = 0.0
        self._last_game_time = 0.0
        self._last_live_hero = ""
        self._sel_lock = threading.Lock()
        self._selected_aug_ids: list[str] = []
        self._last_active_cards: list[ScoredCard] = []
        self._pending_pick: ScoredCard | None = None
        self._sm = MonitorStateMachine(
            settle_delay_s=max(0.15, cfg.settle_delay_ms / 1000.0),
        )

    def get_selected_augments(self) -> list[str]:
        with self._sel_lock:
            return list(self._selected_aug_ids)

    def set_selected_augments(self, aug_ids: list[str]) -> None:
        with self._sel_lock:
            self._selected_aug_ids = [str(x) for x in aug_ids if x][:16]
            snapshot = list(self._selected_aug_ids)
        self.selected_augments_changed.emit(snapshot)

    def add_selected_augment(self, aug_id: str) -> None:
        aid = str(aug_id)
        if not aid:
            return
        changed = False
        with self._sel_lock:
            if aid not in self._selected_aug_ids and len(self._selected_aug_ids) < 16:
                self._selected_aug_ids.append(aid)
                changed = True
            snapshot = list(self._selected_aug_ids)
        if changed:
            self.selected_augments_changed.emit(snapshot)

    def clear_selected_augments(self) -> None:
        with self._sel_lock:
            had = bool(self._selected_aug_ids)
            self._selected_aug_ids.clear()
        if had:
            self.selected_augments_changed.emit([])

    def update_config(self, cfg: AppConfig) -> None:
        self.cfg = cfg
        self._sm.settle_delay_s = max(0.15, cfg.settle_delay_ms / 1000.0)

    def request_manual_scan(self) -> None:
        self._manual_requested = True

    def stop(self) -> None:
        self._running = False
        self.wait(2000)

    def _effective_hero_id(self) -> str:
        if self.cfg.manual_hero_id:
            return self.cfg.manual_hero_id
        if self.cfg.enable_live_client_2999 and self._live_state.connected:
            return self._live_state.active_hero_id
        return ""

    def _effective_hero_label(self) -> str:
        hid = self._effective_hero_id()
        if hid:
            h = self.db.get_hero(hid)
            if h:
                return f"{h['name']} · {h['title']}"
        return "通用模式（未指定英雄）"

    def run_single_scan(self, img: Image.Image) -> tuple[OcrResult, list[ScoredCard]]:
        ocr_res = self.ocr.recognize(img)
        matches = self.matcher.match_segments(ocr_res.segments, img.width)
        hid = self._effective_hero_id()
        live = self._live_state if self.cfg.enable_live_client_2999 else None
        scored = score_matched_cards(
            matches,
            self.db,
            hero_id=hid,
            live_state=live,
            selected_aug_ids=self.get_selected_augments(),
        )
        return ocr_res, scored

    def run(self) -> None:
        self._running = True
        last_wait_msg = 0.0
        my_pid = os.getpid()
        with mss.mss() as sct:
            while self._running:
                now = time.monotonic()

                # Poll 2999 Live Client Data API every 2.5s if enabled
                if self.cfg.enable_live_client_2999 and (now - self._last_live_poll) >= 2.5:
                    self._last_live_poll = now
                    new_live = poll_live_client(self.db)
                    if new_live.connected and new_live.in_game:
                        # Auto-clear selected augments when a brand-new match starts
                        if (
                            (self._last_game_time > 45.0 and new_live.game_time < self._last_game_time - 30.0)
                            or (
                                self._last_live_hero
                                and new_live.active_hero_id
                                and new_live.active_hero_id != self._last_live_hero
                            )
                        ):
                            self.clear_selected_augments()
                        self._last_game_time = new_live.game_time
                        if new_live.active_hero_id:
                            self._last_live_hero = new_live.active_hero_id
                    if new_live != self._live_state:
                        self._live_state = new_live
                        self.live_state_updated.emit(new_live)
                elif not self.cfg.enable_live_client_2999 and self._live_state.connected:
                    self._live_state = LiveGameState(
                        connected=False, status_text="2999 只读端口已关闭（纯截屏模式）"
                    )
                    self.live_state_updated.emit(self._live_state)

                try:
                    rect, src_label, league_rect = resolve_band_rect(self.cfg)
                except Exception as exc:
                    self.status_message.emit(f"定位异常：{exc}")
                    self.msleep(400)
                    continue

                if self._manual_requested:
                    self._manual_requested = False
                    try:
                        img = capture_region(rect, sct=sct)
                        ocr_res, scored = self.run_single_scan(img)
                    except Exception as exc:
                        self.status_message.emit(f"手动扫卡异常：{exc}")
                        self.msleep(250)
                        continue
                    snap = DiagnosticSnapshot(
                        image=img,
                        rect=rect,
                        source_label=src_label,
                        dpi_scale=get_primary_dpi_scale(),
                        league_rect=league_rect,
                        ocr_result=ocr_res,
                        scored_cards=scored,
                        hero_id=self._effective_hero_id(),
                        hero_label=self._effective_hero_label(),
                    )
                    self.manual_snapshot_ready.emit(snap)
                    if scored:
                        self._last_active_cards = list(scored)
                        self.cards_detected.emit(scored, self._live_state)
                    else:
                        self.cards_cleared.emit()

                # Do NOT auto-scan desktop when League window isn't open (in game_window mode)
                if self.cfg.capture_mode == "game_window" and league_rect is None:
                    if self._sm.state != "IDLE":
                        self._sm.state = "IDLE"
                        self._sm.active_grid = None
                        self._sm.active_ids = ()
                        self._last_active_cards = []
                        self._pending_pick = None
                        self.cards_cleared.emit()
                    if (now - last_wait_msg) >= 4.0:
                        last_wait_msg = now
                        self.status_message.emit("等待进入英雄联盟对局窗口（自动监控待机中）")
                    self.msleep(450)
                    continue

                # Do NOT auto-OCR our own helper window if user is clicking inside it
                if get_foreground_pid() == my_pid:
                    self.msleep(300)
                    continue

                try:
                    img = capture_region(rect, sct=sct)
                except Exception as exc:
                    self.status_message.emit(f"截屏异常：{exc}")
                    self.msleep(400)
                    continue

                def _scan(frame: Image.Image) -> list[ScoredCard]:
                    _, cards = self.run_single_scan(frame)
                    return cards if is_valid_auto_detection(cards) else []

                prev_state = self._sm.state
                event, cards = self._sm.step(img, now, _scan)

                # Snapshot cursor when ACTIVE first breaks into SETTLING (likely user clicked a card)
                if prev_state == "ACTIVE" and self._sm.state == "SETTLING":
                    self._pending_pick = infer_picked_card(
                        self._last_active_cards, rect, get_cursor_pos()
                    )

                if event == "detected" and cards:
                    if self._pending_pick is not None and self.cfg.auto_track_selected:
                        prev_ids = {c.aug_id for c in self._last_active_cards}
                        new_ids = {c.aug_id for c in cards}
                        # Consecutive round if at least 2 cards differ or count changed
                        if len(new_ids - prev_ids) >= 2 or len(cards) != len(self._last_active_cards):
                            self.add_selected_augment(self._pending_pick.aug_id)
                            # Rescore new round with newly recorded pick
                            _, cards = self.run_single_scan(img)
                    self._pending_pick = None
                    self._last_active_cards = list(cards)
                    self.cards_detected.emit(cards, self._live_state)
                elif event == "cleared":
                    if self._pending_pick is not None and self.cfg.auto_track_selected:
                        self.add_selected_augment(self._pending_pick.aug_id)
                    self._pending_pick = None
                    self._last_active_cards = []
                    self.cards_cleared.emit()

                self.msleep(max(120, int(self.cfg.poll_interval_ms)))
