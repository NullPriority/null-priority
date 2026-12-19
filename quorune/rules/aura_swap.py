"""Isolated Aura swap keyword owner (CR 702.65a, 702.65b).

CR 702.65a: "Aura swap [cost]" means "[Cost]: You may exchange this permanent
with an Aura card in your hand."
CR 702.65b: If either half of the exchange can't be completed (for example,
the chosen Aura card in hand can't legally enchant the permanent enchanted by
the Aura with aura swap, or the activating player controls but doesn't own the
Aura with aura swap), the ability has no effect.

Delegates the actual simultaneous zone exchange strictly to
``ZoneExchangePlan.aura_swap`` so rollback and attachment legality invariants
share a single authoritative owner.
"""

from __future__ import annotations

from dataclasses import dataclass
import re

from ..aura.grammar import is_aura_type_line
from ..continuous_effect_model import ContinuousObjectIdentity
from ..fixed_mana_model import FIXED_MANA_COST_PATTERN, fixed_mana_variants
from .zone_exchange import ZoneExchangePlan

AURA_SWAP_MECHANIC = "aura swap"
AURA_SWAP_HANDLER_ID = "ability.activated.aura-swap.v1"

_AURA_SWAP_LINE = re.compile(
    rf"Aura swap\s+(?P<cost>{FIXED_MANA_COST_PATTERN})\.?",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class AuraSwapSpec:
    """Typed fixed-mana Aura swap cost descriptor (CR 702.65a)."""

    mana_cost: str
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("Unsupported Aura swap descriptor revision")
        if (
            type(self.mana_cost) is not str
            or "/" in self.mana_cost
            or re.fullmatch(FIXED_MANA_COST_PATTERN, self.mana_cost) is None
        ):
            raise ValueError("Aura swap requires a fixed ordinary mana cost")

    @property
    def mana_requirements(self):
        return fixed_mana_variants(self.mana_cost)[0]

    def to_descriptor(self) -> dict[str, object]:
        return {
            "handler_id": AURA_SWAP_HANDLER_ID,
            "schema_version": self.schema_version,
            "cost": {"mana": self.mana_cost},
            "optional": True,
            "effect": "exchange_with_hand_aura",
            "rule_references": ["702.65a", "702.65b"],
        }


def parse_aura_swap_line(material_line: str) -> AuraSwapSpec | None:
    """Parse ``Aura swap [cost]`` for a closed fixed ordinary mana cost."""
    normalized = " ".join(material_line.strip().split())
    match = _AURA_SWAP_LINE.fullmatch(normalized)
    if match is None or "/" in match["cost"]:
        return None
    return AuraSwapSpec(match["cost"].upper())


def _is_aura_card(host, card) -> bool:
    return is_aura_type_line(str(host._effective_card_data(card).get("type_line") or ""))


def aura_swap_candidate_ids(host, actor: str, source_object_id: str) -> tuple[str, ...]:
    """Return object IDs of Aura cards in ``actor``'s hand that can legally swap.

    Enforces CR 702.65b preconditions:
    - ``actor`` must be an active seat who both controls and owns ``source``.
    - ``source`` must be an unphased Aura on the battlefield attached to a live,
      unphased object on the battlefield.
    - Each candidate must be an Aura card owned by ``actor`` in ``actor``'s hand
      whose attachment restrictions permit enchanting the same host permanent.
    """
    state = host.state
    if actor not in host.active_seats:
        return ()
    source = state.cards.get(source_object_id)
    if (
        source is None
        or source.zone != "battlefield"
        or source.phased_out
        or source.controller != actor
        or source.owner != actor
        or source.attached_to is None
        or not _is_aura_card(host, source)
    ):
        return ()
    target = state.cards.get(source.attached_to)
    if (
        target is None
        or target.zone != "battlefield"
        or target.phased_out
        or target.attachments.count(source.object_id) != 1
    ):
        return ()

    from ..effect_runtime.zones_and_attachments import (
        _attachment_target_is_legal,
        _resolved_attachment_kinds,
    )

    candidates: list[str] = []
    for oid in state.players[actor].zones["hand"]:
        card = state.cards.get(oid)
        if card is None or card.zone != "hand" or card.owner != actor or not card.is_card_object:
            continue
        if card.annotations.get("pending_aura_target") or not _is_aura_card(host, card):
            continue
        kinds_now = _resolved_attachment_kinds(host, card, None)
        if not kinds_now or "aura" not in kinds_now:
            continue
        if all(
            _attachment_target_is_legal(host, card, target, attachment_kind=kind)
            for kind in kinds_now
        ):
            candidates.append(oid)
    return tuple(candidates)


def execute_aura_swap(
    host,
    actor: str,
    source_object_id: str,
    selected_hand_object_id: str | None,
    *,
    accept: bool = True,
    reason: str = "aura_swap",
) -> bool:
    """Resolve an Aura swap activation atomically via ``ZoneExchangePlan.aura_swap``.

    Returns ``True`` only when the simultaneous exchange actually committed.
    When ``accept`` is ``False`` ("you may"), no card is chosen, or either half
    of the exchange cannot be completed (CR 702.65b), returns ``False`` with
    zero state mutation.
    """
    if not accept or selected_hand_object_id is None:
        return False
    state = host.state
    if actor not in host.active_seats:
        return False
    source = state.cards.get(source_object_id)
    selected = state.cards.get(selected_hand_object_id)
    if (
        source is None
        or selected is None
        or source.zone != "battlefield"
        or source.phased_out
        or source.controller != actor
        or source.owner != actor
        or selected.zone != "hand"
        or selected.owner != actor
    ):
        return False
    source_identity = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
    selected_identity = ContinuousObjectIdentity(selected.object_id, selected.logical_object_id)
    plan = ZoneExchangePlan.aura_swap(state, actor, source_identity, selected_identity)
    if plan is None:
        return False
    return plan.commit(host, reason=reason)


__all__ = [
    "AURA_SWAP_HANDLER_ID",
    "AURA_SWAP_MECHANIC",
    "AuraSwapSpec",
    "aura_swap_candidate_ids",
    "execute_aura_swap",
    "parse_aura_swap_line",
]
