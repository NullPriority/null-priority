"""Closed announced-X damage to target creature and controller draws X (Nin, the Pain Artist)."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..rules.source_references import SourceReferenceSpec
from .context import SemanticNodeError

DAMAGE_AND_DRAW_X_OPERATION = "damage_target_creature_and_controller_draw_x"
DAMAGE_AND_DRAW_X_MECHANIC = "damage-target-creature-x-and-controller-draws-x"
DAMAGE_AND_DRAW_X_CAPABILITY = "damage.target_creature_x_and_controller_draws_x"
DAMAGE_AND_DRAW_X_TEMPLATE = "damage-target-creature-x-controller-draws-x-v1"
_CREATURE_TARGET_SCHEMA = {
    "zones": ["battlefield"],
    "categories": ["permanent"],
    "types_any": ["creature"],
    "count": 1,
}


def damage_and_draw_x_effect() -> dict[str, Any]:
    return {
        "op": DAMAGE_AND_DRAW_X_OPERATION,
        "source": "$source",
        "target": "$target.0",
        "amount": "$x",
    }


def damage_and_draw_x_target_schema() -> dict[str, Any]:
    return dict(_CREATURE_TARGET_SCHEMA)


def damage_and_draw_x_template(text: str, *, source_name: str):
    import re

    source = SourceReferenceSpec(source_name).regex_pattern
    normalized = " ".join(text.strip().split()).replace("’", "'")
    match = re.fullmatch(
        rf"(?:{source}|this creature) deals X damage to target creature\. "
        r"That creature's controller draws X cards\.?",
        normalized,
        re.IGNORECASE,
    )
    if match is None:
        return None
    return (
        DAMAGE_AND_DRAW_X_TEMPLATE,
        (damage_and_draw_x_effect(),),
        damage_and_draw_x_target_schema(),
        (DAMAGE_AND_DRAW_X_MECHANIC, "cr-120-damage", "cr-121-drawing-a-card", "cr-115-targets"),
    )


def damage_and_draw_x_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    mechanics = {str(value) for value in mechanic_ids}
    if (
        DAMAGE_AND_DRAW_X_MECHANIC not in mechanics
        and not any(
            isinstance(effect, Mapping) and effect.get("op") == DAMAGE_AND_DRAW_X_OPERATION
            for effect in effects
        )
    ):
        return ()
    if (
        DAMAGE_AND_DRAW_X_MECHANIC not in mechanics
        or len(effects) != 1
        or thaw_value(effects[0]) != damage_and_draw_x_effect()
        or thaw_value(target_schema) != _CREATURE_TARGET_SCHEMA
        or type(target_schema["count"]) is not int
    ):
        return ()
    return (
        DAMAGE_AND_DRAW_X_CAPABILITY,
        "activation.mana_cost.announced_x",
        "damage.amount.positive",
        "target.revalidate_resolution",
        "zone.draw.library_to_hand",
    )


def damage_and_draw_x_runtime_dependencies(program) -> tuple[str, ...]:
    if (
        DAMAGE_AND_DRAW_X_MECHANIC not in program.coverage
        and DAMAGE_AND_DRAW_X_CAPABILITY not in program.capability_dependencies
        and not any(
            isinstance(effect, Mapping) and effect.get("op") == DAMAGE_AND_DRAW_X_OPERATION
            for effect in program.effects
        )
    ):
        return ()
    required = damage_and_draw_x_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required:
        raise ValueError("Target creature X damage and controller draw X requires its exact effect and target")
    return required


def is_closed_damage_and_draw_x_program(program) -> bool:
    owners = damage_and_draw_x_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return bool(owners) and set(owners) <= set(program.capability_dependencies)


@dataclass(frozen=True, slots=True)
class DamageTargetAndControllerDrawXIntent:
    actor: str
    source_ref: str
    target_ref: str
    amount: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.source_ref, self.target_ref, self.reason)):
            raise ValueError("Damage-and-draw-X intent requires actor, source, target, and reason")
        if type(self.amount) is not int or self.amount < 0:
            raise ValueError("Damage-and-draw-X intent requires a nonnegative integer amount")


@dataclass(frozen=True, slots=True)
class DamageTargetAndControllerDrawXHandler:
    operation: str = DAMAGE_AND_DRAW_X_OPERATION
    handler_id: str = "generic.damage-target-creature-and-controller-draw-x.v1"
    schema_version: int = 1
    family: str = DAMAGE_AND_DRAW_X_CAPABILITY
    rule_references: tuple[str, ...] = ("120.3", "121.1", "608.2b", "608.2h")
    capability_dependencies: tuple[str, ...] = (
        "damage.amount.positive",
        "target.revalidate_resolution",
        "zone.draw.library_to_hand",
    )

    def lower(self, effect, context):
        from .intents import IntentPlan

        amount = effect.get("amount")
        if (
            not isinstance(effect, Mapping)
            or set(effect) - {"op", "source", "target", "amount", "reason", "_runtime_source"}
            or effect.get("op") != self.operation
            or type(amount) is not int
            or amount < 0
        ):
            raise SemanticNodeError("Damage-and-draw-X fields are incomplete or unknown")
        try:
            context.query.require_active_seat(context.actor)
            target_ref = effect["target"]
            source_ref = effect["source"]
            intent = DamageTargetAndControllerDrawXIntent(
                actor=context.actor,
                source_ref=str(source_ref),
                target_ref=str(target_ref),
                amount=amount,
                reason=str(effect.get("reason") or context.default_reason),
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))


def execute_damage_and_draw_x(host: Any, intent: DamageTargetAndControllerDrawXIntent) -> tuple[int, str | None]:
    from ..damage import DamageProposal, resolve_damage_batch
    from ..rules.damage_snapshots import recipient_snapshot, source_snapshot

    item = next((frame for frame in reversed(host.state.stack) if frame.context.get("currently_resolving") is True), None)
    if item is None:
        raise GameRuleError("Damage-and-draw-X requires a resolving stack item")
    amount = intent.amount
    if item.x_value is not None and item.x_value != amount:
        raise GameRuleError("Damage-and-draw-X amount does not match resolving announced X")
    target = host._resolve_object(intent.actor, intent.target_ref, zones={"battlefield"})
    if target.phased_out:
        return 0, None
    target_controller = target.controller
    if amount == 0:
        return 0, target_controller
    src_card = host.state.cards.get(item.source_object_id) if item.source_object_id else None
    src_snap = source_snapshot(host, intent.source_ref, controller=intent.actor, source_card=src_card)
    rec_snap = recipient_snapshot(host, intent.target_ref, actor=intent.actor)
    resolve_damage_batch(
        host,
        (
            DamageProposal(
                proposal_id=f"nin:{host.state.revision}:{host.state.event_sequence + 1}",
                source=src_snap,
                recipient=rec_snap,
                amount=amount,
                combat=False,
                reason=intent.reason,
                effect_controller=intent.actor,
            ),
        ),
    )
    if target_controller in host.active_seats:
        host.draw(target_controller, amount, reason=intent.reason, private=True)
    return amount, target_controller
