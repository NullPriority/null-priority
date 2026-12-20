from __future__ import annotations

"""Closed CardProgram capability shape for ordinary fixed-mana Echo."""

from typing import Any, Iterable, Mapping, Sequence

from ..echo import (
    DISCARD_ECHO_CAPABILITY,
    DISCARD_ECHO_TEMPLATE,
    EchoError,
    echo_upkeep_condition,
    validate_discard_echo_effect,
)
from ..fixed_mana_abilities import MANA_COST_KEYS


_VARIABLE_ECHO_EFFECT_KEYS = frozenset(
    {
        "op",
        "schema_version",
        "player",
        "source",
        "variable_cost",
        "cost_kind",
        "cost_template",
        "variable_binding",
        "x_multiplier",
    }
)


def fixed_mana_echo_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    event_condition: Mapping[str, Any] | None,
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return ownership only for one ordinary fixed-mana Echo trigger."""

    mechanics = {str(value).casefold() for value in mechanic_ids}
    if "echo" not in mechanics or len(effects) != 1:
        return ()
    effect = effects[0]
    cost = effect.get("cost")
    if (
        target_schema is not None
        or set(effect) != {"op", "player", "source", "cost"}
        or effect.get("op") != "echo_upkeep"
        or effect.get("player") != "$controller"
        or effect.get("source") != "$source"
        or not isinstance(cost, Mapping)
        or set(cost) != set(MANA_COST_KEYS)
        or any(type(amount) is not int or amount < 0 for amount in cost.values())
    ):
        return ()
    if dict(event_condition or {}) != echo_upkeep_condition():
        return ()
    return ("trigger.keyword.echo.fixed_mana",)


def discard_echo_node_capabilities(*, effects, event_condition, target_schema, mechanic_ids):
    if ("echo" not in mechanic_ids or len(effects) != 1 or target_schema is not None
            or dict(event_condition or {}) != echo_upkeep_condition()):
        return ()
    try:
        validate_discard_echo_effect(effects[0], player="$controller", source="$source")
    except (TypeError, ValueError, KeyError):
        return ()
    return (DISCARD_ECHO_CAPABILITY,)


def discard_echo_runtime_dependencies(program):
    marked = program.provenance.get("template_id") == DISCARD_ECHO_TEMPLATE
    uses_payment = any(effect.get("op") == "echo_upkeep" and ("payment" in effect or "schema_version" in effect)
                       for effect in program.effects)
    if not marked and not uses_payment:
        return ()
    required = discard_echo_node_capabilities(
        effects=program.effects, event_condition=program.event_condition,
        target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not marked or not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or program.cost_schema is not None or program.handlers or "intervening_condition" not in program.coverage):
        raise ValueError("Discard Echo requires the complete intervening upkeep trigger")
    return required


def variable_echo_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    event_condition: Mapping[str, Any] | None,
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return ownership only for one bounded variable-cost Echo trigger (CR 702.1b)."""

    mechanics = {str(value).casefold() for value in mechanic_ids}
    if (
        "echo" not in mechanics
        or len(effects) != 1
        or target_schema is not None
        or dict(event_condition or {}) != echo_upkeep_condition()
    ):
        return ()
    effect = effects[0]
    if not isinstance(effect, Mapping) or set(effect) != _VARIABLE_ECHO_EFFECT_KEYS:
        return ()
    from ..compiler.echo_nodes import (
        VARIABLE_ECHO_CAPABILITY,
        VARIABLE_ECHO_VERSION,
        VariableEchoCostSpec,
    )

    if (
        effect.get("op") != "echo_upkeep"
        or type(effect.get("schema_version")) is not int
        or effect.get("schema_version") != VARIABLE_ECHO_VERSION
        or effect.get("player") != "$controller"
        or effect.get("source") != "$source"
        or effect.get("variable_cost") is not True
        or type(effect.get("x_multiplier")) is not int
    ):
        return ()
    cost_kind = effect.get("cost_kind")
    cost_template = effect.get("cost_template")
    variable_binding = effect.get("variable_binding")
    if cost_kind == "mana":
        source_text = f"Echo {cost_template}, where X is {variable_binding}."
    elif cost_kind == "life":
        source_text = f"Echo—Pay X life, where X is {variable_binding}."
    else:
        return ()
    try:
        spec = VariableEchoCostSpec(
            cost_kind=cost_kind,
            cost_template=cost_template,
            variable_binding=variable_binding,
            source_text=source_text,
            x_multiplier=effect["x_multiplier"],
            schema_version=effect["schema_version"],
        )
    except (EchoError, TypeError, ValueError, KeyError):
        return ()
    if spec.effect_descriptor(player="$controller", source="$source") != dict(effect):
        return ()
    return (VARIABLE_ECHO_CAPABILITY,)


def variable_echo_runtime_dependencies(program):
    """Require the closed variable Echo capability for variable Echo triggers."""
    from ..compiler.echo_nodes import VARIABLE_ECHO_TEMPLATE

    marked = program.provenance.get("template_id") == VARIABLE_ECHO_TEMPLATE
    uses_variable = any(
        effect.get("op") == "echo_upkeep" and effect.get("variable_cost") is not None
        for effect in program.effects
    )
    if not marked and not uses_variable:
        return ()
    required = variable_echo_node_capabilities(
        effects=program.effects,
        event_condition=program.event_condition,
        target_schema=program.target_schema,
        mechanic_ids=program.coverage,
    )
    if (
        not marked
        or not required
        or (program.event, program.active_zone) != ("step.begin", "battlefield")
        or program.cost_schema is not None
        or program.handlers
        or "intervening_condition" not in program.coverage
    ):
        raise ValueError("Variable Echo requires the complete intervening upkeep trigger")
    return required


__all__ = [
    "discard_echo_node_capabilities",
    "discard_echo_runtime_dependencies",
    "fixed_mana_echo_node_capabilities",
    "variable_echo_node_capabilities",
    "variable_echo_runtime_dependencies",
]
