from __future__ import annotations

"""Closed target-spell counter protection using the existing stack counter owner."""

from collections.abc import Mapping
import re

from ..replacement.immutable import FrozenMap, thaw_value


TARGET_SPELL_COUNTER_PROTECTION_OPERATION = "protect_stack_spell_from_counter"
TARGET_SPELL_COUNTER_PROTECTION_CAPABILITY = "stack.counter.prohibition.target_spell"
TARGET_SPELL_COUNTER_PROTECTION_MECHANIC = "target-spell-counter-protection"
TARGET_SPELL_COUNTER_PROTECTION_TEMPLATE = "target-spell-counter-protection-v1"
TARGET_SPELL_COUNTER_PROTECTION_RULES = ("101.2", "115.1b", "608.2b", "701.6a")
TARGET_SPELL_COUNTER_PROTECTION_SCHEMA = {
    "zones": ["stack"],
    "categories": ["spell"],
    "source_exclusion": True,
    "count": 1,
}
TARGET_SPELL_COUNTER_PROTECTION_DEPENDENCIES = (
    TARGET_SPELL_COUNTER_PROTECTION_CAPABILITY,
    "target.revalidate_resolution",
)
_TEXT = re.compile(r"^Target spell can['’]t be countered\.?$", re.IGNORECASE)


def target_spell_counter_protection_effect() -> dict[str, object]:
    return {
        "op": TARGET_SPELL_COUNTER_PROTECTION_OPERATION,
        "schema_version": 1,
        "stack": "$target.0",
    }


def is_target_spell_counter_protection_effect(value: object) -> bool:
    return isinstance(value, Mapping) and value.get("op") == TARGET_SPELL_COUNTER_PROTECTION_OPERATION


def target_spell_counter_protection_payload_dependencies(effect: Mapping[str, object]) -> tuple[str, ...]:
    if (
        not isinstance(effect, Mapping)
        or type(effect.get("schema_version")) is not int
        or FrozenMap(effect) != FrozenMap(target_spell_counter_protection_effect())
    ):
        raise ValueError("Target spell counter protection requires one closed stack target instruction")
    return TARGET_SPELL_COUNTER_PROTECTION_DEPENDENCIES


def target_spell_counter_protection_node_capabilities(*, effects, target_schema, mechanic_ids, **_unused):
    if (
        len(effects) != 1
        or TARGET_SPELL_COUNTER_PROTECTION_MECHANIC not in mechanic_ids
        or not isinstance(target_schema, Mapping)
        or type(target_schema.get("count")) is not int
        or target_schema.get("source_exclusion") is not True
        or thaw_value(target_schema) != TARGET_SPELL_COUNTER_PROTECTION_SCHEMA
    ):
        return ()
    try:
        return target_spell_counter_protection_payload_dependencies(effects[0])
    except (TypeError, ValueError):
        return ()


def is_closed_target_spell_counter_protection_program(program) -> bool:
    required = target_spell_counter_protection_node_capabilities(
        effects=program.effects,
        target_schema=program.target_schema,
        mechanic_ids=program.coverage,
    )
    return bool(required) and set(required) <= set(program.capability_dependencies)


def target_spell_counter_protection_template(text: str):
    if _TEXT.fullmatch(" ".join(text.strip().split())) is None:
        return None
    return (
        TARGET_SPELL_COUNTER_PROTECTION_TEMPLATE,
        (target_spell_counter_protection_effect(),),
        dict(TARGET_SPELL_COUNTER_PROTECTION_SCHEMA),
        (TARGET_SPELL_COUNTER_PROTECTION_MECHANIC, "cr-115-targets"),
    )


def apply_target_spell_counter_protection(host, effect, *, actor, reason):
    stack_ref = effect.get("stack")
    if stack_ref is None:
        return None
    target = next((item for item in host.state.stack if item.ref == stack_ref), None)
    if target is None or target.kind not in {"spell", "spell_copy"}:
        host._log(
            actor,
            "effect.target.skipped",
            f"Skipped counter protection for {stack_ref!r}.",
            {"stack": stack_ref, "operation": TARGET_SPELL_COUNTER_PROTECTION_OPERATION, "reason": "that target is illegal"},
            importance=1,
        )
        return None
    target.context["cant_be_countered"] = True
    host._log(
        actor,
        "stack.counter_protection.applied",
        f"{target.ref} can't be countered.",
        {"stack": target.ref, "controller": target.controller, "reason": reason},
        importance=1,
        changed_players=[target.controller],
    )
    return target.ref
