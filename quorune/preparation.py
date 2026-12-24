from __future__ import annotations

"""Prepared designations and linked copies through the canonical object owners."""

from collections.abc import Mapping
from dataclasses import replace
from typing import TYPE_CHECKING

from .preparation_model import (
    PREPARATION_HANDLER, PREPARATION_RESULT_CAPABILITY, PREPARATION_RESULT_OPERATION,
    PREPARED_FIELD, PREPARE_COPY_FIELD, PREPARE_SPELL_FIELD,
    PreparedDesignation, PrepareSourceIntent, PrepareSpellSpec, UnprepareSourceIntent,
    UNPREPARE_SOURCE_OPERATION,
    preparation_result_node_capabilities, preparation_result_spell,
)
from .errors import GameRuleError

if TYPE_CHECKING:
    from .model import CardInstance


def preparation_result_spells(values):
    from .rules.effect_shape_walkers import nested_effects

    spells = []
    for effect in nested_effects(values):
        # A dynamic stack instruction has no reviewed printed card producer.
        # A complete prepare_source sibling must not grant admission for it.
        if effect["op"].casefold() == UNPREPARE_SOURCE_OPERATION:
            raise ValueError("Source unprepare is restricted to captured stack effects")
        if effect["op"] == PREPARATION_RESULT_OPERATION:
            spells.append(preparation_result_spell(effect))
    return tuple(spells)


def preparation_runtime_dependencies(program):
    from .card_programs.admission import program_has_declared_complete_source_admission

    spells = preparation_result_spells((program.effects, program.target_schema))
    if not spells:
        return ()
    if (program.active_zone != "battlefield"
            or not program.ability_id.startswith(("trigger:", "ability:"))
            or any(spell.oracle_id != program.oracle_id for spell in spells)
            or not program_has_declared_complete_source_admission(program)):
        raise ValueError("Source preparation requires a complete matching battlefield program")
    return (PREPARATION_RESULT_CAPABILITY,)


def is_closed_activated_preparation_program(program):
    """Promote only an independently closed source preparation activation."""
    if getattr(program, "event", None) != "activate" or not getattr(program, "ability_id", "").startswith("ability:"):
        return False
    required = preparation_result_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required or not set(required) <= set(program.capability_dependencies):
        return False
    try:
        return preparation_runtime_dependencies(program) == required
    except (TypeError, ValueError):
        return False


def compiled_prepare_spell(host, card: CardInstance, *, record=None) -> PrepareSpellSpec | None:
    """Read copiable alternatives independently from current ability presence."""
    if card.face_down:return None
    values=card.annotations.get('copy_overrides',{})
    if values.get('is_prepare_spell') is True:return None
    if PREPARE_SPELL_FIELD in values:return PrepareSpellSpec.from_dict(values[PREPARE_SPELL_FIELD])
    if values:return None
    if record is None:record=host.card_record(card)
    if record is None or record.layout!='prepare' or len(record.faces)!=2:return None
    from .entry_copy import copiable_oracle_id
    from .card_programs.admission import (
        program_has_complete_card_program_admission, program_has_declared_complete_source_admission,
    )
    from .semantic_runtime.preparation import PreparationEntryHandler
    specs=[];handler=PreparationEntryHandler()
    for program in host.semantics.runtime_handler_programs_for_oracle(copiable_oracle_id(card),active_zone='all',event='zone.change'):
        if not host.semantic_program_is_current_trusted(program) or not program_has_complete_card_program_admission(program):continue
        for value in program.handlers:
            if value.get('handler_id')==PREPARATION_HANDLER:specs.append(handler.validate(value))
    if specs:
        return specs[0] if len(specs) == 1 else None

    alternatives = {
        spell
        for program in host.semantics.programs_for_oracle(copiable_oracle_id(card), active_zone="battlefield")
        if PREPARATION_RESULT_CAPABILITY in program.capability_dependencies
        and program_has_declared_complete_source_admission(program)
        and host.semantic_program_is_current_trusted(program)
        for spell in preparation_result_spells((program.effects, program.target_schema))
        if spell.oracle_id == record.oracle_id
    }
    return next(iter(alternatives)) if len(alternatives) == 1 else None


def has_prepare_spell(host, card: CardInstance) -> bool:
    """CR 723.2a concerns copiable values, independent of the prepared designation."""
    return compiled_prepare_spell(host, card) is not None


def is_prepare_spell(host, subject) -> bool:
    """CR 723.3d. Recognize a prepare spell and any copy of it for downstream queries."""
    from .model import CardInstance, StackItem

    if isinstance(subject, StackItem):
        if subject.kind not in {"spell", "spell_copy"} or subject.card_object_id is None:
            return False
        card = host.state.cards.get(subject.card_object_id)
        if card is None:
            return False
    elif isinstance(subject, CardInstance):
        card = subject
    else:
        raise TypeError("is_prepare_spell expects a StackItem or CardInstance")
    if card.face_down:
        return False
    values = host._copyable_characteristics(card)
    return isinstance(values, Mapping) and values.get("is_prepare_spell") is True


def prepared_designation(card):
    raw=card.annotations.get(PREPARED_FIELD)
    if raw is None:return None
    try:value=PreparedDesignation.from_dict(raw)
    except (ValueError,TypeError) as exc:raise GameRuleError(str(exc)) from exc
    if (value.source_id!=card.object_id or value.source_ref!=card.ref or value.source_identity!=card.logical_object_id):
        raise GameRuleError('Prepared designation lost its original permanent incarnation')
    return value


def _create_prepare_spell_copy(host,source,designation):
    from .entry_copy import COPIABLE_ORACLE_FIELD,COPIABLE_FACE_FIELD
    spell=designation.spell
    values={'name':spell.face_id,'mana_cost':spell.mana_cost,'mana_value':spell.mana_value,'type_line':spell.type_line,
        'colors':list(spell.colors),'power':None,'toughness':None,'loyalty':None,'defense':None,'keywords':[],
        COPIABLE_ORACLE_FIELD:spell.oracle_id,COPIABLE_FACE_FIELD:spell.face_id,'is_prepare_spell':True}
    copy=host._create_copy_object(controller=source.controller,source=source,characteristics=values,object_kind='card_copy',zone='exile')
    copy.active_face=spell.face_id
    binding=replace(designation,copy_id=copy.object_id)
    copy.annotations[PREPARE_COPY_FIELD]=binding.to_dict()
    source.annotations[PREPARED_FIELD]=binding.to_dict()
    host._log(source.controller,'permanent.prepared',f'{source.ref} became prepared.',
        {'source':source.ref,'copy':copy.ref,'prepare_spell':spell.face_id},changed_objects=[source.object_id,copy.object_id])
    return copy


def become_prepared(host,source,*,spell=None):
    if source.zone!='battlefield' or source.phased_out:raise GameRuleError('Only a present battlefield permanent can become prepared')
    if prepared_designation(source) is not None:return False
    specification=spell or compiled_prepare_spell(host,source)
    if specification is None:return False
    designation=PreparedDesignation(source.object_id,source.ref,source.logical_object_id,specification)
    _create_prepare_spell_copy(host,source,designation)
    return True


def _present_source(host, intent: PrepareSourceIntent) -> CardInstance | None:
    """Preparation effects follow the specified battlefield incarnation only."""
    source = host.state.cards.get(intent.object_id)
    if (source is None or source.zone != "battlefield" or source.phased_out
            or source.logical_object_id != intent.logical_object_id):
        return None
    return source


def resolve_prepare_source(host, intent: PrepareSourceIntent) -> bool:
    """Resolve the stack source's designation change on the captured incarnation."""
    if isinstance(intent, UnprepareSourceIntent):
        return clear_prepared(host, intent)
    source = _present_source(host, intent)
    return source is not None and become_prepared(host, source)


def prepare_copy_link(host, copy: CardInstance) -> tuple[CardInstance, PreparedDesignation] | None:
    """Verify both ends of a preparation link, including during cast commit."""
    raw = copy.annotations.get(PREPARE_COPY_FIELD)
    if raw is None:
        return None
    try:
        binding = PreparedDesignation.from_dict(raw)
    except (ValueError, TypeError) as exc:
        raise GameRuleError(str(exc)) from exc
    source = _present_source(host, PrepareSourceIntent(binding.source_id, binding.source_identity))
    if source is None or source.ref != binding.source_ref or source.controller not in host.active_seats:
        return None
    designation = prepared_designation(source)
    if designation != binding or binding.copy_id != copy.object_id:
        return None
    return source, binding


def _exiled_prepare_link(host, copy: CardInstance) -> tuple[CardInstance, PreparedDesignation] | None:
    if not copy.is_card_copy or copy.zone != "exile":
        return None
    return prepare_copy_link(host, copy)


def preparation_copy_retained(host, copy: CardInstance) -> bool:
    return _exiled_prepare_link(host, copy) is not None


def preparation_cast_permission(host, seat: str, copy: CardInstance) -> bool:
    linked = _exiled_prepare_link(host, copy)
    return linked is not None and linked[0].controller == seat


def synchronize_preparation_copies(host, *, sources=None):
    """Refresh affected links at phasing, or reconcile the full state at stabilization."""
    from .phasing_model import PREPARED_PHASE_IN_VERSION, phasing_lifecycle_version

    version = phasing_lifecycle_version(getattr(host.state, "phasing_lifecycle_version", None))
    current = version == PREPARED_PHASE_IN_VERSION
    if not current and sources is not None:
        # Earlier recordings refreshed links at the following state check.
        return
    for source in tuple(host.state.cards.values() if sources is None else sources):
        if source.zone!='battlefield' or PREPARED_FIELD not in source.annotations:continue
        designation=prepared_designation(source)
        if source.phased_out:
            if designation.copy_id is not None or designation.phase_in_without_spell:
                source.annotations[PREPARED_FIELD] = replace(
                    designation, copy_id=None, phase_in_without_spell=False,
                ).to_dict()
        elif designation.copy_id is None and not designation.phase_in_without_spell:
            # An existing exiled copy retains its original characteristics. Only
            # a new phase-in reads the current copiable alternative again.
            spell = compiled_prepare_spell(host, source) if current else designation.spell
            if spell is None:
                source.annotations[PREPARED_FIELD] = replace(designation, phase_in_without_spell=True).to_dict()
            else:
                _create_prepare_spell_copy(host, source, replace(designation, spell=spell))


def _remove_prepared(host, source: CardInstance, *, cast_spell: CardInstance | None = None) -> None:
    # Both cast completion and an explicit unprepare effect end the same link.
    # Link readers see the change immediately. The existing state-based action
    # retires a stranded exile copy, never a spell already on the stack.
    source.annotations.pop(PREPARED_FIELD)
    actor = source.controller
    details = {"source": source.ref}
    changed = [source.object_id]
    if cast_spell is not None:
        # Preserve the cast event payload and actor for existing recordings.
        actor = cast_spell.controller
        details["spell"] = cast_spell.ref
        changed.append(cast_spell.object_id)
    host._log(actor, "permanent.unprepared", f"{source.ref} became unprepared.",
              details, changed_objects=changed)


def clear_prepared(host, intent: PrepareSourceIntent) -> bool:
    """CR 723.3b. Remove the designation even if the inset has since changed."""
    source = _present_source(host, intent)
    if source is None or prepared_designation(source) is None:
        return False
    _remove_prepared(host, source)
    return True


def consume_prepared_cast(host, copy):
    if PREPARE_COPY_FIELD not in copy.annotations:
        return
    linked = prepare_copy_link(host, copy)
    if linked is None:
        raise GameRuleError("Accepted prepare spell cast lost its prepared permanent")
    source, _ = linked
    _remove_prepared(host, source, cast_spell=copy)


def preparation_cast_face(card,record,requested=None):
    raw=card.annotations.get(PREPARE_COPY_FIELD)
    if raw is not None:
        spell=PrepareSpellSpec.from_dict(raw['spell'])
        if requested is not None and requested.casefold()!=spell.face_id.casefold():raise GameRuleError('Prepare copy has only its inset spell characteristics')
        return spell.face_id
    if record.layout=='prepare' and requested is not None and requested.casefold()!=str(record.faces[0].get('name')).casefold():
        raise GameRuleError('A physical preparation card cannot be cast as its inset spell')
    return requested


def canonical_preparation_name(record,submitted):
    """Preserve a preparation card's individually nameable characteristic set."""
    if record.layout == "adventure":
        # Omen uses the adventure layout. Keep historical lookup precedence
        # while sharing exact face selection with current name choices.
        from .omen import omen_faces
        from .carddb_characteristics import choose_rules_name
        try:
            if omen_faces(record) is not None:
                return choose_rules_name(record, submitted)
        except ValueError:
            return None
    if record.layout=='prepare':
        from .util import normalize_card_name
        normalized=normalize_card_name(submitted)
        for face in record.faces:
            if normalize_card_name(str(face.get('name') or ''))==normalized:return str(face['name'])
        return None
    return record.name
