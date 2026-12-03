from __future__ import annotations

"""Whole ordinary external entry-counter clauses, without runtime source text."""

from . import regex_working_set as re
from ..entry_designations import ENTRY_DESIGNATION_CAPABILITY
from ..external_entry_counter_model import (
    CONTROLLED_SUBTYPE_COUNT,
    EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_CAPABILITY, EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_HANDLER,
    EXTERNAL_ENTRY_COUNTER_CAPABILITY, EXTERNAL_ENTRY_COUNTER_HANDLER, ExternalEntryCounterSpec,
    EXTERNAL_NONTOKEN_ENTRY_COUNTER_CAPABILITY, EXTERNAL_NONTOKEN_ENTRY_COUNTER_HANDLER,
    EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_CAPABILITY, EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_HANDLER,
    EXTERNAL_FIXED_BARE_SUBTYPE_ENTRY_COUNTER_CAPABILITY, EXTERNAL_FIXED_BARE_SUBTYPE_ENTRY_COUNTER_HANDLER,
    FIXED_BARE_SUBTYPE_ENTRY_COUNTER_SPEC_VERSION,
)
from ..rules.source_references import SourceReferenceSpec
from .creature_subtypes import canonical_creature_subtype


_COUNTED_SUBTYPE = re.compile(
    r"Each other (?P<entrant>[^.]+?) you control enters with (?:an|one) additional \+1/\+1 counter"
    r"(?: on it)? for each (?P<counted>[^.]+?) you already control",
    re.IGNORECASE,
)


def _counted_subtype_external_counter_handler(material):
    match = _COUNTED_SUBTYPE.fullmatch(material)
    if match is None:
        return None
    subtype = canonical_creature_subtype(match["entrant"])
    if subtype is None or subtype != canonical_creature_subtype(match["counted"]):
        return None
    spec = ExternalEntryCounterSpec(
        amount_source=CONTROLLED_SUBTYPE_COUNT, required_subtype=subtype, schema_version=2,
    )
    return "external-controlled-subtype-count-entry-v4", {
        "handler_id": EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_HANDLER,
        "schema_version": 4, "event": "zone.change", "entry_counter": spec.to_dict(),
    }, (EXTERNAL_ENTRY_COUNTER_CAPABILITY, "counter.placement.quantity_replacement",
        EXTERNAL_SUBTYPE_COUNT_ENTRY_COUNTER_CAPABILITY)


_FIXED_BARE_SUBTYPE = re.compile(
    r"Each (?P<subtype>[^.]+?) you control enters with (?:an|one) additional \+1/\+1 counter(?: on it)?",
    re.IGNORECASE,
)


def _fixed_bare_subtype_external_counter_handler(material):
    match = _FIXED_BARE_SUBTYPE.fullmatch(material)
    if match is None or (subtype := canonical_creature_subtype(match["subtype"])) is None:
        return None
    spec = ExternalEntryCounterSpec(
        required_subtype=subtype, schema_version=FIXED_BARE_SUBTYPE_ENTRY_COUNTER_SPEC_VERSION,
    )
    return "external-fixed-bare-subtype-entry-v5", {
        "handler_id": EXTERNAL_FIXED_BARE_SUBTYPE_ENTRY_COUNTER_HANDLER,
        "schema_version": 5, "event": "zone.change", "entry_counter": spec.to_dict(),
    }, (EXTERNAL_ENTRY_COUNTER_CAPABILITY, "counter.placement.quantity_replacement",
        EXTERNAL_FIXED_BARE_SUBTYPE_ENTRY_COUNTER_CAPABILITY)


def _chosen_subtype_external_counter_handler(material):
    if material.casefold() != (
        "each other creature you control of the chosen type enters with an additional +1/+1 counter on it"
    ):
        return None
    return "external-chosen-subtype-entry-counter-v2", {
        "handler_id": EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_HANDLER,
        "schema_version": 2, "event": "zone.change", "entry_counter": ExternalEntryCounterSpec().to_dict(),
    }, (EXTERNAL_ENTRY_COUNTER_CAPABILITY, "counter.placement.quantity_replacement",
        ENTRY_DESIGNATION_CAPABILITY, EXTERNAL_CHOSEN_SUBTYPE_ENTRY_COUNTER_CAPABILITY)


def external_entry_counter_handler(text,*,source_name):
    material=' '.join(text.strip().split()).rstrip('.')
    if counted := _counted_subtype_external_counter_handler(material):
        return counted
    if bare_subtype := _fixed_bare_subtype_external_counter_handler(material):
        return bare_subtype
    if chosen := _chosen_subtype_external_counter_handler(material):
        return chosen
    if material.casefold() == "each other nontoken creature you control enters with an additional +1/+1 counter on it":
        return "external-nontoken-entry-counter-v3", {
            "handler_id": EXTERNAL_NONTOKEN_ENTRY_COUNTER_HANDLER,
            "schema_version": 3, "event": "zone.change", "entry_counter": ExternalEntryCounterSpec().to_dict(),
        }, (EXTERNAL_ENTRY_COUNTER_CAPABILITY, "counter.placement.quantity_replacement",
            EXTERNAL_NONTOKEN_ENTRY_COUNTER_CAPABILITY)
    source=SourceReferenceSpec(source_name).regex_pattern
    fixed=re.fullmatch(r'Each other (?P<kind>non-[A-Za-z-]+ |[A-Za-z-]+ )?creature you control enters with an additional \+1/\+1 counter on it',material,re.I)
    if fixed is not None:
        kind=(fixed['kind'] or '').strip();required=excluded=None
        if kind:
            negative=kind.casefold().startswith('non-');subtype=canonical_creature_subtype(kind[4:] if negative else kind)
            if subtype is None:return None
            if negative:excluded=subtype
            else:required=subtype
        spec=ExternalEntryCounterSpec(required_subtype=required,excluded_subtype=excluded)
    else:
        stat=re.fullmatch(rf"Each other creature you control enters with a number of additional \+1/\+1 counters on it equal to (?:this creature['’]s|{source}['’]s) (?P<stat>power|toughness)(?P<mutant> and as a Mutant in addition to its other types)?",material,re.I)
        counters=re.fullmatch(r'Each other creature you control enters with an additional X \+1/\+1 counters on it, where X is the number of \+1/\+1 counters on this creature',material,re.I)
        if stat is not None:
            try:spec=ExternalEntryCounterSpec(amount_source='source_'+stat['stat'].casefold(),add_mutant=bool(stat['mutant']))
            except ValueError:return None
        elif counters is not None:spec=ExternalEntryCounterSpec(amount_source='source_plus_one_counters')
        else:return None
    return ('external-additional-entry-counter-v1',{'handler_id':EXTERNAL_ENTRY_COUNTER_HANDLER,'schema_version':1,
        'event':'zone.change','entry_counter':spec.to_dict()},(EXTERNAL_ENTRY_COUNTER_CAPABILITY,'counter.placement.quantity_replacement'))


def external_entry_counter_node(*,node_id,line,material_line,span,source_name,
        capability_registry,capability_profile,residuals):
    compiled=external_entry_counter_handler(material_line,source_name=source_name)
    if compiled is None:return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .static_runtime_nodes import runtime_handler_node
    return runtime_handler_node(node_id=node_id,line=line,span=span,compiled=compiled,
        kind='static_ability',event='zone.change',active_zone='battlefield',
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        dependency_reason='Additional entry counters require their current-source prospective replacement owner.',
        capability_registry=capability_registry,capability_profile=capability_profile,residuals=residuals)
