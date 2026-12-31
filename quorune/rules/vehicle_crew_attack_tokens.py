from __future__ import annotations

"""Neutral rules owner for Vehicle crew-history attack tokens and once-per-turn Crew.

Covers two reusable Vehicle mechanics (CR 702.122a / 602.5b / 508.1m / 111.10a):
1. Attack trigger creating one Treasure token for each distinct creature
   incarnation that crewed the source permanent this turn (including creatures
   that have left the battlefield before resolution).
2. Once-each-turn Crew activation enforcement, reusing ``kw2_msc_helpers``.

Strictly reuses existing trusted capabilities and ``turn_history_model``
(``CREW_PAYMENT_HISTORY``).
"""

from collections.abc import Mapping
from dataclasses import dataclass
import re
from typing import Any

from ..errors import GameRuleError
from ..turn_history_model import CREW_PAYMENT_HISTORY
from .kw2_msc_helpers import (
    CAP_CREW_ONCE_EACH_TURN,
    CREW_ONCE_PER_TURN_ANNOTATION,
    can_activate_crew_once_each_turn,
    compile_crew_once_each_turn,
    record_crew_once_each_turn_activation,
)


VEHICLE_ATTACK_CREW_TREASURE_TEMPLATE_ID = "vehicle-attack-treasure-per-crew-v1"
VEHICLE_ATTACK_CREW_TREASURE_FIELD = "vehicle_attack_treasure_per_crew"
VEHICLE_ATTACK_CREW_TREASURE_OPERATION = "create_treasure"
VEHICLE_ATTACK_CREW_TREASURE_MECHANIC = "vehicle-attack-treasure-per-crew"
VEHICLE_ATTACK_CREW_TREASURE_CORE_MECHANICS: tuple[str, ...] = (
    "cr-603-handling-triggered-abilities",
    "crew",
    VEHICLE_ATTACK_CREW_TREASURE_MECHANIC,
)
VEHICLE_ATTACK_CREW_TREASURE_COVERAGE: tuple[str, ...] = (
    "vehicle_attack_treasure_per_crew",
)
VEHICLE_ATTACK_CREW_TREASURE_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_self_attack",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "trigger.event.resolved_vehicle_crew",
    "token.creation.fixed_definition",
    "activation.crew.fixed_power",
)

CREW_ONCE_EACH_TURN_TEMPLATE_ID = "crew-once-each-turn-v1"
CREW_ONCE_EACH_TURN_FIELD = "crew_once_each_turn"
CREW_ONCE_EACH_TURN_MECHANIC = "crew"
CREW_ONCE_EACH_TURN_CORE_MECHANICS: tuple[str, ...] = ("crew",)
CREW_ONCE_EACH_TURN_COVERAGE: tuple[str, ...] = ("crew_once_each_turn",)
CREW_ONCE_EACH_TURN_FULL_DEPS: tuple[str, ...] = (
    CAP_CREW_ONCE_EACH_TURN,
    "activation.crew.fixed_power",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "state_query.permanent.public_state_predicate",
)

_ATTACK_TREASURE_RE = re.compile(
    r"^Whenever this Vehicle attacks, create a Treasure token for each creature "
    r"that crewed it this turn\.(?:\s+\(.*\))?$",
    re.IGNORECASE,
)


def _normalize_line(text: str) -> str:
    cleaned = text.strip().replace("\u2018", "'").replace("\u2019", "'")
    return " ".join(cleaned.split())


@dataclass(frozen=True, slots=True)
class VehicleAttackCrewTreasureSpec:
    """Closed schema-1 descriptor for attack-triggered Treasure per crewing creature."""

    token_kind: str = "treasure"
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise GameRuleError("VehicleAttackCrewTreasureSpec schema_version must be 1")
        if self.token_kind != "treasure":
            raise GameRuleError(f"Unsupported token_kind: {self.token_kind!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "token_kind": self.token_kind,
            "count_source": "distinct_crew_payers_this_turn",
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "VehicleAttackCrewTreasureSpec":
        expected = {"schema_version", "token_kind", "count_source"}
        if not isinstance(value, Mapping) or set(value) != expected:
            raise GameRuleError("VehicleAttackCrewTreasureSpec has a closed field set")
        if value["count_source"] != "distinct_crew_payers_this_turn":
            raise GameRuleError("Unsupported count_source for crew-history tokens")
        return cls(
            schema_version=value["schema_version"],
            token_kind=value["token_kind"],
        )


def parse_vehicle_attack_crew_treasure_clause(
    text: str,
) -> VehicleAttackCrewTreasureSpec | None:
    """Parse exact 'Whenever this Vehicle attacks, create a Treasure token for each creature that crewed it this turn.'."""
    if type(text) is not str:
        return None
    if _ATTACK_TREASURE_RE.fullmatch(_normalize_line(text)) is None:
        return None
    return VehicleAttackCrewTreasureSpec()


def vehicle_attack_crew_treasure_effect(
    spec: VehicleAttackCrewTreasureSpec | None = None,
) -> dict[str, Any]:
    """Return the closed descriptor effect for attack-triggered crew Treasure creation."""
    resolved = spec if spec is not None else VehicleAttackCrewTreasureSpec()
    return {
        "op": VEHICLE_ATTACK_CREW_TREASURE_OPERATION,
        "controller": "$controller",
        VEHICLE_ATTACK_CREW_TREASURE_FIELD: resolved.to_dict(),
    }


def vehicle_attack_crew_treasure_condition() -> dict[str, Any]:
    """Return the closed self-attack event condition."""
    return {"field": "card", "op": "eq", "value": "$source.ref"}


def vehicle_attack_crew_treasure_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Any,
) -> tuple[str, ...]:
    """Validate shape and return existing trusted capabilities for the attack trigger."""
    if target_schema is not None or len(effects) != 1:
        return ()
    if VEHICLE_ATTACK_CREW_TREASURE_MECHANIC not in mechanic_ids:
        return ()
    effect = effects[0]
    if not isinstance(effect, Mapping) or VEHICLE_ATTACK_CREW_TREASURE_FIELD not in effect:
        return ()
    try:
        spec = VehicleAttackCrewTreasureSpec.from_dict(
            effect[VEHICLE_ATTACK_CREW_TREASURE_FIELD]
        )
    except (GameRuleError, TypeError, ValueError, KeyError):
        return ()
    if effect != vehicle_attack_crew_treasure_effect(spec):
        return ()
    return VEHICLE_ATTACK_CREW_TREASURE_DEPS


def vehicle_attack_crew_treasure_program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate a compiled CardProgram for crew-history attack Treasure creation."""
    matched = any(
        isinstance(e, Mapping) and VEHICLE_ATTACK_CREW_TREASURE_FIELD in e
        for e in program.effects
    )
    if not matched:
        return ()
    deps = vehicle_attack_crew_treasure_node_capabilities(
        effects=program.effects,
        target_schema=program.target_schema,
        mechanic_ids=program.coverage,
    )
    if not deps or program.event != "creature.attacks" or program.active_zone != "battlefield":
        raise GameRuleError("Invalid vehicle attack crew-Treasure CardProgram")
    return deps


def count_creatures_that_crewed_source_this_turn(
    state: Any,
    *,
    source_logical_object_id: str,
) -> int:
    """Count distinct creature incarnations that crewed ``source_logical_object_id`` this turn.

    Reads ``state.turn_history`` directly so creatures that left the battlefield
    before resolution are still counted (CR 608.2h). Fails closed on missing
    incarnation ID or unsupported crew history version.
    """
    if not isinstance(source_logical_object_id, str) or not source_logical_object_id:
        raise GameRuleError("source_logical_object_id must be a nonempty string")
    history = getattr(state, "turn_history", None)
    if history is None or getattr(history, "crew_history_version", None) != 1:
        raise GameRuleError("Crew payment history version 1 is required")
    if history.turn_sequence != state.turn_sequence:
        return 0
    payers: set[str] = set()
    for event in history.events:
        if (
            event.kind == CREW_PAYMENT_HISTORY
            and event.target_object_incarnation == source_logical_object_id
            and isinstance(event.object_incarnation, str)
            and event.object_incarnation
        ):
            payers.add(event.object_incarnation)
    return len(payers)


def prepare_vehicle_attack_crew_treasure_instructions(
    host: Any,
    item: Any,
    effect: Mapping[str, Any],
) -> tuple[dict[str, Any], ...]:
    """Build canonical ``create_treasure`` instructions for one resolving attack trigger."""
    if not isinstance(effect, Mapping) or VEHICLE_ATTACK_CREW_TREASURE_FIELD not in effect:
        raise GameRuleError("Missing crew-Treasure descriptor")
    spec = VehicleAttackCrewTreasureSpec.from_dict(
        effect[VEHICLE_ATTACK_CREW_TREASURE_FIELD]
    )
    if effect != vehicle_attack_crew_treasure_effect(spec):
        raise GameRuleError("Crew-Treasure effect payload mismatch")
    context = getattr(item, "context", None) or {}
    source_incarnation = context.get("source_logical_object_id")
    if not source_incarnation:
        source_obj = host.state.cards.get(getattr(item, "source_object_id", None))
        source_incarnation = getattr(source_obj, "logical_object_id", None)
    count = count_creatures_that_crewed_source_this_turn(
        host.state,
        source_logical_object_id=str(source_incarnation or ""),
    )
    actor = str(getattr(item, "controller", ""))
    if not actor:
        raise GameRuleError("Resolving trigger item is missing controller")
    return tuple({"op": "create_treasure", "controller": actor} for _ in range(count))


def crew_once_each_turn_effect(threshold: int) -> dict[str, Any]:
    """Return the closed descriptor effect for ``Crew N. Activate only once each turn.``."""
    if type(threshold) is not int or threshold < 0:
        raise GameRuleError("Crew threshold must be a nonnegative integer")
    return {
        "op": "crew",
        "threshold": threshold,
        "once_each_turn": True,
        CREW_ONCE_EACH_TURN_FIELD: {
            "schema_version": 1,
            "threshold": threshold,
            "once_each_turn": True,
        },
    }


def crew_once_each_turn_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Any,
) -> tuple[str, ...]:
    """Validate shape and return existing trusted capabilities for once-per-turn Crew."""
    if target_schema is not None or len(effects) != 1:
        return ()
    if CREW_ONCE_EACH_TURN_MECHANIC not in mechanic_ids:
        return ()
    effect = effects[0]
    if not isinstance(effect, Mapping) or CREW_ONCE_EACH_TURN_FIELD not in effect:
        return ()
    threshold = effect.get("threshold")
    if type(threshold) is not int or threshold < 0:
        return ()
    if effect != crew_once_each_turn_effect(threshold):
        return ()
    return CREW_ONCE_EACH_TURN_FULL_DEPS


def validate_and_record_crew_once_each_turn(card: Any, *, turn_sequence: int) -> None:
    """Enforce and record one Crew activation per turn per permanent incarnation."""
    record_crew_once_each_turn_activation(card, turn_sequence=turn_sequence)


__all__ = [
    "CAP_CREW_ONCE_EACH_TURN",
    "CREW_ONCE_EACH_TURN_CORE_MECHANICS",
    "CREW_ONCE_EACH_TURN_COVERAGE",
    "CREW_ONCE_EACH_TURN_FIELD",
    "CREW_ONCE_EACH_TURN_FULL_DEPS",
    "CREW_ONCE_EACH_TURN_MECHANIC",
    "CREW_ONCE_EACH_TURN_TEMPLATE_ID",
    "CREW_ONCE_PER_TURN_ANNOTATION",
    "VEHICLE_ATTACK_CREW_TREASURE_CORE_MECHANICS",
    "VEHICLE_ATTACK_CREW_TREASURE_COVERAGE",
    "VEHICLE_ATTACK_CREW_TREASURE_DEPS",
    "VEHICLE_ATTACK_CREW_TREASURE_FIELD",
    "VEHICLE_ATTACK_CREW_TREASURE_MECHANIC",
    "VEHICLE_ATTACK_CREW_TREASURE_OPERATION",
    "VEHICLE_ATTACK_CREW_TREASURE_TEMPLATE_ID",
    "VehicleAttackCrewTreasureSpec",
    "can_activate_crew_once_each_turn",
    "compile_crew_once_each_turn",
    "count_creatures_that_crewed_source_this_turn",
    "crew_once_each_turn_effect",
    "crew_once_each_turn_node_capabilities",
    "parse_vehicle_attack_crew_treasure_clause",
    "prepare_vehicle_attack_crew_treasure_instructions",
    "validate_and_record_crew_once_each_turn",
    "vehicle_attack_crew_treasure_condition",
    "vehicle_attack_crew_treasure_effect",
    "vehicle_attack_crew_treasure_node_capabilities",
    "vehicle_attack_crew_treasure_program_dependencies",
]
