"""Return target <subtype> card from your graveyard to your hand, gaining life equal to its power.

CR 107.1b, 115.1, 119.3, 400.2, 400.3, 400.7, 608.2b, 608.2c, 608.2h:
"Whenever this creature enters or attacks, return target <Subtype> card from your
graveyard to your hand. You gain life equal to that card's power."
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..creature_subtypes import canonical_creature_subtype
from ..object_query import exact_numeric_characteristic
from ..replacement.immutable import thaw_value
from ..semantic_runtime.intents import ReturnGraveyardCardToOwnerHandIntent
from .committed_quantity_followups import (
    CommittedQuantityFollowup,
    fixed_quantity_effect,
    quantity_followup_from_count,
)
from .event_subscriptions import FixedEventSubscription, fixed_event_subscription_condition
from .graveyard_card_targets import OwnGraveyardCardTargetSpec
from .rdup_6_common import (
    build_subtype_marker_effect,
    canonical_subtype_or_raise,
    validate_subtype_marker_effect,
)

FIELD = "subtype_gy_return_power_life"
VERSION = 1
TEMPLATE = "fixed-subtype-gy-return-power-life-v1"
MECHANIC = "return-to-owner-hand"
REQUIRED_MECHANICS = frozenset({MECHANIC, "cr-115-targets", "cr-119-life"})
DEPENDENCIES = (
    "card.return.own_graveyard_to_owner_hand",
    "life.change.effect",
    "target.revalidate_resolution",
    "zone.change.destination_replacement",
)
_LIFE_PER_POINT = fixed_quantity_effect({"op": "life", "player": "$controller", "delta": 1})


def _source_ref_condition() -> dict[str, Any]:
    return {"field": "card", "op": "eq", "value": "$source.ref"}


def _allowed_trigger_conditions() -> tuple[tuple[str, str, Any], ...]:
    source = _source_ref_condition()
    enters_or_attacks = fixed_event_subscription_condition((
        FixedEventSubscription("permanent.enter", source),
        FixedEventSubscription("creature.attacks", source),
    ))
    return (
        ("permanent.enter", "battlefield", enters_or_attacks),
        ("permanent.enter", "battlefield", source),
        ("permanent.enter.self", "battlefield", None),
        ("creature.attacks", "battlefield", source),
        ("creature.attacks.self", "battlefield", None),
        ("resolve", "stack", None),
    )


def subtype_gy_return_power_life_target_schema(subtype: str) -> dict[str, Any]:
    """Build the closed own-graveyard target schema matching any card of ``subtype``."""
    canonical = canonical_creature_subtype(subtype)
    if canonical is None:
        raise ValueError(f"Unsupported subtype for graveyard return power life: {subtype!r}")
    return OwnGraveyardCardTargetSpec(None, subtypes_any=(canonical.casefold(),)).to_target_schema()


def subtype_gy_return_power_life_effect(
    subtype: str,
    *,
    card: str = "$target.0",
) -> dict[str, Any]:
    """Build the closed effect descriptor for returning a subtype card and gaining its power as life."""
    return build_subtype_marker_effect(
        op="return_graveyard_card_to_owner_hand",
        field=FIELD,
        version=VERSION,
        subtype=subtype,
        error_prefix="Unsupported subtype graveyard return power life",
        card=card,
    )


def validate_subtype_gy_return_power_life(
    effect: Mapping[str, Any],
    *,
    materialized: bool = False,
) -> str:
    """Validate an unmaterialized or materialized effect descriptor and return its canonical subtype."""
    return validate_subtype_marker_effect(
        effect,
        op="return_graveyard_card_to_owner_hand",
        field=FIELD,
        version=VERSION,
        label="Subtype graveyard return power life",
        materialized=materialized,
    )


def subtype_gy_return_power_life_node_capabilities(
    effects: Any,
    target_schema: Any,
    mechanics: Any,
) -> tuple[str, ...]:
    """Return required capabilities when effects, target schema, and mechanics match this owner exactly."""
    if (
        not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or not REQUIRED_MECHANICS.issubset(mechanics)
        or not isinstance(target_schema, Mapping)
    ):
        return ()
    try:
        subtype = validate_subtype_gy_return_power_life(effects[0])
        expected_target = subtype_gy_return_power_life_target_schema(subtype)
    except (TypeError, ValueError):
        return ()
    schema = thaw_value(target_schema)
    if (
        not isinstance(schema, Mapping)
        or type(schema.get("count")) is not int
        or schema != expected_target
    ):
        return ()
    return DEPENDENCIES


def _program_trigger_frame_valid(program: Any) -> bool:
    event = getattr(program, "event", None)
    active_zone = getattr(program, "active_zone", None)
    condition = thaw_value(getattr(program, "event_condition", None))
    for allowed_event, allowed_zone, allowed_condition in _allowed_trigger_conditions():
        if event == allowed_event and active_zone == allowed_zone and condition == allowed_condition:
            return True
    return False


def subtype_gy_return_power_life_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate a complete compiled program carrying this mechanic and return its dependencies."""
    from .effect_shape_walkers import nested_effects

    source = getattr(program, "provenance", {}) or {}
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    has_field = any(isinstance(e, Mapping) and FIELD in e for e in nested_effects((effects, handlers)))
    if source.get("template_id") != TEMPLATE and not has_field:
        return ()
    required = subtype_gy_return_power_life_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
        getattr(program, "coverage", ()),
    )
    if (
        not required
        or handlers
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or not _program_trigger_frame_valid(program)
    ):
        raise ValueError(
            "Subtype graveyard return power life requires its complete targeted ability and matching subtype schema"
        )
    if getattr(program, "event", None) == "resolve" and "spell_resolution" not in (
        getattr(program, "coverage", ()) or ()
    ):
        raise ValueError("Spell subtype graveyard return power life requires spell_resolution coverage")
    return required


def is_closed_subtype_gy_return_power_life_program(program: Any) -> bool:
    """Return whether ``program`` satisfies this owner's closed capability contract."""
    if (getattr(program, "provenance", {}) or {}).get("template_id") != TEMPLATE:
        return False
    try:
        required = subtype_gy_return_power_life_runtime_dependencies(program)
    except (KeyError, TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(getattr(program, "capability_dependencies", ()) or ())


def clamped_card_power(card: Any, effective: Mapping[str, Any]) -> int:
    """Return a graveyard card's effective power clamped to >= 0 (CR 107.1b, 119.3).

    Non-creature cards with no printed power (e.g. kindred instants/sorceries) yield 0.
    Negative effective power is clamped to 0 so no negative life gain is emitted.
    """
    value = exact_numeric_characteristic(card, effective, "power")
    if value is None or value <= 0:
        return 0
    return value


@dataclass(frozen=True, slots=True)
class ReturnGraveyardCardSubtypePowerLifeIntent(ReturnGraveyardCardToOwnerHandIntent):
    """Intent to return a matching-subtype graveyard card to hand and gain life equal to its power."""

    subtype: str = ""

    def __post_init__(self) -> None:
        ReturnGraveyardCardToOwnerHandIntent.__post_init__(self)
        canonical_subtype_or_raise(
            self.subtype,
            error_message="Subtype graveyard return power life requires a canonical subtype",
        )


def commit_subtype_gy_return_power_life(
    sink: Any,
    intent: ReturnGraveyardCardSubtypePowerLifeIntent,
) -> CommittedQuantityFollowup:
    """Atomically return the targeted subtype card and emit the clamped life-gain follow-up.

    Guarantees:
    - If ``target_snapshot`` is present and the card left the graveyard or changed incarnation,
      fizzles cleanly with an empty follow-up (no return, no life gained).
    - Inspects effective subtype and power while the card is still public in the graveyard (CR 608.2h).
    - Wrong owner or non-physical card fails closed via ``return_graveyard_card_to_owner_hand``.
    - If the card no longer has the required subtype at resolution (CR 608.2b), does not move it
      and gains no life.
    - Negative effective power and missing power (kindred instants/sorceries) clamp to 0 (CR 107.1b).
    - Emits canonical ``{"op": "life", "player": "$controller", "delta": N}`` so all life-gain
      replacement and prohibition effects apply naturally.
    """
    from .. import return_to_hand
    from ..selection.target_query import target_identity_matches_snapshot

    if intent.target_snapshot is not None:
        if not target_identity_matches_snapshot(sink, intent.object_ref, intent.target_snapshot):
            return CommittedQuantityFollowup(())
    card = sink._resolve_object(intent.actor, intent.object_ref, zones={"graveyard"})
    if card.owner != intent.actor or not bool(getattr(card, "is_card_object", True)):
        raise return_to_hand.ReturnToHandError(
            "Graveyard return requires a physical card owned by the acting player"
        )
    # Inspect effective subtype and power while the card is still public in the graveyard (CR 608.2h).
    effective = sink._effective_card_data(card)
    _, subtypes, _ = sink._type_parts(str(effective.get("type_line") or ""))
    if intent.subtype not in {str(part).casefold() for part in subtypes}:
        return CommittedQuantityFollowup(())
    life_amount = clamped_card_power(card, effective)
    result = return_to_hand.return_graveyard_card_to_owner_hand(
        sink,
        intent.object_ref,
        actor=intent.actor,
        reason=intent.reason,
        replacement_selections=intent.replacement_selections,
        target_snapshot=intent.target_snapshot,
        scope=intent.scope,
    )
    if result is None:
        return CommittedQuantityFollowup(())
    return quantity_followup_from_count(_LIFE_PER_POINT, life_amount)


__all__ = [
    "DEPENDENCIES",
    "FIELD",
    "MECHANIC",
    "REQUIRED_MECHANICS",
    "ReturnGraveyardCardSubtypePowerLifeIntent",
    "TEMPLATE",
    "VERSION",
    "clamped_card_power",
    "commit_subtype_gy_return_power_life",
    "is_closed_subtype_gy_return_power_life_program",
    "subtype_gy_return_power_life_effect",
    "subtype_gy_return_power_life_node_capabilities",
    "subtype_gy_return_power_life_runtime_dependencies",
    "subtype_gy_return_power_life_target_schema",
    "validate_subtype_gy_return_power_life",
]
