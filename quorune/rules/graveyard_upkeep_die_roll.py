"""Neutral runtime and capability owner for graveyard upkeep die-roll self-return.

CR 109.5, 113.6m, 400.3, 400.7, 603.3a, 603.4, 608.2c, 706.1, 706.2, 706.4:
"At the beginning of your upkeep, if <this card> is in your graveyard, roll a
<N>-sided die. If the result is <K>, return <this card> from your graveyard to
the battlefield [tapped] / your hand."

Reuses canonical engine owners:
- ``quorune.rules.night_shift_dice.roll_adjusted_game_die`` for instruction-keyed
  deterministic die rolling, keep-highest replacements, tie choices, paid
  adjustments, public ``die.roll`` event logging, and replay continuation.
- ``quorune.semantic_runtime.self_zone_move.SelfZoneMoveEffectHandler`` /
  ``quorune.self_zone_move.resolve_self_zone_move`` via the canonical
  ``self_zone_move`` effect dict tagged with ``GRAVEYARD_SELF_ENTRY_VERSION`` or
  ``GRAVEYARD_SELF_RETURN_VERSION``.
- ``FixedPublicStateConditionKind.SOURCE_MATCHES_QUERY`` (``zones=("graveyard",)``)
  for CR 603.4 intervening-if recheck on trigger and resolution.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
    FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
    FixedPublicStateConditionKind,
    FixedPublicStateConditionSpec,
)
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key
from .graveyard_self_return import (
    GRAVEYARD_SELF_ENTRY_MECHANIC,
    GRAVEYARD_SELF_ENTRY_VERSION,
    GRAVEYARD_SELF_RETURN_VERSION,
)
from .random_selection import valid_die_size


FIELD = "graveyard_upkeep_die_roll_version"
VERSION = 1
OPERATION = "graveyard_upkeep_die_roll_return"
MECHANIC = "graveyard-upkeep-die-roll-return"
TEMPLATE = "graveyard-upkeep-die-roll-self-return-v1"
CAPABILITY = "random.die.graveyard_upkeep_self_return"

EVENT = "step.begin"
ACTIVE_ZONE = "graveyard"
VARIANT = "your upkeep"

SUPPORTED_DESTINATIONS = frozenset({"battlefield", "hand"})
SUPPORTED_DIE_SIDES = frozenset({4, 6, 8, 10, 12, 20})

UPKEEP_COVERAGE: tuple[str, ...] = (
    CURRENT_ABILITY_FRAGMENT_COVERAGE,
    "intervening_condition",
    FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
)

BASE_DEPENDENCIES: tuple[str, ...] = (
    CAPABILITY,
    "trigger.condition.fixed_public_state",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "zone.self_move.activated",
    "zone.change.destination_replacement",
)

BATTLEFIELD_DEPENDENCIES: tuple[str, ...] = (
    *BASE_DEPENDENCIES,
    "zone.return.triggered_self_graveyard_battlefield",
)

HAND_DEPENDENCIES: tuple[str, ...] = (
    *BASE_DEPENDENCIES,
    "zone.return.triggered_self_graveyard_hand",
)

CORE_MECHANICS: tuple[str, ...] = (
    "cr-603-handling-triggered-abilities",
    "cr-706-rolling-dice",
    MECHANIC,
)

_ALLOWED_EFFECT_KEYS = frozenset(
    {"op", FIELD, "sides", "target_results", "destination", "tapped"}
)


def _canonical_target_results(raw: object, *, sides: int) -> tuple[int, ...]:
    if not isinstance(raw, (list, tuple)) or not raw:
        raise ValueError("target_results must be a nonempty sequence of integers")
    values: list[int] = []
    for item in raw:
        if type(item) is not int or not 1 <= item <= sides:
            raise ValueError(f"target_results entries must be ints in 1..{sides}")
        values.append(item)
    canonical = tuple(values)
    if canonical != tuple(sorted(set(canonical))):
        raise ValueError("target_results must be strictly sorted and unique")
    if len(canonical) >= sides:
        raise ValueError("target_results must be a strict subset of die faces")
    return canonical


@dataclass(frozen=True, slots=True)
class GraveyardUpkeepDieRollSpec:
    """Closed specification for a graveyard upkeep die-roll self-return trigger."""

    sides: int = 4
    target_results: tuple[int, ...] = (1,)
    destination: str = "battlefield"
    tapped: bool = False

    def __post_init__(self) -> None:
        if not valid_die_size(self.sides) or self.sides not in SUPPORTED_DIE_SIDES:
            raise ValueError(f"Unsupported die size: {self.sides!r}")
        canonical = _canonical_target_results(self.target_results, sides=self.sides)
        object.__setattr__(self, "target_results", canonical)
        if type(self.destination) is not str or self.destination not in SUPPORTED_DESTINATIONS:
            raise ValueError(f"Unsupported destination: {self.destination!r}")
        if type(self.tapped) is not bool:
            raise ValueError("tapped must be a boolean")
        if self.destination == "hand" and self.tapped:
            raise ValueError("Cannot return to hand tapped")

    @property
    def dependencies(self) -> tuple[str, ...]:
        return BATTLEFIELD_DEPENDENCIES if self.destination == "battlefield" else HAND_DEPENDENCIES

    @property
    def mechanics(self) -> tuple[str, ...]:
        dest_mechanic = (
            GRAVEYARD_SELF_ENTRY_MECHANIC
            if self.destination == "battlefield"
            else "source-graveyard-hand-return"
        )
        return (*CORE_MECHANICS, dest_mechanic)

    def to_effect_dict(self) -> dict[str, Any]:
        return {
            "op": OPERATION,
            FIELD: VERSION,
            "sides": self.sides,
            "target_results": list(self.target_results),
            "destination": self.destination,
            "tapped": self.tapped,
        }

    def to_self_zone_move_effect(self) -> dict[str, Any]:
        version_field = (
            GRAVEYARD_SELF_ENTRY_VERSION
            if self.destination == "battlefield"
            else GRAVEYARD_SELF_RETURN_VERSION
        )
        return {
            "op": "self_zone_move",
            "origin": "graveyard",
            "destination": self.destination,
            "tapped": self.tapped,
            "source_form": "card",
            version_field: 1,
        }

    @classmethod
    def from_effect_dict(cls, effect: Mapping[str, Any]) -> GraveyardUpkeepDieRollSpec:
        if not isinstance(effect, Mapping):
            raise ValueError("Graveyard upkeep die-roll effect must be a mapping")
        raw = thaw_value(effect)
        if set(raw) != _ALLOWED_EFFECT_KEYS:
            raise ValueError("Graveyard upkeep die-roll effect has an invalid field set")
        if raw.get("op") != OPERATION:
            raise ValueError("Graveyard upkeep die-roll effect operation mismatch")
        if type(raw.get(FIELD)) is not int or raw[FIELD] != VERSION:
            raise ValueError("Graveyard upkeep die-roll effect requires schema version 1")
        return cls(
            sides=raw["sides"],
            target_results=raw["target_results"],
            destination=raw["destination"],
            tapped=raw["tapped"],
        )


def graveyard_upkeep_die_roll_condition() -> dict[str, Any]:
    """Return the owner-relative upkeep + CR 603.4 graveyard intervening-if condition."""
    present = FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.SOURCE_MATCHES_QUERY,
        schema_version=2,
        predicate=ObjectQuerySpec(zones=("graveyard",)),
    )
    return {
        "all": [
            {
                "all": [
                    {"field": "player", "op": "eq", "value": "$source.owner"},
                    {"field": "step", "op": "eq", "value": "upkeep"},
                ]
            },
            {
                "field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
                "op": "truthy",
                "value": True,
                "condition": present.to_dict(),
            },
        ]
    }


def graveyard_upkeep_die_roll_effect(
    *,
    sides: int = 4,
    target_results: Sequence[int] = (1,),
    destination: str = "battlefield",
    tapped: bool = False,
) -> dict[str, Any]:
    """Build the closed serialized effect descriptor for this mechanic."""
    return GraveyardUpkeepDieRollSpec(
        sides=sides,
        target_results=tuple(target_results),
        destination=destination,
        tapped=tapped,
    ).to_effect_dict()


def graveyard_upkeep_die_roll_dependencies(effect: Mapping[str, Any]) -> tuple[str, ...]:
    """Validate one effect descriptor and return its closed capability tuple."""
    return GraveyardUpkeepDieRollSpec.from_effect_dict(effect).dependencies


def graveyard_upkeep_die_roll_declared(value: Any) -> bool:
    """Detect any nested reference to this mechanic's marker field or op."""
    if contains_nested_key(value, FIELD):
        return True
    if isinstance(value, Mapping):
        if value.get("op") == OPERATION:
            return True
        return any(graveyard_upkeep_die_roll_declared(child) for child in value.values())
    if isinstance(value, (tuple, list)):
        return any(graveyard_upkeep_die_roll_declared(child) for child in value)
    return False


def graveyard_upkeep_die_roll_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
    cost_schema: Mapping[str, Any] | None = None,
) -> tuple[str, ...]:
    """Return closed capabilities when a node matches this mechanic exactly."""
    if (
        target_schema is not None
        or cost_schema is not None
        or len(effects) != 1
        or MECHANIC not in mechanic_ids
    ):
        return ()
    try:
        spec = GraveyardUpkeepDieRollSpec.from_effect_dict(effects[0])
    except (ValueError, TypeError, KeyError):
        return ()
    return spec.dependencies


def graveyard_upkeep_die_roll_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Fail-closed runtime dependency resolver for CardProgram binding."""
    provenance = getattr(program, "provenance", None) or {}
    marked = provenance.get("template_id") == TEMPLATE
    declared = graveyard_upkeep_die_roll_declared(
        (program.effects, program.target_schema, program.cost_schema, program.handlers)
    )
    if (
        not marked
        and not declared
        and CAPABILITY not in getattr(program, "capability_dependencies", ())
        and MECHANIC not in getattr(program, "coverage", ())
    ):
        return ()
    if (
        not marked
        or (program.event, getattr(program, "active_zone", None)) != (EVENT, ACTIVE_ZONE)
        or not str(getattr(program, "ability_id", "")).startswith("trigger:")
        or program.trigger_limit is not None
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.handlers
        or not set(UPKEEP_COVERAGE).issubset(program.coverage)
        or FrozenMap(program.event_condition or {}) != FrozenMap(graveyard_upkeep_die_roll_condition())
        or len(program.effects) != 1
    ):
        raise ValueError(
            "Graveyard upkeep die-roll return requires its exact owner upkeep trigger, "
            "graveyard intervening-if condition, and single untargeted instruction"
        )
    spec = GraveyardUpkeepDieRollSpec.from_effect_dict(program.effects[0])
    if spec.destination == "battlefield":
        from ..card_programs.admission import program_has_declared_complete_source_admission

        if not program_has_declared_complete_source_admission(program):
            raise ValueError(
                "Graveyard upkeep die-roll battlefield return requires complete source admission"
            )
    return spec.dependencies


def bind_graveyard_upkeep_die_roll(
    host: Any,
    item: Any,
    effect: Mapping[str, Any],
    *,
    instruction_pointer: int,
) -> dict[str, Any] | None:
    """Resolve one graveyard upkeep die roll through canonical engine owners.

    Performs the CR 603.4 / CR 400.7 intervening-if incarnation check BEFORE
    rolling so a departed or replaced card never rolls a die. On a matching
    final (post-replacement, post-adjustment) die result, returns the canonical
    ``self_zone_move`` effect dict for ``SelfZoneMoveEffectHandler``. On a miss
    or stale incarnation, returns ``None``.

    Pause exceptions raised by ``roll_adjusted_game_die`` (for tie selection or
    paid die adjustments) propagate untouched so callers can persist and resume
    atomically.
    """
    from .night_shift_dice import roll_adjusted_game_die

    spec = GraveyardUpkeepDieRollSpec.from_effect_dict(effect)
    context = item.context
    program = host.semantics.get(item.semantic_key)
    if (
        item.kind != "triggered_ability"
        or context.get("currently_resolving") is not True
        or context.get("event") != EVENT
        or context.get("step") != "upkeep"
        or not item.source_object_id
        or not context.get("source_logical_object_id")
        or item.targets
        or item.controller not in host.active_seats
        or program is None
        or not host.semantic_program_is_current_trusted(program)
        or not graveyard_upkeep_die_roll_runtime_dependencies(program)
        or tuple(FrozenMap(entry) for entry in program.effects) != (FrozenMap(effect),)
    ):
        raise ValueError(
            "Graveyard upkeep die-roll return requires its trusted resolving owner upkeep trigger"
        )

    card = host.state.cards.get(item.source_object_id)
    if (
        card is None
        or card.logical_object_id != context["source_logical_object_id"]
        or card.zone != ACTIVE_ZONE
        or card.owner != item.controller
        or card.phased_out
        or card.object_kind != "card"
    ):
        return None

    occurrence = roll_adjusted_game_die(
        host,
        item,
        sides=spec.sides,
        instruction_pointer=instruction_pointer,
    )
    if occurrence.single_result not in spec.target_results:
        return None
    return spec.to_self_zone_move_effect()


__all__ = [
    "ACTIVE_ZONE",
    "BASE_DEPENDENCIES",
    "BATTLEFIELD_DEPENDENCIES",
    "CAPABILITY",
    "CORE_MECHANICS",
    "EVENT",
    "FIELD",
    "GraveyardUpkeepDieRollSpec",
    "HAND_DEPENDENCIES",
    "MECHANIC",
    "OPERATION",
    "SUPPORTED_DESTINATIONS",
    "SUPPORTED_DIE_SIDES",
    "TEMPLATE",
    "UPKEEP_COVERAGE",
    "VARIANT",
    "VERSION",
    "bind_graveyard_upkeep_die_roll",
    "graveyard_upkeep_die_roll_condition",
    "graveyard_upkeep_die_roll_declared",
    "graveyard_upkeep_die_roll_dependencies",
    "graveyard_upkeep_die_roll_effect",
    "graveyard_upkeep_die_roll_node_capabilities",
    "graveyard_upkeep_die_roll_runtime_dependencies",
]
