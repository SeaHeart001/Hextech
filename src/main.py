"""Application entrypoint with Per-Monitor DPI v2 init and --self-test verification."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from PySide6.QtWidgets import QApplication

from src.config import AppConfig
from src.database import Database
from src.matcher import AugmentMatcher
from src.ocr_engine import WindowsOcrEngine
from src.scoring import score_matched_cards
from src.screen_capture import enable_dpi_awareness
from src.ui.main_window import MainWindow


def _run_self_test() -> int:
    """In-process frozen/dev verification of bundle, WinRT OCR, 4-card matching & scoring."""
    db = Database()
    ocr = WindowsOcrEngine()
    matcher = AugmentMatcher(db)

    # Render a 4-card dark Hextech strip with bright Chinese titles
    img = Image.new("RGB", (1600, 260), (12, 22, 40))
    draw = ImageDraw.Draw(img)
    font_path = r"C:\Windows\Fonts\msyhbd.ttc"
    if not Path(font_path).exists():
        font_path = r"C:\Windows\Fonts\simhei.ttf"
    font = ImageFont.truetype(font_path, 34)

    expected = ["物理转魔法", "珠光护手", "歌利亚巨人", "尖端发明家"]
    xs = [60, 440, 820, 1200]
    for x, title in zip(xs, expected):
        draw.rectangle([x - 20, 30, x + 310, 210], fill=(18, 34, 60), outline=(200, 170, 110), width=2)
        draw.text((x + 20, 95), title, fill=(248, 228, 175), font=font)

    ocr_res = ocr.recognize(img)
    matches = matcher.match_segments(ocr_res.segments, img.width)
    # Pick Annie ("1") or first available hero for scoring check
    hero_id = "1" if db.get_hero("1") else next(iter(db.heroes.keys()), "")
    scored = score_matched_cards(matches, db, hero_id=hero_id)

    # Also verify official Augment Set + hero_aug_items synergy
    magic_missile = next((a for a in db.all_augments() if a.get("name") == "魔法飞弹"), None)
    crit_missile = next((a for a in db.all_augments() if a.get("name") == "暴击飞弹"), None)
    set_ok = False
    if magic_missile and crit_missile:
        from src.matcher import MatchedCard

        syn_cards = score_matched_cards(
            [MatchedCard(crit_missile, 100.0, "test", "暴击飞弹", (100, 50, 180, 40))],
            db,
            hero_id=hero_id,
            selected_aug_ids=[str(magic_missile["id"])],
        )
        set_ok = bool(syn_cards and syn_cards[0].set_activated and "神龙烈焰" in syn_cards[0].set_note)

    matched_names = [c.name for c in scored]
    ok = (
        len(db.augments) >= 300
        and len(db.heroes) >= 170
        and len(db.hero_aug_items) >= 160
        and ocr.available
        and matched_names == expected
        and any(c.recommended for c in scored)
        and set_ok
    )

    summary = {
        "ok": ok,
        "patch": db.patch,
        "seq": db.seq,
        "augments_count": len(db.augments),
        "heroes_count": len(db.heroes),
        "hero_aug_items_count": len(db.hero_aug_items),
        "set_synergy_ok": set_ok,
        "ocr_available": ocr.available,
        "ocr_elapsed_ms": ocr_res.elapsed_ms,
        "expected": expected,
        "matched": matched_names,
        "scores": [{"name": c.name, "tier": c.tier, "score": c.score, "rec": c.recommended} for c in scored],
    }

    out_path = Path(os.environ.get("TEMP", ".")) / "hextech_aram_selftest.json"
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if ok else 1


def main() -> int:
    enable_dpi_awareness()
    if "--self-test" in sys.argv:
        return _run_self_test()

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    cfg = AppConfig.load()
    db = Database()
    ocr = WindowsOcrEngine()

    win = MainWindow(cfg, db, ocr)
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
