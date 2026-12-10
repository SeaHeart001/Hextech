"""Hextech dark-gold styling constants and Qt stylesheet."""

from __future__ import annotations

TIER_COLORS = {
    "OP": ("#FFF5FF", "#C026D3"),
    "S": ("#FFFBEB", "#C9891D"),
    "A": ("#E0F2FE", "#0284C7"),
    "B": ("#E2E8F0", "#2C5670"),
    "C": ("#CBD5E1", "#1E293B"),
    "NEW": ("#CCFBF1", "#0F766E"),
}

TIER_PILL_STYLES = {
    "OP": "background-color: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #B8249E, stop:1 #E03A88); color: #FFF8FF; border: 1px solid #F5A3D8;",
    "S": "background-color: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #A16A14, stop:1 #D49A2A); color: #FFF8DC; border: 1px solid #F6D57A;",
    "A": "background-color: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #0E7490, stop:1 #0284C7); color: #E0F7FF; border: 1px solid #56CCF2;",
    "B": "background-color: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #23475E, stop:1 #31607D); color: #D5E8F5; border: 1px solid #5389A8;",
    "C": "background-color: #1B2535; color: #94A3B8; border: 1px solid #3B4B61;",
    "NEW": "background-color: #0F3E3B; color: #5EEAD4; border: 1px solid #2DD4BF;",
}

RARITY_COLORS = {
    "prismatic": "#D946EF",
    "gold": "#F59E0B",
    "silver": "#94A3B8",
}

RARITY_LABELS = {
    "prismatic": "棱彩",
    "gold": "黄金",
    "silver": "白银",
}

APP_STYLESHEET = """
QWidget {
    background-color: #08101C;
    color: #EAE2D0;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}
QDialog {
    background-color: #08101C;
}
QScrollArea {
    background: transparent;
    border: none;
}
QScrollBar:vertical {
    background: #08101C;
    width: 6px;
    margin: 2px 0px;
}
QScrollBar::handle:vertical {
    background: #5C4B2C;
    border-radius: 3px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: #C8AA6E;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QPushButton {
    background-color: #132136;
    color: #EAE0CC;
    border: 1px solid #6B5733;
    border-radius: 5px;
    padding: 6px 12px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #1C314E;
    border-color: #DFC078;
}
QPushButton:pressed {
    background-color: #0D1828;
}
QPushButton:disabled {
    color: #5C6D80;
    border-color: #243347;
    background-color: #0B1422;
}
QPushButton#PillBtn {
    background-color: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #1F3350, stop:0.5 #15243A, stop:1 #0F1B2C);
    color: #F2E8D4;
    border: 1px solid #A88B50;
    border-radius: 19px;
    padding: 8px 18px;
    min-height: 20px;
    font-size: 13px;
    font-weight: 600;
}
QPushButton#PillBtn:hover {
    background-color: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #294266, stop:1 #182940);
    border-color: #F2D58A;
    color: #FFF8E6;
}
QPushButton#GoldActionBtn {
    background-color: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #F3DC96, stop:0.48 #D1A954, stop:1 #A17D30);
    color: #171208;
    border: 1px solid #FBF0C9;
    border-radius: 4px;
    padding: 9px 22px;
    font-size: 14px;
    font-weight: 800;
}
QPushButton#GoldActionBtn:hover {
    background-color: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #FAE7A8, stop:0.5 #DDB660, stop:1 #B68F3C);
}
QPushButton#GoldStopBtn {
    background-color: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #942D34, stop:1 #5C181E);
    color: #FEF2F2;
    border: 1px solid #E68D8D;
    border-radius: 4px;
    padding: 9px 22px;
    font-size: 14px;
    font-weight: 800;
}
QPushButton#GoldStopBtn:hover {
    background-color: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #AA363E, stop:1 #701E25);
}
QPushButton#WinBtn {
    background: transparent;
    border: none;
    color: #93A3B8;
    font-size: 13px;
    font-weight: 700;
    padding: 3px 10px;
    border-radius: 3px;
}
QPushButton#WinBtn:hover {
    background-color: #1A2B42;
    color: #F0E6D2;
}
QPushButton#WinCloseBtn {
    background: transparent;
    border: none;
    color: #93A3B8;
    font-size: 13px;
    font-weight: 700;
    padding: 3px 10px;
    border-radius: 3px;
}
QPushButton#WinCloseBtn:hover {
    background-color: #991B1B;
    color: #FFFFFF;
}
QComboBox, QLineEdit {
    background-color: #091220;
    border: 1px solid #594B31;
    border-radius: 4px;
    padding: 5px 10px;
    color: #F0E6D2;
}
QComboBox:focus, QLineEdit:focus {
    border-color: #D8B76E;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background-color: #0C1626;
    color: #F0E6D2;
    selection-background-color: #1D3554;
    border: 1px solid #C8AA6E;
}
QSlider::groove:horizontal {
    height: 6px;
    background: #1B2B42;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    width: 14px;
    height: 14px;
    margin: -4px 0;
    border-radius: 7px;
    background: #D6B56A;
}
QLabel {
    background: transparent;
}
QLabel#MutedLabel {
    color: #8CA0B8;
    font-size: 12px;
}
"""
