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
