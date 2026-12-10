"""「识图诊断」dialog: inspect cropped wide strip, OCR bounding boxes, raw text & match candidates."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from src.config import AppConfig
from src.database import Database
from src.matcher import AugmentMatcher
from src.monitor import DiagnosticSnapshot
from src.ocr_engine import WindowsOcrEngine
from src.scoring import score_matched_cards
from src.screen_capture import PixelRect, capture_region, get_primary_dpi_scale, resolve_band_rect
from src.ui.theme import APP_STYLESHEET


def _annotate_image(snap: DiagnosticSnapshot) -> QPixmap:
    """Draw cyan boxes for OCR segments and gold boxes for matched augment cards."""
    vis = snap.image.copy().convert("RGB")
    draw = ImageDraw.Draw(vis)

    for seg in snap.ocr_result.segments:
        draw.rectangle(
            [seg.x, seg.y, seg.x + seg.w, seg.y + seg.h],
            outline=(34, 211, 238),
            width=2,
        )

    for card in snap.scored_cards:
        x, y, w, h = card.bbox
        color = (250, 204, 21) if card.recommended else (74, 222, 128)
        draw.rectangle([x, y, x + w, y + h], outline=color, width=3)

    qimg = QImage(
        vis.tobytes("raw", "RGB"),
        vis.width,
        vis.height,
        vis.width * 3,
        QImage.Format.Format_RGB888,
    )
    return QPixmap.fromImage(qimg)


class DiagnosticsDialog(QDialog):
    """Visual OCR & dictionary matching diagnostic tool."""

    def __init__(
        self,
        cfg: AppConfig,
        db: Database,
        ocr: WindowsOcrEngine,
        matcher: AugmentMatcher,
        hero_id_fn,
        selected_ids_fn=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.db = db
        self.ocr = ocr
        self.matcher = matcher
        self.hero_id_fn = hero_id_fn
        self.selected_ids_fn = selected_ids_fn or (lambda: [])

        self.setWindowTitle("识图诊断 — 实时截屏 / 本地截图排错")
        self.resize(920, 680)
        self.setStyleSheet(APP_STYLESHEET)

        root = QVBoxLayout(self)
        root.setSpacing(10)

        # Action toolbar
        bar = QHBoxLayout()
        self._btn_live = QPushButton("立即截取当前画面诊断")
        self._btn_live.setObjectName("GoldActionBtn")
        self._btn_live.clicked.connect(self.run_live_diagnosis)
        bar.addWidget(self._btn_live)

        self._btn_file = QPushButton("导入本地截图测试 (PNG/JPG)")
        self._btn_file.setObjectName("PillBtn")
        self._btn_file.clicked.connect(self.run_file_diagnosis)
        bar.addWidget(self._btn_file)

        self._chk_crop_file = QCheckBox("导入截图时按当前横带比例裁剪")
        self._chk_crop_file.setChecked(True)
        bar.addWidget(self._chk_crop_file)
        bar.addStretch(1)
        root.addLayout(bar)

        self._meta_lbl = QLabel("提示：青色框 = OCR 原始识别文字框；绿色/金色框 = 命中的海克斯卡片。")
        self._meta_lbl.setObjectName("MutedLabel")
        self._meta_lbl.setWordWrap(True)
        root.addWidget(self._meta_lbl)

        # Annotated cropped preview
        self._img_lbl = QLabel("点击上方按钮开始诊断…")
        self._img_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._img_lbl.setMinimumHeight(240)
        self._img_lbl.setStyleSheet(
            "background-color: #050B14; border: 1px solid #2A3B52; border-radius: 6px;"
        )
        root.addWidget(self._img_lbl)

        # Detailed OCR & Match log
        self._report_box = QTextEdit()
        self._report_box.setReadOnly(True)
        self._report_box.setStyleSheet(
            "background-color: #070E1A; border: 1px solid #2A3B52; border-radius: 6px; "
            "font-family: Consolas, 'Microsoft YaHei UI'; font-size: 12px;"
        )
        root.addWidget(self._report_box, 1)

    def display_snapshot(self, snap: DiagnosticSnapshot) -> None:
        pix = _annotate_image(snap)
        scaled = pix.scaled(
            max(480, self._img_lbl.width() - 12),
            280,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._img_lbl.setPixmap(scaled)

        league_str = (
            f"{snap.league_rect.x},{snap.league_rect.y} ({snap.league_rect.w}×{snap.league_rect.h})"
            if snap.league_rect
            else "未检测到"
        )
        self._meta_lbl.setText(
            f"模式: {snap.source_label}  |  系统DPI缩放: {int(snap.dpi_scale * 100)}%  |  "
            f"截取物理框: ({snap.rect.x}, {snap.rect.y}, {snap.rect.w}×{snap.rect.h})  |  "
            f"游戏窗口: {league_str}  |  OCR耗时: {snap.ocr_result.elapsed_ms}ms"
        )

        lines: list[str] = []
        if snap.ocr_result.error:
            lines.append(f"[OCR 错误] {snap.ocr_result.error}")
        lines.append(f"=== 当前英雄视角：{snap.hero_label} ===")
        lines.append(
            f"=== OCR 原始切分片段 ({len(snap.ocr_result.segments)} 条，预处理放大={snap.ocr_result.scale_used}x) ==="
        )
        for idx, seg in enumerate(snap.ocr_result.segments, 1):
            cands = self.matcher.match_text_candidates(seg.text, top_k=3)
            cand_str = (
                ", ".join(f"{c.name}({c.confidence}%/{c.method})" for c in cands)
                if cands
                else "无匹配"
            )
            lines.append(
                f"  [{idx}] 文本={seg.text!r}  框=({seg.x},{seg.y},{seg.w}×{seg.h})  -> 候选: {cand_str}"
            )

        lines.append("")
        lines.append(f"=== 最终命中卡片 ({len(snap.scored_cards)} 张，按从左到右排序) ===")
        if not snap.scored_cards:
            lines.append("  未命中任何海克斯词条。如果截图里有海克斯卡，请检查上方青色框是否偏位或点击「框选选卡横带」重框。")
        for idx, c in enumerate(snap.scored_cards, 1):
            rec_tag = " [★推荐]" if c.recommended else ""
            lines.append(
                f"  {idx}. {c.name}{rec_tag} | 评级={c.tier} ({c.score}分) | "
                f"胜率={c.win_rate * 100:.1f}% (样本={c.games}) | "
                f"匹配置信度={c.confidence}% | OCR原文={c.ocr_text!r}"
            )
        self._report_box.setPlainText("\n".join(lines))

    def run_live_diagnosis(self) -> None:
        rect, src_label, league_rect = resolve_band_rect(self.cfg)
        img = capture_region(rect)
        ocr_res = self.ocr.recognize(img)
        matches = self.matcher.match_segments(ocr_res.segments, img.width)
        hid = self.hero_id_fn()
        hero = self.db.get_hero(hid) if hid else None
        hlabel = f"{hero['name']} · {hero['title']}" if hero else "通用模式"
        scored = score_matched_cards(
            matches,
            self.db,
            hero_id=hid,
            selected_aug_ids=self.selected_ids_fn(),
        )
        snap = DiagnosticSnapshot(
            image=img,
            rect=rect,
            source_label=src_label,
            dpi_scale=get_primary_dpi_scale(),
            league_rect=league_rect,
            ocr_result=ocr_res,
            scored_cards=scored,
            hero_id=hid,
            hero_label=hlabel,
        )
        self.display_snapshot(snap)

    def run_file_diagnosis(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "选择海克斯选卡截图",
            "",
            "Images (*.png *.jpg *.jpeg *.bmp *.webp)",
        )
        if not path_str:
            return
        full_img = Image.open(Path(path_str)).convert("RGB")
        if self._chk_crop_file.isChecked():
            rx, ry, rw, rh = self.cfg.band_ratio
            x1 = int(round(rx * full_img.width))
            y1 = int(round(ry * full_img.height))
            x2 = int(round((rx + rw) * full_img.width))
            y2 = int(round((ry + rh) * full_img.height))
            img = full_img.crop((max(0, x1), max(0, y1), min(full_img.width, x2), min(full_img.height, y2)))
            rect = PixelRect(x1, y1, max(1, x2 - x1), max(1, y2 - y1))
            src = "本地截图（按横带比例裁剪）"
        else:
            img = full_img
            rect = PixelRect(0, 0, full_img.width, full_img.height)
            src = "本地截图（整图直接识别）"

        ocr_res = self.ocr.recognize(img)
        matches = self.matcher.match_segments(ocr_res.segments, img.width)
        hid = self.hero_id_fn()
        hero = self.db.get_hero(hid) if hid else None
        hlabel = f"{hero['name']} · {hero['title']}" if hero else "通用模式"
        scored = score_matched_cards(
            matches,
            self.db,
            hero_id=hid,
            selected_aug_ids=self.selected_ids_fn(),
        )
        snap = DiagnosticSnapshot(
            image=img,
            rect=rect,
            source_label=src,
            dpi_scale=get_primary_dpi_scale(),
            league_rect=None,
            ocr_result=ocr_res,
            scored_cards=scored,
            hero_id=hid,
            hero_label=hlabel,
        )
        self.display_snapshot(snap)
