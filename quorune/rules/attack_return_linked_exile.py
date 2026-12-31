"""Neutral CR 603.2 / CR 607.2d / CR 400.7 owner for attack-triggered linked-exile return.

Handles clauses of the form:
    "Whenever this creature attacks, you may return an instant or sorcery card
     exiled with this creature to its owner's hand."

Also carries the immutable delve-linked exile receipt (``PaidDelveExile``)
from the original spell on the stack to the entering permanent incarnation so
that CR 607.2d linked-ability queries remain exact across:
- permanent entry identity version changes on stack -> battlefield,
- source departure while the attack trigger is on the stack,
- flicker / bounce re-casting (old links do not transfer to new incarnations),
- exiled cards leaving and re-entering exile (new logical ID invalidates links),
- spell copies (copies never inherit the original spell's delve exile).

Reuses existing trusted capabilities only (0 new capabilities):
- casting.payment.delve
- effect.choice.optional_fixed
- trigger.effect.fixed_event
- trigger.placement.apnap
- zone.change.destination_replacement
- zone.exile.linked_ability_pair
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import hashlib
from typing import Any

from ..continuous_effect_model import ContinuousObjectIdentity
from ..errors import GameRuleError
from ..linked_ability_exile_state import (
    linked_exile_snapshot,
    record_linked_ability_exile,
)
from ..linked_exile_return_model import (
    LINKED_ABILITY_BINDING_PREFIX,
    ExiledObjectIdentity,
    validate_linked_ability_binding,
)
from ..replacement.immutable import thaw_value
from ..zone_transitions import ZoneTransitionOwner


FIELD = "attack_return_linked_exile_version"
VERSION = 1

OPERATION = "return_linked_exile_to_owner_hand"
TEMPLATE_ID = "attack-return-linked-exile-type-hand-v1"
MECHANIC = "attack-return-linked-exile-type-hand"

ACTIVE_ZONE = "battlefield"
EVENT = "creature.attacks"

DELVE_LINKED_EXILE_PAIR = (
    LINKED_ABILITY_BINDING_PREFIX
    + hashlib.sha256(b"delve-linked-exile:v1").hexdigest()[:24]
)
PAID_DELVE_EXILE_FIELD = "paid_delve_exile"
CHOICE_HANDLER_ID = "choice.exile.attack-return-linked-type-hand.v1"

SUPPORTED_TYPE_GROUPS: tuple[tuple[str, ...], ...] = (
    ("instant", "sorcery"),
)

DEPENDENCIES: tuple[str, ...] = (
    "casting.payment.delve",
    "effect.choice.optional_fixed",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "zone.exile.linked_ability_pair",
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, "ability_pair", "card_types_any"})
_ALLOWED_OPTIONAL_FIELDS = frozenset({
    "reason",
    "_actor",
    "_stack_ref",
    "_source_object_id",
    "_source_logical_object_id",
    "_ability_pair",
    "_card_types_any",
    "_candidates",
    "_candidate_identities",
    "_chosen_ref",
    "_replacement_selections",
    "replacement_selections",
})


def attack_return_linked_exile_event_condition() -> dict[str, Any]:
    """Return the normalized self-attacks trigger condition."""
    return {"field": "card", "op": "eq", "value": "$source.ref"}


def _normalize_card_types(card_types_any: Sequence[str]) -> tuple[str, ...]:
    if not isinstance(card_types_any, (list, tuple)) or not card_types_any:
        raise ValueError("card_types_any must be a nonempty sequence of card types")
    normalized = tuple(str(t).strip().casefold() for t in card_types_any)
    if any(not t for t in normalized) or len(set(normalized)) != len(normalized):
        raise ValueError("card_types_any entries must be unique nonempty strings")
    if normalized not in SUPPORTED_TYPE_GROUPS:
        raise ValueError(f"Unsupported linked-exile card type group: {normalized!r}")
    return normalized


def attack_return_linked_exile_effect(
    card_types_any: Sequence[str] = ("instant", "sorcery"),
    *,
    ability_pair: str = DELVE_LINKED_EXILE_PAIR,
) -> dict[str, Any]:
    """Construct the closed effect payload for returning a linked exiled card."""
    validate_linked_ability_binding(ability_pair)
    normalized = _normalize_card_types(card_types_any)
    return {
        "op": OPERATION,
        FIELD: VERSION,
        "ability_pair": ability_pair,
        "card_types_any": list(normalized),
    }


def validate_effect_dict(effect: Mapping[str, Any]) -> dict[str, Any]:
    """Validate the closed effect schema (ignoring engine-bound runtime fields)."""
    if not isinstance(effect, Mapping):
        raise ValueError("Attack return linked exile effect must be a mapping")
    unknown = set(effect) - _ALLOWED_EFFECT_KEYS - _ALLOWED_OPTIONAL_FIELDS
    if unknown:
        raise ValueError(f"Unexpected fields in attack return linked exile effect: {sorted(unknown)!r}")
    if effect.get("op") != OPERATION:
        raise ValueError(f"Expected operation {OPERATION!r}, got {effect.get('op')!r}")
    if type(effect.get(FIELD)) is not int or effect.get(FIELD) != VERSION:
        raise ValueError(f"Expected {FIELD} == {VERSION}, got {effect.get(FIELD)!r}")
    ability_pair = effect.get("ability_pair")
    validate_linked_ability_binding(ability_pair)
    card_types = _normalize_card_types(effect.get("card_types_any"))
    return {
        "op": OPERATION,
        FIELD: VERSION,
        "ability_pair": ability_pair,
        "card_types_any": card_types,
    }


def attack_return_linked_exile_node_capabilities(
    *,
    effects: Sequence[Any],
    target_schema: Any = None,
    cost_schema: Any = None,
    active_zone: str | None = ACTIVE_ZONE,
    event: str | None = EVENT,
    event_condition: Any = None,
) -> tuple[str, ...]:
    """Return existing trusted capability dependencies for a valid compiled node."""
    if (
        cost_schema is not None
        or target_schema is not None
        or active_zone != ACTIVE_ZONE
        or event != EVENT
        or len(effects) != 1
    ):
        return ()
    if event_condition is not None and thaw_value(event_condition) != attack_return_linked_exile_event_condition():
        return ()
    try:
        validate_effect_dict(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def attack_return_linked_exile_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate a bound CardProgram and return its exact trusted dependencies."""
    required = attack_return_linked_exile_node_capabilities(
        effects=getattr(program, "effects", ()),
        target_schema=getattr(program, "target_schema", None),
        cost_schema=getattr(program, "cost_schema", None),
        active_zone=getattr(program, "active_zone", None),
        event=getattr(program, "event", None),
        event_condition=getattr(program, "event_condition", None),
    )
    if not required:
        raise ValueError("Invalid attack-return-linked-exile program shape")
    supplied = set(getattr(program, "capability_dependencies", ()) or ())
    if not set(required) <= supplied:
        raise ValueError("Attack-return-linked-exile program is missing required capabilities")
    if getattr(program, "handlers", ()):
        raise ValueError("Attack-return-linked-exile trigger cannot carry extra handlers")
    coverage = tuple(getattr(program, "coverage", ()) or ())
    if MECHANIC not in coverage:
        raise ValueError("Attack-return-linked-exile program is missing mechanic coverage")
    return required


@dataclass(frozen=True, slots=True)
class PaidDelveExile:
    """Immutable receipt carrying Delve-exiled incarnations from spell to entry."""

    spell: ContinuousObjectIdentity
    ability_pair: str
    exiled: tuple[ExiledObjectIdentity, ...]

    def __post_init__(self) -> None:
        validate_linked_ability_binding(self.ability_pair)
        if not self.exiled:
            raise ValueError("PaidDelveExile requires at least one exiled object identity")
        if any(not isinstance(row, ExiledObjectIdentity) for row in self.exiled):
            raise ValueError("PaidDelveExile entries must be typed ExiledObjectIdentity values")
        if any(row.object_id == self.spell.object_id for row in self.exiled):
            raise ValueError("A spell's delve payment cannot exile itself")
        ExiledObjectIdentity.decode_batch([row.to_dict() for row in self.exiled])

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "spell": self.spell.to_dict(),
            "ability_pair": self.ability_pair,
            "exiled": [row.to_dict() for row in self.exiled],
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "PaidDelveExile":
        if (
            not isinstance(value, Mapping)
            or set(value) != {"schema_version", "spell", "ability_pair", "exiled"}
            or type(value["schema_version"]) is not int
            or value["schema_version"] != 1
        ):
            raise ValueError("PaidDelveExile requires a closed schema_version=1 mapping")
        raw_exiled = value["exiled"]
        if not isinstance(raw_exiled, (list, tuple)) or not raw_exiled:
            raise ValueError("PaidDelveExile exiled list must be a nonempty sequence")
        identities = ExiledObjectIdentity.decode_batch(raw_exiled)
        return cls(
            spell=ContinuousObjectIdentity.from_dict(value["spell"]),
            ability_pair=value["ability_pair"],
            exiled=identities,
        )


def capture_paid_delve_exile(paid_card: Any, result_list: list[ExiledObjectIdentity]) -> None:
    """Record one actually exiled Delve payment card incarnation (non-token, non-copy)."""
    if (
        paid_card is None
        or getattr(paid_card, "zone", None) != "exile"
        or getattr(paid_card, "is_token", False)
        or getattr(paid_card, "is_spell_copy", False)
        or not getattr(paid_card, "is_card_object", True)
    ):
        return
    identity = ExiledObjectIdentity(
        paid_card.object_id,
        paid_card.ref,
        paid_card.logical_object_id,
    )
    if identity not in result_list:
        result_list.append(identity)


def bind_paid_delve_exile(
    item: Any,
    card: Any,
    exiled_objects: Sequence[ExiledObjectIdentity],
    *,
    ability_pair: str = DELVE_LINKED_EXILE_PAIR,
) -> None:
    """Bind Delve-exiled identities to the original spell on the stack."""
    exiled = tuple(exiled_objects)
    if not exiled:
        return
    if (
        getattr(item, "kind", None) != "spell"
        or getattr(item, "card_object_id", None) != card.object_id
        or card.zone != "stack"
        or getattr(card, "is_spell_copy", False)
        or PAID_DELVE_EXILE_FIELD in item.context
    ):
        raise GameRuleError("Only the original paid spell can bind its Delve exile")
    fact = PaidDelveExile(
        spell=ContinuousObjectIdentity(card.object_id, card.logical_object_id),
        ability_pair=ability_pair,
        exiled=exiled,
    )
    item.context[PAID_DELVE_EXILE_FIELD] = fact.to_dict()


def mark_resolving_delve_exile(host: Any, card: Any, item: Any) -> None:
    """Transfer a validated PaidDelveExile receipt onto the resolving stack card."""
    del host
    if (
        PAID_DELVE_EXILE_FIELD not in item.context
        or getattr(item, "kind", None) != "spell"
        or getattr(card, "is_spell_copy", False)
    ):
        return
    receipt = PaidDelveExile.from_dict(item.context[PAID_DELVE_EXILE_FIELD])
    if (
        card.zone != "stack"
        or getattr(item, "card_object_id", None) != card.object_id
        or receipt.spell != ContinuousObjectIdentity(card.object_id, card.logical_object_id)
    ):
        raise GameRuleError("A resolving Delve exile lost its original spell incarnation")
    card.annotations[PAID_DELVE_EXILE_FIELD] = receipt.to_dict()


def read_paid_delve_exile(card: Any) -> PaidDelveExile | None:
    """Read a validated PaidDelveExile receipt from a stack card annotation."""
    if getattr(card, "zone", None) != "stack" or PAID_DELVE_EXILE_FIELD not in card.annotations:
        return None
    return PaidDelveExile.from_dict(card.annotations[PAID_DELVE_EXILE_FIELD])


def commit_delve_exile_entry(host: Any, card: Any, departure: Any) -> tuple[ExiledObjectIdentity, ...]:
    """Commit CR 607.2d links on the entering permanent for still-exiled Delve cards."""
    fact = getattr(departure, "paid_delve_exile", None)
    if fact is None or card.zone != "battlefield":
        return ()
    if not isinstance(fact, PaidDelveExile):
        fact = PaidDelveExile.from_dict(fact)
    if (
        departure.origin != "stack"
        or fact.spell.object_id != card.object_id
        or fact.spell.logical_object_id != departure.logical_object_id
    ):
        raise GameRuleError("The Delve exile requires the original spell's successful entry")
    live_exiled = tuple(
        identity
        for identity in fact.exiled
        if identity.matches_exiled_card(host.state.cards.get(identity.object_id))
    )
    if not live_exiled:
        return ()
    return record_linked_ability_exile(
        host,
        source=ContinuousObjectIdentity(card.object_id, card.logical_object_id),
        ability_pair=fact.ability_pair,
        objects=live_exiled,
    )


def _card_matches_types(host: Any, card: Any, card_types_any: tuple[str, ...]) -> bool:
    if card is None or card.zone != "exile" or getattr(card, "face_down", False):
        return False
    if getattr(card, "is_token", False) or getattr(card, "is_spell_copy", False):
        return False
    if not getattr(card, "is_card_object", True):
        return False
    effective = host._effective_card_data(card)
    type_line = str(effective.get("type_line") or "")
    types, _, _ = host._type_parts(type_line)
    lowered = {str(t).casefold() for t in types}
    return bool(lowered.intersection(card_types_any))


def eligible_linked_exile_cards(
    host: Any,
    *,
    source_object_id: str,
    source_logical_object_id: str,
    ability_pair: str,
    card_types_any: tuple[str, ...],
) -> tuple[ExiledObjectIdentity, ...]:
    """Return still-exiled face-up cards matching the exact source incarnation and types."""
    source = ContinuousObjectIdentity(source_object_id, source_logical_object_id)
    snapshot = linked_exile_snapshot(host, source=source, ability_pair=ability_pair)
    result: list[ExiledObjectIdentity] = []
    for identity in snapshot.objects:
        card = host.state.cards.get(identity.object_id)
        if identity.matches_exiled_card(card) and _card_matches_types(host, card, card_types_any):
            result.append(identity)
    return tuple(result)


def _require_current_resolving_item(host: Any, stack_ref: str | None, label: str) -> Any:
    if type(stack_ref) is not str or not stack_ref:
        raise ValueError(f"{label} requires a resolving stack reference")
    for item in host.state.stack:
        if item.ref == stack_ref:
            return item
    raise ValueError(f"{label} lost its resolving stack item {stack_ref!r}")


def bind_attack_return_linked_exile(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind the triggering permanent incarnation and eligible linked-exile candidates."""
    if (
        "_actor" in raw_effect
        and "_stack_ref" in raw_effect
        and "_source_object_id" in raw_effect
        and "_source_logical_object_id" in raw_effect
        and "_candidate_identities" in raw_effect
    ):
        return dict(raw_effect)
    spec = validate_effect_dict(raw_effect)
    source_object_id = getattr(item, "source_object_id", None)
    if type(source_object_id) is not str or not source_object_id:
        raise ValueError("Attack return linked exile trigger is missing its source_object_id")
    context = getattr(item, "context", None) or {}
    source_logical_object_id = context.get("source_logical_object_id")
    if type(source_logical_object_id) is not str or not source_logical_object_id:
        source_card = host.state.cards.get(source_object_id)
        if source_card is None or source_card.zone != "battlefield":
            raise ValueError(
                "Attack return linked exile trigger lost its source permanent incarnation"
            )
        source_logical_object_id = source_card.logical_object_id
    identities = eligible_linked_exile_cards(
        host,
        source_object_id=source_object_id,
        source_logical_object_id=source_logical_object_id,
        ability_pair=spec["ability_pair"],
        card_types_any=spec["card_types_any"],
    )
    return {
        **dict(raw_effect),
        "op": OPERATION,
        FIELD: VERSION,
        "ability_pair": spec["ability_pair"],
        "card_types_any": list(spec["card_types_any"]),
        "_actor": str(item.controller),
        "_stack_ref": str(item.ref),
        "_source_object_id": source_object_id,
        "_source_logical_object_id": source_logical_object_id,
        "_ability_pair": spec["ability_pair"],
        "_card_types_any": list(spec["card_types_any"]),
        "_candidates": [identity.ref for identity in identities],
        "_candidate_identities": [identity.to_dict() for identity in identities],
    }


def resolve_return_linked_exile_to_owner_hand(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str = "",
) -> dict[str, Any]:
    """Return the optionally chosen linked exiled card to its owner's hand (CR 400.3, 607.2d)."""
    if operation != OPERATION:
        raise ValueError(f"Unsupported operation {operation!r}")
    spec = validate_effect_dict(effect)
    stack_ref = effect.get("_stack_ref")
    item = _require_current_resolving_item(host, stack_ref, "Attack return linked exile")
    if item.controller != actor:
        raise ValueError("Attack return linked exile controller mismatch")
    chosen_ref = effect.get("_chosen_ref")
    if chosen_ref is None:
        return {"returned": False, "reason": "declined"}
    if type(chosen_ref) is not str or not chosen_ref:
        raise ValueError("Chosen linked exile ref must be a nonempty string")
    source_object_id = effect.get("_source_object_id")
    source_logical_object_id = effect.get("_source_logical_object_id")
    if (
        type(source_object_id) is not str
        or not source_object_id
        or type(source_logical_object_id) is not str
        or not source_logical_object_id
    ):
        raise ValueError("Attack return linked exile is missing source incarnation identity")
    raw_identities = effect.get("_candidate_identities")
    if not isinstance(raw_identities, (list, tuple)) or not raw_identities:
        raise ValueError("Attack return linked exile has no bound eligible candidates")
    bound_identities = ExiledObjectIdentity.decode_batch(raw_identities)
    bound_by_ref = {identity.ref: identity for identity in bound_identities}
    expected = bound_by_ref.get(chosen_ref)
    if expected is None:
        raise ValueError(f"Card {chosen_ref!r} was not an eligible linked exiled choice")
    live = eligible_linked_exile_cards(
        host,
        source_object_id=source_object_id,
        source_logical_object_id=source_logical_object_id,
        ability_pair=spec["ability_pair"],
        card_types_any=spec["card_types_any"],
    )
    if expected not in live:
        raise ValueError(f"Card {chosen_ref!r} is no longer an eligible linked exiled card")
    card = host.state.cards.get(expected.object_id)
    if card is None or not expected.matches_exiled_card(card):
        raise ValueError(f"Card {chosen_ref!r} changed incarnation before returning")
    replacement_selections = tuple(
        effect.get("_replacement_selections") or effect.get("replacement_selections") or ()
    )
    moved = ZoneTransitionOwner(host).move_card(
        card.object_id,
        "hand",
        reason=reason or "Return linked exiled card to its owner's hand",
        replacement_selections=replacement_selections,
        semantic_events=True,
    )
    return {
        "returned": moved.zone == "hand",
        "card_ref": moved.ref,
        "owner": moved.owner,
        "destination": moved.zone,
    }


__all__ = [
    "ACTIVE_ZONE",
    "CHOICE_HANDLER_ID",
    "DELVE_LINKED_EXILE_PAIR",
    "DEPENDENCIES",
    "EVENT",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "PAID_DELVE_EXILE_FIELD",
    "PaidDelveExile",
    "SUPPORTED_TYPE_GROUPS",
    "TEMPLATE_ID",
    "VERSION",
    "attack_return_linked_exile_effect",
    "attack_return_linked_exile_event_condition",
    "attack_return_linked_exile_node_capabilities",
    "attack_return_linked_exile_runtime_dependencies",
    "bind_attack_return_linked_exile",
    "bind_paid_delve_exile",
    "capture_paid_delve_exile",
    "commit_delve_exile_entry",
    "eligible_linked_exile_cards",
    "mark_resolving_delve_exile",
    "read_paid_delve_exile",
    "resolve_return_linked_exile_to_owner_hand",
    "validate_effect_dict",
]
