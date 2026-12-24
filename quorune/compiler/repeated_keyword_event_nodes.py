"""Compose fully owned fixed keyword clauses without merging their instances."""
from . import regex_working_set as re
from .ir_model import SourceSpan
from .keyword_event_effect_nodes import fixed_keyword_event_effect_spec, fixed_keyword_event_effect_node


_REPEATABLE = frozenset({'frenzy', 'poisonous', 'ingest', 'provoke', 'afflict', 'annihilator', 'firebending', 'mobilize', 'soulshift'})


def numeric_keyword_clause_parts(material):
    # Match both separators accepted by printed_keyword_parts. Keep empty
    # fields so a malformed list cannot accidentally become a shorter one.
    if "," not in material and ";" not in material:
        return None
    clauses = []
    cursor = 0
    for raw in re.split(r"[,;]", material):
        text = raw.strip()
        if not text:
            return None
        spec = fixed_keyword_event_effect_spec(text)
        if spec is None or spec.keyword not in _REPEATABLE:
            return None
        start = cursor + len(raw) - len(raw.lstrip())
        clauses.append((text, start, start + len(text), spec))
        cursor += len(raw) + 1
    return tuple(clauses)


def repeated_numeric_keyword_nodes(**values):
    clauses = numeric_keyword_clause_parts(values['material_line'])
    if clauses is None or tuple(values['mechanics']) != tuple(spec.keyword for _, _, _, spec in clauses):
        return None
    # Source offsets are measured before inline reminder removal.
    raw_line = values['line']
    from .oracle_source_text import material_indices
    offsets = tuple(material_indices(raw_line))
    visible = ''.join(raw_line[i] for i in offsets)
    if visible.strip() != values['material_line']:
        return ()
    left = len(visible) - len(visible.lstrip())
    nodes = []
    staged = list(values["residuals"])
    for index, (text, start, end, spec) in enumerate(clauses):
        start, end = offsets[left + start], offsets[left + end - 1] + 1
        if raw_line[start:end] != text:
            return ()
        node = fixed_keyword_event_effect_node(node_id=values['node_id'] + f':numeric-instance:{index + 1}',
            line=text, material_line=text, span=SourceSpan(start=values['span'].start + start,
                end=values['span'].start + end, line=values['span'].line), mechanics=(spec.keyword,),
            capability_registry=values['capability_registry'], capability_profile=values['capability_profile'],
            residuals=staged)
        if node is None:
            return ()
        nodes.append(node)
    # Publish blockers only after all spans and instances are accepted.
    values["residuals"].extend(staged[len(values["residuals"]):])
    return tuple(nodes)


def mixed_numeric_keyword_parts(material, keywords):
    """Split comma-separated static + repeatable numeric event keywords."""
    if "," not in material and ";" not in material:
        return None
    parts = []
    cursor = 0
    for raw in re.split(r"[,;]", material):
        text = raw.strip()
        if not text:
            return None
        spec = fixed_keyword_event_effect_spec(text)
        if spec is not None and spec.keyword not in _REPEATABLE:
            return None
        start = cursor + len(raw) - len(raw.lstrip())
        parts.append((text, start, start + len(text), spec))
        cursor += len(raw) + 1
    numeric_parts = [p for p in parts if p[3] is not None]
    sibling_parts = [p for p in parts if p[3] is None]
    if not numeric_parts or not sibling_parts:
        return None
    from .keyword_templates import keyword_mechanics
    keyword_values = {str(k).casefold() for k in keywords}
    expected_mechs = []
    sibling_entries = []
    for text, start, end, spec in parts:
        if spec is not None:
            if spec.keyword not in keyword_values:
                return None
            expected_mechs.append(spec.keyword)
        else:
            s_mechs = keyword_mechanics(text, keywords)
            if not s_mechs:
                return None
            expected_mechs.extend(s_mechs)
            sibling_entries.append((text, start, end, s_mechs))
    return tuple(parts), tuple(expected_mechs), tuple(sibling_entries)


def mixed_numeric_keyword_mechanics(material, keywords):
    parsed = mixed_numeric_keyword_parts(material, keywords)
    return parsed[1] if parsed is not None else None


def mixed_numeric_keyword_nodes(*, compile_sibling, **values):
    """Compose comma-separated static + repeatable numeric event keyword clauses."""
    material = values['material_line']
    if compile_sibling is None:
        return None
    parsed = mixed_numeric_keyword_parts(material, values['record'].keywords)
    if parsed is None:
        return None
    parts, expected_mechs, sibling_entries = parsed
    if tuple(values['mechanics']) != expected_mechs:
        return None
    raw_line = values['line']
    from .oracle_source_text import material_indices
    offsets = tuple(material_indices(raw_line))
    visible = ''.join(raw_line[i] for i in offsets)
    if visible.strip() != material:
        return None
    left = len(visible) - len(visible.lstrip())
    nodes = []
    staged = list(values["residuals"])
    sibling_keys = ('record', 'face_id', 'printed_power', 'trusted_mechanics',
                    'capability_registry', 'capability_profile')
    sibling_idx = 0
    numeric_idx = 0
    for text, start, end, spec in parts:
        abs_start, abs_end = offsets[left + start], offsets[left + end - 1] + 1
        if raw_line[abs_start:abs_end] != text:
            return None
        part_span = SourceSpan(start=values['span'].start + abs_start,
                               end=values['span'].start + abs_end, line=values['span'].line)
        if spec is not None:
            numeric_idx += 1
            node = fixed_keyword_event_effect_node(
                node_id=values['node_id'] + f':numeric-instance:{numeric_idx}',
                line=text, material_line=text, span=part_span, mechanics=(spec.keyword,),
                capability_registry=values['capability_registry'],
                capability_profile=values['capability_profile'], residuals=staged,
            )
            if node is None:
                return None
            nodes.append(node)
        else:
            s_text, _s, _e, s_mechs = sibling_entries[sibling_idx]
            sibling_idx += 1
            compiled = compile_sibling(
                **{k: values[k] for k in sibling_keys},
                node_id=values['node_id'] + f':sibling:{sibling_idx}',
                line=s_text, material_line=s_text, span=part_span,
                mechanics=s_mechs, residuals=staged,
            )
            if not compiled:
                return None
            nodes.append(compiled)
    values["residuals"].extend(staged[len(values["residuals"]):])
    return tuple(nodes)
