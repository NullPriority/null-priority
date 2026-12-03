from __future__ import annotations

"""Source-spanned independent scalar clauses for the existing spell composer."""

from dataclasses import replace
from . import regex_working_set as re

from .closed_effect_programs import _top_level_positions
from .ir_model import SourceSpan
from .oracle_source_text import without_parenthetical_reminder
from .program_composition import (
    DISTINCT_CLAUSE_TARGET_COVERAGE, _bounded_public_target_set_schema,
    _component_target_roles_are_exact, _composed_target_schema, _fixed_public_single_target_schema,
    _scope_component_target,
)

_MUTATIONS = {'modify_stats_until_end_of_turn', 'grant_keyword_until_end_of_turn',
    'place_counters', 'tap', 'untap', 'damage', 'life', 'lose_life', 'draw', 'scry', 'mill'}
_TARGET_WORD = re.compile(r'\btarget\b', re.I)
_CROSS_SENTENCE_LINKAGE = re.compile(
    r"^(?:if|unless|when|whenever|otherwise|repeat|it|they|those)\b"
    r"|\b(?:instead|this way|that many|that much|when you do|"
    r"(?:another|different|other) target)\b",
    re.IGNORECASE,
)


_OPTIONAL_TAP_PAIR = re.compile(
    r"(?P<first>You may tap or untap target permanent), then "
    r"(?P<second>you may tap or untap another target permanent[.])",
    re.I,
)


def prepare_target_clause_context(material_rows,*,spell,oracle_id,face_id,oracle_text,card_name,type_line,keywords,
        trusted_mechanics,capability_registry,capability_profile,effect_template,activated_or_event_node,trigger_node,allow_linked_card_type=False):
    """Prepare source rows before their shared modal block classification."""
    distinct_spans=set()
    if spell:
        material_rows = grouped_terminal_spell_rows(material_rows, source_name=card_name, oracle_text=oracle_text)
        material_rows,distinct_spans=independent_target_source_rows(material_rows,
            source_name=card_name,compile_effect=effect_template)
    from .modal_context_nodes import fixed_nonrepeating_modal_context_blocks
    blocks=fixed_nonrepeating_modal_context_blocks(material_rows=material_rows,oracle_id=oracle_id,face_id=face_id,
        oracle_text=oracle_text,card_name=card_name,type_line=type_line,keywords=keywords,
        trusted_mechanics=trusted_mechanics,capability_registry=capability_registry,capability_profile=capability_profile,
        effect_template=effect_template,activated_or_event_node=activated_or_event_node,trigger_node=trigger_node)
    if allow_linked_card_type:
        from .linked_card_type_nodes import add_linked_card_type_context_nodes

        blocks = add_linked_card_type_context_nodes(
            blocks, material_rows, card_name=card_name, face_id=face_id,
            capability_registry=capability_registry, capability_profile=capability_profile,
        )
    return material_rows,distinct_spans,blocks


def grouped_terminal_spell_rows(rows, *, source_name, oracle_text):
    from .counter_templates import is_intrinsically_uncounterable_spell
    from .multisentence_effect_components import grouped_destroy_draw_turn_clauses
    from .spell_self_exile import terminal_self_exile_body

    if len(rows) not in (2, 3) or len(rows) == 3 and not is_intrinsically_uncounterable_spell(rows[0][1]):
        return rows
    (_, body, first), (_, terminal, last) = rows[-2:]
    if grouped_destroy_draw_turn_clauses(body) is None:
        return rows
    material = f"{body} {terminal}"
    if terminal_self_exile_body(material, source_name=source_name) is None:
        return rows
    span = SourceSpan(first.start, last.end, first.line)
    original = oracle_text[span.start:span.end]
    return [*rows[:-2], (original, material, span)]


def _closed_grouped_target_component(effects, schema, mechanics):
    if len(effects) == 2:
        from ..rules.tap_state_capability_shapes import targeted_tap_state_node_capabilities

        return bool(targeted_tap_state_node_capabilities(
            effects=effects, target_schema=schema, mechanic_ids=mechanics,
        ))
    operation = effects[0].get('op')
    if operation in _MUTATIONS:
        return True
    if operation not in {'destroy', 'place_counters_on_set', 'choose_option'}:
        return False
    from ..rules.fixed_effect_clause_shapes import closed_effect_component_capabilities

    return bool(closed_effect_component_capabilities(effects, target_schema=schema, mechanics=set(mechanics)))


def _target_partition(line, span, positions, *, conjunction, source_name, compile_effect):
    separator_length = 5 if conjunction else 2
    boundaries = (0, *(position + separator_length for position in positions), len(line))
    parts, marked, domains = [], [], []
    ordinary = True
    for index, (start, end) in enumerate(zip(boundaries, boundaries[1:])):
        fragment = line[start:end]
        if conjunction and index == 0:
            fragment = fragment.removesuffix(' and ')
        raw = fragment.strip()
        left = start + len(fragment) - len(fragment.lstrip())
        body = without_parenthetical_reminder(raw)
        another = bool(re.search(r'\banother target\b', body, re.I))
        if another:
            if len(parts) != 1:
                return None
            body = re.sub(r'\banother target\b', 'target', body, count=1, flags=re.I)
        template, effects, schema, mechanics = compile_effect(body, card_name=source_name)
        if (template is None or not 1 <= len(effects) <= 2 or not mechanics or schema is None
                or len(_TARGET_WORD.findall(body)) != 1
                or not _component_target_roles_are_exact(_scope_component_target(effects, 0), 0)):
            return None
        scalar = _fixed_public_single_target_schema(schema)
        regular = scalar and _closed_grouped_target_component(effects, schema, mechanics)
        if not regular and not _mixed_target_component(effects, schema, scalar):
            return None
        ordinary = ordinary and regular
        domains.append(tuple(schema['zones']))
        child_span = SourceSpan(span.start + left, span.start + left + len(raw), span.line)
        parts.append((raw, body, child_span))
        if another:
            marked.append((child_span.start, child_span.end))
    mixed = len(parts) == 2 and set(domains) == {('stack',), ('battlefield',)} and not marked
    if mixed or (ordinary and not conjunction and len(parts) >= 2 and (not marked or len(parts) == 2)):
        return parts, marked
    return None


def _mixed_target_component(effects, schema, scalar):
    if len(effects) != 1:
        return False
    operation = effects[0].get('op')
    return (
        scalar and schema.get('zones') == ['stack'] and operation == 'counter_stack_target'
        or scalar and schema.get('zones') == ['battlefield'] and operation == 'bounce'
        or operation == 'place_counters_on_targets' and _bounded_public_target_set_schema(schema)
    )


def _optional_tap_pair_partition(line, span):
    match = _OPTIONAL_TAP_PAIR.fullmatch(line)
    if match is None:
        return None
    parts = []
    for role in ("first", "second"):
        start, end = match.span(role)
        raw = match[role]
        lowered = re.sub(r"\banother target\b", "target", raw, count=1, flags=re.I)
        parts.append((raw, lowered, SourceSpan(span.start + start, span.start + end, span.line)))
    second = parts[1][2]
    return parts, {(second.start, second.end)}


def _independent_sentence_partition(line, span, positions, *, source_name, compile_effect):
    """Reuse exact printed-order components with closed, independent roles."""
    parts = []
    schemas = []
    boundaries = (0, *(position + 2 for position in positions), len(line))
    for index, (start, end) in enumerate(zip(boundaries, boundaries[1:])):
        fragment = line[start:end]
        raw = fragment.strip()
        left = start + len(fragment) - len(fragment.lstrip())
        body = without_parenthetical_reminder(raw)
        if index:
            body = re.sub(r"^then\s+", "", body, flags=re.IGNORECASE)
            if _CROSS_SENTENCE_LINKAGE.search(body):
                return None
        template, effects, schema, mechanics = compile_effect(body, card_name=source_name)
        if not template or not effects or not mechanics:
            return None
        if schema is not None:
            schemas.append(schema)
            if not _component_target_roles_are_exact(_scope_component_target(effects, 0), 0):
                return None
        child_span = SourceSpan(span.start + left, span.start + left + len(raw), span.line)
        parts.append((raw, body, child_span))
    if len(schemas) > 1 and _composed_target_schema(schemas) is None:
        return None
    return parts


def _announced_counter_payment_partition(line, span, positions, *, source_name, compile_effect):
    """Probe the first clause's shape before the spell-level X declaration is available."""
    from ..query_effect_amount_model import CastXAmountSpec
    from .counter_templates import targeted_controller_payment_template
    from .declared_effect_amounts import declared_effect_amount_template

    if len(positions) != 1:
        return None
    split, = positions
    suffix = re.fullmatch(r"Then\s+(.+)", line[split + 2:].strip(), re.IGNORECASE)
    if suffix is None:
        return None
    payment = targeted_controller_payment_template(suffix[1], source_name=source_name)
    if payment is None or not payment.optional_spell:
        return None
    first = without_parenthetical_reminder(line[:split + 1].strip())
    compiled = declared_effect_amount_template(
        first, source_name=source_name, compile_fixed=lambda text: compile_effect(text, card_name=source_name),
        cast_x_available=True, forbid_public_x=True,
    )
    controlled_creature = {
        "zones": ["battlefield"], "categories": ["permanent"], "count": 1,
        "types_any": ["creature"], "controller_relation": "you",
    }
    if compiled is None or compiled[2] != controlled_creature or len(compiled[1]) != 1:
        return None
    effect, = compiled[1]
    if (set(effect) != {"op", "card", "amount", "counter", "source"}
            or (effect["op"], effect["card"], effect["amount"], effect["source"])
            != ("place_counters", "$target.0", CastXAmountSpec().to_dict(), "$source")):
        return None

    def compile_partition(body, *, card_name):
        return compiled if body == first else compile_effect(body, card_name=card_name)

    return _independent_sentence_partition(
        line, span, positions, source_name=source_name, compile_effect=compile_partition,
    )


def independent_target_source_rows(rows, *, source_name, compile_effect):
    expanded = []
    distinct_spans = set()
    for line, material, span in rows:
        if pair := _optional_tap_pair_partition(line, span):
            parts, marked = pair
            expanded.extend(parts)
            distinct_spans.update(marked)
            continue
        positions = _top_level_positions(line, '. ')
        conjunction = positions == () and material.casefold().startswith('counter target ')
        if conjunction:
            positions = _top_level_positions(line, ' and ')
            if positions is None or len(positions) != 1:
                expanded.append((line, material, span))
                continue
        targets = len(_TARGET_WORD.findall(material))
        if (positions is None or not 1 <= len(positions) <= 3
                or compile_effect(material, card_name=source_name)[0] is not None):
            expanded.append((line, material, span))
            continue
        if not conjunction and (parts := _announced_counter_payment_partition(
            line, span, positions, source_name=source_name, compile_effect=compile_effect,
        )):
            expanded.extend(parts)
            continue
        partitions = (positions,) if targets >= 2 and len(positions) <= 2 else ()
        if not conjunction and len(positions) == targets == 2:
            # A second sentence can finish the same target's independently owned result.
            partitions += tuple((position,) for position in positions)
        for partition in partitions:
            result = _target_partition(line, span, partition, conjunction=conjunction,
                                       source_name=source_name, compile_effect=compile_effect)
            if result is not None:
                parts, marked = result
                expanded.extend(parts)
                distinct_spans.update(marked)
                break
        else:
            parts = (
                _independent_sentence_partition(line, span, positions,
                    source_name=source_name, compile_effect=compile_effect)
                if not conjunction and without_parenthetical_reminder(line) == material else None
            )
            expanded.extend(parts or [(line, material, span)])
    return expanded, distinct_spans


def mark_independent_target_nodes(nodes,distinct_spans):
    return [replace(node,runtime_coverage=tuple(dict.fromkeys((*node.runtime_coverage,DISTINCT_CLAUSE_TARGET_COVERAGE))))
        if (node.span.start,node.span.end) in distinct_spans else node for node in nodes]
