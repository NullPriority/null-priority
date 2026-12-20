"""Ravenous reads the spell that became an entry, using existing zone ownership."""
from contextlib import contextmanager
from contextvars import ContextVar
from collections.abc import Mapping
from ..ravenous_model import EntryXInformation,ENTRY_X_FIELD,ENTRY_X_CONDITION,validate_ravenous_condition

_RESOLVING=ContextVar('resolving_ravenous_entry_x',default=None)


def ravenous_reader_present(host):
    from ..entry_x_amount_model import entry_x_amount_dependencies
    from .entry_x_graveyard_target import has_entry_x_target_limit
    from .kicked_artifact_entry import has_kicked_artifact_entry_limit
    from .p2_b1_w06 import YAO_GUAI_ETB_OP
    return any((isinstance(program.event_condition,Mapping) and program.event_condition.get('field')==ENTRY_X_CONDITION
        or has_entry_x_target_limit(program.target_schema) or has_kicked_artifact_entry_limit(program.target_schema)
        or entry_x_amount_dependencies(program.effects)
        or any(isinstance(effect, Mapping) and effect.get("op") == YAO_GUAI_ETB_OP for effect in program.effects))
        and host.semantic_program_is_current_trusted(program)
        for program in host.semantics.programs_for_event('permanent.enter.self'))


@contextmanager
def resolving_ravenous_entry(host,item):
    from .casting_additional_costs import CostXBinding

    amount = CostXBinding(item.x_value).declared
    token = _RESOLVING.set((host, item.card_object_id, amount)
                           if item.kind in {"spell", "spell_copy"} else None)
    try:yield
    finally:_RESOLVING.reset(token)


def ravenous_entry_information(host,card,departure):
    if card.zone!='battlefield' or not ravenous_reader_present(host):return None
    current=_RESOLVING.get();amount=0
    if current is not None and current[0] is host and current[1]==card.object_id and departure.origin=='stack':amount=current[2]
    return EntryXInformation(card.object_id,card.logical_object_id,amount).to_dict()


def ravenous_condition_value(condition,source,context):
    validate_ravenous_condition(condition)
    info=EntryXInformation.from_dict(context.get(ENTRY_X_FIELD))
    if info.object_id!=source.object_id:return False
    identity=context.get('card_object_identity')
    if identity is not None and identity!=info.logical_object_id:raise ValueError('Ravenous entry condition changed its event incarnation')
    return info.amount>=5
