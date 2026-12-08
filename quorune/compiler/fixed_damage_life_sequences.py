"""Compose fixed damage and independent fixed life gain in source context."""
from ..native_rules import native


def fixed_damage_life_clauses(text, *, allow_sentences=False):
    from .fixed_effect_clause_sequences import _top_level_scope_text

    material = ' '.join(text.split())
    if material[-6:].lower() != ' life.':
        return None
    outer = _top_level_scope_text(material) if any(mark in material for mark in '"()') else material
    return native.split_fixed_damage_life_clauses(material, outer, allow_sentences)


def fixed_damage_life_sequence_template(text, *, compile_clause, allow_sentences=False):
    clauses = fixed_damage_life_clauses(text, allow_sentences=allow_sentences)
    if clauses is None:
        return None
    from .fixed_effect_clause_sequences import fixed_effect_clause_sequence_template

    result = fixed_effect_clause_sequence_template(text, compile_clause=compile_clause, damage_life=clauses)
    return result.compiled() if result is not None else None


def binding_damage_life_result(binding, body, *, card_name, effect_template):
    from .trigger_result_templates import binding_effect_template

    current = []

    def compile_child(text):
        compiled, source_current = binding_effect_template(
            binding, text, card_name=card_name, effect_template=effect_template,
        )
        current.append(source_current)
        return compiled

    compiled = fixed_damage_life_sequence_template(body, compile_clause=compile_child)
    return (compiled, any(current)) if compiled is not None else None
