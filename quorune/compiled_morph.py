from __future__ import annotations

from typing import Any, Protocol

from .card_programs.admission import program_has_complete_card_program_admission
from .morph import (
    FACE_DOWN_CAST_METHODS,
    FACE_DOWN_METHOD_RUNTIME_EVENTS,
    FixedManaMorphSpec,
    MORPH_CAST_METHOD,
    VariableXFaceDownMethodSpec,
)
from .semantic_runtime.morph import (
    default_fixed_mana_morph_registry,
    default_variable_x_morph_registry,
)


class CompiledMorphHost(Protocol):
    semantics: Any

    def card_record(self, card: Any) -> Any: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...


def printed_face_down_cast_methods(record: Any) -> tuple[str, ...]:
    if record is None or record.layout != "normal" or record.faces:
        return ()
    keywords = {str(value).casefold() for value in record.keywords}
    return tuple(method for method in FACE_DOWN_CAST_METHODS if method in keywords)


def compiled_fixed_mana_face_down_method_spec(
    host: CompiledMorphHost,
    card: Any,
    *,
    method: str,
    use_copiable_source: bool = False,
) -> FixedManaMorphSpec | VariableXFaceDownMethodSpec | None:
    """Return one current trusted fixed-cost or variable-{X} face-down method descriptor."""

    if method not in FACE_DOWN_CAST_METHODS:
        return None
    record = host.card_record(card)
    identity = card.oracle_id
    if use_copiable_source:
        from .entry_copy import copiable_oracle_id
        identity = copiable_oracle_id(card)
        if record is None or identity != record.oracle_id:
            if type(identity) is not str or not identity:
                return None
            try:
                record = host.card_db.by_oracle_id(identity)
            except KeyError:
                return None
    if (
        record is None or not identity or record.oracle_id != identity
        or method not in printed_face_down_cast_methods(record)
        or not use_copiable_source and (
            card.annotations.get("copy_overrides") is not None
            or getattr(card, "permanent_composition", None) is not None
            or getattr(card, "active_face", None) is not None
        )
    ):
        return None
    fixed_registry = default_fixed_mana_morph_registry()
    variable_x_registry = default_variable_x_morph_registry()
    result: list[FixedManaMorphSpec | VariableXFaceDownMethodSpec] = []
    for program in host.semantics.runtime_handler_programs_for_oracle(
        record.oracle_id,
        active_zone="all",
        event=FACE_DOWN_METHOD_RUNTIME_EVENTS[method],
    ):
        if getattr(program, "oracle_id", record.oracle_id) != record.oracle_id:
            continue
        if not host.semantic_program_is_current_trusted(program):
            continue
        if not program_has_complete_card_program_admission(program):
            continue
        for descriptor in program.handlers:
            handler_id = str(descriptor.get("handler_id") or "")
            if fixed_registry.describe(handler_id) is not None:
                result.extend(fixed_registry.lower(descriptor, None))
            elif variable_x_registry.describe(handler_id) is not None:
                result.extend(variable_x_registry.lower(descriptor, None))
    return (
        result[0]
        if len(result) == 1 and result[0].method == method
        else None
    )


def compiled_fixed_mana_morph_spec(
    host: CompiledMorphHost,
    card: Any,
) -> FixedManaMorphSpec | VariableXFaceDownMethodSpec | None:
    return compiled_fixed_mana_face_down_method_spec(
        host,
        card,
        method=MORPH_CAST_METHOD,
    )


def current_face_down_spell_is_trusted(host,item,card):
    """Validate a current empty creature resolution against its whole cast source."""
    from collections.abc import Mapping
    from .morph import public_face_down_method, MorphError, validate_morph_face_down_state
    if (card is None or host.state.cards.get(card.object_id) is not card
            or not isinstance(card.annotations, Mapping) or item.kind!='spell' or item.card_object_id!=card.object_id
            or getattr(item, "chosen_face", None) is not None
            or getattr(card, "active_face", None) is not None
            or card.zone!='stack' or card.face_down is not True or item.default_destination!='battlefield'):
        return False
    method = public_face_down_method(card)
    if method not in FACE_DOWN_CAST_METHODS or item.semantic_key!=f'builtin:{method}-face-down':return False
    spec=compiled_fixed_mana_face_down_method_spec(host,card,method=method)
    if spec is None:return False
    try:validate_morph_face_down_state(card,spec)
    except (MorphError,ValueError):return False
    return True


__all__ = [
    "CompiledMorphHost",
    "compiled_fixed_mana_face_down_method_spec",
    "compiled_fixed_mana_morph_spec",
]
