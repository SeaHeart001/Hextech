"""Database loader for merged Hextech ARAM augments, heroes, and stats."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from src.paths import get_bundled_data_path, get_user_bundle_path


def _norm_hero_key(text: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", text.lower())


class Database:
    """Thread-safe read-only view of the active bundle.json."""

    def __init__(self) -> None:
        self.patch: str = ""
        self.seq: int = 0
        self.snapshot_at: str = ""
        self.attribution: str = ""
        self.augments: dict[str, dict[str, Any]] = {}
        self.heroes: dict[str, dict[str, Any]] = {}
        self.hero_augments: dict[str, dict[str, dict[str, Any]]] = {}
        self.hero_aug_items: dict[str, dict[str, list[str]]] = {}
        self.item_stats: dict[str, dict[str, Any]] = {}
        self._hero_lookup: dict[str, str] = {}
        self.source_path: Path | None = None
        self.reload()

    def reload(self) -> None:
        bundled = get_bundled_data_path()
        user_file = get_user_bundle_path()

        chosen: Path | None = None
        if user_file.exists() and bundled.exists():
            try:
                u_meta = json.loads(user_file.read_text(encoding="utf-8"))
                b_meta = json.loads(bundled.read_text(encoding="utf-8"))
                u_seq = int(u_meta.get("seq", 0) or 0)
                b_seq = int(b_meta.get("seq", 0) or 0)
                chosen = user_file if u_seq >= b_seq else bundled
            except Exception:
                chosen = bundled
        elif user_file.exists():
            chosen = user_file
        elif bundled.exists():
            chosen = bundled

        if not chosen:
            raise FileNotFoundError(f"未找到离线词库文件：{bundled}")

        data = json.loads(chosen.read_text(encoding="utf-8"))
        self.source_path = chosen
        self.patch = str(data.get("patch", ""))
        self.seq = int(data.get("seq", 0) or 0)
        self.snapshot_at = str(data.get("snapshot_at", ""))
        self.attribution = str(data.get("attribution", ""))
        self.augments = {
            k: v
            for k, v in (data.get("augments") or {}).items()
            if str(k) != "404"
            and "404" not in str(v.get("name", ""))
            and "未找到" not in str(v.get("name", ""))
            and str(v.get("api_name", "")).lower() != "augment404"
        }
        self.heroes = data.get("heroes", {})
        self.hero_augments = data.get("hero_augments", {})
        self.hero_aug_items = data.get("hero_aug_items", {})
        self.item_stats = data.get("item_stats", {})

        self._hero_lookup.clear()
        for hid, h in self.heroes.items():
            for alias in (hid, h.get("key", ""), h.get("name", ""), h.get("title", "")):
                if alias:
                    self._hero_lookup[_norm_hero_key(str(alias))] = hid

    def all_augments(self) -> list[dict[str, Any]]:
        return list(self.augments.values())

    def get_augment(self, aug_id: str) -> dict[str, Any] | None:
        return self.augments.get(str(aug_id))

    def all_heroes(self) -> list[dict[str, Any]]:
        return sorted(
            self.heroes.values(),
            key=lambda h: (int(h.get("rank", 999)), h.get("name", "")),
        )

    def get_hero(self, hero_id: str) -> dict[str, Any] | None:
        return self.heroes.get(str(hero_id))

    def find_hero(self, name_or_raw: str) -> dict[str, Any] | None:
        if not name_or_raw:
            return None
        cleaned = name_or_raw.strip()
        # Handle rawChampionName like "game_character_displayname_Ahri"
        if "displayname_" in cleaned:
            cleaned = cleaned.split("displayname_", 1)[1]
        key = _norm_hero_key(cleaned)
        hid = self._hero_lookup.get(key)
        if hid:
            return self.heroes.get(hid)
        return None

    def get_hero_augment_stats(self, hero_id: str, aug_id: str) -> dict[str, Any] | None:
        if not hero_id:
            return None
        return self.hero_augments.get(str(hero_id), {}).get(str(aug_id))

    def get_hero_augment_items(self, hero_id: str, aug_id: str) -> list[str]:
        if not hero_id:
            return []
        return list(self.hero_aug_items.get(str(hero_id), {}).get(str(aug_id), []))

    def get_item_stats(self, item_id: str | int) -> dict[str, Any]:
        return self.item_stats.get(str(item_id), {})

    def get_item_name(self, item_id: str | int) -> str:
        return str(self.item_stats.get(str(item_id), {}).get("name") or "")
