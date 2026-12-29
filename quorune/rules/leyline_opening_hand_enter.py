"""Neutral owner for opening-hand battlefield entry permanents with paired static or trigger clauses.

Reuses existing trusted capabilities where available:
- ``game.opening_hand.battlefield`` (``permission.action.opening-hand-battlefield.v1``)
- ``trigger.event.normalized_target_announcement`` and
  ``trigger.event.controller_or_controlled_permanent_target``
- ``stack.copy.cast_event_spell`` and ``trigger.event.normalized_spell_cast``
- ``damage.amount.positive``, ``damage.result.player_life``, and
  ``damage.source.stack_current_or_lki``

For Layer-4 nonland legendary supertype addition, ``continuous.supertype.nonland_legendary``
is declared as a separate proposed capability (``NONLAND_LEGENDARY_STATIC_CAPABILITY``)
instead of reusing ``state_based.legend_rule.fixed_exemption``, which covers legend-rule
exemptions rather than adding the legendary supertype.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectOrigin,
    ContinuousOperation,
    Layer,
)
from ..event_spell_copy_model import (
    EVENT_SPELL_COPY_CAPABILITY,
    EVENT_SPELL_COPY_MECHANIC,
    event_spell_copy_effect,
)
from ..object_predicate import ObjectQuerySpec
from ..semantic_runtime.action_permissions import (
    OPENING_HAND_BATTLEFIELD_CAPABILITY,
    OPENING_HAND_BATTLEFIELD_HANDLER_ID,
)
from ..semantic_runtime.component_registry import exact_fields
from ..semantic_runtime.context import SemanticNodeError
from .target_announcements import (
    PROTECTED_TARGET_ANNOUNCEMENT_CAPABILITY,
    PROTECTED_TARGET_ANNOUNCEMENT_EVENT,
    TARGET_ANNOUNCEMENT_CAPABILITY,
    protected_target_announcement_condition,
)


MECHANIC = "leyline-opening-hand-enter"
TEMPLATE = "opening-hand-battlefield-permission-v1"
OPENING_HAND_LINE_TEMPLATE = TEMPLATE
PROTECTED_TARGET_DAMAGE_TEMPLATE = "leyline-protected-target-damage-trigger-v1"
NONLAND_LEGENDARY_STATIC_TEMPLATE = "leyline-nonland-permanents-legendary-static-v1"
SINGLE_CREATURE_SPELL_COPY_TEMPLATE = "leyline-single-controlled-creature-spell-copy-v1"

NONLAND_LEGENDARY_STATIC_HANDLER = "continuous.supertype.nonland-legendary.v1"
NONLAND_LEGENDARY_STATIC_CAPABILITY = "continuous.supertype.nonland_legendary"
NONLAND_LEGENDARY_STATIC_EVENT = "characteristics.evaluate"
SPELL_CAST_EVENT = "spell.cast"
CONTINUOUS_EVENT = NONLAND_LEGENDARY_STATIC_EVENT
ACTIVE_ZONE = "battlefield"
COVERAGE: tuple[str, ...] = (CURRENT_ABILITY_FRAGMENT_COVERAGE,)

BASE_OPENING_HAND_DEPENDENCIES: tuple[str, ...] = (
    OPENING_HAND_BATTLEFIELD_CAPABILITY,
)

PROTECTED_TARGET_DAMAGE_DEPENDENCIES: tuple[str, ...] = (
    OPENING_HAND_BATTLEFIELD_CAPABILITY,
    PROTECTED_TARGET_ANNOUNCEMENT_CAPABILITY,
    TARGET_ANNOUNCEMENT_CAPABILITY,
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "damage.amount.positive",
    "damage.result.player_life",
    "damage.source.stack_current_or_lki",
)

NONLAND_LEGENDARY_STATIC_DEPENDENCIES: tuple[str, ...] = (
    OPENING_HAND_BATTLEFIELD_CAPABILITY,
    NONLAND_LEGENDARY_STATIC_CAPABILITY,
)

SINGLE_CREATURE_SPELL_COPY_DEPENDENCIES: tuple[str, ...] = (
    OPENING_HAND_BATTLEFIELD_CAPABILITY,
    EVENT_SPELL_COPY_CAPABILITY,
    "trigger.event.normalized_spell_cast",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)

TRUSTED_REUSED_DEPENDENCIES: tuple[str, ...] = tuple(
    dict.fromkeys(
        (
            *PROTECTED_TARGET_DAMAGE_DEPENDENCIES,
            *SINGLE_CREATURE_SPELL_COPY_DEPENDENCIES,
        )
    )
)

DEPENDENCIES: tuple[str, ...] = tuple(
    dict.fromkeys(
        (
            *PROTECTED_TARGET_DAMAGE_DEPENDENCIES,
            *NONLAND_LEGENDARY_STATIC_DEPENDENCIES,
            *SINGLE_CREATURE_SPELL_COPY_DEPENDENCIES,
        )
    )
)

CORE_MECHANICS_BY_KIND: dict[str, tuple[str, ...]] = {
    "protected_target_damage": (
        "cr-103-6-opening-hand-action",
        "cr-603-handling-triggered-abilities",
        "trigger-event-normalized-target-announcement",
        "cr-120-damage",
    ),
    "nonland_legendary_static": (
        "cr-103-6-opening-hand-action",
        "cr-613-interaction-of-continuous-effects",
        "cr-704-5j-legend-rule",
    ),
    "single_controlled_creature_spell_copy": (
        "cr-103-6-opening-hand-action",
        "cr-603-handling-triggered-abilities",
        "trigger-event-normalized-spell-cast",
        EVENT_SPELL_COPY_MECHANIC,
        "cr-707-copying-objects",
        "cr-115-targets",
    ),
}

_ALLOWED_SPELL_TYPES = frozenset({"instant", "sorcery"})
_SPEC_KEYS = frozenset({"schema_version", "kind", "damage_amount", "spell_types", "retarget"})


class LeylineOpeningHandKind(str, Enum):
    PROTECTED_TARGET_DAMAGE = "protected_target_damage"
    NONLAND_LEGENDARY_STATIC = "nonland_legendary_static"
    SINGLE_CREATURE_SPELL_COPY = "single_controlled_creature_spell_copy"


@dataclass(frozen=True, slots=True)
class LeylineOpeningHandSpec:
    kind: LeylineOpeningHandKind
    damage_amount: int | None = None
    spell_types: tuple[str, ...] = ()
    retarget: bool = False
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("Unsupported opening-hand entry schema version")
        if not isinstance(self.kind, LeylineOpeningHandKind):
            raise ValueError("Unsupported opening-hand entry variant")
        if self.kind is LeylineOpeningHandKind.PROTECTED_TARGET_DAMAGE:
            if (
                type(self.damage_amount) is not int
                or self.damage_amount <= 0
                or self.spell_types != ()
                or self.retarget is not False
            ):
                raise ValueError("Protected-target damage variant requires a positive integer amount")
        elif self.kind is LeylineOpeningHandKind.NONLAND_LEGENDARY_STATIC:
            if (
                self.damage_amount is not None
                or self.spell_types != ()
                or self.retarget is not False
            ):
                raise ValueError("Nonland-legendary static variant takes no extra parameters")
        elif self.kind is LeylineOpeningHandKind.SINGLE_CREATURE_SPELL_COPY:
            if (
                self.damage_amount is not None
                or type(self.retarget) is not bool
                or not self.spell_types
                or tuple(sorted(set(self.spell_types))) != tuple(self.spell_types)
                or not set(self.spell_types).issubset(_ALLOWED_SPELL_TYPES)
            ):
                raise ValueError("Single-creature spell copy variant requires canonical spell types")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "kind": self.kind.value,
            "damage_amount": self.damage_amount,
            "spell_types": list(self.spell_types),
            "retarget": self.retarget,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> LeylineOpeningHandSpec:
        if not isinstance(value, Mapping) or set(value) != _SPEC_KEYS:
            raise ValueError("Opening-hand entry spec requires exact closed fields")
        raw_kind = value["kind"]
        if type(raw_kind) is not str:
            raise ValueError("Opening-hand entry kind must be a string")
        try:
            kind = LeylineOpeningHandKind(raw_kind)
        except ValueError as exc:
            raise ValueError(f"Unsupported opening-hand entry kind: {raw_kind!r}") from exc
        raw_spell_types = value["spell_types"]
        if not isinstance(raw_spell_types, (list, tuple)) or any(
            type(item) is not str for item in raw_spell_types
        ):
            raise ValueError("spell_types must be a sequence of strings")
        return cls(
            kind=kind,
            damage_amount=value["damage_amount"],
            spell_types=tuple(raw_spell_types),
            retarget=value["retarget"],
            schema_version=value["schema_version"],
        )


def opening_hand_battlefield_handler_descriptor() -> dict[str, Any]:
    """Return the canonical descriptor reusing the existing opening-hand capability."""
    return {
        "handler_id": OPENING_HAND_BATTLEFIELD_HANDLER_ID,
        "event": "action_permission",
        "permission": "opening_hand_battlefield",
        "requires_complete_card_program": True,
    }


def protected_target_damage_condition() -> dict[str, Any]:
    """Reuse the native protected player-or-controlled-permanent target condition."""
    return dict(protected_target_announcement_condition())


def protected_target_damage_effect(amount: int) -> dict[str, Any]:
    """Deal fixed positive damage from the source permanent to the announcing opponent.

    Uses canonical ``"op": "damage"`` and ``"source": "$source"`` matching
    ``quorune.effect_contracts`` and ``quorune.rules.target_announcements``.
    """
    if type(amount) is not int or amount <= 0:
        raise ValueError("Damage amount must be a positive integer")
    return {
        "op": "damage",
        "source": "$source",
        "target": "$context.stack_controller",
        "amount": amount,
    }


def nonland_legendary_static_descriptor() -> dict[str, Any]:
    """Return the closed descriptor stating that all nonland permanents are legendary."""
    return {
        "handler_id": NONLAND_LEGENDARY_STATIC_HANDLER,
        "schema_version": 1,
        "event": NONLAND_LEGENDARY_STATIC_EVENT,
        "zone": ACTIVE_ZONE,
        "scope": "all_nonland_permanents",
        "add_supertypes": ["Legendary"],
    }


@dataclass(frozen=True, slots=True)
class NonlandLegendaryStaticHandler:
    """Layer-4 continuous component making all nonland battlefield permanents legendary."""

    handler_id: str = NONLAND_LEGENDARY_STATIC_HANDLER
    schema_version: int = 1
    family: str = "continuous.supertype.nonland_legendary"
    event: str = NONLAND_LEGENDARY_STATIC_EVENT
    source_component_layer: Layer = Layer.TYPE
    rule_references: tuple[str, ...] = ("205.4a", "611.3a", "611.3b", "613.1d", "704.5j")
    capability_dependencies: tuple[str, ...] = (NONLAND_LEGENDARY_STATIC_CAPABILITY,)

    def validate(self, descriptor: Mapping[str, Any]) -> Mapping[str, Any]:
        exact_fields(
            descriptor,
            {"handler_id", "schema_version", "event", "zone", "scope", "add_supertypes"},
            field="nonland legendary static",
        )
        if (
            descriptor["handler_id"] != self.handler_id
            or type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != 1
            or descriptor["event"] != self.event
            or descriptor["zone"] != ACTIVE_ZONE
            or descriptor["scope"] != "all_nonland_permanents"
            or list(descriptor["add_supertypes"]) != ["Legendary"]
        ):
            raise SemanticNodeError("Nonland legendary static component identity changed")
        return descriptor

    def lower(self, descriptor: Mapping[str, Any], context: Any) -> tuple[ContinuousEffect, ...]:
        self.validate(descriptor)
        return (
            ContinuousEffect(
                effect_id=f"{context.source_object_id}:{context.component_id}",
                source_id=context.source_object_id,
                layer=Layer.TYPE,
                sublayer="4",
                timestamp=context.source_timestamp,
                operations=(ContinuousOperation("add_types", ("Legendary",), field="supertypes"),),
                origin=ContinuousEffectOrigin.STATIC_ABILITY,
                applies=ObjectQuerySpec(zones=("battlefield",), excluded_types=("land",)),
            ),
        )


def single_controlled_creature_spell_copy_condition(
    spell_types: tuple[str, ...] = ("instant", "sorcery"),
) -> dict[str, Any]:
    """Match a spell cast by source's controller targeting only one controlled creature."""
    normalized = tuple(sorted(set(t.casefold() for t in spell_types)))
    if not normalized or not set(normalized).issubset(_ALLOWED_SPELL_TYPES):
        raise ValueError("Unsupported spell types for single-creature spell copy")
    return {
        "all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "card_types", "op": "contains_any", "value": list(normalized)},
            {"field": "targets_only_single_controlled_creature", "op": "eq", "value": True},
        ]
    }


def single_controlled_creature_spell_copy_effect(*, retarget: bool = True) -> dict[str, Any]:
    """Reuse the existing cast-event spell copy effect payload."""
    if type(retarget) is not bool:
        raise ValueError("retarget must be a boolean")
    return event_spell_copy_effect(retain_targets_only=not retarget)


def leyline_opening_hand_dependencies(kind: LeylineOpeningHandKind) -> tuple[str, ...]:
    """Return strictly existing trusted capabilities for the selected variant."""
    if kind is LeylineOpeningHandKind.PROTECTED_TARGET_DAMAGE:
        return PROTECTED_TARGET_DAMAGE_DEPENDENCIES
    if kind is LeylineOpeningHandKind.NONLAND_LEGENDARY_STATIC:
        return NONLAND_LEGENDARY_STATIC_DEPENDENCIES
    if kind is LeylineOpeningHandKind.SINGLE_CREATURE_SPELL_COPY:
        return SINGLE_CREATURE_SPELL_COPY_DEPENDENCIES
    raise ValueError(f"Unsupported opening-hand entry kind: {kind!r}")


def leyline_opening_hand_program_dependencies(program: Any) -> tuple[str, ...]:
    """Extract required existing trusted capabilities from a compiled node or program."""
    template_id = getattr(program, "template_id", None)
    if template_id is None:
        provenance = getattr(program, "provenance", None)
        if isinstance(provenance, Mapping):
            template_id = provenance.get("template_id")
    if template_id == PROTECTED_TARGET_DAMAGE_TEMPLATE:
        return PROTECTED_TARGET_DAMAGE_DEPENDENCIES
    if template_id == NONLAND_LEGENDARY_STATIC_TEMPLATE:
        return NONLAND_LEGENDARY_STATIC_DEPENDENCIES
    if template_id == SINGLE_CREATURE_SPELL_COPY_TEMPLATE:
        return SINGLE_CREATURE_SPELL_COPY_DEPENDENCIES
    return ()


def is_nonland_permanent_made_legendary(
    card_types: Iterable[str],
    supertypes: Iterable[str],
) -> tuple[str, ...]:
    """Apply 'All nonland permanents are legendary.' idempotently to a permanent's supertypes."""
    normalized_types = {t.casefold() for t in card_types}
    normalized_supertypes = [s.casefold() for s in supertypes]
    if "land" in normalized_types:
        return tuple(dict.fromkeys(normalized_supertypes))
    if "legendary" not in normalized_supertypes:
        normalized_supertypes.append("legendary")
    return tuple(dict.fromkeys(normalized_supertypes))


def spell_targets_single_controlled_creature(
    controller: str,
    targets: Iterable[Mapping[str, Any]],
) -> bool:
    """CR 115.9c: True iff every target slot resolves to the same single controlled creature."""
    if type(controller) is not str or not controller:
        return False
    unique_refs: set[str] = set()
    for target in targets:
        if not isinstance(target, Mapping):
            return False
        ref = target.get("ref")
        kind = target.get("kind")
        target_controller = target.get("controller")
        types = target.get("types", ())
        if (
            type(ref) is not str
            or not ref
            or kind != "permanent"
            or target_controller != controller
            or not isinstance(types, (list, tuple, set, frozenset))
            or "creature" not in {str(t).casefold() for t in types}
        ):
            return False
        unique_refs.add(ref)
        if len(unique_refs) > 1:
            return False
    return len(unique_refs) == 1


def single_controlled_creature_spell_copy_condition_holds(
    host: Any,
    condition: Mapping[str, Any],
    context: Mapping[str, Any],
    source: Any,
) -> bool:
    """Runtime predicate for trigger_condition_values dispatch.

    Reuses ``sole_cast_target`` from ``quorune.rules.cast_target_copy`` to enforce
    CR 115.9c sole-target identity on the original cast spell.
    """
    from .cast_target_copy import sole_cast_target

    if condition.get("field") != "targets_only_single_controlled_creature" or condition.get("value") is not True:
        raise ValueError("Invalid single-creature spell copy condition")
    if context.get("controller") != source.controller:
        return False
    card = sole_cast_target(host, context)
    if card is None or card.controller != source.controller:
        return False
    data = host._effective_card_data(card)
    card_types, _subtypes, _supertypes = host._type_parts(str(data.get("type_line") or ""))
    return "creature" in {str(t).casefold() for t in card_types}
