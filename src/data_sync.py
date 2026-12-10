"""Sync and merge国服 ARAM: Mayhem stats + CommunityDragon + DataDragon into bundle.json."""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import requests

from src.paths import get_bundled_data_path, get_user_bundle_path

ARAMHEX_BASE = "https://raw.githubusercontent.com/czgreat/aramhex-data/main"
CDRAGON_CHERRY_URL = (
    "https://raw.communitydragon.org/latest/plugins/rcp-be-lol-game-data/"
    "global/zh_cn/v1/cherry-augments.json"
)
CDRAGON_ARENA_URL = "https://raw.communitydragon.org/latest/cdragon/arena/zh_cn.json"
DDRAGON_VERSIONS_URL = "https://ddragon.leagueoflegends.com/api/versions.json"

ATTRIBUTION = "数据来源：github.com/czgreat/aramhex-data (CC BY-NC 4.0) & CommunityDragon / DataDragon"

RARITY_MAP = {
    "kSilver": "silver",
    "silver": "silver",
    "0": "silver",
    "kGold": "gold",
    "gold": "gold",
    "1": "gold",
    "kPrismatic": "prismatic",
    "prismatic": "prismatic",
    "2": "prismatic",
}

DISPLAY_TAG_MAP = {
    "kGeneral": "通用",
    "kAD": "物理",
    "kAP": "法强",
    "kAttackSpeed": "攻速",
    "kCrit": "暴击",
    "kTank": "坦克",
    "kHealShield": "治疗护盾",
    "kAbilityHaste": "技能急速",
    "kMoveSpeed": "移速",
    "kOnHit": "攻击特效",
    "kBurn": "灼烧",
    "kUtility": "功能",
    "kSummoner": "召唤师技能",
    "kShield": "护盾",
    "kHeal": "治疗",
    "kArmorPen": "穿甲",
    "kMagicPen": "法穿",
}


def _fetch_json(url: str, timeout: int = 25, retries: int = 3) -> Any:
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            resp = requests.get(url, timeout=timeout)
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:
            last_err = exc
            if attempt < retries - 1:
                time.sleep(1.2 * (attempt + 1))
    raise RuntimeError(f"请求失败 ({url}): {last_err}")


def _clean_desc(raw_desc: str, data_values: dict[str, Any] | None = None) -> str:
    if not raw_desc:
        return ""
    text = raw_desc
    text = re.sub(r"<br\s*/?>", "；", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)

    # Resolve @Var@ placeholders using dataValues when available
    if data_values and isinstance(data_values, dict):
        def _repl(match: re.Match[str]) -> str:
            expr = match.group(1)
            key = expr.split("*")[0].split(".")[0].strip()
            vals = data_values.get(key)
            if isinstance(vals, list) and vals:
                v = vals[0]
                if "*100" in expr and isinstance(v, (int, float)):
                    v = v * 100
                if isinstance(v, float):
                    return f"{v:.1f}".rstrip("0").rstrip(".")
                return str(v)
            return "一定"

        text = re.sub(r"@([^@]+)@", _repl, text)
    else:
        text = re.sub(r"@[^@]+@", "一定", text)

    text = re.sub(r"\s+", " ", text).strip(" ；;，,")
    if len(text) > 72:
        text = text[:69].rstrip("；;，, ") + "..."
    return text


def _is_placeholder_augment(aug_id: str, name: str, api_name: str = "") -> bool:
    n = name.strip()
    a = api_name.strip().lower()
    if str(aug_id) == "404" or a == "augment404":
        return True
    if "404" in n or "未找到" in n:
        return True
    if n.startswith(("TFT", "Test", "Debug")):
        return True
    return False


def _infer_tags(name: str, summary: str, display_tags: list[str] | None) -> list[str]:
    tags: list[str] = []
    for dt in display_tags or []:
        mapped = DISPLAY_TAG_MAP.get(dt)
        if mapped and mapped != "通用" and mapped not in tags:
            tags.append(mapped)

    blob = f"{name} {summary}"
    rules = [
        ("法强", ("法术强度", "法强", "魔法伤害", "AP", "法穿")),
        ("物理", ("攻击力", "物理伤害", "AD", "穿甲", "破甲")),
        ("暴击", ("暴击",)),
        ("攻速", ("攻击速度", "攻速")),
        ("攻击特效", ("攻击特效", "普攻附加", "附带")),
        ("技能急速", ("技能急速", "冷却", "缩减")),
        ("坦克", ("生命值", "护甲", "魔抗", "抗性", "体型", "格挡", "减伤")),
        ("治疗护盾", ("治疗", "回复", "吸血", "全能吸血", "护盾")),
        ("移速", ("移动速度", "移速", "冲刺", "闪现")),
        ("灼烧", ("灼烧", "点燃", "持续伤害")),
    ]
    for label, keywords in rules:
        if label not in tags and any(k in blob for k in keywords):
            tags.append(label)
        if len(tags) >= 3:
            break
    if not tags:
        tags.append("通用")
    return tags[:3]


def _normalize_win_rate(val: Any) -> float:
    try:
        wr = float(val)
    except Exception:
        return 0.5
    if wr > 1.0:
        wr = wr / 100.0
    return max(0.0, min(1.0, wr))


def wr_to_score_and_tier(wr: float, delta: float = 0.0, use_delta: bool = False) -> tuple[int, str]:
    if use_delta:
        raw_score = 52.0 + delta * 620.0
    else:
        raw_score = 50.0 + (wr - 0.50) * 600.0
    score = int(round(max(12.0, min(99.0, raw_score))))
    if score >= 85:
        tier = "OP"
    elif score >= 73:
        tier = "S"
    elif score >= 58:
        tier = "A"
    elif score >= 42:
        tier = "B"
    else:
        tier = "C"
    return score, tier


def check_remote_latest(timeout: int = 10) -> dict[str, Any]:
    """Fetch remote aramhex-data latest.json metadata."""
    return _fetch_json(f"{ARAMHEX_BASE}/latest.json", timeout=timeout, retries=2)


def sync_bundle(
    output_path: Path | None = None,
    progress_cb: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Download, merge, and save the complete offline Chinese bundle."""
    def log(msg: str) -> None:
        if progress_cb:
            progress_cb(msg)

    log("正在检查国服最新海克斯统计版本 (aramhex-data)...")
    latest = _fetch_json(f"{ARAMHEX_BASE}/latest.json", timeout=20)
    data_path = latest["path"]
    patch = str(latest.get("patch", ""))
    seq = int(latest.get("seq", 0) or 0)
    snapshot_at = str(latest.get("snapshot_at", ""))
    base_dir_url = f"{ARAMHEX_BASE}/{data_path}"

    log(f"正在下载国服 {patch} 版本英雄、海克斯胜率与推荐出装...")
    aramhex_augs: dict[str, Any] = _fetch_json(f"{base_dir_url}/augments.json")
    aramhex_heroes: dict[str, Any] = _fetch_json(f"{base_dir_url}/heroes.json")
    aramhex_ha: dict[str, Any] = _fetch_json(f"{base_dir_url}/hero_augments.json")
    aramhex_hai: dict[str, Any] = {}
    try:
        aramhex_hai = _fetch_json(f"{base_dir_url}/hero_augment_items.json")
    except Exception as exc:
        log(f"警告：hero_augment_items.json 拉取失败 ({exc})，将跳过出装流派联动数据")

    log("正在下载全量中文海克斯词库 (CommunityDragon)...")
    cherry_raw: list[dict[str, Any]] = []
    arena_raw: list[dict[str, Any]] = []
    try:
        cherry_raw = _fetch_json(CDRAGON_CHERRY_URL, timeout=25)
    except Exception as exc:
        log(f"警告：cherry-augments.json 拉取失败 ({exc})，跳过补充")
    try:
        arena_obj = _fetch_json(CDRAGON_ARENA_URL, timeout=25)
        arena_raw = arena_obj.get("augments", []) if isinstance(arena_obj, dict) else []
    except Exception as exc:
        log(f"警告：arena/zh_cn.json 拉取失败 ({exc})，跳过说明补充")

    log("正在同步 DataDragon 英雄映射与装备属性...")
    dd_ver = ""
    dd_champs: dict[str, Any] = {}
    dd_items: dict[str, Any] = {}
    try:
        versions = _fetch_json(DDRAGON_VERSIONS_URL, timeout=15)
        dd_ver = versions[0]
        dd_champs = _fetch_json(
            f"https://ddragon.leagueoflegends.com/cdn/{dd_ver}/data/zh_CN/champion.json",
            timeout=20,
        ).get("data", {})
        dd_items = _fetch_json(
            f"https://ddragon.leagueoflegends.com/cdn/{dd_ver}/data/zh_CN/item.json",
            timeout=20,
        ).get("data", {})
    except Exception as exc:
        log(f"警告：DataDragon 拉取部分失败 ({exc})，使用基础英雄表")

    # Index CDragon details by id and normalized name
    cherry_by_id: dict[str, dict[str, Any]] = {}
    cherry_by_name: dict[str, dict[str, Any]] = {}
    for item in cherry_raw:
        aid = str(item.get("id", "")).strip()
        name = str(item.get("nameTRA", "") or "").strip()
        if aid:
            cherry_by_id[aid] = item
        if name:
            cherry_by_name[name] = item

    arena_by_id: dict[str, dict[str, Any]] = {}
    arena_by_name: dict[str, dict[str, Any]] = {}
    for item in arena_raw:
        aid = str(item.get("id", "")).strip()
        name = str(item.get("name", "") or "").strip()
        if aid:
            arena_by_id[aid] = item
        if name:
            arena_by_name[name] = item

    # Aggregate global augment games & wins across all heroes
    aug_totals: dict[str, dict[str, int]] = {}
    total_aug_picks = 0
    for hero_id, aug_map in aramhex_ha.items():
        if not isinstance(aug_map, dict):
            continue
        for aug_id, st in aug_map.items():
            g = int(st.get("games", 0) or 0)
            w = int(st.get("wins", 0) or 0)
            bucket = aug_totals.setdefault(str(aug_id), {"games": 0, "wins": 0})
            bucket["games"] += g
            bucket["wins"] += w
            total_aug_picks += g

    augments_out: dict[str, dict[str, Any]] = {}

    def _upsert_augment(
        aug_id: str,
        name: str,
        rarity: str,
        api_name: str = "",
        summary: str = "",
        display_tags: list[str] | None = None,
        has_stats: bool = False,
    ) -> None:
        clean_name = name.strip()
        if not clean_name:
            return
        norm_rarity = RARITY_MAP.get(str(rarity), "silver")
        tot = aug_totals.get(aug_id, {"games": 0, "wins": 0})
        games = tot["games"]
        wins = tot["wins"]
        if games > 0:
            smoothed_wr = (wins + 0.50 * 300.0) / (games + 300.0)
            score, tier = wr_to_score_and_tier(smoothed_wr, use_delta=False)
            pick_share = games / max(1, total_aug_picks)
        else:
            smoothed_wr = 0.50
            score = 50
            tier = "NEW"
            pick_share = 0.0

        tags = _infer_tags(clean_name, summary, display_tags)
        existing = augments_out.get(aug_id)
        if existing:
            if not existing.get("summary") and summary:
                existing["summary"] = summary
            if not existing.get("api_name") and api_name:
                existing["api_name"] = api_name
            if existing.get("tags") == ["通用"] and tags != ["通用"]:
                existing["tags"] = tags
            return

        augments_out[aug_id] = {
            "id": aug_id,
            "name": clean_name,
            "rarity": norm_rarity,
            "api_name": api_name,
            "summary": summary,
            "tags": tags,
            "games": games,
            "wins": wins,
            "global_wr": round(smoothed_wr, 5),
            "pick_share": round(pick_share, 6),
            "global_score": score,
            "global_tier": tier,
            "has_stats": has_stats and games > 0,
        }

    # 1. Primary: aramhex-data augments (guaranteed国服名称 + 统计数据)
    for aug_id, info in aramhex_augs.items():
        aid = str(aug_id)
        name = str(info.get("name", "")).strip()
        rarity = str(info.get("rarity", "silver"))
        ch = cherry_by_id.get(aid) or cherry_by_name.get(name) or {}
        ar = arena_by_id.get(aid) or arena_by_name.get(name) or {}
        raw_summary = str(ch.get("summaryDescription") or ar.get("desc") or "")
        summary = _clean_desc(raw_summary, ar.get("dataValues"))
        api_name = str(ch.get("augmentNameId") or ar.get("apiName") or "")
        display_tags = ch.get("augmentDisplayTags") or []
        _upsert_augment(aid, name, rarity, api_name, summary, display_tags, has_stats=True)

    # 2. Secondary: CommunityDragon cherry-augments (catches new ARAM_* & unreleased augments)
    seen_names = {v["name"] for v in augments_out.values()}
    for ch in cherry_raw:
        aid = str(ch.get("id", "")).strip()
        name = str(ch.get("nameTRA", "") or "").strip()
        if not aid or not name or name in seen_names:
            continue
        if _is_placeholder_augment(aid, name, str(ch.get("augmentNameId") or "")):
            continue
        ar = arena_by_id.get(aid) or arena_by_name.get(name) or {}
        raw_summary = str(ch.get("summaryDescription") or ar.get("desc") or "")
        summary = _clean_desc(raw_summary, ar.get("dataValues"))
        api_name = str(ch.get("augmentNameId") or ar.get("apiName") or "")
        _upsert_augment(
            aid,
            name,
            str(ch.get("rarity", "kSilver")),
            api_name,
            summary,
            ch.get("augmentDisplayTags") or [],
            has_stats=(aid in aug_totals),
        )
        seen_names.add(name)

    # 3. Tertiary: arena/zh_cn.json leftover Chinese augments
    for ar in arena_raw:
        aid = str(ar.get("id", "")).strip()
        name = str(ar.get("name", "") or "").strip()
        if not aid or not name or name in seen_names:
            continue
        if _is_placeholder_augment(aid, name, str(ar.get("apiName") or "")):
            continue
        summary = _clean_desc(str(ar.get("desc") or ""), ar.get("dataValues"))
        _upsert_augment(
            aid,
            name,
            str(ar.get("rarity", "0")),
            str(ar.get("apiName") or ""),
            summary,
            [],
            has_stats=(aid in aug_totals),
        )
        seen_names.add(name)

    # Heroes mapping (merge aramhex-data stats + DataDragon tags/alias)
    dd_by_key: dict[str, dict[str, Any]] = {}
    for eng_id, cinfo in dd_champs.items():
        dd_by_key[str(cinfo.get("key", ""))] = cinfo

    heroes_out: dict[str, dict[str, Any]] = {}
    for hid, hinfo in aramhex_heroes.items():
        shid = str(hid)
        dd = dd_by_key.get(shid, {})
        heroes_out[shid] = {
            "id": shid,
            "key": dd.get("id", ""),  # e.g. "MonkeyKing", "Ahri"
            "name": str(hinfo.get("name") or dd.get("name") or shid),
            "title": str(hinfo.get("title") or dd.get("title") or ""),
            "tags": dd.get("tags", []),
            "games": int(hinfo.get("games", 0) or 0),
            "wins": int(hinfo.get("wins", 0) or 0),
            "win_rate": round(_normalize_win_rate(hinfo.get("win_rate", 0.5)), 5),
            "pick_rate": float(hinfo.get("pick_rate", 0.0) or 0.0),
            "rank": int(hinfo.get("rank", 999) or 999),
        }

    # Compact hero_augments (only keep non-zero games)
    ha_out: dict[str, dict[str, dict[str, Any]]] = {}
    for hid, amap in aramhex_ha.items():
        if not isinstance(amap, dict):
            continue
        inner: dict[str, dict[str, Any]] = {}
        for aid, st in amap.items():
            g = int(st.get("games", 0) or 0)
            w = int(st.get("wins", 0) or 0)
            if g <= 0:
                continue
            inner[str(aid)] = {
                "g": g,
                "w": w,
                "wr": round(_normalize_win_rate(st.get("win_rate", w / g)), 5),
                "low": bool(st.get("low_sample", g < 150)),
            }
        if inner:
            ha_out[str(hid)] = inner

    # Item damage/defense classification for 2999 live enemy breakdown & build synergy
    item_stats_out: dict[str, dict[str, Any]] = {}
    for iid, iinfo in dd_items.items():
        stats = iinfo.get("stats") or {}
        tags = iinfo.get("tags") or []
        ad = float(stats.get("FlatPhysicalDamageMod", 0.0) or 0.0)
        ap = float(stats.get("FlatMagicDamageMod", 0.0) or 0.0)
        armor = float(stats.get("FlatArmorMod", 0.0) or 0.0)
        mr = float(stats.get("FlatSpellBlockMod", 0.0) or 0.0)
        hp = float(stats.get("FlatHPPoolMod", 0.0) or 0.0)
        iname = str(iinfo.get("name") or "").strip()
        if any(x > 0 for x in (ad, ap, armor, mr, hp)) or iname:
            item_stats_out[str(iid)] = {
                "name": iname,
                "ad": ad,
                "ap": ap,
                "armor": armor,
                "mr": mr,
                "hp": hp,
                "crit": 1.0 if "CriticalStrike" in tags else 0.0,
            }

    # Compact hero_augment_items: top 5 core items per (hero_id, aug_id)
    hai_out: dict[str, dict[str, list[str]]] = {}
    for hid, amap in aramhex_hai.items():
        if not isinstance(amap, dict):
            continue
        inner_items: dict[str, list[str]] = {}
        for aid, entry in amap.items():
            items_list = entry.get("items") if isinstance(entry, dict) else None
            if not items_list:
                continue
            valid = [x for x in items_list if not x.get("low_sample", False)]
            if not valid:
                valid = list(items_list)
            valid.sort(key=lambda x: (int(x.get("games", 0) or 0), int(x.get("wins", 0) or 0)), reverse=True)
            top_ids: list[str] = []
            for x in valid[:5]:
                iid = str(x.get("item", "")).strip()
                if not iid:
                    continue
                top_ids.append(iid)
                if iid not in item_stats_out and x.get("name"):
                    item_stats_out[iid] = {"name": str(x["name"]).strip()}
                elif iid in item_stats_out and not item_stats_out[iid].get("name") and x.get("name"):
                    item_stats_out[iid]["name"] = str(x["name"]).strip()
            if top_ids:
                inner_items[str(aid)] = top_ids
        if inner_items:
            hai_out[str(hid)] = inner_items

    bundle: dict[str, Any] = {
        "schema_version": 2,
        "patch": patch,
        "seq": seq,
        "snapshot_at": snapshot_at,
        "ddragon_version": dd_ver,
        "synced_at": datetime.now(timezone.utc).isoformat(),
        "attribution": ATTRIBUTION,
        "augments": augments_out,
        "heroes": heroes_out,
        "hero_augments": ha_out,
        "hero_aug_items": hai_out,
        "item_stats": item_stats_out,
    }

    target = output_path or get_user_bundle_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
    log(
        f"同步完成！版本 {patch} (seq={seq})：共收录 {len(augments_out)} 个海克斯、"
        f"{len(heroes_out)} 个英雄。"
    )
    return bundle


if __name__ == "__main__":
    out = get_bundled_data_path()
    result = sync_bundle(output_path=out, progress_cb=print)
    print(
        "Saved:",
        out,
        "size_mb=",
        round(out.stat().st_size / (1024 * 1024), 2),
        "augments=",
        len(result["augments"]),
        "heroes=",
        len(result["heroes"]),
    )
