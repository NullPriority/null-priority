from __future__ import annotations

"""Ordered existing leaf owners around independently evaluated result quantities."""

from . import regex_working_set as re
from functools import partial
from .closed_effect_programs import ClosedEffectProgramTemplate, _candidate_partitions, _NESTED_SEQUENCE_MECHANICS
from .public_query_effect_amounts import public_query_effect_amount_template
from .scalar_effect_amounts import scalar_effect_amount_template
from .declared_effect_amounts import declared_effect_amount_template


_ANNOUNCED_MILL_COUNTERS = re.compile(
    r"Choose (?P<target>target creature)\. (?P<mill>Mill three cards), then "
    r"put a \+1/\+1 counter on that creature for each creature card in your graveyard\.",
    re.I,
)


def _fixed_quantity_component(body, *, compile_fixed, compile_atomic):
    """Preserve existing fixed payloads before the complete closed leaf owner."""
    compiled = compile_fixed(body)
    return compile_atomic(body) if compiled[0] is None else compiled


def ordered_quantity_sequence_template(text: str, *, source_name: str, compile_atomic, compile_fixed):
    normalized = text.strip()
    if re.search(r'\b(?:if|unless|may|random|repeat|this way|that much|different target)\b', normalized, re.I):
        return None
    # Bind the announced creature to the counter instruction. Only that
    # instruction reads the graveyard, after the independent mill commits.
    if announced := _ANNOUNCED_MILL_COUNTERS.fullmatch(normalized):
        normalized = (f"{announced['mill']}. Put a +1/+1 counter on {announced['target']} "
                      "for each creature card in your graveyard.")
    complete_fixed = partial(_fixed_quantity_component,compile_fixed=compile_fixed,compile_atomic=compile_atomic)
    for clauses in _candidate_partitions(normalized):
        components = []
        scaled = 0
        for clause in clauses:
            material = re.sub(r'^Then\s+', '', clause, flags=re.I)
            compiled = compile_atomic(material)
            if compiled[0] is None:
                compiled = public_query_effect_amount_template(material, source_name=source_name, compile_fixed=complete_fixed)
            if compiled is None or compiled[0] is None:
                compiled = scalar_effect_amount_template(material,source_name=source_name,compile_fixed=complete_fixed)
            if compiled is None or compiled[0] is None:
                compiled = declared_effect_amount_template(material,source_name=source_name,compile_fixed=complete_fixed)
            if compiled is None or compiled[0] is None or not compiled[1] or not compiled[3]:
                break
            if {'public-query-effect-amount','scalar-effect-amount'}.intersection(compiled[3]):
                scaled += 1
            components.append(compiled)
        if len(components) != len(clauses) or scaled < 1:
            continue
        schemas = [component[2] for component in components if component[2] is not None]
        if len(schemas) > 1 or (schemas and schemas[0].get('count') != 1):
            continue
        mechanics = tuple(dict.fromkeys(('closed-effect-program', *(mechanic for component in components for mechanic in component[3] if mechanic not in _NESTED_SEQUENCE_MECHANICS))))
        return ClosedEffectProgramTemplate(
            component_template_ids=tuple(component[0] for component in components),
            component_effect_counts=tuple(len(component[1]) for component in components),
            _effects=tuple(effect for component in components for effect in component[1]),
            _target_schema=schemas[0] if schemas else None, mechanic_ids=mechanics,
        ).compiled()
    return None


query_counter_sequence_template = ordered_quantity_sequence_template

def is_source_counter_then_maximum_power_draw(program, scalar_specs) -> bool:
    """Limit activation promotion to a closed counter instruction before private draw."""
    from collections.abc import Mapping

    from ..public_characteristic_aggregate_model import (
        CONTROLLED_CREATURES_POWER_QUERY,
        PublicCharacteristicAggregateSpec,
    )
    from ..scalar_effect_amount_model import SCALAR_AMOUNT_KIND, ScalarAmountOrigin, ScalarEffectAmountSpec

    if getattr(program, "event", None) != "activate" or program.target_schema is not None or len(program.effects) != 2:
        return False
    counter, draw = program.effects
    amount = draw.get("count")
    if (counter.get("op") != "place_counters" or counter.get("card") != "$source.zone_object"
            or draw.get("op") != "draw" or draw.get("player") != "$controller" or draw.get("private") is not True
            or not isinstance(amount, Mapping) or amount.get("kind") != SCALAR_AMOUNT_KIND):
        return False
    aggregate = PublicCharacteristicAggregateSpec(
        "power", "maximum", "source_controller", CONTROLLED_CREATURES_POWER_QUERY,
    )
    expected = ScalarEffectAmountSpec(ScalarAmountOrigin.PUBLIC_AGGREGATE, schema_version=3, aggregate=aggregate)
    return scalar_specs == (expected,)
