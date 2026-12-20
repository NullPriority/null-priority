"""Closed announced-X target-set unblockable grant for power <= 2 (Runed Arch)."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..continuous_effect_state import (
    create_resolution_declaration_rule_effect,
    resolution_effect_source,
)
from ..errors import GameRuleError
from ..query_effect_amount_model import CastXAmountSpec
from ..replacement.immutable import thaw_value
from ..rules.temporary_declaration_restrictions import temporary_declaration_restriction
from ..target_cardinality import AnnouncedTargetCardinality
from .context import SemanticNodeError

ANNOUNCED_UNBLOCKABLE_POWER2_OPERATION = "grant_announced_unblockable_power2_eot"
ANNOUNCED_UNBLOCKABLE_POWER2_MECHANIC = "announced-x-unblockable-power2"
ANNOUNCED_UNBLOCKABLE_POWER2_CAPABILITY = "combat.block.announced_x_unblockable_power_lte2"
ANNOUNCED_UNBLOCKABLE_POWER2_TEMPLATE = "announced-x-unblockable-power2-eot-v1"


def announced_unblockable_power2_target_schema() -> dict[str, Any]:
    return {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["creature"],
        "numeric_characteristic": {
            "characteristic": "power",
            "comparison": "at_most",
            "value": 2,
        },
        "count_parameter": AnnouncedTargetCardinality(selection="exact").to_dict(),
    }


def announced_unblockable_power2_effect() -> dict[str, Any]:
    return {
        "op": ANNOUNCED_UNBLOCKABLE_POWER2_OPERATION,
        "cards": "$targets",
        "maximum_targets": CastXAmountSpec().to_dict(),
        "announced_target_count": True,
    }


def announced_unblockable_power2_template(text: str):
    import re

    normalized = " ".join(text.strip().split())
    if re.fullmatch(
        r"X target creatures with power 2 or less can['’]t be blocked this turn\.?",
        normalized,
        re.IGNORECASE,
    ) is None:
        return None
    return (
        ANNOUNCED_UNBLOCKABLE_POWER2_TEMPLATE,
        (announced_unblockable_power2_effect(),),
        announced_unblockable_power2_target_schema(),
        (
            ANNOUNCED_UNBLOCKABLE_POWER2_MECHANIC,
            "cr-611-continuous-effects",
            "cr-509-declare-blockers-step",
            "cr-115-targets",
        ),
    )


def announced_unblockable_power2_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    mechanics = {str(value) for value in mechanic_ids}
    if (
        ANNOUNCED_UNBLOCKABLE_POWER2_MECHANIC not in mechanics
        and not any(
            isinstance(effect, Mapping) and effect.get("op") == ANNOUNCED_UNBLOCKABLE_POWER2_OPERATION
            for effect in effects
        )
    ):
        return ()
    if (
        ANNOUNCED_UNBLOCKABLE_POWER2_MECHANIC not in mechanics
        or len(effects) != 1
        or thaw_value(effects[0]) != announced_unblockable_power2_effect()
        or thaw_value(target_schema) != announced_unblockable_power2_target_schema()
    ):
        return ()
    return (
        ANNOUNCED_UNBLOCKABLE_POWER2_CAPABILITY,
        "activation.mana_cost.announced_x",
        "combat.declaration.typed_components",
        "continuous.resolution.declaration_rules_until_end_of_turn",
        "quantity_expression.declared_effect_amount",
        "target.revalidate_resolution",
    )


def announced_unblockable_power2_runtime_dependencies(program) -> tuple[str, ...]:
    if (
        ANNOUNCED_UNBLOCKABLE_POWER2_MECHANIC not in program.coverage
        and ANNOUNCED_UNBLOCKABLE_POWER2_CAPABILITY not in program.capability_dependencies
        and not any(
            isinstance(effect, Mapping) and effect.get("op") == ANNOUNCED_UNBLOCKABLE_POWER2_OPERATION
            for effect in program.effects
        )
    ):
        return ()
    required = announced_unblockable_power2_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required:
        raise ValueError("Announced-X power<=2 unblockable requires its exact target set and effect")
    return required


def is_closed_announced_unblockable_power2_program(program) -> bool:
    owners = announced_unblockable_power2_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return bool(owners) and set(owners) <= set(program.capability_dependencies)


@dataclass(frozen=True, slots=True)
class AnnouncedUnblockablePower2Intent:
    actor: str
    card_refs: tuple[str, ...]
    reason: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor or type(self.reason) is not str or not self.reason:
            raise ValueError("Announced unblockable intent requires actor and reason")
        if any(type(ref) is not str or not ref for ref in self.card_refs):
            raise ValueError("Announced unblockable target refs must be non-empty strings")


@dataclass(frozen=True, slots=True)
class AnnouncedUnblockablePower2Handler:
    operation: str = ANNOUNCED_UNBLOCKABLE_POWER2_OPERATION
    handler_id: str = "generic.announced-unblockable-power2-eot.v1"
    schema_version: int = 1
    family: str = ANNOUNCED_UNBLOCKABLE_POWER2_CAPABILITY
    rule_references: tuple[str, ...] = ("509.1b", "608.2b", "611.2c")
    capability_dependencies: tuple[str, ...] = ("target.revalidate_resolution",)

    def lower(self, effect, context):
        from .intents import IntentPlan

        if (
            not isinstance(effect, Mapping)
            or set(effect) - {"op", "cards", "maximum_targets", "announced_target_count", "reason", "_runtime_source"}
            or effect.get("op") != self.operation
            or effect.get("announced_target_count") is not True
            or not isinstance(effect.get("cards"), (list, tuple))
        ):
            raise SemanticNodeError("Announced unblockable effect fields are malformed")
        try:
            context.query.require_active_seat(context.actor)
            refs = tuple(effect["cards"])
            if len(set(refs)) != len(refs):
                raise ValueError("Duplicate target refs in announced unblockable set")
            intent = AnnouncedUnblockablePower2Intent(
                actor=context.actor,
                card_refs=refs,
                reason=str(effect.get("reason") or context.default_reason),
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))


def execute_announced_unblockable_power2(host: Any, intent: AnnouncedUnblockablePower2Intent) -> str | None:
    if not intent.card_refs:
        return None
    cards = tuple(
        host._resolve_object(intent.actor, ref, zones={"battlefield"})
        for ref in intent.card_refs
    )
    if any(card.phased_out for card in cards):
        raise GameRuleError("Announced unblockable targets cannot include phased-out permanents")
    rule = create_resolution_declaration_rule_effect(
        host,
        source=resolution_effect_source(host, {}, fallback_card=cards[0]),
        targets=cards,
        restriction=temporary_declaration_restriction("unblockable"),
        live_query=None,
    )
    if rule is None:
        return None
    host._log(
        intent.actor,
        "combat.declaration_restriction",
        intent.reason,
        {"continuous_effect": rule.effect_id, "targets": list(intent.card_refs), "restriction": "unblockable"},
        importance=1,
        changed_objects=[card.object_id for card in cards],
    )
    return rule.effect_id
