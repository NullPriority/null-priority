"""Neutral runtime and capability helper for end-step opponent-graveyard library reanimation.

CR 110.2, 115.1a, 400.7, 603.3d, 608.2b, 608.2c, 608.2h:
"At the beginning of your end step, choose target artifact or creature card in
an opponent's graveyard that was put there from their library this turn. Put it
onto the battlefield under your control."

Reuses ``quorune.turn_history.current_graveyard_incarnation_qualifies`` with
``qualification='library_arrival_this_turn'`` and canonical
``quorune.zone_transitions.ZoneTransitionOwner.move_card`` so provenance,
multiplayer ownership vs. control, replacements, and replay stay authoritative.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..controller_creature_keyword_absence import is_controller_end_step_schedule
from ..effect_contracts import REANIMATE_OPERATION
from ..external_entry_state_model import PERMANENT_CARD_TYPES
from ..replacement.immutable import thaw_value


TEMPLATE = "end-step-opponent-gy-library-reanimate-v1"
PREDICATE = "current_turn_library_arrival"
QUALIFICATION = "library_arrival_this_turn"
OPERATION = "opponent_gy_library_reanimate"
CAPABILITY = "target.graveyard.opponent_current_turn_library_arrival"
MECHANIC = "opponent-gy-library-reanimate"

SUPPORTED_PERMANENT_TYPES = PERMANENT_CARD_TYPES
SUPPORTED_OWNER_RELATIONS = frozenset({"opponent", "any", "you"})

DEPENDENCIES = (
    CAPABILITY,
    "zone.reanimate.fixed_target",
    "target.revalidate_resolution",
    "trigger.placement.apnap",
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", "card", "controller", "tapped"})
_ALLOWED_SCHEMA_KEYS = frozenset(
    {"zones", "categories", "owner_relation", "types_any", "predicate", "count"}
)


@dataclass(frozen=True, slots=True)
class OpponentGyLibraryReanimateResult:
    """Committed outcome of resolving one library-arrival graveyard reanimation."""

    target_ref: str | None
    object_id: str | None
    previous_logical_object_id: str | None
    new_logical_object_id: str | None
    owner: str | None
    controller: str | None
    destination: str | None
    reanimated: bool
    fizzled: bool
    fizzle_reason: str | None


def canonical_types_any(types_any: Iterable[str]) -> tuple[str, ...]:
    """Validate and canonically sort a nonempty set of permanent card types."""
    if isinstance(types_any, (str, bytes)) or not isinstance(types_any, Iterable):
        raise ValueError("types_any must be a nonempty iterable of permanent card type names")
    seen: set[str] = set()
    for raw in types_any:
        if type(raw) is not str:
            raise ValueError("Permanent card type entries must be strings")
        value = raw.strip().casefold()
        if value not in SUPPORTED_PERMANENT_TYPES:
            raise ValueError(f"Unsupported permanent card type: {raw!r}")
        if value in seen:
            raise ValueError(f"Duplicate permanent card type: {raw!r}")
        seen.add(value)
    if not seen:
        raise ValueError("types_any must contain at least one permanent card type")
    return tuple(sorted(seen))


def _validate_owner_relation(owner_relation: Any) -> str:
    if type(owner_relation) is not str or owner_relation not in SUPPORTED_OWNER_RELATIONS:
        raise ValueError(f"Unsupported owner_relation: {owner_relation!r}")
    return owner_relation


def opponent_gy_library_reanimate_target_schema(
    *,
    types_any: Iterable[str] = ("artifact", "creature"),
    owner_relation: str = "opponent",
) -> dict[str, Any]:
    """Return the closed target schema for a card put into a graveyard from library this turn."""
    canonical_types = canonical_types_any(types_any)
    relation = _validate_owner_relation(owner_relation)
    return {
        "zones": ["graveyard"],
        "categories": ["card"],
        "owner_relation": relation,
        "types_any": list(canonical_types),
        "predicate": PREDICATE,
        "count": 1,
    }


def opponent_gy_library_reanimate_effect(
    *,
    controller: str = "$controller",
    card: str = "$target.0",
    tapped: bool = False,
) -> dict[str, Any]:
    """Return the canonical reanimate effect dict putting the target onto the battlefield."""
    if type(controller) is not str or not controller.strip():
        raise ValueError("Reanimate controller must be a nonempty string")
    if type(card) is not str or not card.strip():
        raise ValueError("Reanimate card reference must be a nonempty string")
    if type(tapped) is not bool:
        raise ValueError("Reanimate tapped flag must be a boolean")
    return {
        "op": REANIMATE_OPERATION,
        "card": card,
        "controller": controller,
        "tapped": tapped,
    }


def _card_effective_types(host: Any, card: Any) -> set[str]:
    data = host._effective_card_data(card)
    if not isinstance(data, Mapping):
        raise ValueError("Effective card characteristics must be a mapping")
    type_line = str(data.get("type_line") or "")
    card_types = host._type_parts(type_line)[0]
    return {str(t).casefold() for t in card_types}


def _owner_relation_matches(
    host: Any,
    card: Any,
    *,
    actor: str | None,
    owner_relation: str,
) -> bool:
    if owner_relation == "any":
        return True
    if actor is None:
        return True
    if type(actor) is not str or not actor:
        return False
    if owner_relation == "opponent":
        return card.owner != actor and card.owner in host.active_seats
    if owner_relation == "you":
        return card.owner == actor
    return False


def target_matches(
    host: Any,
    card: Any,
    types: Iterable[str],
    *,
    actor: str | None = None,
    owner_relation: str = "opponent",
    types_any: Iterable[str] = ("artifact", "creature"),
) -> bool:
    """Return True iff ``card`` is a legal graveyard card put there from library this turn.

    Directly delegates provenance checking to
    ``quorune.turn_history.current_graveyard_incarnation_qualifies`` with
    ``qualification='library_arrival_this_turn'``.
    """
    from ..turn_history import current_graveyard_incarnation_qualifies

    relation = _validate_owner_relation(owner_relation)
    allowed = canonical_types_any(types_any)
    if card is None or not getattr(card, "is_card_object", False) or card.zone != "graveyard":
        return False
    if not _owner_relation_matches(host, card, actor=actor, owner_relation=relation):
        return False
    effective_types = {str(t).casefold() for t in types}
    if not (effective_types & set(allowed) & SUPPORTED_PERMANENT_TYPES):
        return False
    return current_graveyard_incarnation_qualifies(
        host.state.turn_history,
        turn_sequence=host.state.turn_sequence,
        card=card,
        qualification=QUALIFICATION,
    )


def eligible_opponent_gy_library_targets(
    host: Any,
    *,
    actor: str,
    types_any: Iterable[str] = ("artifact", "creature"),
    owner_relation: str = "opponent",
) -> tuple[Any, ...]:
    """Return all currently legal graveyard targets for ``actor`` in deterministic order."""
    relation = _validate_owner_relation(owner_relation)
    allowed = canonical_types_any(types_any)
    eligible: list[Any] = []
    for card in host.state.cards.values():
        if not getattr(card, "is_card_object", False) or card.zone != "graveyard":
            continue
        if not _owner_relation_matches(host, card, actor=actor, owner_relation=relation):
            continue
        types = _card_effective_types(host, card)
        if target_matches(
            host,
            card,
            types,
            actor=actor,
            owner_relation=relation,
            types_any=allowed,
        ):
            eligible.append(card)
    eligible.sort(key=lambda entry: (entry.ref, entry.object_id))
    return tuple(eligible)


def _fizzle(
    target_ref: str | None,
    reason: str,
    *,
    object_id: str | None = None,
    previous_logical_object_id: str | None = None,
    owner: str | None = None,
) -> OpponentGyLibraryReanimateResult:
    return OpponentGyLibraryReanimateResult(
        target_ref=target_ref,
        object_id=object_id,
        previous_logical_object_id=previous_logical_object_id,
        new_logical_object_id=None,
        owner=owner,
        controller=None,
        destination=None,
        reanimated=False,
        fizzled=True,
        fizzle_reason=reason,
    )


def resolve_opponent_gy_library_reanimate(
    host: Any,
    *,
    actor: str,
    target_ref: str | None,
    expected_logical_object_id: str | None = None,
    types_any: Iterable[str] = ("artifact", "creature"),
    owner_relation: str = "opponent",
    tapped: bool = False,
    reason: str = OPERATION,
    replacement_selections: Sequence[str | Mapping[str, Any]] = (),
    stack_item: Any | None = None,
) -> OpponentGyLibraryReanimateResult:
    """Revalidate the targeted graveyard card and put it onto the battlefield under ``actor``.

    Guarantees:
    - Invalid ``actor``, mismatched ``stack_item.controller``, or malformed spec fail
      closed with ``GameRuleError`` before any state mutation.
    - Missing target, departed card, changed incarnation, wrong owner, wrong card
      type, or non-library/previous-turn arrival fizzle cleanly with zero mutation.
    - Moves the card via canonical ``ZoneTransitionOwner.move_card`` preserving
      original owner in multiplayer while assigning ``controller=actor``.
    """
    from ..errors import GameRuleError
    from ..turn_history import current_graveyard_incarnation_qualifies
    from ..zone_transitions import ZoneTransitionOwner

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Opponent-graveyard library reanimate requires an active acting player")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")
    try:
        allowed = canonical_types_any(types_any)
        relation = _validate_owner_relation(owner_relation)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    if type(tapped) is not bool:
        raise GameRuleError("Reanimate tapped flag must be a boolean")
    if not isinstance(replacement_selections, (list, tuple)):
        raise GameRuleError("Reanimate replacement selections must be a sequence")

    if target_ref is None or type(target_ref) is not str or not target_ref:
        return _fizzle(target_ref if isinstance(target_ref, str) else None, "no_target")

    card = next(
        (
            entry
            for entry in host.state.cards.values()
            if entry.ref == target_ref
            and getattr(entry, "is_card_object", False)
            and entry.zone == "graveyard"
        ),
        None,
    )
    if card is None:
        return _fizzle(target_ref, "left_graveyard")

    prev_logical = card.logical_object_id
    if expected_logical_object_id is not None and prev_logical != expected_logical_object_id:
        return _fizzle(
            target_ref,
            "incarnation_changed",
            object_id=card.object_id,
            previous_logical_object_id=prev_logical,
            owner=card.owner,
        )

    if not _owner_relation_matches(host, card, actor=actor, owner_relation=relation):
        return _fizzle(
            target_ref,
            "illegal_owner",
            object_id=card.object_id,
            previous_logical_object_id=prev_logical,
            owner=card.owner,
        )

    try:
        card_types = _card_effective_types(host, card)
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise GameRuleError("Could not evaluate targeted graveyard card's effective types") from exc
    if not (card_types & set(allowed) & SUPPORTED_PERMANENT_TYPES):
        return _fizzle(
            target_ref,
            "illegal_type",
            object_id=card.object_id,
            previous_logical_object_id=prev_logical,
            owner=card.owner,
        )

    if not current_graveyard_incarnation_qualifies(
        host.state.turn_history,
        turn_sequence=host.state.turn_sequence,
        card=card,
        qualification=QUALIFICATION,
    ):
        return _fizzle(
            target_ref,
            "not_from_library_this_turn",
            object_id=card.object_id,
            previous_logical_object_id=prev_logical,
            owner=card.owner,
        )

    moved = ZoneTransitionOwner(host).move_card(
        card.object_id,
        "battlefield",
        controller=actor,
        putting_player=actor,
        tapped=tapped,
        reason=reason,
        semantic_events=True,
        replacement_selections=tuple(replacement_selections),
    )
    entered_battlefield = moved.zone == "battlefield"
    return OpponentGyLibraryReanimateResult(
        target_ref=target_ref,
        object_id=moved.object_id,
        previous_logical_object_id=prev_logical,
        new_logical_object_id=moved.logical_object_id,
        owner=moved.owner,
        controller=moved.controller,
        destination=moved.zone,
        reanimated=entered_battlefield,
        fizzled=False,
        fizzle_reason=None,
    )


def _matches_exact_effect(effect: Any) -> bool:
    if not isinstance(effect, Mapping):
        return False
    raw = thaw_value(effect)
    return (
        isinstance(raw, Mapping)
        and set(raw) == _ALLOWED_EFFECT_KEYS
        and raw.get("op") == REANIMATE_OPERATION
        and raw.get("card") == "$target.0"
        and raw.get("controller") == "$controller"
        and type(raw.get("tapped")) is bool
        and raw.get("tapped") is False
    )


def _matches_exact_target_schema(
    target_schema: Any,
    *,
    owner_relation: str = "opponent",
) -> bool:
    if not isinstance(target_schema, Mapping):
        return False
    raw = thaw_value(target_schema)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_SCHEMA_KEYS
        or type(raw.get("count")) is not int
        or raw.get("count") != 1
        or raw.get("zones") != ["graveyard"]
        or raw.get("categories") != ["card"]
        or raw.get("owner_relation") != owner_relation
        or raw.get("predicate") != PREDICATE
    ):
        return False
    raw_types = raw.get("types_any")
    if not isinstance(raw_types, list):
        return False
    try:
        canonical = canonical_types_any(raw_types)
    except ValueError:
        return False
    return raw_types == list(canonical)


def node_dependencies(effects: Any, target_schema: Any) -> tuple[str, ...]:
    """Return capability dependencies when effects and target_schema match this owner exactly."""
    if (
        not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not _matches_exact_effect(effects[0])
        or not _matches_exact_target_schema(target_schema, owner_relation="opponent")
    ):
        return ()
    return DEPENDENCIES


def runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching end-step trigger program."""
    schema = getattr(program, "target_schema", None)
    deps = getattr(program, "capability_dependencies", ()) or ()
    marked = isinstance(schema, Mapping) and schema.get("predicate") == PREDICATE
    if not marked and CAPABILITY not in deps:
        return ()
    required = node_dependencies(getattr(program, "effects", ()), schema)
    if (
        not required
        or (getattr(program, "event", None), getattr(program, "active_zone", None))
        != ("step.begin", "battlefield")
        or not is_controller_end_step_schedule(getattr(program, "event_condition", None))
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "handlers", ())
    ):
        raise ValueError(
            "Opponent-graveyard library reanimate requires its exact end-step battlefield trigger program"
        )
    return required


__all__ = [
    "CAPABILITY",
    "DEPENDENCIES",
    "MECHANIC",
    "OPERATION",
    "OpponentGyLibraryReanimateResult",
    "PREDICATE",
    "QUALIFICATION",
    "SUPPORTED_OWNER_RELATIONS",
    "SUPPORTED_PERMANENT_TYPES",
    "TEMPLATE",
    "canonical_types_any",
    "eligible_opponent_gy_library_targets",
    "node_dependencies",
    "opponent_gy_library_reanimate_effect",
    "opponent_gy_library_reanimate_target_schema",
    "resolve_opponent_gy_library_reanimate",
    "runtime_dependencies",
    "target_matches",
]
