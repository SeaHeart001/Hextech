"""Read-only Riot Live Client Data API (127.0.0.1:2999) poller.

Strictly read-only HTTP GET to Riot's official local game client endpoint.
Never touches LCU, game memory, files, or shop item sets.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import requests
import urllib3

from src.database import Database

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

LIVE_API_URL = "https://127.0.0.1:2999/liveclientdata/allgamedata"


@dataclass
class LiveGameState:
    connected: bool = False
    in_game: bool = False
    active_hero_id: str = ""
    active_hero_name: str = ""
    active_items: list[str] = field(default_factory=list)
    game_time: float = 0.0
    game_mode: str = ""
    ad_ratio: float = 0.5
    ap_ratio: float = 0.5
    fed_enemies: list[str] = field(default_factory=list)
    status_text: str = "等待进入对局"


def _estimate_player_damage_profile(
    player: dict[str, Any],
    db: Database,
) -> tuple[float, float]:
    """Return (ad_weight, ap_weight) estimated from hero tags and purchased items."""
    hero = db.find_hero(str(player.get("rawChampionName") or player.get("championName") or ""))
    ad_w = 1.0
    ap_w = 1.0
    if hero:
        tags = hero.get("tags") or []
        if "Marksman" in tags or "Fighter" in tags or "Assassin" in tags:
            ad_w += 1.5
        if "Mage" in tags or "Support" in tags:
            ap_w += 1.5
        if "Tank" in tags and "Mage" not in tags:
            ad_w += 0.6
            ap_w += 0.4

    for item in player.get("items") or []:
        iid = item.get("itemID")
        st = db.get_item_stats(iid)
        if not st:
            continue
        ad_w += st.get("ad", 0.0) / 30.0 + st.get("crit", 0.0) * 1.2
        ap_w += st.get("ap", 0.0) / 45.0

    return ad_w, ap_w


def parse_live_game_data(payload: dict[str, Any], db: Database) -> LiveGameState:
    """Parse allgamedata JSON payload into LiveGameState."""
    active = payload.get("activePlayer") or {}
    all_players = payload.get("allPlayers") or []
    game_data = payload.get("gameData") or {}

    active_summoner = str(active.get("summonerName") or "")
    active_riot_id = str(active.get("riotId") or "")
    my_team = ""
    my_hero_id = ""
    my_hero_name = ""
    my_items: list[str] = []

    for p in all_players:
        p_sum = str(p.get("summonerName") or "")
        p_rid = str(p.get("riotId") or "")
        if (active_riot_id and p_rid == active_riot_id) or (
            active_summoner and p_sum == active_summoner
        ):
            my_team = str(p.get("team") or "")
            my_items = [
                str(it.get("itemID"))
                for it in (p.get("items") or [])
                if it.get("itemID") is not None
            ]
            hero = db.find_hero(
                str(p.get("rawChampionName") or p.get("championName") or "")
            )
            if hero:
                my_hero_id = hero["id"]
                my_hero_name = f"{hero['name']} · {hero['title']}"
            else:
                my_hero_name = str(p.get("championName") or "")
            break

    total_ad = 0.0
    total_ap = 0.0
    fed: list[str] = []
    for p in all_players:
        if my_team and p.get("team") == my_team:
            continue
        ad_w, ap_w = _estimate_player_damage_profile(p, db)
        total_ad += ad_w
        total_ap += ap_w

        scores = p.get("scores") or {}
        kills = int(scores.get("kills", 0) or 0)
        deaths = int(scores.get("deaths", 0) or 0)
        if kills >= 6 and (kills - deaths) >= 3:
            hero = db.find_hero(
                str(p.get("rawChampionName") or p.get("championName") or "")
            )
            cname = hero["name"] if hero else str(p.get("championName") or "敌方")
            dmg_tag = "AP" if ap_w > ad_w * 1.25 else ("AD" if ad_w > ap_w * 1.25 else "混伤")
            fed.append(f"{cname}({kills}杀/{dmg_tag})")

    denom = max(0.01, total_ad + total_ap)
    ad_ratio = round(total_ad / denom, 2)
    ap_ratio = round(1.0 - ad_ratio, 2)

    return LiveGameState(
        connected=True,
        in_game=bool(all_players),
        active_hero_id=my_hero_id,
        active_hero_name=my_hero_name,
        active_items=my_items,
        game_time=float(game_data.get("gameTime", 0.0) or 0.0),
        game_mode=str(game_data.get("gameMode") or ""),
        ad_ratio=ad_ratio,
        ap_ratio=ap_ratio,
        fed_enemies=fed[:2],
        status_text=(
            f"已连接对局 | {my_hero_name or '未知英雄'} | "
            f"敌方伤害估测 AD {int(ad_ratio * 100)}% / AP {int(ap_ratio * 100)}%"
        ),
    )


def poll_live_client(db: Database, timeout: float = 1.2) -> LiveGameState:
    """Query local port 2999 safely; returns disconnected state when not in game."""
    try:
        resp = requests.get(LIVE_API_URL, timeout=timeout, verify=False)
        if resp.status_code != 200:
            return LiveGameState(connected=False, status_text="2999 端口未就绪（等待进入对局）")
        return parse_live_game_data(resp.json(), db)
    except Exception:
        return LiveGameState(connected=False, status_text="等待进入对局（2999 只读待机中）")
