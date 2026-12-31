"""Closed public choices addressed by the established occurrence-player binder."""
from __future__ import annotations

from ..native_rules import native
AffectedSacrificeAlternative = native.AffectedSacrificeAlternative
EventPlayerChoiceCompiler = native.EventPlayerChoiceCompiler

from .fixed_entry_return_requirements import FixedEntryReturnRequirementSpec
from .spell_cast_predicates import FixedSpellCastController, FixedSpellCastQuality, FixedSpellCastSubject
from ..object_predicate import ObjectQuerySpec


EVENT_PLAYER_CHOICE_CAPABILITY = "resolution.event_player.fixed_sacrifice"
EVENT_PLAYER_CHOICE_MECHANIC = "fixed-event-player-sacrifice"
SPELL_CASTER_LAND_RETURN_MECHANIC = "spell-caster-land-return"
_SPELL_CASTER_LAND_RETURN = FixedEntryReturnRequirementSpec(
    count=1, predicate=ObjectQuerySpec(zones=("battlefield",), types_all=("land",)),
    excludes_source=False, sacrifice_source_unless_paid=False,
)
_UNQUALIFIED_CAST = FixedSpellCastSubject(FixedSpellCastController.ANY, FixedSpellCastQuality.ANY)


def spell_caster_land_return_effect():
    return EventPlayerChoiceCompiler.land_return(_SPELL_CASTER_LAND_RETURN)


def fixed_event_player_choice_result(binding, body, *, card_name=None):
    return (AffectedSacrificeAlternative.compile_result(binding, body, card_name)
            or EventPlayerChoiceCompiler.event_choice(binding, body))


def scheduled_sacrifice_body(body):
    return EventPlayerChoiceCompiler.scheduled_sacrifice_body(body)


def source_death_player_sacrifice_result(body, *, event_phrase):
    return EventPlayerChoiceCompiler.source_death(body, event_phrase)


def attacked_defender_exile_result(binding, body):
    return EventPlayerChoiceCompiler.defender_exile(binding, body)
