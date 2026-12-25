from __future__ import annotations

"""Narrow current-source capture for an external entry-counter replacement."""

from ..native_rules import native
native_external_entry_source_amount = native.native_external_entry_source_amount

from ..external_entry_counter_model import (
    EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_HANDLER, EXTERNAL_SUBTYPE_COUNT_AMOUNT,
    ExternalEntryCounterSpec, ExternalEntryCounterSourceSnapshot,
)
from .chosen_type_events import chosen_type_event_value


def snapshot_external_entry_counter_source(host,source,descriptor):
    spec=ExternalEntryCounterSpec.from_dict(descriptor['entry_counter'])
    if source.zone!='battlefield' or source.phased_out:
        raise ValueError('External entry-counter source is not currently phased in on the battlefield')
    if spec.amount_source == EXTERNAL_SUBTYPE_COUNT_AMOUNT:
        amount = native_external_entry_source_amount(host, source, spec.amount_source, spec.required_subtype)
    else:
        amount = native_external_entry_source_amount(host, source, spec.amount_source)
    chosen = (chosen_type_event_value(source)
              if descriptor.get("handler_id") == EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_HANDLER else None)
    return ExternalEntryCounterSourceSnapshot(
        source.object_id, source.logical_object_id, source.controller, amount, chosen,
    )
