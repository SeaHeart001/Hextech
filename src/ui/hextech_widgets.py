"""Luxury League of Legends Hextech Client custom-painted Qt widgets.

Uses smooth concave Art-Deco corners, metallic gold gradient strokes,
frosted-glass top highlights, and ambient glows to match official Hextech UI.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QCheckBox, QLabel, QPushButton, QVBoxLayout, QWidget


def _artdeco_concave_path(w: float, h: float, r: float, inset: float = 1.5) -> QPainterPath:
    """Smooth Art-Deco concave-arc corner path (authentic Hextech filigree silhouette)."""
    x1, y1 = inset, inset
    x2, y2 = max(inset + 8.0, w - inset), max(inset + 8.0, h - inset)
    c = min(r, (x2 - x1) * 0.14, (y2 - y1) * 0.14)

    path = QPainterPath()
    # Start top edge after top-left concave corner
    path.moveTo(x1 + c, y1)
    path.lineTo(x2 - c, y1)
    # Top-right concave curve
    path.quadTo(x2 - c * 0.85, y1 + c * 0.85, x2, y1 + c)
    path.lineTo(x2, y2 - c)
    # Bottom-right concave curve
    path.quadTo(x2 - c * 0.85, y2 - c * 0.85, x2 - c, y2)
    path.lineTo(x1 + c, y2)
    # Bottom-left concave curve
    path.quadTo(x1 + c * 0.85, y2 - c * 0.85, x1, y2 - c)
    path.lineTo(x1, y1 + c)
    # Top-left concave curve
    path.quadTo(x1 + c * 0.85, y1 + c * 0.85, x1 + c, y1)
    path.closeSubpath()
    return path


def _gold_metallic_gradient(w: float, h: float, bright: bool = False) -> QLinearGradient:
    g = QLinearGradient(0, 0, w, h)
    if bright:
        g.setColorAt(0.0, QColor("#F8E5A8"))
        g.setColorAt(0.35, QColor("#C8A355"))
        g.setColorAt(0.65, QColor("#8D6E33"))
        g.setColorAt(1.0, QColor("#EED289"))
    else:
        g.setColorAt(0.0, QColor("#DEC178"))
        g.setColorAt(0.32, QColor("#9C7F42"))
        g.setColorAt(0.68, QColor("#735B2B"))
        g.setColorAt(1.0, QColor("#CFAF67"))
    return g


def draw_artdeco_frame(
    p: QPainter,
    w: float,
    h: float,
    corner: float = 12.0,
    bg_top: QColor | None = None,
    bg_bot: QColor | None = None,
    bright_gold: bool = False,
    inner_line: bool = True,
) -> None:
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    outer = _artdeco_concave_path(w, h, corner, inset=1.5)

    # Rich vertical obsidian-navy gradient fill
    bg = QLinearGradient(0, 0, 0, h)
    bg.setColorAt(0.0, bg_top or QColor(16, 28, 46, 245))
    bg.setColorAt(0.55, QColor(11, 20, 35, 248))
    bg.setColorAt(1.0, bg_bot or QColor(7, 13, 24, 250))
    p.setBrush(bg)
    p.setPen(QPen(_gold_metallic_gradient(w, h, bright=bright_gold), 1.4))
    p.drawPath(outer)

    # Subtle top-center ambient glass sheen
    sheen = QRadialGradient(w * 0.5, 0.0, max(w, h) * 0.7)
    sheen.setColorAt(0.0, QColor(90, 150, 215, 24))
    sheen.setColorAt(1.0, QColor(10, 20, 35, 0))
    p.setBrush(sheen)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawPath(outer)

    if inner_line and w > 36 and h > 36:
        inner = _artdeco_concave_path(w, h, max(5.0, corner - 2.0), inset=5.0)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(210, 180, 115, 62), 0.9))
        p.drawPath(inner)


class HextechFrame(QWidget):
    """Luxury Art-Deco concave-corner dark-navy frame with metallic gold border."""

    def __init__(
        self,
        corner: int = 12,
        bg_top: QColor | None = None,
        bg_bot: QColor | None = None,
        bright_gold: bool = False,
        inner_border: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._corner = corner
        self._bg_top = bg_top
        self._bg_bot = bg_bot
        self._bright_gold = bright_gold
        self._inner_border = inner_border
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        draw_artdeco_frame(
            p,
            float(self.width()),
            float(self.height()),
            corner=float(self._corner),
            bg_top=self._bg_top,
            bg_bot=self._bg_bot,
            bright_gold=self._bright_gold,
            inner_line=self._inner_border,
        )


class HextechPanel(QWidget):
    """Ornate Hextech panel with frosted-steel header strip and metallic gold trim."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._title = title
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 4, 6, 8)
        root.setSpacing(0)

        header = QWidget()
        header.setObjectName("PanelHdr")
        header.setStyleSheet("QWidget#PanelHdr { background: transparent; }")
        header.setFixedHeight(42)
        h_lay = QVBoxLayout(header)
        h_lay.setContentsMargins(12, 2, 12, 2)
        self._title_lbl = QLabel(title)
        self._title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title_lbl.setStyleSheet(
            "background: transparent; color: #F4EAD4; font-size: 15px; font-weight: 700; letter-spacing: 1.5px;"
        )
        h_lay.addWidget(self._title_lbl)
        root.addWidget(header)

        self.body = QWidget()
        self.body.setObjectName("PanelBody")
        self.body.setStyleSheet("QWidget#PanelBody { background: transparent; }")
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(18, 16, 18, 14)
        self.body_layout.setSpacing(11)
        root.addWidget(self.body, 1)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        w, h = float(self.width()), float(self.height())
        draw_artdeco_frame(
            p,
            w,
            h,
            corner=12.0,
            bg_top=QColor(15, 27, 45, 245),
            bg_bot=QColor(8, 15, 27, 250),
            bright_gold=False,
            inner_line=False,
        )
        # Subtle steel-glass header band
        hdr_rect = QRectF(11.0, 3.0, max(10.0, w - 22.0), 40.0)
        hgrad = QLinearGradient(0, hdr_rect.top(), 0, hdr_rect.bottom())
        hgrad.setColorAt(0.0, QColor(34, 52, 78, 195))
        hgrad.setColorAt(1.0, QColor(17, 29, 48, 175))
        p.setBrush(hgrad)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRect(hdr_rect)

        # Tapered metallic gold divider below header
        line_grad = QLinearGradient(hdr_rect.left(), 0, hdr_rect.right(), 0)
        line_grad.setColorAt(0.0, QColor(160, 130, 72, 20))
        line_grad.setColorAt(0.22, QColor(220, 188, 118, 190))
        line_grad.setColorAt(0.78, QColor(220, 188, 118, 190))
        line_grad.setColorAt(1.0, QColor(160, 130, 72, 20))
        p.setPen(QPen(line_grad, 1.0))
        p.drawLine(QPointF(hdr_rect.left(), hdr_rect.bottom()), QPointF(hdr_rect.right(), hdr_rect.bottom()))


class HextechGoldButton(QPushButton):
    """Custom-painted brushed metallic champagne-gold primary CTA button."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._danger = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(44)

    def set_danger_mode(self, danger: bool) -> None:
        self._danger = danger
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        hovered = self.underMouse() and self.isEnabled()
        pressed = self.isDown()

        # Soft outer ambient glow
        glow_rect = QRectF(1.0, 1.0, w - 2.0, h - 2.0)
        if not self._danger:
            glow_col = QColor(235, 200, 115, 65 if hovered else 36)
        else:
            glow_col = QColor(225, 95, 95, 60 if hovered else 30)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(glow_col, 3.0))
        p.drawRoundedRect(glow_rect, 6.0, 6.0)

        rect = QRectF(2.5, 2.5, w - 5.0, h - 5.0)
        grad = QLinearGradient(0, rect.top(), 0, rect.bottom())
        if not self._danger:
            if pressed:
                grad.setColorAt(0.0, QColor("#C69E49"))
                grad.setColorAt(1.0, QColor("#8F6C27"))
            elif hovered:
                grad.setColorAt(0.0, QColor("#FCEAA8"))
                grad.setColorAt(0.45, QColor("#DCBA66"))
                grad.setColorAt(1.0, QColor("#AE8837"))
            else:
                grad.setColorAt(0.0, QColor("#F3DC96"))
                grad.setColorAt(0.48, QColor("#CEA752"))
                grad.setColorAt(1.0, QColor("#9C782D"))
            border_pen = QPen(QColor("#FFF3C4"), 1.3)
            txt_col = QColor("#181207")
        else:
            if hovered:
                grad.setColorAt(0.0, QColor("#A6363E"))
                grad.setColorAt(1.0, QColor("#6E1D24"))
            else:
                grad.setColorAt(0.0, QColor("#8F2B33"))
                grad.setColorAt(1.0, QColor("#59161C"))
            border_pen = QPen(QColor("#E89292"), 1.3)
            txt_col = QColor("#FFF1F2")

        p.setBrush(grad)
        p.setPen(border_pen)
        p.drawRoundedRect(rect, 5.0, 5.0)

        # Crisp top specular highlight line
        p.setPen(QPen(QColor(255, 255, 240, 125 if not self._danger else 65), 1.0))
        p.drawLine(QPointF(rect.left() + 6, rect.top() + 1.5), QPointF(rect.right() - 6, rect.top() + 1.5))

        f = QFont("Microsoft YaHei UI", 11, QFont.Weight.Bold)
        p.setFont(f)
        p.setPen(txt_col)
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.text())


class HextechPillButton(QPushButton):
    """Custom-painted 3D glass-bevel dark-navy pill button with metallic gold rim."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(38)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        hovered = self.underMouse() and self.isEnabled()
        pressed = self.isDown()
        radius = (h - 3.0) / 2.0

        rect = QRectF(1.5, 1.5, w - 3.0, h - 3.0)
        bg = QLinearGradient(0, rect.top(), 0, rect.bottom())
        if not self.isEnabled():
            bg.setColorAt(0.0, QColor("#111C2D"))
            bg.setColorAt(1.0, QColor("#0B1320"))
        elif pressed:
            bg.setColorAt(0.0, QColor("#122033"))
            bg.setColorAt(1.0, QColor("#1B2E48"))
        elif hovered:
            bg.setColorAt(0.0, QColor("#294162"))
            bg.setColorAt(0.5, QColor("#1D314D"))
            bg.setColorAt(1.0, QColor("#142338"))
        else:
            bg.setColorAt(0.0, QColor("#213552"))
            bg.setColorAt(0.5, QColor("#16263C"))
            bg.setColorAt(1.0, QColor("#0F1B2C"))

        rim = QLinearGradient(0, rect.top(), 0, rect.bottom())
        if hovered:
            rim.setColorAt(0.0, QColor("#F5DC94"))
            rim.setColorAt(1.0, QColor("#A68747"))
        else:
            rim.setColorAt(0.0, QColor("#CFAF68"))
            rim.setColorAt(1.0, QColor("#6E582C"))

        p.setBrush(bg)
        p.setPen(QPen(rim, 1.35))
        p.drawRoundedRect(rect, radius, radius)

        # Subtle inner glass top highlight
        inner = QRectF(3.0, 3.0, w - 6.0, h - 6.0)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(150, 200, 255, 55 if hovered else 32), 0.9))
        p.drawRoundedRect(inner, max(4.0, radius - 1.5), max(4.0, radius - 1.5))

        f = QFont("Microsoft YaHei UI", 10, QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(QColor("#FFF8E7") if hovered else (QColor("#EFE6D4") if self.isEnabled() else QColor("#607085")))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.text())


class HextechCheckBox(QCheckBox):
    """Custom-painted Hextech checkbox with metallic gold rim and crisp checkmark."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(26)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        box_size = 18.0
        y = (self.height() - box_size) / 2.0
        box = QRectF(1.0, y, box_size, box_size)

        if self.isChecked():
            grad = QLinearGradient(box.topLeft(), box.bottomRight())
            grad.setColorAt(0.0, QColor("#4A3A1A"))
            grad.setColorAt(1.0, QColor("#21190B"))
            p.setBrush(grad)
            p.setPen(QPen(QColor("#ECCB7A"), 1.5))
            p.drawRoundedRect(box, 3.0, 3.0)

            chk = QPainterPath()
            chk.moveTo(box.left() + 4.0, box.top() + 9.2)
            chk.lineTo(box.left() + 7.6, box.top() + 13.0)
            chk.lineTo(box.left() + 14.2, box.top() + 5.0)
            pen = QPen(QColor("#FCE6A2"), 2.2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(chk)
        else:
            p.setBrush(QColor("#0A1322"))
            border_c = QColor("#DFC178") if self.underMouse() else QColor("#7A6845")
            p.setPen(QPen(border_c, 1.3))
            p.drawRoundedRect(box, 3.0, 3.0)

        p.setPen(QColor("#F2E9D8") if self.isChecked() else QColor("#C4D0DF"))
        p.setFont(self.font())
        txt_rect = QRectF(box_size + 12.0, 0.0, self.width() - box_size - 14.0, float(self.height()))
        p.drawText(txt_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())


class SidebarIconButton(QPushButton):
    """Crisp metallic gold & cyan vector icon button matching League Client sidebar."""

    def __init__(self, icon_kind: str, tooltip: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._kind = icon_kind
        self._active = False
        self.setFixedSize(56, 46)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if tooltip:
            self.setToolTip(tooltip)

    def set_active(self, active: bool) -> None:
        self._active = active
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        cx, cy = w / 2.0, h / 2.0

        if self._active:
            bg = QLinearGradient(0, 0, w, 0)
            bg.setColorAt(0.0, QColor(218, 182, 108, 72))
            bg.setColorAt(1.0, QColor(218, 182, 108, 6))
            p.fillRect(QRectF(0, 2, w, h - 4), bg)
            p.fillRect(QRectF(0, 4, 3.0, h - 8), QColor("#F0D080"))
            stroke = QColor("#FAE29B")
        elif self.underMouse():
            p.fillRect(QRectF(0, 2, w, h - 4), QColor(255, 255, 255, 16))
            stroke = QColor("#E5C77B")
        else:
            stroke = QColor("#38BDF8") if self._kind == "diag" else QColor("#9C8657")

        pen = QPen(stroke, 1.85)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        if self._kind == "home":
            poly = QPolygonF(
                [
                    QPointF(cx, cy - 9.5),
                    QPointF(cx + 8.5, cy - 5.2),
                    QPointF(cx + 7.2, cy + 4.2),
                    QPointF(cx, cy + 9.5),
                    QPointF(cx - 7.2, cy + 4.2),
                    QPointF(cx - 8.5, cy - 5.2),
                ]
            )
            p.drawPolygon(poly)
            p.drawLine(QPointF(cx, cy - 4.2), QPointF(cx, cy + 4.2))
            p.drawLine(QPointF(cx - 4.2, cy), QPointF(cx + 4.2, cy))
        elif self._kind == "diag":
            p.drawEllipse(QPointF(cx, cy), 7.8, 7.8)
            p.drawEllipse(QPointF(cx, cy), 2.3, 2.3)
            p.drawLine(QPointF(cx, cy - 11.5), QPointF(cx, cy - 6))
            p.drawLine(QPointF(cx, cy + 6), QPointF(cx, cy + 11.5))
            p.drawLine(QPointF(cx - 11.5, cy), QPointF(cx - 6, cy))
            p.drawLine(QPointF(cx + 6, cy), QPointF(cx + 11.5, cy))
        elif self._kind == "settings":
            p.drawEllipse(QPointF(cx, cy), 3.8, 3.8)
            p.drawEllipse(QPointF(cx, cy), 8.0, 8.0)
            for k in range(6):
                ang = math.radians(k * 60)
                p.drawLine(
                    QPointF(cx + 7.5 * math.cos(ang), cy + 7.5 * math.sin(ang)),
                    QPointF(cx + 10.6 * math.cos(ang), cy + 10.6 * math.sin(ang)),
                )
        elif self._kind == "power":
            p.drawArc(QRectF(cx - 7.5, cy - 7.5, 15, 15), 130 * 16, 280 * 16)
            p.drawLine(QPointF(cx, cy - 10), QPointF(cx, cy - 2))


class ScoreProgressBar(QWidget):
    """Tier-colored neon gradient progress bar with subtle glow bloom."""

    def __init__(self, score: int = 50, tier: str = "A", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._score = max(0, min(100, int(score)))
        self._tier = tier
        self.setFixedHeight(8)

    def set_value(self, score: int, tier: str) -> None:
        self._score = max(0, min(100, int(score)))
        self._tier = tier
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        track_y = 2.0
        track_h = h - 4.0

        p.setBrush(QColor("#1A2434"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(0, track_y, w, track_h), 2.0, 2.0)

        fill_w = min(w, max(12.0, (self._score / 100.0) * w))
        grad = QLinearGradient(0, 0, fill_w, 0)
        if self._tier == "OP":
            grad.setColorAt(0.0, QColor("#EC4899"))
            grad.setColorAt(0.45, QColor("#22D3EE"))
            grad.setColorAt(1.0, QColor("#F59E0B"))
            bloom = QColor(34, 211, 238, 65)
        elif self._tier == "S":
            grad.setColorAt(0.0, QColor("#D97706"))
            grad.setColorAt(1.0, QColor("#FDE047"))
            bloom = QColor(245, 158, 11, 60)
        elif self._tier == "A":
            grad.setColorAt(0.0, QColor("#0284C7"))
            grad.setColorAt(1.0, QColor("#67E8F9"))
            bloom = QColor(56, 189, 248, 55)
        elif self._tier == "NEW":
            grad.setColorAt(0.0, QColor("#0D9488"))
            grad.setColorAt(1.0, QColor("#5EEAD4"))
            bloom = QColor(45, 212, 191, 55)
        else:
            grad.setColorAt(0.0, QColor("#0E7490"))
            grad.setColorAt(1.0, QColor("#38BDF8"))
            bloom = QColor(56, 189, 248, 40)

        # Soft bloom halo
        p.setBrush(bloom)
        p.drawRoundedRect(QRectF(0, 0.5, fill_w, h - 1.0), 3.0, 3.0)

        # Crisp core bar
        p.setBrush(grad)
        p.drawRoundedRect(QRectF(0, track_y, fill_w, track_h), 2.0, 2.0)


class HextechEmblem(QWidget):
    """Glowing hexagonal cyan-and-gold Hextech core emblem."""

    def __init__(self, size: int = 38, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        cx, cy = w / 2.0, h / 2.0
        r_out = min(w, h) * 0.46
        r_mid = r_out * 0.72
        r_in = r_out * 0.42

        halo = QRadialGradient(cx, cy, r_out)
        halo.setColorAt(0.0, QColor(56, 224, 248, 155))
        halo.setColorAt(0.6, QColor(14, 116, 144, 65))
        halo.setColorAt(1.0, QColor(8, 16, 28, 0))
        p.setBrush(halo)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), r_out, r_out)

        def _hex(radius: float) -> QPolygonF:
            pts = []
            for k in range(6):
                ang = math.radians(60 * k - 90)
                pts.append(QPointF(cx + radius * math.cos(ang), cy + radius * math.sin(ang)))
            return QPolygonF(pts)

        p.setBrush(QColor("#0B1829"))
        p.setPen(QPen(_gold_metallic_gradient(w, h, bright=True), 1.6))
        p.drawPolygon(_hex(r_out * 0.90))

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#5EEAD4"), 1.2))
        p.drawPolygon(_hex(r_mid))

        core = QLinearGradient(cx - r_in, cy - r_in, cx + r_in, cy + r_in)
        core.setColorAt(0.0, QColor("#CFFAFE"))
        core.setColorAt(1.0, QColor("#0891B2"))
        p.setBrush(core)
        p.setPen(QPen(QColor("#ECFEFF"), 0.9))
        p.drawPolygon(_hex(r_in))


class SelectedSlotBox(QPushButton):
    """Art-Deco concave-corner gold slot box for recorded selected augments (supports 5+)."""

    def __init__(self, slot_index: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._slot_index = slot_index
        self._aug_name = ""
        self._aug_id = ""
        self.setFixedHeight(38)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.set_augment("", "")

    @property
    def aug_id(self) -> str:
        return self._aug_id

    def set_augment(self, aug_id: str, aug_name: str) -> None:
        self._aug_id = aug_id
        self._aug_name = aug_name
        if aug_name:
            self.setText(f"{aug_name}  ×")
            self.setToolTip(f"点击移除已选海克斯：{aug_name}")
            self.setEnabled(True)
        else:
            self.setText(f"槽位 {self._slot_index}")
            self.setToolTip("等待局内自动记录或下方手动添加")
            self.setEnabled(False)
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        path = _artdeco_concave_path(w, h, 8.0, inset=1.5)
        if self._aug_name:
            bg = QLinearGradient(0, 0, 0, h)
            if self.underMouse():
                bg.setColorAt(0.0, QColor("#253C5E"))
                bg.setColorAt(1.0, QColor("#15263E"))
            else:
                bg.setColorAt(0.0, QColor("#182A43"))
                bg.setColorAt(1.0, QColor("#0F1C2F"))
            p.setBrush(bg)
            p.setPen(QPen(_gold_metallic_gradient(w, h, bright=self.underMouse()), 1.25))
            p.drawPath(path)
            txt_col = QColor("#FCE6A2")
        else:
            p.setBrush(QColor(11, 19, 32, 210))
            p.setPen(QPen(QColor("#625235"), 1.1))
            p.drawPath(path)
            txt_col = QColor("#4A5A6E")

        p.setPen(txt_col)
        font = self.font()
        font.setPointSize(9)
        font.setBold(bool(self._aug_name))
        p.setFont(font)
        p.drawText(QRectF(10, 0, w - 20, h), Qt.AlignmentFlag.AlignCenter, self.text())
