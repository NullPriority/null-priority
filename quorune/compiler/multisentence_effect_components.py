from __future__ import annotations

"""Compose independently exact leaves whose own grammar spans sentences."""

from . import regex_working_set as re
from .closed_effect_programs import (
    CLOSED_EFFECT_PROGRAM_MECHANIC, ClosedEffectProgramTemplate, _NESTED_SEQUENCE_MECHANICS, _top_level_positions,
)
from .fixed_numbers import FIXED_COUNT_PATTERN


_CAPTURED_DRAW_KEYWORD_GRANT = re.compile(
    r"Draw a card for each creature you control with a \+1/\+1 counter on it\. "
    r"Those creatures gain indestructible until end of turn\.",
    re.IGNORECASE,
)


_DESTROY_DRAW_TURN = re.compile(
    rf"(Destroy target permanent\.) (Target player draws (?:a card|(?:{FIXED_COUNT_PATTERN}) cards?)\.) "
    r"(Take an extra turn after this one\.)",
    re.IGNORECASE,
)


def grouped_destroy_draw_turn_clauses(text):
    match = _DESTROY_DRAW_TURN.fullmatch(" ".join(text.split()))
    return match.groups() if match is not None else None


def _grouped_destroy_draw_turn(text, compile_component):
    clauses = grouped_destroy_draw_turn_clauses(text)
    if clauses is None:
        return None
    from ..rules.closed_effect_program_shapes import destroy_draw_turn_target_schema, grouped_destroy_draw_turn_dependencies
    from ..target_clause_binding import scope_clause_effect

    components = tuple(compile_component(text) for text in clauses)
    if any(template is None or len(effects) != 1 for template, effects, _, _ in components):
        return None
    destroy, draw, turn = (component[1][0] for component in components)
    effects = (scope_clause_effect(destroy, 0), scope_clause_effect(draw, 1), turn)
    schema = destroy_draw_turn_target_schema()
    if not grouped_destroy_draw_turn_dependencies(effects, schema):
        return None
    mechanics = tuple(dict.fromkeys((CLOSED_EFFECT_PROGRAM_MECHANIC,
                     *(value for part in components for value in part[3]))))
    return ClosedEffectProgramTemplate(
        tuple(component[0] for component in components), (1, 1, 1), effects, schema, mechanics,
    ).compiled()


def multisentence_effect_program(text: str, *, compile_component):
    normalized = text.strip()
    if grouped := _grouped_destroy_draw_turn(normalized, compile_component):
        return grouped
    if _CAPTURED_DRAW_KEYWORD_GRANT.fullmatch(" ".join(normalized.split())):
        from ..rules.captured_draw_keyword_grant import CAPTURED_DRAW_KEYWORD_MECHANICS, captured_draw_keyword_instruction

        return "captured-draw-keyword-grant-v1", (captured_draw_keyword_instruction(),), None, CAPTURED_DRAW_KEYWORD_MECHANICS
    from ..native_rules import native

    normalized = native.native_opponent_discard_then_mill_clauses(normalized) or normalized
    positions = _top_level_positions(normalized, '. ')
    if positions is None or not 2 <= len(positions) <= 7:
        return None
    boundaries = (0, *(position + 2 for position in positions), len(normalized))
    cache = {}

    def paths(start, components=()):
        if start == len(boundaries) - 1:
            if len(components) >= 2:
                yield components
            return
        if len(components) == 4:
            return
        for end in range(start + 1, len(boundaries)):
            key = (start, end)
            if key not in cache:
                clause = re.sub(r'^Then\s+', '', normalized[boundaries[start]:boundaries[end]].strip(), flags=re.I)
                cache[key] = compile_component(clause)
            component = cache[key]
            if component[0] is None or not component[1] or not component[3] or 'closed-effect-program' in component[3]:
                continue
            yield from paths(end, (*components, component))

    for components in paths(0):
        effects = tuple(effect for component in components for effect in component[1])
        if not 2 <= len(effects) <= 8:
            continue
        schemas = [component[2] for component in components if component[2] is not None]
        if len(schemas) > 1 or schemas and schemas[0].get('count') != 1:
            continue
        mechanics = tuple(dict.fromkeys(('closed-effect-program', *(mechanic for component in components
            for mechanic in component[3] if mechanic not in _NESTED_SEQUENCE_MECHANICS))))
        from ..rules.closed_effect_program_shapes import closed_effect_program_node_capabilities
        schema = schemas[0] if schemas else None
        if not closed_effect_program_node_capabilities(effects=effects, target_schema=schema, mechanic_ids=mechanics):
            continue
        return ClosedEffectProgramTemplate(tuple(component[0] for component in components),
            tuple(len(component[1]) for component in components), effects, schema, mechanics).compiled()
    return None
