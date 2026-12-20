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

from collections.abc import Mapping
from dataclasses import dataclass
import re

from ..aura.grammar import is_aura_type_line
from ..continuous_effect_model import ContinuousObjectIdentity
from ..fixed_mana_model import FIXED_MANA_COST_PATTERN, fixed_mana_variants
from ..model import StackItem
from ..util import pay_mana_from_pool
from .keyword_meta import KeywordCostSpec, extract_keyword_variable_cost
from .zone_exchange import ZoneExchangePlan

AURA_SWAP_MECHANIC = "aura swap"
AURA_SWAP_HANDLER_ID = "ability.activated.aura-swap.v1"
AURA_SWAP_CAPABILITY = "ability.activated.aura_swap.fixed_mana"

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

    @property
    def variable_cost_spec(self) -> KeywordCostSpec:
        """Return the CR 702.1a variable-only Aura swap cost descriptor."""
        return extract_keyword_variable_cost(
            AURA_SWAP_MECHANIC,
            variable_cost=self.mana_cost,
            fixed_costs=(),
            source_text=f"Aura swap {self.mana_cost}",
        )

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


def aura_swap_variable_cost(spec: AuraSwapSpec) -> KeywordCostSpec:
    """Return the CR 702.1a variable-only cost for an Aura swap ability."""
    return spec.variable_cost_spec


def build_aura_swap_activation_spec(material_line: str) -> dict[str, object] | None:
    """Return a compiler-ready activation descriptor for ``Aura swap [cost]``."""
    spec = parse_aura_swap_line(material_line)
    if spec is None:
        return None
    return {
        **spec.to_descriptor(),
        "capability_id": AURA_SWAP_CAPABILITY,
        "mechanic": AURA_SWAP_MECHANIC,
    }


def can_pay_aura_swap_cost(host, actor: str, spec: AuraSwapSpec) -> bool:
    """Return ``True`` when ``actor``'s current mana pool can pay ``spec.mana_cost``."""
    player = host.state.players.get(actor)
    if player is None:
        return False
    try:
        pay_mana_from_pool(player.mana_pool, spec.mana_requirements)
    except ValueError:
        return False
    return True


def dispatch_aura_swap(
    host,
    actor: str,
    source_object_id: str,
    selected_hand_object_id: str | None,
    *,
    spec: AuraSwapSpec | None = None,
    payment: Mapping[str, int] | None = None,
    accept: bool = True,
    reason: str = "aura_swap",
) -> bool:
    """Activate, place on stack, and resolve an Aura swap ability (CR 702.65a, 702.65b).

    If the activation itself is illegal (inactive actor, ``source`` not a live
    unphased Aura controlled by ``actor`` on the battlefield, or unpayable
    ``spec.mana_cost``), returns ``False`` with zero state mutation.
    Once legally activated, the mana cost is paid, a stack item is pushed and
    resolved via ``execute_aura_swap``, and the stack item is popped. If the
    player declines ("you may") or either half of the exchange cannot complete
    (CR 702.65b), the ability has no effect on zones and returns ``False``.
    """
    state = host.state
    if actor not in host.active_seats:
        return False
    source = state.cards.get(source_object_id)
    if (
        source is None
        or source.zone != "battlefield"
        or source.phased_out
        or source.controller != actor
        or not _is_aura_card(host, source)
    ):
        return False
    new_pool: dict[str, int] | None = None
    if spec is not None:
        player = state.players.get(actor)
        if player is None:
            return False
        try:
            new_pool, _spent = pay_mana_from_pool(
                player.mana_pool,
                spec.mana_requirements,
                payment=payment,
            )
        except ValueError:
            return False

    stack_ref = f"stack:aura_swap:{len(state.stack) + 1}:{source.object_id}"
    item = StackItem(
        stack_id=stack_ref,
        ref=stack_ref,
        kind="activated_ability",
        controller=actor,
        label="Aura swap",
        source_object_id=source.object_id,
        semantic_key=AURA_SWAP_HANDLER_ID,
        context={
            "currently_resolving": True,
            "accept": bool(accept),
            "selected_hand_object_id": selected_hand_object_id,
        },
    )
    with host.transaction():
        if new_pool is not None:
            state.players[actor].mana_pool = new_pool
        state.stack.append(item)
        try:
            committed = execute_aura_swap(
                host,
                actor,
                source_object_id,
                selected_hand_object_id,
                accept=accept,
                reason=reason,
            )
        finally:
            if state.stack and state.stack[-1] is item:
                state.stack.pop()
            elif item in state.stack:
                state.stack.remove(item)
    return committed


__all__ = [
    "AURA_SWAP_CAPABILITY",
    "AURA_SWAP_HANDLER_ID",
    "AURA_SWAP_MECHANIC",
    "AuraSwapSpec",
    "aura_swap_candidate_ids",
    "aura_swap_variable_cost",
    "build_aura_swap_activation_spec",
    "can_pay_aura_swap_cost",
    "dispatch_aura_swap",
    "execute_aura_swap",
    "parse_aura_swap_line",
]
