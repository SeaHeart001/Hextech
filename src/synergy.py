"""Official Hextech ARAM Augment Sets & data-driven item-build route synergy."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.database import Database
from src.matcher import normalize_cn
from src.paths import get_user_data_dir


@dataclass(frozen=True)
class AugmentSetDef:
    name: str
    thresholds: list[int]
    effect: str
    members: list[str]


DEFAULT_AUGMENT_SETS: list[AugmentSetDef] = [
    AugmentSetDef(
        name="俯冲炸弹",
        thresholds=[2],
        effect="减少复活时间",
        members=["小丑学院", "最终都市列车", "自我毁灭", "俯冲轰炸"],
    ),
    AugmentSetDef(
        name="神龙烈焰",
        thresholds=[2, 3, 4],
        effect="爆竹额外弹跳+50%伤害",
        members=["连拨击锤", "魔法飞弹", "暴击飞弹", "点亮他们！", "台风", "双生火焰"],
    ),
    AugmentSetDef(
        name="掷骰狂人",
        thresholds=[2, 3, 4],
        effect="小兵几率掉落属性锻造器",
        members=[
            "质变：混沌",
            "质变：棱彩阶",
            "质变：黄金阶",
            "质变：白银阶",
            "潘多拉的魔盒",
            "属性！",
            "属性叠属性！",
            "属性叠属性叠属性！",
        ],
    ),
    AugmentSetDef(
        name="叠角龙",
        thresholds=[2, 3, 4],
        effect="叠层获得额外100%~200%层数",
        members=[
            "无限循环往复",
            "物法皆修",
            "踢踏舞",
            "坦克引擎",
            "吞噬灵魂",
            "钢化你心",
            "任务：钢化你心",
            "超凡邪恶",
            "缩小引擎",
            "升级：狂妄",
            "扇巴掌",
        ],
    ),
    AugmentSetDef(
        name="完全自动化",
        thresholds=[2, 3],
        effect="缩短自动施放CD/吃技能急速",
        members=["量子计算", "舞会女王", "回力OK镖", "冰霜 幽灵", "完全自动化"],
    ),
    AugmentSetDef(
        name="下雪天",
        thresholds=[2, 3],
        effect="雪球巨额急速与额外伤害",
        members=["升级：雪球", "史上最大雪球", "神圣雪球", "雪球大战！", "雪球扭蛋机"],
    ),
    AugmentSetDef(
        name="喂呜喂呜",
        thresholds=[2, 3],
        effect="朝友军加速并大幅提升治疗护盾",
        members=[
            "风语者的祝福",
            "会心治疗",
            "我们的治疗",
            "激光治疗",
            "自然即是治愈",
            "强力护盾",
            "加固护盾",
            "升级：米凯尔的祝福",
        ],
    ),
    AugmentSetDef(
        name="金币雨",
        thresholds=[2, 3, 4],
        effect="大幅提升击杀与符文金币获取",
        members=["先攻", "黄金矿工", "贪欲束缚", "金钱雨", "金币雨"],
    ),
]


@dataclass
class SynergyInfo:
    set_note: str = ""
    set_activated: bool = False
    build_note: str = ""
    build_positive: bool | None = None  # True=aligned, False=divergent, None=neutral
    bonus: int = 0
    core_item_names: list[str] = field(default_factory=list)


def load_augment_sets(custom_path: Path | None = None) -> list[AugmentSetDef]:
    sets_by_name: dict[str, AugmentSetDef] = {s.name: s for s in DEFAULT_AUGMENT_SETS}
    target = custom_path or (get_user_data_dir() / "custom_sets.json")
    if target.exists():
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                for item in raw:
                    name = str(item.get("name", "")).strip()
                    members = [str(m).strip() for m in (item.get("members") or []) if m]
                    if name and members:
                        sets_by_name[name] = AugmentSetDef(
                            name=name,
                            thresholds=[int(t) for t in (item.get("thresholds") or [2])],
                            effect=str(item.get("effect", "")),
                            members=members,
                        )
        except Exception:
            pass
    return list(sets_by_name.values())


def _items_profile(item_ids: list[str], db: Database) -> tuple[float, float, float]:
    """Return (ad_weight, ap_weight, tank_weight) summed across item IDs."""
    ad_w = 0.0
    ap_w = 0.0
    tank_w = 0.0
    for iid in item_ids:
        st = db.get_item_stats(iid)
        if not st:
            continue
        ad_w += float(st.get("ad", 0.0)) / 35.0 + float(st.get("crit", 0.0)) * 1.2
        ap_w += float(st.get("ap", 0.0)) / 55.0
        tank_w += (
            float(st.get("armor", 0.0)) / 35.0
            + float(st.get("mr", 0.0)) / 35.0
            + float(st.get("hp", 0.0)) / 350.0
        )
    return ad_w, ap_w, tank_w


def _dominant_axis(ad_w: float, ap_w: float) -> str:
    if ad_w >= 1.2 and ad_w > ap_w * 1.8:
        return "AD"
    if ap_w >= 1.2 and ap_w > ad_w * 1.8:
        return "AP"
    return ""


def evaluate_synergy(
    aug: dict[str, Any],
    db: Database,
    hero_id: str = "",
    selected_aug_ids: list[str] | None = None,
    active_items: list[str] | None = None,
    sets_list: list[AugmentSetDef] | None = None,
) -> SynergyInfo:
    """Evaluate official Augment Set progress & data-driven item-build synergy."""
    aug_id = str(aug.get("id", ""))
    aug_norm = normalize_cn(str(aug.get("name", "")))
    selected_ids = [str(x) for x in (selected_aug_ids or []) if str(x)]
    owned_items = [str(x) for x in (active_items or []) if str(x)]

    all_sets = sets_list if sets_list is not None else load_augment_sets()

    # Layer 1: Official Augment Sets
    set_bonus = 0
    set_note = ""
    set_activated = False

    selected_norms: dict[str, str] = {}
    for sid in selected_ids:
        saug = db.get_augment(sid)
        if saug:
            selected_norms[sid] = normalize_cn(str(saug.get("name", "")))

    for sdef in all_sets:
        member_norms = {normalize_cn(m) for m in sdef.members}
        if aug_norm not in member_norms:
            continue
        have_count = sum(1 for sid, sn in selected_norms.items() if sid != aug_id and sn in member_norms)
        next_count = have_count + 1
        if next_count in sdef.thresholds:
            set_bonus = 6
            set_activated = True
            set_note = f"凑齐[{sdef.name}]{next_count}件套（{sdef.effect}）"
        elif have_count >= 1:
            next_th = next((t for t in sorted(sdef.thresholds) if t > next_count), sdef.thresholds[-1])
            set_bonus = 2
            set_note = f"[{sdef.name}]套装进度 {next_count}/{next_th}"
        else:
            set_note = f"[{sdef.name}]套装组件"
        break

    # Layer 2: Objective Item-Build Synergy from hero_augment_items + active_items
    cand_items = db.get_hero_augment_items(hero_id, aug_id) if hero_id else []
    core_item_names = [
        name for iid in cand_items[:3] if (name := db.get_item_name(iid))
    ]

    build_bonus = 0
    build_note = ""
    build_positive: bool | None = None

    if cand_items:
        cand_set = set(cand_items)
        cand_ad, cand_ap, _ = _items_profile(cand_items, db)
        cand_axis = _dominant_axis(cand_ad, cand_ap)

        # 2a. Compare against player's current owned items from 2999
        if owned_items:
            shared_owned = cand_set & set(owned_items)
            if shared_owned:
                build_bonus += 3
                build_note = "契合当前已出装备"
                build_positive = True
            else:
                own_ad, own_ap, _ = _items_profile(owned_items, db)
                own_axis = _dominant_axis(own_ad, own_ap)
                if cand_axis and own_axis and cand_axis != own_axis:
                    build_bonus -= 2
                    build_note = "与当前出装路线分歧"
                    build_positive = False

        # 2b. Compare against previously selected augments' core items for the same hero
        if selected_ids and hero_id:
            max_shared = 0
            max_jaccard = 0.0
            any_opposite = False
            for sid in selected_ids:
                if sid == aug_id:
                    continue
                s_items = db.get_hero_augment_items(hero_id, sid)
                if not s_items:
                    continue
                s_set = set(s_items)
                inter = len(cand_set & s_set)
                union = len(cand_set | s_set)
                max_shared = max(max_shared, inter)
                if union > 0:
                    max_jaccard = max(max_jaccard, inter / union)
                s_ad, s_ap, _ = _items_profile(s_items, db)
                s_axis = _dominant_axis(s_ad, s_ap)
                if cand_axis and s_axis and cand_axis != s_axis and inter == 0:
                    any_opposite = True

            if max_shared >= 2 or max_jaccard >= 0.35:
                if build_bonus < 3:
                    build_bonus = max(build_bonus, 3)
                if not build_note:
                    build_note = "与已选海克斯出装高度同向"
                    build_positive = True
            elif any_opposite and not build_note:
                build_bonus = min(build_bonus, -2)
                build_note = "与已选流派装备分歧"
                build_positive = False

    total_bonus = max(-4, min(9, set_bonus + build_bonus))
    return SynergyInfo(
        set_note=set_note,
        set_activated=set_activated,
        build_note=build_note,
        build_positive=build_positive,
        bonus=total_bonus,
        core_item_names=core_item_names,
    )
