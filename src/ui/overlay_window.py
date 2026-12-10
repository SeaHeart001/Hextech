"""Frameless click-through luxury Hextech vertical overlay matching Image 1."""

from __future__ import annotations

import ctypes

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from src.live_client import LiveGameState
from src.scoring import ScoredCard
from src.ui.hextech_widgets import HextechEmblem, HextechFrame, ScoreProgressBar
from src.ui.theme import TIER_PILL_STYLES

user32 = ctypes.windll.user32
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_NOACTIVATE = 0x08000000


class _VerticalAugmentCard(QWidget):
    """Frosted obsidian-glass card with soft golden outer glow when recommended."""

    def __init__(self, index: int, card: ScoredCard) -> None:
        super().__init__()
        self._recommended = card.recommended
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 11, 14, 11)
        layout.setSpacing(6)

        # Row 1: Title + Glossy Tier Capsule
        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        title_col = "#FCE39A" if card.recommended else ("#F1EAE0" if index == 2 else "#B4C0CF")
        prefix = "★ " if card.recommended else ""
        title_lbl = QLabel(f"{prefix}[{index}] {card.name}")
        title_lbl.setStyleSheet(
            f"background: transparent; font-size: 16px; font-weight: 800; color: {title_col};"
        )
        title_lbl.setWordWrap(True)
        top_row.addWidget(title_lbl, 1)

        pill_txt = f"{card.tier} · {card.score}" if card.has_any_stats else "NEW"
        pill_lbl = QLabel(pill_txt)
        pill_style = TIER_PILL_STYLES.get(card.tier, TIER_PILL_STYLES["B"])
        pill_lbl.setStyleSheet(
            f"{pill_style} border-radius: 11px; padding: 2px 12px; font-size: 12px; font-weight: 800;"
        )
        pill_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top_row.addWidget(pill_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(top_row)

        # Row 2: Clean, concise [Tags] + WinRate + short reason (uncluttered)
        tags_str = "/".join(card.tags[:2])
        wr_part = f"胜率 {card.win_rate * 100:.1f}%" if card.has_any_stats else "新符文"

        reason_html = ""
        if card.set_note:
            short_set = card.set_note.split("（")[0]
            col = "#FCE39A" if card.set_activated else "#C4B5FD"
            icon = "🔥" if card.set_activated else "🧩"
            reason_html += f" <span style='color:{col};'>· {icon}{short_set}</span>"
        if card.build_note:
            col = "#7DD3FC" if card.build_positive else "#F87171"
            reason_html += f" <span style='color:{col};'>· {card.build_note}</span>"
        elif card.context_note:
            reason_html += f" <span style='color:#7DD3FC;'>· {card.context_note}</span>"
        elif not reason_html:
            reason_html += " <span style='color:#93A4BA;'>· 常规可用</span>"

        info_lbl = QLabel(f"<span style='color:#93A4BA;'>[{tags_str}] {wr_part}</span>{reason_html}")
        info_lbl.setTextFormat(Qt.TextFormat.RichText)
        info_lbl.setStyleSheet("background: transparent; font-size: 12px;")
        info_lbl.setWordWrap(True)
        layout.addWidget(info_lbl)

        # Row 3: Glowing Neon Tier Progress Bar
        layout.addWidget(ScoreProgressBar(card.score, card.tier))

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())

        if self._recommended:
            # Soft outer warm-gold glow halo
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(240, 200, 105, 58), 4.0))
            p.drawRoundedRect(QRectF(1.5, 1.5, w - 3.0, h - 3.0), 8.0, 8.0)

            rect = QRectF(2.5, 2.5, w - 5.0, h - 5.0)
            bg = QLinearGradient(0, 0, w, h)
            bg.setColorAt(0.0, QColor(42, 46, 56, 238))
            bg.setColorAt(0.55, QColor(24, 33, 49, 238))
            bg.setColorAt(1.0, QColor(15, 23, 37, 240))
            p.setBrush(bg)
            p.setPen(QPen(QColor("#F0CE79"), 1.6))
            p.drawRoundedRect(rect, 7.0, 7.0)

            # Warm golden top-left sheen
            sheen = QRadialGradient(w * 0.25, 0.0, w * 0.65)
            sheen.setColorAt(0.0, QColor(245, 210, 120, 38))
            sheen.setColorAt(1.0, QColor(245, 210, 120, 0))
            p.setBrush(sheen)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(rect, 7.0, 7.0)
        else:
            rect = QRectF(1.5, 1.5, w - 3.0, h - 3.0)
            bg = QLinearGradient(0, 0, 0, h)
            bg.setColorAt(0.0, QColor(26, 38, 56, 220))
            bg.setColorAt(1.0, QColor(14, 22, 36, 225))
            p.setBrush(bg)
            p.setPen(QPen(QColor("#344966"), 1.1))
            p.drawRoundedRect(rect, 7.0, 7.0)

            # Crisp frosted-glass top rim highlight
            p.setPen(QPen(QColor(155, 198, 250, 48), 1.0))
            p.drawLine(QPointF(rect.left() + 8, rect.top() + 1.0), QPointF(rect.right() - 8, rect.top() + 1.0))


class OverlayWindow(QWidget):
    """Click-through always-on-top luxury Hextech vertical recommendation overlay."""

    position_changed = Signal(int, int)

    def __init__(self) -> None:
        super().__init__()
        self._locked = True
        self._drag_offset: QPoint | None = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedWidth(368)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self._frame = HextechFrame(
            corner=13,
            bg_top=QColor(12, 22, 38, 240),
            bg_bot=QColor(7, 13, 24, 246),
            bright_gold=True,
            inner_border=True,
        )
        outer.addWidget(self._frame)

        c_layout = QVBoxLayout(self._frame)
        c_layout.setContentsMargins(18, 15, 18, 15)
        c_layout.setSpacing(10)

        # Header Row
        hdr = QHBoxLayout()
        hdr.setSpacing(8)
        hdr.addWidget(HextechEmblem(22))
        self._header_lbl = QLabel("海克斯大乱斗 · 实时推荐")
        self._header_lbl.setStyleSheet(
            "background: transparent; color: #F4EAD6; font-size: 14px; font-weight: 700; letter-spacing: 0.5px;"
        )
        hdr.addWidget(self._header_lbl, 1)
        c_layout.addLayout(hdr)

        div_top = QFrame()
        div_top.setFixedHeight(1)
        div_top.setStyleSheet("background-color: rgba(210, 178, 114, 110);")
        c_layout.addWidget(div_top)

        # Top Gold Recommendation Banner
        self._banner_lbl = QLabel("★ 等待识别海克斯卡片…")
        self._banner_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._banner_lbl.setWordWrap(True)
        self._banner_lbl.setStyleSheet(
            "background-color: qlineargradient(x1:0,y1:0,x2:0,y2:1, "
            "stop:0 #4F3E1D, stop:1 #2A200E); "
            "color: #FBE49B; border: 1px solid #D8B872; border-radius: 7px; "
            "padding: 8px 12px; font-size: 13px; font-weight: 800;"
        )
        c_layout.addWidget(self._banner_lbl)

        # Dynamic Vertical Card Stack (1..4+ cards)
        self._cards_col = QVBoxLayout()
        self._cards_col.setSpacing(9)
        c_layout.addLayout(self._cards_col)

        div_bot = QFrame()
        div_bot.setFixedHeight(1)
        div_bot.setStyleSheet("background-color: rgba(210, 178, 114, 90);")
        c_layout.addWidget(div_bot)

        # Footer Row (unlimited selected augments, auto-wraps cleanly)
        self._footer_lbl = QLabel("本局已选 (0)：暂无")
        self._footer_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._footer_lbl.setWordWrap(True)
        self._footer_lbl.setStyleSheet("background: transparent; color: #A6B6CA; font-size: 12px;")
        c_layout.addWidget(self._footer_lbl)

        self.set_locked(True)

    def set_locked(self, locked: bool) -> None:
        self._locked = locked
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, locked)
        if not self.isHidden():
            self.show()
        self._apply_win32_exstyle()

    def _apply_win32_exstyle(self) -> None:
        try:
            hwnd = int(self.winId())
            ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            ex |= WS_EX_LAYERED | WS_EX_NOACTIVATE
            if self._locked:
                ex |= WS_EX_TRANSPARENT
            else:
                ex &= ~WS_EX_TRANSPARENT
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex)
        except Exception:
            pass

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._apply_win32_exstyle()

    def mousePressEvent(self, event) -> None:
        if not self._locked and event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event) -> None:
        if not self._locked and self._drag_offset is not None:
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, event) -> None:
        if not self._locked and self._drag_offset is not None:
            self._drag_offset = None
            self.position_changed.emit(self.x(), self.y())

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 0))

    def show_cards(
        self,
        cards: list[ScoredCard],
        hero_label: str = "",
        live_state: LiveGameState | None = None,
        selected_names: list[str] | None = None,
        is_preview: bool = False,
    ) -> None:
        while self._cards_col.count():
            item = self._cards_col.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()

        hdr_parts = ["海克斯大乱斗 · 实时推荐"]
        if is_preview:
            hdr_parts.append("[预览]")
        elif not self._locked:
            hdr_parts.append("[可拖动]")
        if hero_label and hero_label not in ("通用推荐", "预览示例"):
            hdr_parts.append(hero_label.split("·")[0].strip())
        self._header_lbl.setText("  ".join(hdr_parts))

        rec_idx = next((i + 1 for i, c in enumerate(cards) if c.recommended), 1)
        if cards:
            rc = cards[rec_idx - 1]
            score_tag = f"{rc.tier} · {rc.score}分" if rc.has_any_stats else "新符文"
            self._banner_lbl.setText(f"★ 推荐选第 {rec_idx} 个：{rc.name} ({score_tag})")
        else:
            self._banner_lbl.setText("未识别到海克斯卡片")

        for idx, card in enumerate(cards, start=1):
            self._cards_col.addWidget(_VerticalAugmentCard(idx, card))

        sel_list = selected_names or []
        footer_parts = [
            f"本局已选 ({len(sel_list)})：{' · '.join(sel_list) if sel_list else '暂无'}"
        ]
        if live_state and live_state.connected and live_state.in_game:
            footer_parts.append(
                f"敌方 AD {int(live_state.ad_ratio * 100)}% / AP {int(live_state.ap_ratio * 100)}%"
            )
        self._footer_lbl.setText("  |  ".join(footer_parts))

        self.adjustSize()
        self.show()
        self.raise_()
        self._apply_win32_exstyle()
