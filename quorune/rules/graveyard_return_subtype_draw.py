"""Return target creature card from your graveyard to your hand, drawing if it matches a subtype."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import re
from typing import Any

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import ReturnGraveyardCardToOwnerHandIntent
from .committed_quantity_followups import CommittedQuantityFollowup
from .rdup_6_common import (
    build_subtype_marker_effect,
    canonical_subtype_or_raise,
    match_subtype_marker_template,
    subtype_marker_node_capabilities,
    validate_subtype_marker_effect,
)

FIELD = "graveyard_return_subtype_draw"
VERSION = 115
TEMPLATE = "fixed-graveyard-return-subtype-draw-v1"
MECHANIC = "return-to-owner-hand"
OWN_CREATURE_TARGET = {
    "zones": ["graveyard"],
    "categories": ["card"],
    "types_any": ["creature"],
    "owner_relation": "you",
    "count": 1,
}
DEPENDENCIES = (
    "card.return.own_graveyard_to_owner_hand",
    "target.revalidate_resolution",
    "zone.change.destination_replacement",
    "zone.draw.library_to_hand",
)
_PATTERN = re.compile(
    r"Return target creature card from your graveyard to your hand\. "
    r"If it['’]s an? (?P<subtype>[A-Za-z][A-Za-z'-]*) card, draw a card\.",
    re.IGNORECASE,
)


def graveyard_return_subtype_draw_effect(
    subtype: str,
    *,
    card: str = "$target.0",
) -> dict[str, Any]:
    return build_subtype_marker_effect(
        op="return_graveyard_card_to_owner_hand",
        field=FIELD,
        version=VERSION,
        subtype=subtype,
        error_prefix="Unsupported graveyard return subtype check",
        card=card,
    )


def validate_graveyard_return_subtype_draw(
    effect: Mapping[str, Any],
    *,
    materialized: bool = False,
) -> str:
    return validate_subtype_marker_effect(
        effect,
        op="return_graveyard_card_to_owner_hand",
        field=FIELD,
        version=VERSION,
        label="Graveyard return subtype draw",
        materialized=materialized,
    )


def graveyard_return_subtype_draw_template(text: str):
    return match_subtype_marker_template(
        text,
        pattern=_PATTERN,
        template_id=TEMPLATE,
        effect_builder=graveyard_return_subtype_draw_effect,
        target_schema=OWN_CREATURE_TARGET,
        mechanics=(MECHANIC, "cr-115-targets", "cr-121-drawing-a-card"),
    )


def graveyard_return_subtype_draw_node_capabilities(
    effects,
    target_schema,
    mechanics,
) -> tuple[str, ...]:
    return subtype_marker_node_capabilities(
        effects,
        target_schema,
        mechanics,
        required_mechanics={MECHANIC, "cr-115-targets", "cr-121-drawing-a-card"},
        expected_target=OWN_CREATURE_TARGET,
        validator=validate_graveyard_return_subtype_draw,
        dependencies=DEPENDENCIES,
    )


def graveyard_return_subtype_draw_runtime_dependencies(program) -> tuple[str, ...]:
    """Bind the complete printed spell, independently of its declared dependencies."""
    from .effect_shape_walkers import nested_effects

    source = getattr(program, "provenance", {}) or {}
    if source.get("template_id") != TEMPLATE and not any(FIELD in e for e in nested_effects(program.effects)):
        return ()
    required = graveyard_return_subtype_draw_node_capabilities(
        program.effects, program.target_schema, program.coverage,
    )
    # The generic descriptor codec also supports resolved references and other
    # subtypes. Only the reviewed Zombie result is closed for a printed spell.
    face = source.get("face_id")
    ability = getattr(program, "ability_id", None)
    oracle = getattr(program, "oracle_id", None)
    if (not required or source.get("template_id") != TEMPLATE or "components" in source
            or type(face) is not str or not face.strip() or len(face.split(":")) != 1
            or ability != f"spell:{face}" or type(oracle) is not str or not oracle.strip()
            or getattr(program, "key", None) != f"{oracle}:{ability}"
            or (program.event, program.active_zone, program.destination) != ("resolve", "stack", "graveyard")
            or program.handlers or program.cost_schema is not None or program.event_condition is not None
            or program.trigger_limit is not None or "spell_resolution" not in program.coverage
            or type(program.target_schema["count"]) is not int
            or dict(program.effects[0]) != graveyard_return_subtype_draw_effect("zombie")):
        raise ValueError("Subtype draw requires the complete owned creature return and Zombie condition")
    return required


def is_closed_graveyard_return_subtype_draw_program(program) -> bool:
    if (getattr(program, "provenance", {}) or {}).get("template_id") != TEMPLATE:
        return False
    try:
        required = graveyard_return_subtype_draw_runtime_dependencies(program)
    except (KeyError, TypeError, ValueError):
        return False
    return bool(required) and set(required) == set(program.capability_dependencies)


@dataclass(frozen=True, slots=True)
class ReturnGraveyardCardSubtypeDrawIntent(ReturnGraveyardCardToOwnerHandIntent):
    draw_if_subtype: str = ""

    def __post_init__(self) -> None:
        ReturnGraveyardCardToOwnerHandIntent.__post_init__(self)
        canonical_subtype_or_raise(
            self.draw_if_subtype,
            error_message="Graveyard return subtype draw requires a canonical subtype",
        )


def commit_graveyard_return_subtype_draw(
    sink: Any,
    intent: ReturnGraveyardCardSubtypeDrawIntent,
) -> CommittedQuantityFollowup | None:
    from .. import return_to_hand

    card = sink._resolve_object(intent.actor, intent.object_ref, zones={"graveyard"})
    # Inspect the card's subtype while it is still public in the graveyard (CR 608.2h).
    effective = sink._effective_card_data(card)
    _, subtypes, _ = sink._type_parts(str(effective.get("type_line") or ""))
    matches = intent.draw_if_subtype in subtypes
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
        return None
    if not matches:
        return CommittedQuantityFollowup(())
    return CommittedQuantityFollowup((FrozenMap({
        "op": "draw",
        "player": intent.actor,
        "count": 1,
        "private": True,
    }),))
