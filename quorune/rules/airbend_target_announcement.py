from __future__ import annotations

"""Optional event-bound Airbend when another controlled creature becomes targeted."""

from collections.abc import Mapping

from ..compiler.optional_effect_templates import (
    FIXED_OPTIONAL_EFFECT_CAPABILITY,
    FIXED_OPTIONAL_EFFECT_MECHANIC,
    OPTIONAL_EFFECT_OPERATION,
)
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from .airbend import CAST_CAPABILITY, AirbendBatch
from .target_announcements import TARGET_ANNOUNCEMENT_CAPABILITY, TARGET_ANNOUNCEMENT_EVENT


TARGET_ANNOUNCEMENT_AIRBEND_CAPABILITY = "keyword_action.airbend_target_announcement"
TARGET_ANNOUNCEMENT_AIRBEND_MECHANIC = "airbend-target-announcement"
TARGET_ANNOUNCEMENT_AIRBEND_VARIANT = "another_controlled_creature_becomes_target"
TARGET_ANNOUNCEMENT_AIRBEND_TEMPLATE = "target-announcement-optional-airbend-v1"
TARGET_ANNOUNCEMENT_AIRBEND_FIELD = "airbend_target_announcement"
TARGET_ANNOUNCEMENT_AIRBEND_VERSION = 1

_TRIGGER_DEPENDENCIES = (
    "trigger.placement.apnap",
    "trigger.effect.fixed_event",
    TARGET_ANNOUNCEMENT_CAPABILITY,
)


def another_controlled_creature_target_condition() -> dict[str, object]:
    return {
        "all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "types", "op": "contains_any", "value": ["creature"]},
            {"field": "card", "op": "ne", "value": "$source.ref"},
        ]
    }


def target_announcement_airbend_effect() -> dict[str, object]:
    return {
        "op": "exile_all",
        TARGET_ANNOUNCEMENT_AIRBEND_FIELD: TARGET_ANNOUNCEMENT_AIRBEND_VERSION,
    }


def target_announcement_optional_airbend_effect() -> dict[str, object]:
    return {
        "op": OPTIONAL_EFFECT_OPERATION,
        "player": "$controller",
        "effects": [target_announcement_airbend_effect()],
    }


def uses_target_announcement_airbend(effect: object) -> bool:
    return (
        isinstance(effect, Mapping)
        and effect.get("op") == "exile_all"
        and TARGET_ANNOUNCEMENT_AIRBEND_FIELD in effect
    )


def target_announcement_airbend_dependencies(
    effects: object,
    target_schema: object,
) -> tuple[str, ...]:
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    wrapper = effects[0]
    if not isinstance(wrapper, Mapping):
        return ()
    if FrozenMap(wrapper) != FrozenMap(target_announcement_optional_airbend_effect()):
        return ()
    return (
        TARGET_ANNOUNCEMENT_AIRBEND_CAPABILITY,
        FIXED_OPTIONAL_EFFECT_CAPABILITY,
        CAST_CAPABILITY,
        "zone.change.destination_replacement",
        *_TRIGGER_DEPENDENCIES,
    )


def target_announcement_airbend_program_dependencies(program: object) -> tuple[str, ...]:
    effects = getattr(program, "effects", ())
    if not effects or not isinstance(effects[0], Mapping):
        return ()
    children = effects[0].get("effects")
    if not (
        isinstance(children, (list, tuple))
        and any(uses_target_announcement_airbend(child) for child in children)
    ):
        return ()
    required = target_announcement_airbend_dependencies(effects, getattr(program, "target_schema", None))
    if (
        not required
        or getattr(program, "event", None) != TARGET_ANNOUNCEMENT_EVENT
        or getattr(program, "active_zone", None) != "battlefield"
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "handlers", ())
        or FrozenMap(getattr(program, "event_condition", None) or {})
        != FrozenMap(another_controlled_creature_target_condition())
    ):
        raise ValueError("Target-announcement Airbend requires the exact another-controlled-creature trigger")
    return required


def apply_target_announcement_airbend(host, effect: Mapping[str, object], *, actor: str, reason: str):
    if not isinstance(effect, Mapping):
        raise GameRuleError("Malformed target-announcement Airbend effect")
    base_effect = {
        k: v for k, v in effect.items()
        if k not in {"_replacement_selections", "_runtime_source"}
    }
    if FrozenMap(base_effect) != FrozenMap(target_announcement_airbend_effect()):
        raise GameRuleError("Malformed target-announcement Airbend effect")
    item = host.state.stack[-1] if host.state.stack else None
    runtime_source = effect.get("_runtime_source")
    if (
        isinstance(runtime_source, Mapping)
        and item is not None
        and runtime_source.get("stack_ref") not in (None, item.ref)
    ):
        raise GameRuleError("Target-announcement Airbend lost its resolving stack frame")
    if (
        item is None
        or item.kind != "triggered_ability"
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
        or item.targets
        or item.context.get("event") != TARGET_ANNOUNCEMENT_EVENT
    ):
        raise GameRuleError("Target-announcement Airbend requires its original resolving untargeted trigger")
    program = host.semantics.get(item.semantic_key)
    if (
        program is None
        or not host.semantic_program_is_current_trusted(program)
        or not target_announcement_airbend_program_dependencies(program)
    ):
        raise GameRuleError("Target-announcement Airbend requires its admitted trusted trigger")
    ref = item.context.get("card")
    identity = item.context.get("card_object_identity")
    if any(type(value) is not str or not value for value in (ref, identity)):
        raise GameRuleError("Target-announcement Airbend requires its original targeted object")
    try:
        card = host._resolve_object(actor, ref, zones={"battlefield"})
    except GameRuleError:
        return ()
    if card.logical_object_id != identity or card.phased_out:
        return ()
    batch = AirbendBatch.select(host.state, actor=actor, permanents=(card,))
    return batch.resolve(
        host,
        item=item,
        reason=reason,
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
    )


__all__ = [
    "FIXED_OPTIONAL_EFFECT_MECHANIC",
    "TARGET_ANNOUNCEMENT_AIRBEND_CAPABILITY",
    "TARGET_ANNOUNCEMENT_AIRBEND_FIELD",
    "TARGET_ANNOUNCEMENT_AIRBEND_MECHANIC",
    "TARGET_ANNOUNCEMENT_AIRBEND_TEMPLATE",
    "TARGET_ANNOUNCEMENT_AIRBEND_VARIANT",
    "TARGET_ANNOUNCEMENT_AIRBEND_VERSION",
    "another_controlled_creature_target_condition",
    "apply_target_announcement_airbend",
    "target_announcement_airbend_dependencies",
    "target_announcement_airbend_effect",
    "target_announcement_airbend_program_dependencies",
    "target_announcement_optional_airbend_effect",
    "uses_target_announcement_airbend",
]
