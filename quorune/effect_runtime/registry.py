from __future__ import annotations

from dataclasses import dataclass
from types import ModuleType
from typing import Any, Callable, Mapping

from ..errors import GameRuleError
from . import (
    declaration_effects,
    damage_modifiers,
    damage_life_and_turns,
    life_effects,
    objects_stack_and_tokens,
    state_and_permissions,
    zones_and_attachments,
)
from .owned_dispatch import apply_owned_effect


EffectFunction = Callable[..., Any]


@dataclass(frozen=True, slots=True)
class EffectFamily:
    family_id: str
    operations: frozenset[str]
    owner: ModuleType
    apply: EffectFunction | None = None


FAMILIES = tuple(
    EffectFamily(
        family_id,
        owner.OPERATIONS,
        owner,
        owner.apply_effect if owner is objects_stack_and_tokens else None,
    )
    for family_id, owner in (
        ("state-and-permissions.v1", state_and_permissions),
        ("zones-and-attachments.v1", zones_and_attachments),
        ("damage-modifiers.v1", damage_modifiers),
        ("declaration-effects.v1", declaration_effects),
        ("damage-life-and-turns.v1", damage_life_and_turns),
        ("life-effects.v2", life_effects),
        ("objects-stack-and-tokens.v1", objects_stack_and_tokens),
    )
)


_BY_OPERATION: dict[str, EffectFamily] = {}
for family in FAMILIES:
    handler_operations = frozenset(family.owner.HANDLERS)
    if handler_operations != family.operations:
        missing = sorted(family.operations - handler_operations)
        undeclared = sorted(handler_operations - family.operations)
        raise RuntimeError(
            f"Effect family {family.family_id!r} inventory drifted: "
            f"missing handlers={missing!r}; undeclared handlers={undeclared!r}"
        )
    for operation in family.operations:
        if operation in _BY_OPERATION:
            raise RuntimeError(
                f"Effect operation {operation!r} has multiple owners"
            )
        _BY_OPERATION[operation] = family


def dispatch_effect(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    family = _BY_OPERATION.get(operation)
    if family is None:
        raise GameRuleError(f"Unsupported effect operation {operation!r}")
    if family.apply is not None and operation == objects_stack_and_tokens.VERSIONED_CHARACTERISTIC_OPERATION:
        return family.apply(host, effect, actor=actor, operation=operation, reason=reason)
    return apply_owned_effect(family.owner.HANDLERS, host, effect, actor=actor, operation=operation, reason=reason)


def effect_family_inventory() -> tuple[dict[str, Any], ...]:
    return tuple(
        {
            "family_id": family.family_id,
            "operations": tuple(sorted(family.operations)),
        }
        for family in FAMILIES
    )
