"""Comprehensive unit & end-to-end WinRT OCR tests for Hextech ARAM Helper CN."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from src.config import DEFAULT_BAND_RATIO, AppConfig
from src.database import Database
from src.live_client import LiveGameState, parse_live_game_data
from src.matcher import AugmentMatcher, MatchedCard
from src.monitor import MonitorStateMachine, infer_picked_card, is_valid_auto_detection
from src.ocr_engine import OcrSegment, WindowsOcrEngine
from src.scoring import score_matched_cards
from src.screen_capture import PixelRect, ratio_from_physical_rect
from src.synergy import evaluate_synergy


def _render_mock_selection_screen(titles: list[str], two_line: bool = False) -> Image.Image:
    """Render a realistic 1920x1080 dark Hextech selection screen with glowing Chinese titles."""
    w, h = 1920, 1080
    img = Image.new("RGB", (w, h), (10, 18, 30))
    draw = ImageDraw.Draw(img)

    # Top fake HUD noise (should NOT be inside the cropped band or confuse matcher)
    font_path = r"C:\Windows\Fonts\msyhbd.ttc"
    if not Path(font_path).exists():
        font_path = r"C:\Windows\Fonts\simhei.ttf"
    hud_font = ImageFont.truetype(font_path, 22)
    title_font = ImageFont.truetype(font_path, 34)
    desc_font = ImageFont.truetype(font_path, 19)

    draw.text((20, 16), "击杀 12 / 死亡 3 / 助攻 18", fill=(200, 210, 225), font=hud_font)
    draw.text((760, 140), "选择一个强化符文", fill=(230, 210, 160), font=ImageFont.truetype(font_path, 38))

    n = len(titles)
    card_w = 320
    gap = 48 if n >= 4 else 80
    total_w = n * card_w + (n - 1) * gap
    start_x = (w - total_w) // 2
    top_y = 290

    # Render glowing title layer
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)

    for idx, t in enumerate(titles):
        cx1 = start_x + idx * (card_w + gap)
        cx2 = cx1 + card_w
        draw.rounded_rectangle(
            [cx1, top_y, cx2, top_y + 420],
            radius=12,
            fill=(16, 28, 48),
            outline=(195, 162, 98),
            width=3,
        )
        # Draw soft golden/cyan glow behind title
        if two_line and len(t) >= 4:
            mid = len(t) // 2
            line1, line2 = t[:mid], t[mid:]
            gdraw.text((cx1 + 68, top_y + 72), line1, fill=(90, 210, 255, 180), font=title_font)
            gdraw.text((cx1 + 68, top_y + 114), line2, fill=(90, 210, 255, 180), font=title_font)
        else:
            gdraw.text((cx1 + 44, top_y + 92), t, fill=(255, 220, 130, 180), font=title_font)

        draw.text((cx1 + 36, top_y + 210), "获得强化效果加成", fill=(150, 168, 190), font=desc_font)

    glow = glow.filter(ImageFilter.GaussianBlur(radius=3))
    img = Image.alpha_composite(img.convert("RGBA"), glow).convert("RGB")
    draw = ImageDraw.Draw(img)

    for idx, t in enumerate(titles):
        cx1 = start_x + idx * (card_w + gap)
        if two_line and len(t) >= 4:
            mid = len(t) // 2
            draw.text((cx1 + 68, top_y + 72), t[:mid], fill=(246, 234, 196), font=title_font)
            draw.text((cx1 + 68, top_y + 114), t[mid:], fill=(246, 234, 196), font=title_font)
        else:
            draw.text((cx1 + 44, top_y + 92), t, fill=(246, 234, 196), font=title_font)

    return img


def _crop_default_band(full_img: Image.Image) -> Image.Image:
    rx, ry, rw, rh = DEFAULT_BAND_RATIO
    x1 = int(round(rx * full_img.width))
    y1 = int(round(ry * full_img.height))
    x2 = int(round((rx + rw) * full_img.width))
    y2 = int(round((ry + rh) * full_img.height))
    return full_img.crop((x1, y1, x2, y2))


@pytest.fixture(scope="module")
def db() -> Database:
    return Database()


@pytest.fixture(scope="module")
def ocr() -> WindowsOcrEngine:
    eng = WindowsOcrEngine()
    assert eng.available, f"Windows zh-Hans-CN OCR unavailable: {eng._init_error}"
    return eng


def test_bundle_integrity(db: Database) -> None:
    assert len(db.augments) >= 350
    assert len(db.heroes) >= 170
    assert len(db.hero_aug_items) >= 160
    assert db.patch
    assert "CC BY-NC 4.0" in db.attribution
    names = {a["name"] for a in db.all_augments()}
    assert "物理转魔法" in names
    assert "珠光护手" in names
    assert "歌利亚巨人" in names


def test_dpi_ratio_conversion() -> None:
    league = PixelRect(x=160, y=90, w=1600, h=900)
    band = PixelRect(x=256, y=306, w=1408, h=270)
    ratio = ratio_from_physical_rect(band, league)
    assert ratio == [0.06, 0.24, 0.88, 0.3]


def test_e2e_winrt_ocr_three_cards(db: Database, ocr: WindowsOcrEngine) -> None:
    expected = ["物理转魔法", "珠光护手", "歌利亚巨人"]
    screen = _render_mock_selection_screen(expected)
    band = _crop_default_band(screen)

    ocr_res = ocr.recognize(band)
    matcher = AugmentMatcher(db)
    matches = matcher.match_segments(ocr_res.segments, band.width)
    assert [m.augment["name"] for m in matches] == expected

    scored = score_matched_cards(matches, db, hero_id="1")
    assert len(scored) == 3
    assert sum(1 for c in scored if c.recommended) == 1


def test_e2e_winrt_ocr_four_cards_and_wrapped(db: Database, ocr: WindowsOcrEngine) -> None:
    expected = ["物理转魔法", "珠光护手", "歌利亚巨人", "尖端发明家"]
    screen = _render_mock_selection_screen(expected, two_line=True)
    band = _crop_default_band(screen)

    ocr_res = ocr.recognize(band)
    matcher = AugmentMatcher(db)
    matches = matcher.match_segments(ocr_res.segments, band.width)
    assert [m.augment["name"] for m in matches] == expected

    scored = score_matched_cards(matches, db, hero_id="1")
    assert len(scored) == 4
    assert sum(1 for c in scored if c.recommended) == 1


def test_fuzzy_alias_and_noise_rejection(db: Database, tmp_path: Path) -> None:
    alias_file = tmp_path / "custom_aliases.json"
    alias_file.write_text(json.dumps({"错别字卡": "物理转魔法"}, ensure_ascii=False), encoding="utf-8")
    matcher = AugmentMatcher(db, alias_path=alias_file)

    segs = [
        OcrSegment("物 理 转 魔 洁", 60, 40, 180, 36),  # 1-char OCR typo
        OcrSegment("错别字卡", 400, 40, 150, 36),          # custom alias
        OcrSegment("击杀12死亡3助攻18推塔", 700, 10, 260, 30),  # HUD noise
    ]
    hits = matcher.match_segments(segs, crop_width=1200)
    # Note: both map to 物理转魔法 so deduplicated to 1 match; test separate alias too
    assert len(hits) == 1
    assert hits[0].augment["name"] == "物理转魔法"

    # Unrelated noise alone yields empty
    noise_only = matcher.match_segments(
        [OcrSegment("按TAB查看战绩面板", 100, 20, 240, 30)],
        crop_width=1200,
    )
    assert noise_only == []


def test_live_client_parsing_and_context_scoring(db: Database) -> None:
    payload = {
        "activePlayer": {"summonerName": "Player1", "riotId": "Player1#CN1"},
        "gameData": {"gameMode": "KIWI"},
        "allPlayers": [
            {
                "summonerName": "Player1",
                "riotId": "Player1#CN1",
                "team": "ORDER",
                "championName": "安妮",
                "rawChampionName": "game_character_displayname_Annie",
                "items": [],
                "scores": {"kills": 3, "deaths": 1},
            },
            {
                "summonerName": "E1",
                "team": "CHAOS",
                "rawChampionName": "game_character_displayname_Lux",
                "items": [{"itemID": 3089}],  # Rabadon's Deathcap
                "scores": {"kills": 8, "deaths": 2},
            },
            {
                "summonerName": "E2",
                "team": "CHAOS",
                "rawChampionName": "game_character_displayname_Xerath",
                "items": [{"itemID": 3089}],
                "scores": {"kills": 4, "deaths": 3},
            },
        ],
    }
    st = parse_live_game_data(payload, db)
    assert st.connected and st.in_game
    assert st.active_hero_id == "1"
    assert st.ap_ratio > 0.62
    assert any("拉克丝" in f for f in st.fed_enemies)


def test_monitor_state_machine_consecutive_rounds_and_reroll(db: Database) -> None:
    sm = MonitorStateMachine(settle_delay_s=0.35, max_settle_s=0.90, follow_up_s=0.50)
    matcher = AugmentMatcher(db)

    blank = Image.new("RGB", (1200, 240), (12, 20, 35))
    round1_titles = ["物理转魔法", "珠光护手", "歌利亚巨人"]
    round2_titles = ["物理转魔法", "珠光护手", "歌利亚巨人", "尖端发明家"]

    round1_band = _crop_default_band(_render_mock_selection_screen(round1_titles))
    round2_band = _crop_default_band(_render_mock_selection_screen(round2_titles))

    # Map synthetic frames directly to deterministic scan_fn for fast state-machine verification
    frame_map = {
        id(blank): [],
        id(round1_band): score_matched_cards(
            matcher.match_segments(
                [OcrSegment(t, 100 + i * 320, 50, 160, 36) for i, t in enumerate(round1_titles)],
                1200,
            ),
            db,
        ),
        id(round2_band): score_matched_cards(
            matcher.match_segments(
                [OcrSegment(t, 60 + i * 260, 50, 160, 36) for i, t in enumerate(round2_titles)],
                1200,
            ),
            db,
        ),
    }
    scan = lambda im: frame_map[id(im)]

    # 1. Idle blank frame
    ev, _ = sm.step(blank, 0.0, scan)
    assert ev == "noop" and sm.state == "IDLE"

    # 2. Round 1 appears (animation transition -> settling -> stable 0.35s)
    ev, _ = sm.step(round1_band, 0.25, scan)
    assert ev == "noop" and sm.state == "SETTLING"
    ev, _ = sm.step(round1_band, 0.35, scan)
    assert ev == "noop"
    ev, cards1 = sm.step(round1_band, 0.75, scan)
    assert ev == "detected" and cards1 is not None and len(cards1) == 3
    assert sm.state == "ACTIVE"

    # 3. Back-to-back consecutive round 2 (4 cards!) replaces round 1 seamlessly
    ev, _ = sm.step(round2_band, 1.50, scan)
    assert ev == "noop" and sm.state == "SETTLING"
    ev, _ = sm.step(round2_band, 1.60, scan)
    assert ev == "noop"
    ev, cards2 = sm.step(round2_band, 2.00, scan)
    assert ev == "detected" and cards2 is not None and len(cards2) == 4
    assert sm.state == "ACTIVE"

    # 4. Selection ends -> blank returns -> cleared after confirmation retry
    ev, _ = sm.step(blank, 3.00, scan)
    assert ev == "noop" and sm.state == "SETTLING"
    ev, _ = sm.step(blank, 3.10, scan)
    ev, _ = sm.step(blank, 3.50, scan)  # first scan -> empty -> retry scheduled
    assert ev == "noop"
    ev, _ = sm.step(blank, 3.90, scan)  # retry -> empty -> cleared
    assert ev == "cleared" and sm.state == "IDLE"


def test_official_augment_set_and_item_synergy(db: Database) -> None:
    by_name = {a["name"]: a for a in db.all_augments()}
    magic_missile = by_name["魔法飞弹"]
    crit_missile = by_name["暴击飞弹"]

    # Selecting 魔法飞弹 -> 暴击飞弹 activates 神龙烈焰 2-piece set
    syn = evaluate_synergy(
        aug=crit_missile,
        db=db,
        hero_id="1",
        selected_aug_ids=[str(magic_missile["id"])],
        active_items=[],
    )
    assert syn.set_activated is True
    assert "神龙烈焰" in syn.set_note
    assert syn.bonus >= 6

    # Objective item-build route alignment: Annie ("1") + owned AP item in hero_aug_items
    annie_augs = db.hero_aug_items.get("1", {})
    assert annie_augs
    sample_aid, core_ids = next(iter(annie_augs.items()))
    sample_aug = db.get_augment(sample_aid)
    assert sample_aug is not None and core_ids
    syn_item = evaluate_synergy(
        aug=sample_aug,
        db=db,
        hero_id="1",
        selected_aug_ids=[],
        active_items=[core_ids[0]],
    )
    assert syn_item.build_positive is True
    assert "契合" in syn_item.build_note
    assert len(syn_item.core_item_names) >= 1


def test_infer_picked_card_cursor_tracking(db: Database) -> None:
    band = PixelRect(x=100, y=260, w=1600, h=300)
    augs = [a for a in db.all_augments() if a.get("has_stats")][:3]
    matches = [
        MatchedCard(aug, 100.0, "exact", aug["name"], (150 + i * 500, 60, 200, 40))
        for i, aug in enumerate(augs)
    ]
    cards = score_matched_cards(matches, db)

    # Cursor near middle card (rel_x ~ 750 -> phys x ~ 850)
    picked = infer_picked_card(cards, band, (845, 420))
    assert picked is not None and picked.aug_id == cards[1].aug_id

    # Cursor far outside card area returns None
    assert infer_picked_card(cards, band, (20, 20)) is None


def test_no_404_placeholder_and_strict_auto_gate(db: Database) -> None:
    assert "404" not in db.augments
    assert all("404" not in a["name"] and "未找到" not in a["name"] for a in db.all_augments())

    matcher = AugmentMatcher(db)
    # Generic UI phrases like "强化符文" must NOT falsely match long placeholder names
    assert matcher.match_segments([OcrSegment("强化符文", 100, 40, 120, 32)], crop_width=1200) == []
    assert matcher.match_segments([OcrSegment("选择一个强化符文", 100, 40, 220, 32)], crop_width=1200) == []

    # Auto-popup gate: reject single weak/inactive/2-char hit, accept 2+ or strong 3+ char active hit
    augs = [a for a in db.all_augments() if a.get("has_stats") and len(a["name"]) >= 4][:2]
    c_active = score_matched_cards(
        [MatchedCard(augs[0], 100.0, "exact", augs[0]["name"], (100, 50, 180, 40))], db
    )
    assert is_valid_auto_detection(c_active) is True

    c_weak = score_matched_cards(
        [MatchedCard(augs[0], 78.0, "fuzzy", augs[0]["name"], (100, 50, 180, 40))], db
    )
    assert is_valid_auto_detection(c_weak) is False

    two_char = next(a for a in db.all_augments() if len(a["name"]) == 2 and a.get("has_stats"))
    c_two = score_matched_cards(
        [MatchedCard(two_char, 100.0, "exact", two_char["name"], (100, 50, 100, 40))], db
    )
    assert is_valid_auto_detection(c_two) is False

    c_pair = score_matched_cards(
        [
            MatchedCard(augs[0], 85.0, "fuzzy", augs[0]["name"], (100, 50, 180, 40)),
            MatchedCard(augs[1], 85.0, "fuzzy", augs[1]["name"], (500, 50, 180, 40)),
        ],
        db,
    )
    assert is_valid_auto_detection(c_pair) is True


def test_hextech_ui_smoke(db: Database, ocr: WindowsOcrEngine) -> None:
    from PySide6.QtWidgets import QApplication
    from src.ui.main_window import MainWindow
    from src.ui.overlay_window import OverlayWindow

    app = QApplication.instance() or QApplication([])
    cfg = AppConfig(auto_start_monitoring=False, auto_check_updates=False)
    win = MainWindow(cfg, db, ocr)
    assert win.windowTitle().startswith("海克斯大乱斗助手")

    augs = [a for a in db.all_augments() if a.get("has_stats")][:6]
    win._on_selected_augments_changed([str(a["id"]) for a in augs])
    assert len(win._slot_boxes) == 6
    assert "(6)" in win._sel_title_lbl.text()

    matches = [
        MatchedCard(a, 100.0, "exact", a["name"], (100 + i * 220, 40, 180, 40))
        for i, a in enumerate(augs[:4])
    ]
    cards = score_matched_cards(matches, db, hero_id="1")

    ov = OverlayWindow()
    ov.show_cards(cards[:3], hero_label="安妮", selected_names=[a["name"] for a in augs], is_preview=True)
    assert "(6)" in ov._footer_lbl.text()
    ov.show_cards(cards, hero_label="安妮", selected_names=[a["name"] for a in augs], is_preview=True)
    ov.hide()
    win._tray.hide()
    win.close()
    ov.close()
    app.processEvents()
