"""Main control window styled with high-fidelity League Hextech Client aesthetics."""

from __future__ import annotations

import ctypes
import os
import random
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QPoint, QThread, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from src import __version__
from src.config import AppConfig
from src.data_sync import check_remote_latest, sync_bundle
from src.database import Database
from src.live_client import LiveGameState
from src.matcher import AugmentMatcher, MatchedCard
from src.monitor import DiagnosticSnapshot, MonitorWorker
from src.ocr_engine import WindowsOcrEngine
from src.paths import get_user_bundle_path, get_user_data_dir
from src.scoring import ScoredCard, score_matched_cards
from src.screen_capture import PixelRect, get_primary_dpi_scale
from src.ui.calibrator import RegionCalibrator
from src.ui.diagnostics_dialog import DiagnosticsDialog
from src.ui.hextech_widgets import (
    HextechCheckBox,
    HextechEmblem,
    HextechFrame,
    HextechGoldButton,
    HextechPanel,
    HextechPillButton,
    SelectedSlotBox,
    SidebarIconButton,
)
from src.ui.overlay_window import OverlayWindow
from src.ui.theme import APP_STYLESHEET

user32 = ctypes.windll.user32
WM_HOTKEY = 0x0312
HOTKEY_SCAN_F8 = 1001
HOTKEY_TOGGLE_F9 = 1002
VK_F8 = 0x77
VK_F9 = 0x78


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", wintypes.POINT),
    ]


class _HotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, on_f8, on_f9) -> None:
        super().__init__()
        self._on_f8 = on_f8
        self._on_f9 = on_f9

    def nativeEventFilter(self, event_type, message):
        if event_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            msg = _MSG.from_address(int(message))
            if msg.message == WM_HOTKEY:
                if msg.wParam == HOTKEY_SCAN_F8:
                    self._on_f8()
                    return True, 0
                if msg.wParam == HOTKEY_TOGGLE_F9:
                    self._on_f9()
                    return True, 0
        return False, 0


def _build_hextech_icon() -> QIcon:
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor("#0D1B2A"))
    p.setPen(QColor("#C8AA6E"))
    p.drawRoundedRect(4, 4, 56, 56, 12, 12)
    p.setBrush(QColor("#22D3EE"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(20, 20, 24, 24)
    p.end()
    return QIcon(pix)


class DataSyncThread(QThread):
    progress = Signal(str)
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, only_if_newer_seq: int | None = None) -> None:
        super().__init__()
        self.only_if_newer_seq = only_if_newer_seq

    def run(self) -> None:
        try:
            if self.only_if_newer_seq is not None:
                latest = check_remote_latest(timeout=10)
                remote_seq = int(latest.get("seq", 0) or 0)
                if remote_seq <= self.only_if_newer_seq:
                    self.finished_ok.emit(
                        f"当前已是最新国服数据 ({latest.get('patch', '')} seq={remote_seq})"
                    )
                    return
            bundle = sync_bundle(
                output_path=get_user_bundle_path(),
                progress_cb=self.progress.emit,
            )
            self.finished_ok.emit(
                f"已同步国服 {bundle.get('patch', '')} (seq={bundle.get('seq', 0)})："
                f"{len(bundle.get('augments', {}))} 个海克斯"
            )
        except Exception as exc:
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    def __init__(self, cfg: AppConfig, db: Database, ocr: WindowsOcrEngine) -> None:
        super().__init__()
        self.cfg = cfg
        self.db = db
        self.ocr = ocr
        self.matcher = AugmentMatcher(self.db)

        self._calibrator: RegionCalibrator | None = None
        self._diag_dialog: DiagnosticsDialog | None = None
        self._sync_thread: DataSyncThread | None = None
        self._preview_active = False
        self._live_state = LiveGameState()
        self._drag_offset: QPoint | None = None

        self.setWindowTitle(f"海克斯大乱斗助手 v{__version__}")
        self.setWindowIcon(_build_hextech_icon())
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowSystemMenuHint
        )
        self.resize(920, 640)
        self.setMinimumSize(840, 600)
        self.setStyleSheet(APP_STYLESHEET)

        self.overlay = OverlayWindow()
        self.overlay.move(self.cfg.overlay_x, self.cfg.overlay_y)
        self.overlay.setWindowOpacity(self.cfg.overlay_opacity)
        self.overlay.set_locked(self.cfg.overlay_locked)
        self.overlay.position_changed.connect(self._on_overlay_moved)

        self.worker = MonitorWorker(self.cfg, self.db, self.ocr, self.matcher)
        self.worker.cards_detected.connect(self._on_cards_detected)
        self.worker.cards_cleared.connect(self._on_cards_cleared)
        self.worker.live_state_updated.connect(self._on_live_state)
        self.worker.manual_snapshot_ready.connect(self._on_manual_snapshot)
        self.worker.selected_augments_changed.connect(self._on_selected_augments_changed)
        self.worker.status_message.connect(self._set_status)

        self._build_ui()
        self._setup_tray()
        self._register_hotkeys()

        if self.cfg.auto_start_monitoring:
            self._start_monitoring()
        if self.cfg.auto_check_updates:
            self._start_sync(silent_check=True)

    def _build_ui(self) -> None:
        shell = QFrame()
        shell.setObjectName("ClientShell")
        shell.setStyleSheet(
            """
            QFrame#ClientShell {
                background: qradialgradient(
                    cx:0.55, cy:0.35, radius:0.85,
                    stop:0 #0F1D32, stop:0.65 #091220, stop:1 #060C16
                );
                border: 1px solid #4E422B;
            }
            """
        )
        self.setCentralWidget(shell)

        shell_lay = QHBoxLayout(shell)
        shell_lay.setContentsMargins(0, 0, 0, 0)
        shell_lay.setSpacing(0)

        # Left Vertical Navigation Sidebar (Custom Vector Icons)
        sidebar = QFrame()
        sidebar.setFixedWidth(56)
        sidebar.setStyleSheet(
            "background-color: #060C15; border-right: 1px solid #2A384D;"
        )
        sb_lay = QVBoxLayout(sidebar)
        sb_lay.setContentsMargins(0, 12, 0, 12)
        sb_lay.setSpacing(4)

        logo_wrap = QHBoxLayout()
        logo_wrap.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_wrap.addWidget(HextechEmblem(30))
        sb_lay.addLayout(logo_wrap)
        sb_lay.addSpacing(12)

        self._nav_home = SidebarIconButton("home", "主控台")
        self._nav_home.set_active(True)
        self._nav_home.clicked.connect(lambda: self._switch_page(0))
        sb_lay.addWidget(self._nav_home)

        self._nav_diag = SidebarIconButton("diag", "识图诊断（实时截屏 / 导入截图）")
        self._nav_diag.clicked.connect(self._open_diagnostics)
        sb_lay.addWidget(self._nav_diag)

        self._nav_settings = SidebarIconButton("settings", "高级设置与快捷键")
        self._nav_settings.clicked.connect(lambda: self._switch_page(1))
        sb_lay.addWidget(self._nav_settings)

        sb_lay.addStretch(1)

        btn_quit_sb = SidebarIconButton("power", "彻底退出助手")
        btn_quit_sb.clicked.connect(self._quit_app)
        sb_lay.addWidget(btn_quit_sb)

        shell_lay.addWidget(sidebar)

        # Right Main Column
        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(0)

        # Draggable Top Window Chrome (clean obsidian bezel matching Image 2)
        self._title_bar = QWidget()
        self._title_bar.setFixedHeight(32)
        self._title_bar.setStyleSheet("background: transparent;")
        tb_lay = QHBoxLayout(self._title_bar)
        tb_lay.setContentsMargins(18, 4, 12, 0)
        tb_lay.setSpacing(6)
        tb_lay.addStretch(1)

        btn_min = QPushButton("—")
        btn_min.setObjectName("WinBtn")
        btn_min.clicked.connect(self.showMinimized)
        tb_lay.addWidget(btn_min)

        btn_close = QPushButton("✕")
        btn_close.setObjectName("WinCloseBtn")
        btn_close.setToolTip("最小化到系统托盘（右键托盘或点左下角电源彻底退出）")
        btn_close.clicked.connect(self.close)
        tb_lay.addWidget(btn_close)
        right_col.addWidget(self._title_bar)

        self._pages = QStackedWidget()
        self._pages.setObjectName("MainPages")
        self._pages.setStyleSheet("QStackedWidget#MainPages { background: transparent; }")
        self._pages.addWidget(self._build_dashboard_page())
        self._pages.addWidget(self._build_settings_page())
        right_col.addWidget(self._pages, 1)

        shell_lay.addLayout(right_col, 1)

    def _build_dashboard_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("DashPage")
        page.setStyleSheet("QWidget#DashPage { background: transparent; }")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 6, 18, 16)
        lay.setSpacing(14)

        # Top Ornate Hero Banner (Smooth Art-Deco Concave Double Gold Frame)
        hero_banner = HextechFrame(
            corner=13,
            bg_top=QColor(18, 32, 54, 246),
            bg_bot=QColor(9, 17, 31, 250),
            bright_gold=True,
            inner_border=True,
        )
        hb_lay = QHBoxLayout(hero_banner)
        hb_lay.setContentsMargins(24, 18, 24, 18)
        hb_lay.setSpacing(16)
        hb_lay.addWidget(HextechEmblem(50))

        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        main_title = QLabel("海克斯大乱斗助手")
        main_title.setStyleSheet(
            "font-size: 25px; font-weight: 800; color: #F6ECD8; letter-spacing: 1.5px;"
        )
        title_col.addWidget(main_title)

        self._status_lbl = QLabel("当前状态：待机中 · 进游戏弹出海克斯将自动推荐")
        self._status_lbl.setStyleSheet("font-size: 13px; color: #9FB0C6;")
        title_col.addWidget(self._status_lbl)
        hb_lay.addLayout(title_col, 1)

        self._btn_toggle_mon = HextechGoldButton("▶  开启自动监测")
        self._btn_toggle_mon.setFixedWidth(182)
        self._btn_toggle_mon.clicked.connect(self._toggle_monitoring)
        hb_lay.addWidget(self._btn_toggle_mon)
        lay.addWidget(hero_banner)

        # Two-Column Panels
        cols = QHBoxLayout()
        cols.setSpacing(14)

        # LEFT PANEL: 功能开关
        left_panel = HextechPanel("功能开关")
        ll = left_panel.body_layout

        self._chk_auto_mon = HextechCheckBox("弹窗出现时自动识别并推荐")
        self._chk_auto_mon.setChecked(self.cfg.auto_start_monitoring)
        self._chk_auto_mon.toggled.connect(self._on_auto_mon_toggled)
        ll.addWidget(self._chk_auto_mon)

        self._chk_auto_track = HextechCheckBox("点选卡片后自动记录已选海克斯")
        self._chk_auto_track.setChecked(self.cfg.auto_track_selected)
        self._chk_auto_track.toggled.connect(self._on_auto_track_toggled)
        ll.addWidget(self._chk_auto_track)

        self._chk_2999 = HextechCheckBox("读取官方 2999 只读接口（英雄与敌方伤害占比）")
        self._chk_2999.setChecked(self.cfg.enable_live_client_2999)
        self._chk_2999.toggled.connect(self._on_2999_toggled)
        ll.addWidget(self._chk_2999)

        self._chk_lock = HextechCheckBox("浮窗鼠标穿透（取消勾选可拖动浮窗位置）")
        self._chk_lock.setChecked(self.cfg.overlay_locked)
        self._chk_lock.toggled.connect(self._on_lock_toggled)
        ll.addWidget(self._chk_lock)

        ll.addSpacing(8)

        self._btn_preview = HextechPillButton("预览 / 隐藏局内浮窗效果")
        self._btn_preview.clicked.connect(self._toggle_preview)
        ll.addWidget(self._btn_preview)

        btn_cal = HextechPillButton("重新框选海克斯弹窗区域")
        btn_cal.clicked.connect(self._open_calibrator)
        ll.addWidget(btn_cal)

        self._btn_sync = HextechPillButton("更新最新海克斯词库与梯度表")
        self._btn_sync.clicked.connect(lambda: self._start_sync(silent_check=False))
        ll.addWidget(self._btn_sync)

        btn_diag = HextechPillButton("打开识图诊断（实时 / 截图测试）")
        btn_diag.clicked.connect(self._open_diagnostics)
        ll.addWidget(btn_diag)

        ll.addStretch(1)
        cols.addWidget(left_panel, 1)

        # RIGHT PANEL: 运行状态与本局信息
        right_panel = HextechPanel("运行状态与本局信息")
        rl = right_panel.body_layout

        # DB status line (clean, spacious, matching Image 2)
        db_row = QHBoxLayout()
        db_row.setSpacing(8)
        dot = QLabel("●")
        dot.setStyleSheet("color: #34D399; font-size: 14px;")
        db_row.addWidget(dot)
        self._db_lbl = QLabel()
        self._db_lbl.setStyleSheet("color: #6EE7B7; font-size: 14px; font-weight: 700;")
        db_row.addWidget(self._db_lbl, 1)
        rl.addLayout(db_row)
        self._refresh_db_label()

        # Recessed info box
        info_box = QFrame()
        info_box.setObjectName("InfoBox")
        info_box.setStyleSheet(
            "QFrame#InfoBox { background-color: rgba(8, 16, 28, 215); border: 1px solid #263B57; border-radius: 6px; }"
        )
        ib_lay = QVBoxLayout(info_box)
        ib_lay.setContentsMargins(14, 12, 14, 12)
        ib_lay.setSpacing(9)

        hero_row = QHBoxLayout()
        hero_row.addWidget(QLabel("当前英雄："))
        self._hero_combo = QComboBox()
        self._hero_combo.setEditable(True)
        self._hero_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self._populate_heroes()
        self._hero_combo.currentIndexChanged.connect(self._on_hero_changed)
        hero_row.addWidget(self._hero_combo, 1)
        ib_lay.addLayout(hero_row)

        self._live_lbl = QLabel(
            "对局接口：等待进入对局" if self.cfg.enable_live_client_2999 else "对局接口：已关闭（纯截屏模式）"
        )
        self._live_lbl.setObjectName("MutedLabel")
        self._live_lbl.setWordWrap(True)
        ib_lay.addWidget(self._live_lbl)

        reg_row = QHBoxLayout()
        self._region_lbl = QLabel()
        self._region_lbl.setObjectName("MutedLabel")
        self._refresh_region_label()
        reg_row.addWidget(self._region_lbl, 1)

        btn_scan = QPushButton("扫卡 (F8)")
        btn_scan.setStyleSheet(
            "background-color: #162842; color: #EFE5D0; border: 1px solid #8A7140; "
            "border-radius: 4px; padding: 3px 10px; font-size: 11px;"
        )
        btn_scan.clicked.connect(self._trigger_manual_scan)
        reg_row.addWidget(btn_scan)
        ib_lay.addLayout(reg_row)

        rl.addWidget(info_box)

        # 本局已选海克斯 (Scrollable dynamic 2-col grid supporting 5, 6, 7, 8+ augments!)
        self._sel_title_lbl = QLabel("本局已选海克斯 (0)")
        self._sel_title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._sel_title_lbl.setStyleSheet(
            "color: #EFE5D0; font-size: 14px; font-weight: 700; margin-top: 2px;"
        )
        rl.addWidget(self._sel_title_lbl)

        self._slots_scroll = QScrollArea()
        self._slots_scroll.setWidgetResizable(True)
        self._slots_scroll.setMinimumHeight(92)
        self._slots_scroll.setMaximumHeight(138)
        self._slots_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._slots_container = QWidget()
        self._slots_container.setStyleSheet("background: transparent;")
        self._slots_grid = QGridLayout(self._slots_container)
        self._slots_grid.setContentsMargins(0, 2, 4, 2)
        self._slots_grid.setSpacing(8)
        self._slots_scroll.setWidget(self._slots_container)
        rl.addWidget(self._slots_scroll)
        self._rebuild_selected_slots([])

        add_row = QHBoxLayout()
        add_row.setSpacing(6)
        self._aug_combo = QComboBox()
        self._aug_combo.setEditable(True)
        self._aug_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self._populate_augments_combo()
        add_row.addWidget(self._aug_combo, 1)

        btn_add_aug = QPushButton("添加")
        btn_add_aug.clicked.connect(self._on_add_selected_aug)
        add_row.addWidget(btn_add_aug)

        btn_clear_aug = QPushButton("清空")
        btn_clear_aug.clicked.connect(self.worker.clear_selected_augments)
        add_row.addWidget(btn_clear_aug)
        rl.addLayout(add_row)

        cols.addWidget(right_panel, 1)
        lay.addLayout(cols, 1)

        return page

    def _build_settings_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("SettingsPage")
        page.setStyleSheet("QWidget#SettingsPage { background: transparent; }")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 6, 18, 16)
        lay.setSpacing(14)

        panel = HextechPanel("高级设置与快捷键说明")
        pl = panel.body_layout

        op_row = QHBoxLayout()
        op_row.addWidget(QLabel("局内浮窗透明度："))
        self._op_slider = QSlider(Qt.Orientation.Horizontal)
        self._op_slider.setRange(55, 100)
        self._op_slider.setValue(int(self.cfg.overlay_opacity * 100))
        self._op_slider.valueChanged.connect(self._on_opacity_changed)
        op_row.addWidget(self._op_slider, 1)
        self._op_val_lbl = QLabel(f"{int(self.cfg.overlay_opacity * 100)}%")
        op_row.addWidget(self._op_val_lbl)
        pl.addLayout(op_row)

        self._chk_auto_sync = HextechCheckBox("每次启动自动检查国服最新胜率与词库更新")
        self._chk_auto_sync.setChecked(self.cfg.auto_check_updates)
        self._chk_auto_sync.toggled.connect(self._on_auto_sync_toggled)
        pl.addWidget(self._chk_auto_sync)

        btn_row = QHBoxLayout()
        btn_reset = HextechPillButton("恢复默认 16:9 选卡横带区域")
        btn_reset.clicked.connect(self._reset_region)
        btn_row.addWidget(btn_reset)

        btn_open_dir = HextechPillButton("打开配置与自定义目录 (%APPDATA%)")
        btn_open_dir.clicked.connect(lambda: os.startfile(str(get_user_data_dir())))
        btn_row.addWidget(btn_open_dir)
        pl.addLayout(btn_row)

        tips = QLabel(
            "• 快捷键 F8：立刻截取当前横带并刷新识别结果\n"
            "• 快捷键 F9：快速显示 / 隐藏局内浮窗\n"
            "• 本局已选海克斯：支持动态扩展 5/6/7/8+ 个槽位（超出 4 个自动滚动）\n"
            "• 自定义扩展：可在配置目录放置 custom_aliases.json（别名纠偏）或 custom_sets.json（套装规则）\n"
            "• 安全边界：仅外部桌面截屏与官方 2999 只读端口，不读内存、不注入 DLL、不改游戏文件\n"
            f"• {self.db.attribution or '数据来源：github.com/czgreat/aramhex-data (CC BY-NC 4.0)'}"
        )
        tips.setObjectName("MutedLabel")
        tips.setWordWrap(True)
        pl.addWidget(tips)
        pl.addStretch(1)

        lay.addWidget(panel, 1)
        return page

    def _switch_page(self, index: int) -> None:
        self._pages.setCurrentIndex(index)
        self._nav_home.set_active(index == 0)
        self._nav_settings.set_active(index == 1)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() <= 44:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None:
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, _event) -> None:
        self._drag_offset = None

    def _populate_augments_combo(self) -> None:
        self._aug_combo.blockSignals(True)
        self._aug_combo.clear()
        augs = sorted(self.db.all_augments(), key=lambda a: a.get("name", ""))
        for a in augs:
            self._aug_combo.addItem(a["name"], str(a["id"]))
        self._aug_combo.blockSignals(False)

    def _populate_heroes(self) -> None:
        self._hero_combo.blockSignals(True)
        self._hero_combo.clear()
        self._hero_combo.addItem("自动识别（或通用不限英雄）", "")
        target_idx = 0
        for idx, h in enumerate(self.db.all_heroes(), start=1):
            label = f"{h['name']} · {h['title']}"
            self._hero_combo.addItem(label, h["id"])
            if h["id"] == self.cfg.manual_hero_id:
                target_idx = idx
        self._hero_combo.setCurrentIndex(target_idx)
        self._hero_combo.blockSignals(False)

    def _refresh_region_label(self) -> None:
        if self.cfg.capture_mode == "game_window":
            rx, ry, rw, rh = self.cfg.band_ratio
            self._region_lbl.setText(
                f"选区：游戏窗口比例 ({rx:.2f}, {ry:.2f}, {rw:.2f}×{rh:.2f})"
            )
        else:
            ax, ay, aw, ah = self.cfg.band_rect_abs
            self._region_lbl.setText(f"选区：屏幕物理像素 ({ax}, {ay}, {aw}×{ah})")

    def _refresh_db_label(self) -> None:
        self._db_lbl.setText(
            f"词库状态：已就绪 (版本 {self.db.patch or '离线'} · {len(self.db.augments)} 条)"
        )

    def _set_status(self, msg: str) -> None:
        self._status_lbl.setText(f"当前状态：{msg}")

    def _on_auto_mon_toggled(self, checked: bool) -> None:
        self.cfg.auto_start_monitoring = checked
        self.cfg.save()
        if checked and not self.worker.isRunning():
            self._start_monitoring()
        elif not checked and self.worker.isRunning():
            self._stop_monitoring()

    def _toggle_monitoring(self) -> None:
        if self.worker.isRunning():
            self._stop_monitoring()
        else:
            self._start_monitoring()

    def _start_monitoring(self) -> None:
        if not self.worker.isRunning():
            self.worker.start()
        if hasattr(self, "_chk_auto_mon"):
            self._chk_auto_mon.blockSignals(True)
            self._chk_auto_mon.setChecked(True)
            self._chk_auto_mon.blockSignals(False)
        self._btn_toggle_mon.setText("⏸  暂停自动监测")
        self._btn_toggle_mon.set_danger_mode(True)
        self._set_status("自动监测已开启 · 进游戏弹出海克斯将自动推荐")

    def _stop_monitoring(self) -> None:
        if self.worker.isRunning():
            self.worker.stop()
        if hasattr(self, "_chk_auto_mon"):
            self._chk_auto_mon.blockSignals(True)
            self._chk_auto_mon.setChecked(False)
            self._chk_auto_mon.blockSignals(False)
        self._btn_toggle_mon.setText("▶  开启自动监测")
        self._btn_toggle_mon.set_danger_mode(False)
        self._set_status("自动监测已暂停")

    def _trigger_manual_scan(self) -> None:
        if self.worker.isRunning():
            self.worker.request_manual_scan()
            self._set_status("已触发手动扫卡 (F8)…")
        else:
            diag = self._ensure_diagnostics()
            diag.run_live_diagnosis()
            diag.show()

    def _on_hero_changed(self, _idx: int) -> None:
        hid = self._hero_combo.currentData()
        self.cfg.manual_hero_id = str(hid or "")
        self.cfg.save()
        self.worker.update_config(self.cfg)

    def _on_2999_toggled(self, checked: bool) -> None:
        self.cfg.enable_live_client_2999 = checked
        self.cfg.save()
        self.worker.update_config(self.cfg)
        self._live_lbl.setText(
            "对局接口：等待进入对局" if checked else "对局接口：已关闭（纯截屏模式）"
        )

    def _on_auto_track_toggled(self, checked: bool) -> None:
        self.cfg.auto_track_selected = checked
        self.cfg.save()
        self.worker.update_config(self.cfg)

    def _on_auto_sync_toggled(self, checked: bool) -> None:
        self.cfg.auto_check_updates = checked
        self.cfg.save()

    def _on_add_selected_aug(self) -> None:
        aid = self._aug_combo.currentData()
        if not aid:
            txt = self._aug_combo.currentText().strip()
            for a in self.db.all_augments():
                if a.get("name") == txt:
                    aid = str(a["id"])
                    break
        if aid:
            self.worker.add_selected_augment(str(aid))

    def _on_slot_clicked(self, box: SelectedSlotBox) -> None:
        if box.aug_id:
            cur = [x for x in self.worker.get_selected_augments() if x != box.aug_id]
            self.worker.set_selected_augments(cur)

    def _rebuild_selected_slots(self, aug_ids: list[str]) -> None:
        while self._slots_grid.count():
            item = self._slots_grid.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()

        self._sel_title_lbl.setText(f"本局已选海克斯 ({len(aug_ids)})")
        # At least 4 slots; grows dynamically to 6, 8, 10... when > 4 augments are picked
        total_slots = max(4, len(aug_ids) + (len(aug_ids) % 2))
        self._slot_boxes: list[SelectedSlotBox] = []
        for idx in range(total_slots):
            box = SelectedSlotBox(idx + 1)
            if idx < len(aug_ids):
                aid = aug_ids[idx]
                aug = self.db.get_augment(aid)
                box.set_augment(aid, aug["name"] if aug else aid)
            box.clicked.connect(lambda _chk=False, b=box: self._on_slot_clicked(b))
            self._slot_boxes.append(box)
            self._slots_grid.addWidget(box, idx // 2, idx % 2)

    def _on_selected_augments_changed(self, aug_ids: list[str]) -> None:
        self._rebuild_selected_slots(aug_ids)

    def _open_calibrator(self) -> None:
        self._calibrator = RegionCalibrator()
        self._calibrator.calibrated.connect(self._on_calibrated)
        self._calibrator.show()

    def _on_calibrated(self, phys: PixelRect, ratio: list[float] | None, _league_rect) -> None:
        if ratio is not None:
            self.cfg.capture_mode = "game_window"
            self.cfg.band_ratio = ratio
        else:
            self.cfg.capture_mode = "screen_absolute"
            self.cfg.band_rect_abs = [phys.x, phys.y, phys.w, phys.h]
        self.cfg.save()
        self.worker.update_config(self.cfg)
        self._refresh_region_label()
        self._set_status("选卡横带区域已校准并保存")

    def _reset_region(self) -> None:
        self.cfg.capture_mode = "game_window"
        self.cfg.reset_default_region()
        self.cfg.save()
        self.worker.update_config(self.cfg)
        self._refresh_region_label()
        self._set_status("已恢复默认 16:9 横带区域")

    def _toggle_preview(self) -> None:
        if self._preview_active:
            self._preview_active = False
            self.overlay.hide()
            return

        self._preview_active = True
        samples = [a for a in self.db.all_augments() if a.get("has_stats")]
        set_sample = next(
            (a for a in samples if a.get("name") in ("暴击飞弹", "小丑学院", "魔法飞弹")),
            None,
        )
        others = [a for a in samples if a is not set_sample]
        picked = ([set_sample] if set_sample else []) + random.sample(others, k=min(3, len(others)))
        hid = self.cfg.manual_hero_id or "1"
        sel_ids = self.worker.get_selected_augments()
        if not sel_ids:
            magic_missile = next((str(a["id"]) for a in samples if a.get("name") == "魔法飞弹"), "")
            preview_sel = [magic_missile] if magic_missile else []
        else:
            preview_sel = sel_ids

        fake_matches = [
            MatchedCard(
                augment=aug,
                confidence=100.0,
                method="preview",
                ocr_text=aug["name"],
                bbox=(i * 220, 40, 180, 40),
            )
            for i, aug in enumerate(picked)
        ]
        scored = score_matched_cards(
            fake_matches,
            self.db,
            hero_id=hid,
            live_state=self._live_state,
            selected_aug_ids=preview_sel,
        )
        sel_names = [
            self.db.get_augment(x)["name"]
            for x in preview_sel
            if self.db.get_augment(x)
        ]
        self.overlay.show_cards(
            scored,
            hero_label="预览示例",
            selected_names=sel_names,
            is_preview=True,
        )

    def _on_lock_toggled(self, checked: bool) -> None:
        self.cfg.overlay_locked = checked
        self.cfg.save()
        self.overlay.set_locked(checked)
        if not checked and self.overlay.isHidden():
            self._toggle_preview()

    def _toggle_overlay_visibility(self) -> None:
        if self.overlay.isVisible():
            self._preview_active = False
            self.overlay.hide()
        else:
            self._toggle_preview()

    def _on_overlay_moved(self, x: int, y: int) -> None:
        self.cfg.overlay_x = x
        self.cfg.overlay_y = y
        self.cfg.save()

    def _on_opacity_changed(self, value: int) -> None:
        self._op_val_lbl.setText(f"{value}%")
        self.cfg.overlay_opacity = round(value / 100.0, 2)
        self.cfg.save()
        self.overlay.setWindowOpacity(self.cfg.overlay_opacity)

    def _ensure_diagnostics(self) -> DiagnosticsDialog:
        if self._diag_dialog is None:
            self._diag_dialog = DiagnosticsDialog(
                self.cfg,
                self.db,
                self.ocr,
                self.matcher,
                lambda: self.cfg.manual_hero_id
                or (self._live_state.active_hero_id if self.cfg.enable_live_client_2999 else ""),
                self.worker.get_selected_augments,
                self,
            )
        return self._diag_dialog

    def _open_diagnostics(self) -> None:
        diag = self._ensure_diagnostics()
        diag.show()
        diag.raise_()
        diag.run_live_diagnosis()

    def _on_cards_detected(self, cards: list[ScoredCard], live_state: LiveGameState) -> None:
        self._preview_active = False
        hid = self.cfg.manual_hero_id or (
            live_state.active_hero_id if self.cfg.enable_live_client_2999 else ""
        )
        hero = self.db.get_hero(hid) if hid else None
        hero_label = f"{hero['name']} · {hero['title']}" if hero else "通用推荐"
        sel_names = [
            self.db.get_augment(x)["name"]
            for x in self.worker.get_selected_augments()
            if self.db.get_augment(x)
        ]
        self.overlay.show_cards(
            cards,
            hero_label=hero_label,
            live_state=live_state,
            selected_names=sel_names,
        )
        names = " / ".join(c.name for c in cards)
        self._set_status(f"识别到 {len(cards)} 张海克斯：{names}")

    def _on_cards_cleared(self) -> None:
        if not self._preview_active:
            self.overlay.hide()
            self._set_status("选卡结束，浮窗已自动收起（等待下一轮…）")

    def _on_live_state(self, st: LiveGameState) -> None:
        self._live_state = st
        self._live_lbl.setText(f"对局接口：{st.status_text}")

    def _on_manual_snapshot(self, snap: DiagnosticSnapshot) -> None:
        if self._diag_dialog is not None and self._diag_dialog.isVisible():
            self._diag_dialog.display_snapshot(snap)

    def _start_sync(self, silent_check: bool) -> None:
        if self._sync_thread and self._sync_thread.isRunning():
            return
        self._btn_sync.setEnabled(False)
        only_seq = self.db.seq if silent_check else None
        self._sync_thread = DataSyncThread(only_if_newer_seq=only_seq)
        if not silent_check:
            self._sync_thread.progress.connect(self._set_status)
        self._sync_thread.finished_ok.connect(lambda msg: self._on_sync_done(msg, silent_check))
        self._sync_thread.failed.connect(lambda err: self._on_sync_fail(err, silent_check))
        self._sync_thread.start()

    def _on_sync_done(self, msg: str, silent: bool) -> None:
        self._btn_sync.setEnabled(True)
        self.db.reload()
        self.matcher.rebuild_index()
        self._populate_heroes()
        self._populate_augments_combo()
        self._refresh_db_label()
        if not silent or "已同步" in msg:
            self._set_status(msg)

    def _on_sync_fail(self, err: str, silent: bool) -> None:
        self._btn_sync.setEnabled(True)
        if not silent:
            QMessageBox.warning(
                self,
                "数据同步失败",
                f"网络拉取失败，将继续使用本地离线词库：\n{err}",
            )
            self._set_status("同步失败，已保持本地词库")

    def _setup_tray(self) -> None:
        self._tray = QSystemTrayIcon(_build_hextech_icon(), self)
        menu = QMenu()
        act_show = QAction("显示主界面", self)
        act_show.triggered.connect(self.showNormal)
        act_quit = QAction("退出助手", self)
        act_quit.triggered.connect(self._quit_app)
        menu.addAction(act_show)
        menu.addAction(act_quit)
        self._tray.setContextMenu(menu)
        self._tray.activated.connect(
            lambda reason: self.showNormal()
            if reason == QSystemTrayIcon.ActivationReason.DoubleClick
            else None
        )
        self._tray.show()

    def _register_hotkeys(self) -> None:
        user32.RegisterHotKey(None, HOTKEY_SCAN_F8, 0, VK_F8)
        user32.RegisterHotKey(None, HOTKEY_TOGGLE_F9, 0, VK_F9)
        self._hotkey_filter = _HotkeyFilter(
            self._trigger_manual_scan,
            self._toggle_overlay_visibility,
        )
        app = QApplication.instance()
        if app:
            app.installNativeEventFilter(self._hotkey_filter)

    def _quit_app(self) -> None:
        user32.UnregisterHotKey(None, HOTKEY_SCAN_F8)
        user32.UnregisterHotKey(None, HOTKEY_TOGGLE_F9)
        self.worker.stop()
        self.overlay.close()
        self._tray.hide()
        QApplication.quit()

    def closeEvent(self, event) -> None:
        if self._tray.isVisible():
            event.ignore()
            self.hide()
            self._tray.showMessage(
                "海克斯大乱斗助手",
                "已最小化到系统托盘继续后台识卡（右键托盘图标可退出）",
                QSystemTrayIcon.MessageIcon.Information,
                2000,
            )
        else:
            self._quit_app()
