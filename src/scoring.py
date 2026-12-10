"""Bayesian win-rate smoothing, tier grading, live context, and synergy scoring."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from src.data_sync import wr_to_score_and_tier
from src.database import Database
from src.live_client import LiveGameState
from src.matcher import MatchedCard
from src.synergy import evaluate_synergy


@dataclass
class ScoredCard:
    aug_id: str
    name: str
    rarity: str  # silver / gold / prismatic
    score: int
    tier: str  # OP / S / A / B / C / NEW
    win_rate: float  # 0..1
    delta_wr: float  # vs hero baseline or 0.50
    games: int
    low_sample: bool
    has_hero_stats: bool
    has_any_stats: bool
    tags: list[str]
    summary: str
    context_note: str = ""
    set_note: str = ""
    set_activated: bool = False
    build_note: str = ""
    build_positive: bool | None = None
    synergy_bonus: int = 0
    core_items: list[str] = field(default_factory=list)
    confidence: float = 0.0
    ocr_text: str = ""
    bbox: tuple[int, int, int, int] = (0, 0, 0, 0)
    recommended: bool = False
    top_candidates: list[Any] = field(default_factory=list)


def score_matched_cards(
    matches: list[MatchedCard],
    db: Database,
    hero_id: str = "",
    live_state: LiveGameState | None = None,
    selected_aug_ids: list[str] | None = None,
) -> list[ScoredCard]:
    """Compute contextual score, tier, synergy notes, and recommendation flag."""
    hero = db.get_hero(hero_id) if hero_id else None
    hero_base_wr = float(hero["win_rate"]) if hero else 0.50
    active_items = live_state.active_items if (live_state and live_state.connected) else []

    scored_list: list[ScoredCard] = []
    for m in matches:
        aug = m.augment
        aid = str(aug["id"])
        tags = list(aug.get("tags") or ["通用"])
        summary = str(aug.get("summary") or "")
        rarity = str(aug.get("rarity") or "silver")

        ha = db.get_hero_augment_stats(hero_id, aid) if hero_id else None
        g_games = int(aug.get("games", 0) or 0)
        g_wr = float(aug.get("global_wr", 0.50) or 0.50)
        g_score = int(aug.get("global_score", 50) or 50)

        has_hero_stats = ha is not None and int(ha.get("g", 0)) > 0
        has_any_stats = has_hero_stats or bool(aug.get("has_stats")) or g_games > 0

        if has_hero_stats and ha is not None:
            games = int(ha["g"])
            wins = int(ha["w"])
            smoothed_wr = (wins + hero_base_wr * 250.0) / (games + 250.0)
            delta = smoothed_wr - hero_base_wr
            low_sample = bool(ha.get("low", games < 150))
            hero_score, _ = wr_to_score_and_tier(smoothed_wr, delta=delta, use_delta=True)
            if low_sample:
                score = int(round(hero_score * 0.6 + g_score * 0.4))
            else:
                score = hero_score
            win_rate = smoothed_wr
        elif g_games > 0:
            games = g_games
            win_rate = g_wr
            delta = g_wr - 0.50
            low_sample = games < 300
            score = g_score
        else:
            games = 0
            win_rate = 0.50
            delta = 0.0
            low_sample = True
            score = 50

        context_note = ""
        if live_state and live_state.connected and live_state.in_game:
            if live_state.ap_ratio >= 0.62 and any(
                t in tags for t in ("坦克", "治疗护盾")
            ):
                score = min(99, score + 4)
                context_note = "敌方AP偏高，生存/续航加分"
            elif live_state.ad_ratio >= 0.62 and any(
                t in tags for t in ("坦克", "治疗护盾")
            ):
                score = min(99, score + 4)
                context_note = "敌方AD偏高，抗伤/续航加分"

        syn = evaluate_synergy(
            aug=aug,
            db=db,
            hero_id=hero_id,
            selected_aug_ids=selected_aug_ids,
            active_items=active_items,
        )
        score = max(10, min(99, score + syn.bonus))

        if not has_any_stats and syn.bonus == 0:
            tier = "NEW"
        elif score >= 85:
            tier = "OP"
        elif score >= 73:
            tier = "S"
        elif score >= 58:
            tier = "A"
        elif score >= 42:
            tier = "B"
        else:
            tier = "C"

        scored_list.append(
            ScoredCard(
                aug_id=aid,
                name=str(aug["name"]),
                rarity=rarity,
                score=score,
                tier=tier,
                win_rate=win_rate,
                delta_wr=delta,
                games=games,
                low_sample=low_sample,
                has_hero_stats=has_hero_stats,
                has_any_stats=has_any_stats,
                tags=tags,
                summary=summary,
                context_note=context_note,
                set_note=syn.set_note,
                set_activated=syn.set_activated,
                build_note=syn.build_note,
                build_positive=syn.build_positive,
                synergy_bonus=syn.bonus,
                core_items=syn.core_item_names,
                confidence=m.confidence,
                ocr_text=m.ocr_text,
                bbox=m.bbox,
                recommended=False,
                top_candidates=m.top_candidates,
            )
        )

    if scored_list:
        best_idx = max(
            range(len(scored_list)),
            key=lambda i: (
                1 if (scored_list[i].has_any_stats or scored_list[i].synergy_bonus > 0) else 0,
                scored_list[i].score,
                scored_list[i].win_rate,
            ),
        )
        if scored_list[best_idx].has_any_stats or scored_list[best_idx].synergy_bonus > 0 or len(scored_list) == 1:
            scored_list[best_idx].recommended = True

    return scored_list
