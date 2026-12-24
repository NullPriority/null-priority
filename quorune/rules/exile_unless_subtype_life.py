"""Exile target creature with conditional life loss equal to its toughness if a subtype isn't controlled."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import re
from typing import Any

from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..semantic_runtime.intents import ExilePermanentIntent, LifeChangeIntent
from .rdup_6_common import (
    build_subtype_marker_effect,
    canonical_subtype_or_raise,
    match_subtype_marker_template,
    subtype_marker_node_capabilities,
    validate_subtype_marker_effect,
)

FIELD = "exile_unless_subtype_life"
VERSION = 114
TEMPLATE = "fixed-exile-unless-subtype-life-v1"
MECHANIC = "exile"
CREATURE_TARGET = {
    "zones": ["battlefield"],
    "categories": ["permanent"],
    "types_any": ["creature"],
    "count": 1,
}
DEPENDENCIES = (
    "permanent.exile.effect",
    "target.revalidate_resolution",
    "zone.change.destination_replacement",
    "life.change.effect",
)
_PATTERN = re.compile(
    r"Exile target creature\. "
    r"If you don['’]t control an? (?P<subtype>[A-Za-z][A-Za-z'-]*), "
    r"you lose life equal to that creature['’]s toughness\.",
    re.IGNORECASE,
)


def exile_unless_subtype_life_effect(
    subtype: str,
    *,
    card: str = "$target.0",
) -> dict[str, Any]:
    return build_subtype_marker_effect(
        op="exile_permanent",
        field=FIELD,
        version=VERSION,
        subtype=subtype,
        error_prefix="Unsupported exile subtype check",
        card=card,
    )


def uses_exile_unless_subtype_life(effect: Any) -> bool:
    return (
        isinstance(effect, Mapping)
        and effect.get("op") == "exile_permanent"
        and FIELD in effect
    )


def validate_exile_unless_subtype_life(
    effect: Mapping[str, Any],
    *,
    materialized: bool = False,
) -> str:
    return validate_subtype_marker_effect(
        effect,
        op="exile_permanent",
        field=FIELD,
        version=VERSION,
        label="Exile unless subtype life",
        materialized=materialized,
    )


def exile_unless_subtype_life_template(text: str):
    return match_subtype_marker_template(
        text,
        pattern=_PATTERN,
        template_id=TEMPLATE,
        effect_builder=exile_unless_subtype_life_effect,
        target_schema=CREATURE_TARGET,
        mechanics=(MECHANIC, "cr-115-targets", "cr-119-life"),
    )


def exile_unless_subtype_life_node_capabilities(
    effects,
    target_schema,
    mechanics,
) -> tuple[str, ...]:
    return subtype_marker_node_capabilities(
        effects,
        target_schema,
        mechanics,
        required_mechanics={MECHANIC, "cr-115-targets", "cr-119-life"},
        expected_target=CREATURE_TARGET,
        validator=validate_exile_unless_subtype_life,
        dependencies=DEPENDENCIES,
    )


@dataclass(frozen=True, slots=True)
class ExileUnlessSubtypeLifeIntent(ExilePermanentIntent):
    subtype: str = ""
    stack_ref: str | None = None

    def __post_init__(self) -> None:
        ExilePermanentIntent.__post_init__(self)
        canonical_subtype_or_raise(
            self.subtype,
            error_message="Exile unless subtype life requires a canonical subtype",
        )
        if self.stack_ref is not None and (type(self.stack_ref) is not str or not self.stack_ref):
            raise ValueError("Exile unless subtype life stack reference must be nonempty")


def _actor_controls_subtype(sink: Any, actor: str, subtype: str) -> bool:
    for obj in sink.state.cards.values():
        if obj.zone != "battlefield" or obj.controller != actor or getattr(obj, "phased_out", False):
            continue
        effective = sink._effective_card_data(obj)
        _, subtypes, _ = sink._type_parts(str(effective.get("type_line") or ""))
        if subtype in subtypes:
            return True
    return False


def commit_exile_unless_subtype_life(sink: Any, intent: ExileUnlessSubtypeLifeIntent):
    from .. import permanent_exile
    from ..object_query import exact_numeric_characteristic

    target = sink._resolve_object(intent.actor, intent.object_ref, zones={"battlefield"})
    effective = sink._effective_card_data(target)
    toughness = exact_numeric_characteristic(target, effective, "toughness")
    if toughness is None:
        raise GameRuleError("Target creature toughness could not be determined")
    moved = permanent_exile.exile_permanent(
        sink,
        intent.object_ref,
        actor=intent.actor,
        reason=intent.reason,
        replacement_selections=intent.replacement_selections,
        triggered_movement_cause=intent.triggered_movement_cause,
    )
    # Check subtype control *after* exile so exiling your own sole matching
    # creature still causes life loss equal to its last known toughness (CR 608.2h).
    if toughness > 0 and not _actor_controls_subtype(sink, intent.actor, intent.subtype):
        sink.apply_life_change_intent(
            LifeChangeIntent(
                actor=intent.actor,
                player=intent.actor,
                amount=-toughness,
                reason=intent.reason,
                source_ref=intent.stack_ref,
            )
        )
    return moved
