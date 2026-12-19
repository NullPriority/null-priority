from __future__ import annotations

"""Closed conditional result gated by the spell's sealed was_foretold cast fact."""

from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Mapping

from ..compiler import regex_working_set as re
from ..replacement.immutable import thaw_value
from ..resolution_conditions import (
    RESOLUTION_CONDITION_CAPABILITY,
    RESOLUTION_CONDITION_MECHANIC,
    RESOLUTION_CONDITION_OPERATION,
    cast_fact_result_is_fixed,
)


from ..foretold_spell_condition_model import (
    FORETOLD_CAST_CAPABILITY,
    FORETOLD_CAST_FACT,
    FORETOLD_CAST_MECHANIC,
    FORETOLD_CAST_VERSION,
    ForetoldCastCondition,
    validate_foretold_instruction,
)


def foretold_spell_condition_template(text: str, *, compile_component):
    match = re.fullmatch(
        r"(?P<prefix>.+?\. )?If this spell was foretold, (?P<body>.+)",
        text.strip(),
        re.IGNORECASE,
    )
    if match is None:
        return None
    body = match["body"]
    if re.search(r"\b(?:instead|additional|this way|otherwise|if)\b", body, re.IGNORECASE):
        return None
    conditional = compile_component(body)
    prefix = compile_component((match["prefix"] or "").strip()) if match["prefix"] else (None, (), None, ())
    if (
        conditional[0] is None
        or not conditional[1]
        or conditional[2] is not None
        or (match["prefix"] and prefix[0] is None)
    ):
        return None
    if (
        not cast_fact_result_is_fixed(conditional[1], conditional[3])
        or len(prefix[1]) + len(conditional[1]) > 8
    ):
        return None
    wrapper = {
        "op": RESOLUTION_CONDITION_OPERATION,
        "schema_version": FORETOLD_CAST_VERSION,
        "player": "$controller",
        "condition": ForetoldCastCondition().to_dict(),
        "cast_fact": FORETOLD_CAST_FACT,
        "effects": deepcopy(list(conditional[1])),
        "mechanic_ids": list(conditional[3]),
        "prefix_mechanic_ids": list(prefix[3]),
    }
    validate_foretold_instruction(wrapper)
    return (
        "fixed-foretold-spell-condition-v1",
        (*prefix[1], wrapper),
        prefix[2],
        tuple(dict.fromkeys((RESOLUTION_CONDITION_MECHANIC, FORETOLD_CAST_MECHANIC, *prefix[3], *conditional[3]))),
    )


def foretold_condition_node_capabilities(effects, target_schema, mechanics):
    from .closed_effect_program_shapes import _contains_target_reference
    from .fixed_effect_clause_shapes import closed_effect_component_capabilities

    if (
        not effects
        or not isinstance(effects[-1], Mapping)
        or effects[-1].get("op") != RESOLUTION_CONDITION_OPERATION
        or effects[-1].get("schema_version") != FORETOLD_CAST_VERSION
    ):
        return ()
    wrapper = effects[-1]
    prefix = effects[:-1]
    if any(isinstance(child, Mapping) and child.get("op") == RESOLUTION_CONDITION_OPERATION for child in prefix):
        return ()
    if FORETOLD_CAST_MECHANIC not in set(mechanics) or wrapper.get("player") != "$controller":
        return ()
    try:
        _condition, conditional = validate_foretold_instruction(wrapper)
    except (ValueError, TypeError, KeyError):
        return ()
    if _contains_target_reference(conditional):
        return ()
    dependencies = {RESOLUTION_CONDITION_CAPABILITY, FORETOLD_CAST_CAPABILITY}
    if prefix:
        prefix_caps = closed_effect_component_capabilities(
            prefix,
            target_schema=target_schema,
            mechanics=set(wrapper["prefix_mechanic_ids"]),
        )
        if not prefix_caps:
            return ()
        dependencies.update(prefix_caps)
    elif target_schema is not None:
        return ()
    conditional_caps = closed_effect_component_capabilities(
        conditional,
        target_schema=None,
        mechanics=set(wrapper["mechanic_ids"]),
    )
    if not conditional_caps:
        return ()
    dependencies.update(conditional_caps)
    return tuple(sorted(dependencies))


def foretold_condition_runtime_dependencies(program):
    if not any(
        isinstance(effect, Mapping)
        and effect.get("op") == RESOLUTION_CONDITION_OPERATION
        and effect.get("schema_version") == FORETOLD_CAST_VERSION
        for effect in program.effects
    ):
        return ()
    if (
        program.event != "resolve"
        or program.active_zone != "stack"
        or not str(program.ability_id).startswith("spell:")
        or program.cost_schema is not None
        or program.event_condition is not None
        or program.handlers
    ):
        raise ValueError("Foretold spell condition requires its ordinary resolving spell")
    dependencies = foretold_condition_node_capabilities(
        program.effects,
        program.target_schema,
        program.coverage,
    )
    if not dependencies:
        raise ValueError("Foretold spell condition requires complete prefix and conditional owners")
    return dependencies
