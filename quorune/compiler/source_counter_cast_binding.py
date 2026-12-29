"""Bind source counters to native comparisons and fixed spell-cast predicates."""
from ..native_rules import native
parse_source_counter_cast = native.parse_source_counter_cast

from ..rules.source_counter_cast_value import SourceCounterCastValueSpec
from .regex_working_set import fullmatch


def _opponent_source_counter_binding(text):
    event, _, body = text.partition(", ")
    event = event.casefold()
    if not event.startswith("whenever an opponent casts a "):
        return None
    from .public_event_binding_spec import public_event_all_conditions, public_event_binding
    from .spell_cast_predicates import (
        FixedSpellCastController, FixedSpellCastQuality, FixedSpellCastSubject, FixedSpellCastTurnRelation,
        _spell_cast_characteristic_query, _spell_cast_characteristic_term,
    )

    opponent = FixedSpellCastController.OPPONENT
    if (event == "whenever an opponent casts a nonartifact spell"
            and body.casefold() == "put a charge counter on this artifact."):
        artifact = _spell_cast_characteristic_term("artifact")
        if artifact is None:
            return None
        caster = FixedSpellCastSubject(controller=opponent, quality=FixedSpellCastQuality.ANY)
        condition = public_event_all_conditions(caster.event_condition, {"not": artifact.event_condition})
        variant = "opponent_nonartifact_cast"
    elif (event == "whenever an opponent casts a blue or black spell during your turn"
          and body.casefold() == "put a +1/+1 counter on this creature."):
        colors = _spell_cast_characteristic_query("blue or black")
        if colors is None:
            return None
        subject = FixedSpellCastSubject(
            controller=opponent, characteristic_query=colors, turn_relation=FixedSpellCastTurnRelation.SOURCE,
        )
        condition, variant = subject.event_condition, subject.variant
    else:
        return None
    return public_event_binding(
        "spell.cast", variant, body, "fixed-counter-spell-cast-characteristic-trigger-v1",
        "trigger-event-normalized-spell-cast", condition=condition,
    )


def source_counter_cast_binding_spec(text, *, card_name=None):
    parsed = parse_source_counter_cast(text, fullmatch)
    if parsed is None:
        return _opponent_source_counter_binding(text)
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
