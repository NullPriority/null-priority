"""Adapt native source-counter cast parsing to the compiler's binding model."""
from ..native_rules import native
parse_source_counter_cast = native.parse_source_counter_cast

from ..rules.source_counter_cast_value import SourceCounterCastValueSpec
from .regex_working_set import fullmatch


def source_counter_cast_binding_spec(text, *, card_name=None):
    parsed = parse_source_counter_cast(text, fullmatch)
    if parsed is None:
        return None
    counter, body = parsed
    spec = SourceCounterCastValueSpec(counter)
    from .fixed_public_event_trigger_bindings import FixedPublicEventBindingSpec

    return FixedPublicEventBindingSpec(
        event="spell.cast", variant="public_cast_value_source_counter", body=body,
        template_id="fixed-counter-spell-cast-characteristic-trigger-v1",
        mechanic="trigger-event-normalized-spell-cast", condition=spec.condition(),
        capabilities=spec.capabilities,
    )


def source_threshold_cast_counter_node(
    *, node_id, line, material_line, span, card_name, capability_registry, capability_profile, residuals, **_,
):
    from ..native_rules import native
    native_source_threshold_grammar = native.native_source_threshold_grammar
    from ..rules.source_counter_cast_value import (
        SOURCE_THRESHOLD_CAST_COVERAGE, SOURCE_THRESHOLD_CAST_DEPENDENCIES, SOURCE_THRESHOLD_CAST_TEMPLATE,
    )
    from . import regex_working_set as re
    from .fixed_numbers import fixed_number
    from .gated_node import build_gated_triggered_node
    from .public_event_binding_spec import public_event_source_subject

    parsed = native_source_threshold_grammar(material_line, card_name, re, public_event_source_subject, fixed_number)
    if parsed is None:
        return None
    condition, effect = parsed
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=SOURCE_THRESHOLD_CAST_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="spell.cast",
        reason="A source counter threshold needs its original cast and source placement authority",
        template_id=SOURCE_THRESHOLD_CAST_TEMPLATE, effects=(effect,), event_condition=condition,
        mechanics=("cr-603-handling-triggered-abilities", "cr-122-counters"),
        runtime_coverage=SOURCE_THRESHOLD_CAST_COVERAGE,
    )
