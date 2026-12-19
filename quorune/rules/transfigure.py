"""Isolated Transfigure keyword owner (CR 702.71a).

CR 702.71a: Transfigure is an activated ability. "Transfigure [cost]" means
"[Cost], Sacrifice this permanent: Search your library for a creature card with
the same mana value as this permanent and put it onto the battlefield. Then
shuffle your library. Activate only as a sorcery."
"""

from __future__ import annotations

from dataclasses import dataclass
import re

from ..fixed_mana_model import FIXED_MANA_COST_PATTERN, fixed_mana_variants

TRANSFIGURE_MECHANIC = "transfigure"
TRANSFIGURE_HANDLER_ID = "ability.activated.transfigure.v1"

_TRANSFIGURE_LINE = re.compile(
    rf"Transfigure\s+(?P<cost>{FIXED_MANA_COST_PATTERN})\.?",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class TransfigureSpec:
    """Typed fixed-mana Transfigure cost descriptor (CR 702.71a)."""

    mana_cost: str
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("Unsupported Transfigure descriptor revision")
        if (
            type(self.mana_cost) is not str
            or "/" in self.mana_cost
            or re.fullmatch(FIXED_MANA_COST_PATTERN, self.mana_cost) is None
        ):
            raise ValueError("Transfigure requires a fixed ordinary mana cost")

    @property
    def mana_requirements(self):
        return fixed_mana_variants(self.mana_cost)[0]

    def to_descriptor(self) -> dict[str, object]:
        return {
            "handler_id": TRANSFIGURE_HANDLER_ID,
            "schema_version": self.schema_version,
            "cost": {"mana": self.mana_cost, "sacrifice_self": True},
            "sorcery_speed_only": True,
            "effect": "search_creature_same_mana_value_to_battlefield_and_shuffle",
            "rule_references": ["702.71a"],
        }


def parse_transfigure_line(material_line: str) -> TransfigureSpec | None:
    """Parse ``Transfigure [cost]`` for a closed fixed ordinary mana cost."""
    normalized = " ".join(material_line.strip().split())
    match = _TRANSFIGURE_LINE.fullmatch(normalized)
    if match is None or "/" in match["cost"]:
        return None
    return TransfigureSpec(match["cost"].upper())


def _card_mana_value(host, card) -> int | None:
    data = host._effective_card_data(card)
    mv = data.get("mana_value")
    if mv is None:
        mv = data.get("cmc")
    if isinstance(mv, bool) or mv is None:
        return None
    if isinstance(mv, int):
        return mv
    if isinstance(mv, float) and mv.is_integer():
        return int(mv)
    return None


def _is_creature_card(host, card) -> bool:
    type_line = str(host._effective_card_data(card).get("type_line") or "")
    tokens = {tok.casefold() for tok in type_line.replace("—", " ").split()}
    return "creature" in tokens


def can_activate_transfigure(host, actor: str, source_object_id: str) -> bool:
    """Enforce CR 702.71a sorcery-speed and battlefield control requirements."""
    state = host.state
    if actor not in host.active_seats:
        return False
    source = state.cards.get(source_object_id)
    if source is None or source.zone != "battlefield" or source.controller != actor or source.phased_out:
        return False
    if state.active_player != actor or state.priority_player != actor or state.stack:
        return False
    if (state.phase, state.step) not in {("precombat_main", "main"), ("postcombat_main", "main")}:
        return False
    return True


def transfigure_candidate_ids(host, actor: str, mana_value: int) -> tuple[str, ...]:
    """Return creature cards in ``actor``'s library matching ``mana_value`` (CR 702.71a)."""
    if actor not in host.active_seats or type(mana_value) is not int or mana_value < 0:
        return ()
    candidates = []
    for oid in host.state.players[actor].zones["library"]:
        card = host.state.cards.get(oid)
        if card is None or card.zone != "library" or card.owner != actor:
            continue
        if not _is_creature_card(host, card):
            continue
        if _card_mana_value(host, card) == mana_value:
            candidates.append(oid)
    return tuple(candidates)


def resolve_transfigure(
    host,
    actor: str,
    source_object_id: str,
    selected_library_object_id: str | None,
    *,
    reason: str = "transfigure",
) -> str | None:
    """Sacrifice ``source``, put a same-MV creature from library onto the battlefield, and shuffle.

    Enforces CR 702.71a sorcery-speed activation, snapshots mana value prior to
    sacrifice, supports fail-to-find (``selected_library_object_id=None`` still
    sacrifices and shuffles), and rejects illegal selections atomically before
    mutating state.
    """
    if not can_activate_transfigure(host, actor, source_object_id):
        return None
    source = host.state.cards[source_object_id]
    mv = _card_mana_value(host, source)
    if mv is None:
        return None
    legal = transfigure_candidate_ids(host, actor, mv)
    if selected_library_object_id is not None and selected_library_object_id not in legal:
        return None

    with host.transaction():
        host.move_card(source.object_id, "graveyard", reason=reason, semantic_events=True)
        entered_id: str | None = None
        if selected_library_object_id is not None:
            host.move_card(selected_library_object_id, "battlefield", reason=reason, semantic_events=True)
            entered_id = selected_library_object_id
        host.shuffle_library(actor, reason=reason)
    return entered_id


__all__ = [
    "TRANSFIGURE_HANDLER_ID",
    "TRANSFIGURE_MECHANIC",
    "TransfigureSpec",
    "can_activate_transfigure",
    "parse_transfigure_line",
    "resolve_transfigure",
    "transfigure_candidate_ids",
]
