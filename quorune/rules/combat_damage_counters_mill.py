"""Combat-damage-to-player replacement converting damage into +1/+1 counters and mill (Szadek, Lord of Secrets)."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import thaw_value


COMBAT_DAMAGE_COUNTERS_MILL_CAPABILITY = "damage.replacement.self_combat_counters_mill"
COMBAT_DAMAGE_COUNTERS_MILL_HANDLER = "replacement.damage.self-combat-counters-mill.v1"
COMBAT_DAMAGE_COUNTERS_MILL_DEPENDENCIES = (
    COMBAT_DAMAGE_COUNTERS_MILL_CAPABILITY,
    "damage.replacement.order",
)


def combat_damage_counters_mill_descriptor() -> dict[str, object]:
    return {
        "handler_id": COMBAT_DAMAGE_COUNTERS_MILL_HANDLER,
        "schema_version": 1,
        "event": "damage",
    }


@dataclass(frozen=True, slots=True)
class CombatDamageCountersMillPlan:
    """Immutable conversion bundle for one combat-damage-to-player event."""

    source_ref: str
    damaged_player: str
    prevented_damage: int
    plus_counters: int
    mill_count: int

    def __post_init__(self) -> None:
        if any(type(value) is not str or not value for value in (self.source_ref, self.damaged_player)):
            raise ValueError("Combat damage counter/mill plan requires source and damaged player")
        if (
            any(type(value) is not int or value <= 0 for value in (self.prevented_damage, self.plus_counters, self.mill_count))
            or self.prevented_damage != self.plus_counters
            or self.prevented_damage != self.mill_count
        ):
            raise ValueError("Combat damage counter/mill quantities must match the positive replaced damage amount")


def plan_combat_damage_counters_mill(
    *,
    source_ref: str,
    damaged_player: str,
    damage_amount: int,
    is_combat: bool,
    target_kind: str,
) -> CombatDamageCountersMillPlan | None:
    if (
        not is_combat
        or target_kind != "player"
        or type(damage_amount) is not int
        or damage_amount <= 0
    ):
        return None
    return CombatDamageCountersMillPlan(
        source_ref=source_ref,
        damaged_player=damaged_player,
        prevented_damage=damage_amount,
        plus_counters=damage_amount,
        mill_count=damage_amount,
    )


@dataclass(frozen=True, slots=True)
class CombatDamageCountersMillHandler:
    handler_id: str = COMBAT_DAMAGE_COUNTERS_MILL_HANDLER
    schema_version: int = 1
    family: str = "replacement.damage.self_combat_counters_mill"
    event: str = "damage"
    rule_references: tuple[str, ...] = ("120.1", "122.1a", "614.1a", "614.6", "616.1", "701.13")
    capability_dependencies: tuple[str, ...] = COMBAT_DAMAGE_COUNTERS_MILL_DEPENDENCIES

    def validate(self, descriptor) -> None:
        from ..semantic_runtime.component_registry import exact_fields
        from ..semantic_runtime.context import SemanticNodeError

        exact_fields(
            descriptor,
            {"handler_id", "schema_version", "event"},
            field="combat damage counters and mill replacement",
        )
        if (
            descriptor["handler_id"] != self.handler_id
            or type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != 1
            or descriptor["event"] != self.event
            or thaw_value(descriptor) != combat_damage_counters_mill_descriptor()
        ):
            raise SemanticNodeError("Combat damage counters and mill replacement identity changed")

    def lower(self, descriptor, context):
        from ..replacement.model import ReplacementClass, ReplacementEffect
        from ..replacement.operations import ReplaceCombatDamageWithCountersMill

        self.validate(descriptor)
        component_id = context.component_id or "self"
        return (
            ReplacementEffect(
                effect_id=f"{self.handler_id}:{context.source_ref}:{component_id}",
                source_id=context.source_ref,
                event_kind=self.event,
                replacement_class=ReplacementClass.OTHER,
                conditions={
                    "source": {"eq": context.source_ref},
                    "combat": {"eq": True},
                    "target_kind": {"eq": "player"},
                    "amount": {"not_in": [0]},
                },
                operations=(ReplaceCombatDamageWithCountersMill(source_ref=context.source_ref),),
                label=f"{context.source_ref}: replace combat damage to a player with +1/+1 counters and mill",
            ),
        )
