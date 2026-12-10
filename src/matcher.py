"""Spatial OCR clustering and Chinese fuzzy augment matching."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz

from src.database import Database
from src.ocr_engine import OcrSegment
from src.paths import get_user_data_dir

_STRIP_RE = re.compile(r"[\s·•・.,，。!！?？:：;；'\"“”‘’()（）\[\]【】<>《》\-—_+/\\|~`]+")


def normalize_cn(text: str) -> str:
    return _STRIP_RE.sub("", text).strip()


def load_custom_aliases(path: Path | None = None) -> dict[str, str]:
    target = path or (get_user_data_dir() / "custom_aliases.json")
    if not target.exists():
        return {}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {normalize_cn(str(k)): str(v).strip() for k, v in data.items() if k and v}
    except Exception:
        pass
    return {}


@dataclass
class CandidateScore:
    aug_id: str
    name: str
    confidence: float
    method: str


@dataclass
class MatchedCard:
    augment: dict[str, Any]
    confidence: float
    method: str
    ocr_text: str
    bbox: tuple[int, int, int, int]  # x, y, w, h in crop coordinates
    top_candidates: list[CandidateScore] = field(default_factory=list)

    @property
    def cx(self) -> float:
        return self.bbox[0] + self.bbox[2] / 2.0


def _group_multiline_blocks(segments: list[OcrSegment], crop_width: int) -> list[OcrSegment]:
    """Merge vertically stacked OCR segments belonging to the same card column."""
    if not segments:
        return []

    sorted_segs = sorted(segments, key=lambda s: (s.y, s.x))
    blocks: list[OcrSegment] = list(sorted_segs)  # Keep all single lines as candidates too
    used_pairs: set[tuple[int, int]] = set()

    max_dx = max(65.0, crop_width * 0.08)
    for i, top in enumerate(sorted_segs):
        for j in range(i + 1, len(sorted_segs)):
            bot = sorted_segs[j]
            dy = bot.y - (top.y + top.h)
            max_dy = max(28, int(max(top.h, bot.h) * 1.45))
            if dy < -4 or dy > max_dy:
                continue
            # Check horizontal alignment (center distance OR horizontal overlap)
            overlap_x = min(top.x + top.w, bot.x + bot.w) - max(top.x, bot.x)
            if abs(top.cx - bot.cx) <= max_dx or overlap_x >= min(top.w, bot.w) * 0.35:
                pair = (i, j)
                if pair in used_pairs:
                    continue
                used_pairs.add(pair)
                nx1 = min(top.x, bot.x)
                ny1 = min(top.y, bot.y)
                nx2 = max(top.x + top.w, bot.x + bot.w)
                ny2 = max(top.y + top.h, bot.y + bot.h)
                blocks.append(
                    OcrSegment(
                        text=f"{top.text}{bot.text}",
                        x=nx1,
                        y=ny1,
                        w=nx2 - nx1,
                        h=ny2 - ny1,
                    )
                )
    return blocks


class AugmentMatcher:
    """Matches spatial OCR segments against the merged augment dictionary."""

    def __init__(self, db: Database, alias_path: Path | None = None) -> None:
        self.db = db
        self.alias_path = alias_path
        self._entries: list[tuple[str, str, dict[str, Any]]] = []
        self._aliases: dict[str, str] = {}
        self.rebuild_index()

    def rebuild_index(self) -> None:
        self._aliases = load_custom_aliases(self.alias_path)
        self._entries = []
        for aug in self.db.all_augments():
            norm = normalize_cn(str(aug.get("name", "")))
            if len(norm) >= 2:
                self._entries.append((str(aug["id"]), norm, aug))

    def match_text_candidates(self, raw_text: str, top_k: int = 3) -> list[CandidateScore]:
        norm_text = normalize_cn(raw_text)
        if len(norm_text) < 2 or len(norm_text) > 22:
            return []

        # Apply optional user alias override
        if norm_text in self._aliases:
            target_norm = normalize_cn(self._aliases[norm_text])
            for aid, anorm, aug in self._entries:
                if anorm == target_norm:
                    return [CandidateScore(aid, aug["name"], 99.5, "alias")]

        scored: list[CandidateScore] = []
        for aid, anorm, aug in self._entries:
            alen = len(anorm)
            has_stats = bool(aug.get("has_stats"))
            if norm_text == anorm:
                scored.append(CandidateScore(aid, aug["name"], 100.0, "exact"))
                continue

            # Clean substring match (stricter for inactive/placeholder entries and 2-char names)
            if has_stats:
                if alen >= 3 and anorm in norm_text and len(norm_text) <= alen + 4:
                    conf = 96.5 - min(5.0, float(len(norm_text) - alen))
                    scored.append(CandidateScore(aid, aug["name"], round(conf, 1), "substr"))
                    continue
                if alen == 2 and anorm in norm_text and len(norm_text) <= 3:
                    scored.append(CandidateScore(aid, aug["name"], 94.0, "substr"))
                    continue
            else:
                if alen >= 3 and anorm in norm_text and len(norm_text) <= alen + 2:
                    scored.append(CandidateScore(aid, aug["name"], 93.0, "substr"))
                    continue

            # Fuzzy match for OCR typos / missing strokes — enforce tight length bounds
            min_len = max(2, int(alen * 0.65))
            max_len = max(alen + 3, int(alen * 1.45))
            if len(norm_text) < min_len or len(norm_text) > max_len:
                continue

            ratio = fuzz.ratio(norm_text, anorm)
            partial = fuzz.partial_ratio(norm_text, anorm) if len(norm_text) >= alen else 0.0
            score = max(ratio, partial * 0.92)

            common = len(set(norm_text) & set(anorm))
            min_common = max(2, int(round(alen * 0.60)))
            if common < min_common:
                continue

            if not has_stats:
                if alen < 3 or score < 85.0:
                    continue
            elif alen <= 2:
                if score < 88.0:
                    continue
            elif alen == 3:
                if score < 74.0:
                    continue
            else:
                if score < 68.0:
                    continue

            scored.append(CandidateScore(aid, aug["name"], round(float(score), 1), "fuzzy"))

        scored.sort(key=lambda c: (c.confidence, len(normalize_cn(c.name))), reverse=True)
        return scored[:top_k]

    def match_segments(
        self,
        segments: list[OcrSegment],
        crop_width: int,
    ) -> list[MatchedCard]:
        """Match all OCR segments & multi-line pairs, deduplicate per card, sort left-to-right."""
        if not segments:
            return []

        blocks = _group_multiline_blocks(segments, crop_width)
        raw_hits: list[MatchedCard] = []

        for seg in blocks:
            cands = self.match_text_candidates(seg.text, top_k=3)
            if not cands:
                continue
            best = cands[0]
            aug = self.db.get_augment(best.aug_id)
            if not aug:
                continue
            raw_hits.append(
                MatchedCard(
                    augment=aug,
                    confidence=best.confidence,
                    method=best.method,
                    ocr_text=seg.text,
                    bbox=(seg.x, seg.y, seg.w, seg.h),
                    top_candidates=cands,
                )
            )

        if not raw_hits:
            return []

        # Deduplicate: prioritize higher confidence & exactness, prevent same augment or same column twice
        raw_hits.sort(
            key=lambda m: (
                m.confidence,
                len(normalize_cn(m.augment["name"])),
                1 if m.method == "exact" else 0,
            ),
            reverse=True,
        )

        col_gap = max(60.0, crop_width * 0.085)
        kept: list[MatchedCard] = []
        seen_ids: set[str] = set()

        for hit in raw_hits:
            aid = str(hit.augment["id"])
            if aid in seen_ids:
                continue
            if any(abs(hit.cx - k.cx) < col_gap for k in kept):
                continue
            seen_ids.add(aid)
            kept.append(hit)

        # Sort left-to-right so overlay columns match physical card order on screen
        kept.sort(key=lambda m: m.cx)
        return kept
