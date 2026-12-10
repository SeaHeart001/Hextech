"""DPI-accurate fullscreen single-strip region calibrator."""

from __future__ import annotations

from PIL import Image
from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from src.screen_capture import (
    PixelRect,
    capture_virtual_desktop,
    find_league_client_rect,
    ratio_from_physical_rect,
)


def _pil_to_pixmap(img: Image.Image) -> QPixmap:
    rgb = img.convert("RGB")
    qimg = QImage(
        rgb.tobytes("raw", "RGB"),
        rgb.width,
        rgb.height,
        rgb.width * 3,
        QImage.Format.Format_RGB888,
    )
    return QPixmap.fromImage(qimg)


class RegionCalibrator(QWidget):
    """Fullscreen freeze-frame selector that outputs physical PixelRect + ratios."""

    calibrated = Signal(object, object, object)  # PixelRect, ratio list or None, league_rect

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._bg_img, self._vbounds = capture_virtual_desktop()
        self._bg_pixmap = _pil_to_pixmap(self._bg_img)
        self._league_rect = find_league_client_rect()

        self._dragging = False
        self._start_pt = QPoint()
        self._end_pt = QPoint()

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)

        # Cover the union of all Qt screens cleanly
        total_geom = QRect()
        for scr in QGuiApplication.screens():
            total_geom = total_geom.united(scr.geometry())
        self.setGeometry(total_geom)

    def _widget_rect_to_physical(self, qrect: QRect) -> PixelRect:
        """Convert logical widget QRect into physical desktop pixels accurately under any DPI."""
        norm = qrect.normalized()
        w_total = max(1, self.width())
        h_total = max(1, self.height())
        # Map proportional to virtual desktop physical freeze-frame dimensions
        px = int(round(self._vbounds.x + (norm.x() / w_total) * self._vbounds.w))
        py = int(round(self._vbounds.y + (norm.y() / h_total) * self._vbounds.h))
        pw = max(32, int(round((norm.width() / w_total) * self._vbounds.w)))
        ph = max(24, int(round((norm.height() / h_total) * self._vbounds.h)))
        return PixelRect(x=px, y=py, w=pw, h=ph).clamped(self._vbounds)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._start_pt = event.position().toPoint()
            self._end_pt = self._start_pt
            self.update()

    def mouseMoveEvent(self, event) -> None:
        if self._dragging:
            self._end_pt = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self._end_pt = event.position().toPoint()
            sel = QRect(self._start_pt, self._end_pt).normalized()
            if sel.width() >= 40 and sel.height() >= 24:
                phys = self._widget_rect_to_physical(sel)
                ratio = (
                    ratio_from_physical_rect(phys, self._league_rect)
                    if self._league_rect is not None
                    else None
                )
                self.calibrated.emit(phys, ratio, self._league_rect)
                self.close()
            else:
                self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.drawPixmap(self.rect(), self._bg_pixmap)
        painter.fillRect(self.rect(), QColor(6, 12, 22, 145))

        # Banner
        banner_h = 56
        painter.fillRect(0, 0, self.width(), banner_h, QColor(9, 17, 30, 230))
        painter.setPen(QColor("#C8AA6E"))
        painter.setFont(QFont("Microsoft YaHei UI", 13, QFont.Weight.Bold))
        mode_hint = (
            f"已锁定游戏窗口 ({self._league_rect.w}×{self._league_rect.h})"
            if self._league_rect
            else "未检测到游戏窗口（将保存屏幕绝对物理坐标）"
        )
        painter.drawText(
            24,
            35,
            f"拖动框选【整排海克斯卡片标题横带】（覆盖 2~4 张卡区域）   |   {mode_hint}   |   ESC 取消",
        )

        if self._dragging or (self._start_pt != self._end_pt):
            sel = QRect(self._start_pt, self._end_pt).normalized()
            if sel.width() > 4 and sel.height() > 4:
                # Draw bright un-dimmed region inside selection
                src_x = sel.x() / max(1, self.width()) * self._bg_pixmap.width()
                src_y = sel.y() / max(1, self.height()) * self._bg_pixmap.height()
                src_w = sel.width() / max(1, self.width()) * self._bg_pixmap.width()
                src_h = sel.height() / max(1, self.height()) * self._bg_pixmap.height()
                painter.drawPixmap(
                    sel,
                    self._bg_pixmap,
                    QRect(int(src_x), int(src_y), int(src_w), int(src_h)),
                )
                pen = QPen(QColor("#22D3EE"), 2)
                painter.setPen(pen)
                painter.drawRect(sel)

                phys = self._widget_rect_to_physical(sel)
                painter.setFont(QFont("Microsoft YaHei UI", 11, QFont.Weight.Bold))
                painter.setPen(QColor("#FDE68A"))
                painter.drawText(
                    sel.x() + 6,
                    max(banner_h + 20, sel.y() - 8),
                    f"物理像素: {phys.x}, {phys.y}  ({phys.w}×{phys.h})",
                )
