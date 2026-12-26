from __future__ import annotations

"""Whole ordinary external entry-counter clauses, without runtime source text."""

from . import regex_working_set as re
from ..native_rules import native
native_external_entry_amount_text = native.native_external_entry_amount_text
from ..entry_designations import ENTRY_DESIGNATION_CAPABILITY
from ..external_entry_counter_model import (
    EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_CAPABILITY, EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_HANDLER,
    EXTERNAL_ENTRY_COUNTER_CAPABILITY, EXTERNAL_ENTRY_COUNTER_HANDLER, ExternalEntryCounterSpec,
    EXTERNAL_NONTOKEN_ENTRY_COUNTER_CAPABILITY, EXTERNAL_NONTOKEN_ENTRY_COUNTER_HANDLER,
    EXTERNAL_DEATH_COUNT_ENTRY_COUNTER_CAPABILITY, EXTERNAL_DEATH_COUNT_ENTRY_COUNTER_HANDLER,
    EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_CAPABILITY, EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_HANDLER,
    EXTERNAL_COLORLESS_FIXED_TWO_VERSION, EXTERNAL_PLANESWALKER_LOYALTY_VERSION,
    EXTERNAL_SUBTYPE_ONLY_ENTRY_COUNTER_VERSION,
)
from ..rules.source_references import SourceReferenceSpec
from ..creature_subtypes import canonical_creature_subtype
from .descriptor_template_common import descriptor_envelope


_BASE = (EXTERNAL_ENTRY_COUNTER_CAPABILITY, "counter.placement.quantity_replacement")
_SHAPES = {
    7: ("graveyard-subtype-creature-entry-counter-v1", EXTERNAL_ENTRY_COUNTER_HANDLER, _BASE),
    1: ("external-additional-entry-counter-v1", EXTERNAL_ENTRY_COUNTER_HANDLER, _BASE),
    2: ("external-chosen-subtype-entry-counter-v2", EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_HANDLER,
        (*_BASE, ENTRY_DESIGNATION_CAPABILITY, EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_CAPABILITY)),
    3: ("external-nontoken-entry-counter-v3", EXTERNAL_NONTOKEN_ENTRY_COUNTER_HANDLER,
        (*_BASE, EXTERNAL_NONTOKEN_ENTRY_COUNTER_CAPABILITY)),
    4: ("external-nontoken-death-count-entry-counter-v4", EXTERNAL_DEATH_COUNT_ENTRY_COUNTER_HANDLER,
        (*_BASE, EXTERNAL_NONTOKEN_ENTRY_COUNTER_CAPABILITY, EXTERNAL_DEATH_COUNT_ENTRY_COUNTER_CAPABILITY)),
    5: ("external-subtype-count-entry-counter-v5", EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_HANDLER,
        (*_BASE, EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_CAPABILITY, "state_query.permanent.public_state_predicate")),
}


def external_entry_counter_handler(text, *, source_name):
    material = ' '.join(text.strip().split()).rstrip('.')
    parsed = native_external_entry_amount_text(material, re, source_name, SourceReferenceSpec, canonical_creature_subtype)
    if parsed is None:
        return None
    version, amount, required, excluded, mutant = parsed
    if version == 6:
        spec = ExternalEntryCounterSpec(amount, required, excluded, mutant,
                                        schema_version=EXTERNAL_SUBTYPE_ONLY_ENTRY_COUNTER_VERSION)
        return ("external-subtype-only-entry-counter-v1",
                descriptor_envelope(
                    EXTERNAL_ENTRY_COUNTER_HANDLER,
                    "zone.change",
                    entry_counter=spec.to_dict(),
                ), _BASE)
    if version == 8:
        spec = ExternalEntryCounterSpec(amount, required, excluded, mutant,
                                        schema_version=EXTERNAL_COLORLESS_FIXED_TWO_VERSION)
        return ("external-colorless-two-entry-counter-v1",
                descriptor_envelope(
                    EXTERNAL_ENTRY_COUNTER_HANDLER,
                    "zone.change",
                    entry_counter=spec.to_dict(),
                ), _BASE)
    if version == 9:
        spec = ExternalEntryCounterSpec(amount, required, excluded, mutant,
                                        schema_version=EXTERNAL_PLANESWALKER_LOYALTY_VERSION)
        return ("external-planeswalker-loyalty-entry-counter-v1",
                descriptor_envelope(
                    EXTERNAL_ENTRY_COUNTER_HANDLER,
                    "zone.change",
                    entry_counter=spec.to_dict(),
                ), _BASE)
    template, handler, capabilities = _SHAPES[version]
    if version == 7:
        version = 1
    spec = ExternalEntryCounterSpec(amount, required, excluded, mutant)
    return template, {"handler_id": handler, "schema_version": version, "event": "zone.change",
                      "entry_counter": spec.to_dict()}, capabilities


def external_entry_counter_node(*,node_id,line,material_line,span,source_name,
        capability_registry,capability_profile,residuals):
    compiled=external_entry_counter_handler(material_line,source_name=source_name)
    if compiled is None:return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .static_runtime_nodes import runtime_handler_node
    return runtime_handler_node(node_id=node_id,line=line,span=span,compiled=compiled,
        kind='static_ability',event='zone.change',
        active_zone='graveyard' if compiled[0] == 'graveyard-subtype-creature-entry-counter-v1' else 'battlefield',
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        dependency_reason='Additional entry counters require their current-source prospective replacement owner.',
        capability_registry=capability_registry,capability_profile=capability_profile,residuals=residuals)
