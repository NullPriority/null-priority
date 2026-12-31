"""Neutral owner for optional beginning-of-combat temporary self-copy with fixed P/T and unblockable exceptions.

CR 115.1d, 603.2, 603.3, 608.2b, 608.2d, 611.2c, 613.1a, 613.4c, 707.2, 707.9b, 707.9d:
"At the beginning of combat on your turn, you may have this creature become a copy of
another target creature until end of turn, except it's P/T and has 'This creature can't be blocked.'"
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from ..ability_fragments import ability_fragment_to_dict
from ..declaration_fragments import DeclarationRestrictionTemplate
from ..defined_token_faces import single_face_copy_values
from ..entry_results import record_temporary_copy, temporary_copy_timestamp
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..token_copy_recipes import TokenCopyExceptionSpec, apply_copy_exception
from .condition_schema_common import controller_step_condition
from .rdup_5_common import is_closed_native_program


TEMP_SELF_COPY_EXCEPTION_FIELD = "temp_self_copy_exception_version"
TEMP_SELF_COPY_EXCEPTION_VERSION = 1
TEMP_SELF_COPY_EXCEPTION_OPERATION = "copy_until_end_of_turn"
TEMP_SELF_COPY_EXCEPTION_TEMPLATE = "temp-self-copy-pt-unblockable-v1"
TEMP_SELF_COPY_EXCEPTION_MECHANIC = "temporary-self-copy-pt-unblockable"
TEMP_SELF_COPY_EXCEPTION_EVENT = "step.begin"
TEMP_SELF_COPY_EXCEPTION_ACTIVE_ZONE = "battlefield"

UNBLOCKABLE_FRAGMENT = DeclarationRestrictionTemplate(
    template_id="intrinsic-unblockable-v1",
    declarations=("block",),
    scope="source_option",
)
UNBLOCKABLE_FRAGMENT_DICT: dict[str, Any] = ability_fragment_to_dict(UNBLOCKABLE_FRAGMENT)

# CR 707.9d: When a copy exception specifies power and toughness, P/T
# characteristic-defining abilities of the copied object are not copied.
_PT_CDA_FRAGMENT_KINDS = frozenset({
    "dynamic_power_toughness",
    "query_power_toughness_definition",
})

CORE_MECHANICS: tuple[str, ...] = (
    "cr-603-handling-triggered-abilities",
    "cr-115-targets",
    "cr-707-copying-objects",
    "fixed-optional-effect-choice",
    TEMP_SELF_COPY_EXCEPTION_MECHANIC,
)

# All reused capabilities are already trusted on traditional/commander_duel/commander_review.
LEAF_DEPENDENCIES: tuple[str, ...] = (
    "continuous.resolution.temporary_self_copy",
    "combat.declaration.typed_components",
    "target.revalidate_resolution",
)
DEPENDENCIES: tuple[str, ...] = (
    *LEAF_DEPENDENCIES,
    "effect.choice.optional_fixed",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)


def temp_self_copy_exception_condition() -> dict[str, Any]:
    """Return the controller beginning-of-combat event condition."""
    return controller_step_condition("beginning_combat")


def temp_self_copy_exception_target_schema() -> dict[str, Any]:
    """Return the exact target schema for 'another target creature'."""
    return {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["creature"],
        "count": 1,
        "another": True,
    }


def temp_self_copy_exception_spec(power: int, toughness: int) -> TokenCopyExceptionSpec:
    """Build the closed Layer 1 copy exception: fixed P/T plus unblockable."""
    if type(power) is not int or power < 0 or type(toughness) is not int or toughness < 0:
        raise ValueError("Temporary self-copy exception requires nonnegative integer power and toughness")
    return TokenCopyExceptionSpec(
        power=power,
        toughness=toughness,
        add_ability_fragments=(UNBLOCKABLE_FRAGMENT_DICT,),
    )


def temp_self_copy_exception_instruction(power: int, toughness: int) -> dict[str, Any]:
    """Return the canonical inner temporary copy instruction."""
    return {
        "op": TEMP_SELF_COPY_EXCEPTION_OPERATION,
        TEMP_SELF_COPY_EXCEPTION_FIELD: TEMP_SELF_COPY_EXCEPTION_VERSION,
        "source": "$source.zone_object",
        "target": "$target.0",
        "copy_exception": temp_self_copy_exception_spec(power, toughness).to_dict(),
    }


def temp_self_copy_exception_effect(power: int, toughness: int) -> dict[str, Any]:
    """Return the canonical optional wrapper effect for the combat trigger."""
    return {
        "op": "offer_optional_effect",
        "player": "$controller",
        "effects": [temp_self_copy_exception_instruction(power, toughness)],
    }


def is_temp_self_copy_exception_effect(effect: Any) -> bool:
    """True iff ``effect`` carries the temporary self-copy exception marker."""
    return isinstance(effect, Mapping) and TEMP_SELF_COPY_EXCEPTION_FIELD in effect


def validate_temp_self_copy_exception_instruction(
    effect: Any,
    *,
    resolved: bool = False,
) -> TokenCopyExceptionSpec:
    """Validate and return the closed ``TokenCopyExceptionSpec`` for an instruction."""
    if not is_temp_self_copy_exception_effect(effect):
        raise ValueError("Temporary self-copy exception requires its exact version field")
    version = effect.get(TEMP_SELF_COPY_EXCEPTION_FIELD)
    if type(version) is not int or version != TEMP_SELF_COPY_EXCEPTION_VERSION:
        raise ValueError("Temporary self-copy exception requires version 1")
    raw_exception = effect.get("copy_exception")
    if not isinstance(raw_exception, Mapping):
        raise ValueError("Temporary self-copy exception requires a mapping copy_exception")
    spec = TokenCopyExceptionSpec.from_dict(thaw_value(raw_exception))
    if (
        spec.schema_version != 1
        or type(spec.power) is not int
        or spec.power < 0
        or type(spec.toughness) is not int
        or spec.toughness < 0
    ):
        raise ValueError("Temporary self-copy exception requires nonnegative integer power and toughness")
    canonical = temp_self_copy_exception_spec(spec.power, spec.toughness)
    if spec != canonical:
        raise ValueError("Temporary self-copy exception may only set fixed P/T and unblockable")
    expected = temp_self_copy_exception_instruction(spec.power, spec.toughness)
    if not resolved:
        if thaw_value(effect) != expected:
            raise ValueError("Temporary self-copy exception requires its original source and announced target")
        return spec
    if (
        set(effect) - {"_runtime_source", "reason"} != set(expected)
        or effect.get("op") != TEMP_SELF_COPY_EXCEPTION_OPERATION
        or thaw_value(effect.get("copy_exception")) != expected["copy_exception"]
    ):
        raise ValueError("Resolved temporary self-copy exception fields are malformed")
    target = effect.get("target")
    source = effect.get("source")
    if type(target) is not str or not target or target.startswith("$"):
        raise ValueError("Resolved temporary self-copy exception requires a concrete target ref")
    if source is not None and (type(source) is not str or not source or source.startswith("$")):
        raise ValueError("Resolved temporary self-copy exception requires a concrete source ref or None")
    return spec


def temp_self_copy_exception_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return capability dependencies iff node effects, target, and mechanics match exactly."""
    if not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    wrapper = effects[0]
    if not isinstance(wrapper, Mapping):
        return ()
    children = wrapper.get("effects")
    if (
        wrapper.get("op") != "offer_optional_effect"
        or wrapper.get("player") != "$controller"
        or set(wrapper) != {"op", "player", "effects"}
        or not isinstance(children, (list, tuple))
        or len(children) != 1
    ):
        return ()
    try:
        spec = validate_temp_self_copy_exception_instruction(children[0])
    except (KeyError, TypeError, ValueError):
        return ()
    if thaw_value(wrapper) != temp_self_copy_exception_effect(spec.power, spec.toughness):
        return ()
    if (
        not isinstance(target_schema, Mapping)
        or type(target_schema.get("count")) is not int
        or target_schema.get("another") is not True
        or thaw_value(target_schema) != temp_self_copy_exception_target_schema()
    ):
        return ()
    if not set(CORE_MECHANICS).issubset({str(value).casefold() for value in mechanic_ids}):
        return ()
    return DEPENDENCIES


def temp_self_copy_exception_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return capability dependencies for a closed trigger program."""
    effects = thaw_value(getattr(program, "effects", ()))
    if not isinstance(effects, list) or len(effects) != 1 or not isinstance(effects[0], Mapping):
        return ()
    children = effects[0].get("effects")
    if not isinstance(children, list) or len(children) != 1 or not is_temp_self_copy_exception_effect(children[0]):
        return ()
    spec = validate_temp_self_copy_exception_instruction(children[0])
    expected_effect = temp_self_copy_exception_effect(spec.power, spec.toughness)
    coverage = set(getattr(program, "coverage", ()))
    if (
        getattr(program, "event", None) != TEMP_SELF_COPY_EXCEPTION_EVENT
        or getattr(program, "active_zone", None) != TEMP_SELF_COPY_EXCEPTION_ACTIVE_ZONE
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "handlers", ())
        or FrozenMap(thaw_value(getattr(program, "event_condition", None)) or {})
        != FrozenMap(temp_self_copy_exception_condition())
        or FrozenMap(thaw_value(getattr(program, "target_schema", None)) or {})
        != FrozenMap(temp_self_copy_exception_target_schema())
        or effects != [expected_effect]
        or "intervening_condition" in coverage
    ):
        raise ValueError("Temporary self-copy exception requires its exact combat trigger and optional target")
    return DEPENDENCIES


def is_closed_temp_self_copy_exception_program(program: Any) -> bool:
    """True iff ``program`` is a closed temporary self-copy exception trigger."""
    return is_closed_native_program(temp_self_copy_exception_runtime_dependencies, program)


def prepare_temp_self_copy_exception_values(
    host: Any,
    model: Any,
    *,
    power: int,
    toughness: int,
) -> dict[str, Any]:
    """Capture Layer 1 copiable values of ``model`` with fixed P/T and unblockable exceptions.

    CR 707.9d: drops P/T characteristic-defining abilities since P/T is fixed by the exception.
    Avoids duplicating an identical ``intrinsic-unblockable-v1`` fragment if ``model`` already has it.
    """
    base_spec = temp_self_copy_exception_spec(power, toughness)
    values = single_face_copy_values(host._copyable_characteristics(model))
    raw_fragments = [thaw_value(entry) for entry in (values.get("ability_fragments") or ())]
    filtered_fragments = [
        entry for entry in raw_fragments
        if not (isinstance(entry, Mapping) and entry.get("kind") in _PT_CDA_FRAGMENT_KINDS)
    ]
    values["ability_fragments"] = filtered_fragments
    canonical_unblockable = thaw_value(UNBLOCKABLE_FRAGMENT_DICT)
    has_unblockable = any(
        isinstance(entry, Mapping) and thaw_value(entry) == canonical_unblockable
        for entry in filtered_fragments
    )
    exception = (
        TokenCopyExceptionSpec(power=base_spec.power, toughness=base_spec.toughness)
        if has_unblockable
        else base_spec
    )
    return apply_copy_exception(values, exception)


def apply_temp_self_copy_exception(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    reason: str,
) -> str | None:
    """Resolve one optional beginning-of-combat temporary self-copy with fixed P/T and unblockable."""
    from ..effect_runtime.persistent_copy import resolving_persistent_copy_source
    from ..effect_runtime.persistent_public_copy import original_copy_permanent

    try:
        spec = validate_temp_self_copy_exception_instruction(effect, resolved=True)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    resolved = resolving_persistent_copy_source(
        host, effect, actor=actor, kind="triggered_ability", allow_copy=True,
    )
    if resolved is None:
        return None
    item, source = resolved
    program = host.semantics.get(item.semantic_key)
    if (
        program is None
        or not host.semantic_program_is_current_trusted(program)
        or not is_closed_temp_self_copy_exception_program(program)
        or item.context.get("targets_revalidated") is not True
        or tuple(item.targets) != (effect["target"],)
    ):
        raise GameRuleError("Temporary self-copy requires its trusted resolving trigger and revalidated target")
    expected_spec = validate_temp_self_copy_exception_instruction(program.effects[0]["effects"][0])
    if spec != expected_spec:
        raise GameRuleError("Temporary self-copy exception lost its printed P/T values")
    model = original_copy_permanent(host, item, effect["target"])
    if model.logical_object_id == source.logical_object_id:
        raise GameRuleError("The copy model must be another creature")
    effective_types, _, _ = host._effective_type_parts(model)
    if "creature" not in effective_types:
        raise GameRuleError("The copy model must be a creature")
    values = prepare_temp_self_copy_exception_values(
        host, model, power=spec.power, toughness=spec.toughness,
    )
    clock = temporary_copy_timestamp(host, (source,))
    record_temporary_copy(source, values, timestamp=clock)
    host._log(
        actor,
        "permanent.copy",
        f"{source.ref} became a copy of {model.ref} until end of turn.",
        {
            "source": source.ref,
            "target": model.ref,
            "duration": "until_end_of_turn",
            "power": spec.power,
            "toughness": spec.toughness,
            "unblockable": True,
            "reason": reason,
        },
        importance=2,
        changed_objects=[source.object_id],
    )
    return source.ref


__all__ = [
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "LEAF_DEPENDENCIES",
    "TEMP_SELF_COPY_EXCEPTION_ACTIVE_ZONE",
    "TEMP_SELF_COPY_EXCEPTION_EVENT",
    "TEMP_SELF_COPY_EXCEPTION_FIELD",
    "TEMP_SELF_COPY_EXCEPTION_MECHANIC",
    "TEMP_SELF_COPY_EXCEPTION_OPERATION",
    "TEMP_SELF_COPY_EXCEPTION_TEMPLATE",
    "TEMP_SELF_COPY_EXCEPTION_VERSION",
    "UNBLOCKABLE_FRAGMENT",
    "UNBLOCKABLE_FRAGMENT_DICT",
    "apply_temp_self_copy_exception",
    "is_closed_temp_self_copy_exception_program",
    "is_temp_self_copy_exception_effect",
    "prepare_temp_self_copy_exception_values",
    "temp_self_copy_exception_condition",
    "temp_self_copy_exception_effect",
    "temp_self_copy_exception_instruction",
    "temp_self_copy_exception_node_capabilities",
    "temp_self_copy_exception_runtime_dependencies",
    "temp_self_copy_exception_spec",
    "temp_self_copy_exception_target_schema",
    "validate_temp_self_copy_exception_instruction",
]
