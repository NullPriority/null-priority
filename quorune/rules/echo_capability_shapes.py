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
from .rdup_5_common import (
    fixed_mana_upkeep_node_capabilities,
    intervening_echo_runtime_dependencies,
    match_single_upkeep_effect,
)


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

    return fixed_mana_upkeep_node_capabilities(
        effects, event_condition, target_schema, mechanic_ids,
        mechanic="echo", op="echo_upkeep", cost_key="cost",
        expected_condition=echo_upkeep_condition(),
        capability="trigger.keyword.echo.fixed_mana", require_nonzero=False,
    )


def discard_echo_node_capabilities(*, effects, event_condition, target_schema, mechanic_ids):
    effect = match_single_upkeep_effect(
        effects, event_condition, target_schema, mechanic_ids,
        mechanic="echo", expected_condition=echo_upkeep_condition(), casefold=False,
    )
    if effect is None:
        return ()
    try:
        validate_discard_echo_effect(effect, player="$controller", source="$source")
    except (TypeError, ValueError, KeyError):
        return ()
    return (DISCARD_ECHO_CAPABILITY,)


def discard_echo_runtime_dependencies(program):
    return intervening_echo_runtime_dependencies(
        program,
        template_id=DISCARD_ECHO_TEMPLATE,
        uses_effect=lambda effect: effect.get("op") == "echo_upkeep" and (
            "payment" in effect or "schema_version" in effect
        ),
        node_capabilities=discard_echo_node_capabilities,
        error_message="Discard Echo requires the complete intervening upkeep trigger",
    )


def variable_echo_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    event_condition: Mapping[str, Any] | None,
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return ownership only for one bounded variable-cost Echo trigger (CR 702.1b)."""

    effect = match_single_upkeep_effect(
        effects, event_condition, target_schema, mechanic_ids,
        mechanic="echo", expected_condition=echo_upkeep_condition(),
    )
    if effect is None or not isinstance(effect, Mapping) or set(effect) != _VARIABLE_ECHO_EFFECT_KEYS:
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

    return intervening_echo_runtime_dependencies(
        program,
        template_id=VARIABLE_ECHO_TEMPLATE,
        uses_effect=lambda effect: effect.get("op") == "echo_upkeep" and effect.get("variable_cost") is not None,
        node_capabilities=variable_echo_node_capabilities,
        error_message="Variable Echo requires the complete intervening upkeep trigger",
    )


__all__ = [
    "discard_echo_node_capabilities",
    "discard_echo_runtime_dependencies",
    "fixed_mana_echo_node_capabilities",
    "variable_echo_node_capabilities",
    "variable_echo_runtime_dependencies",
]
