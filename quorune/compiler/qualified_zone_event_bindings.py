from __future__ import annotations

"""Adapt native public zone-event grammar to the compiler's typed objects."""

from dataclasses import dataclass

from ..native_rules import native as _native

from ..object_predicate import PermanentStatePredicateSpec
from ..permanent_event_state_model import PERMANENT_EVENT_STATE_PREFIX
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .direct_target import DirectPermanentTargetSpec, direct_permanent_target_spec
from .public_event_binding_spec import FixedPublicEventBindingSpec, public_event_source_subject


QUALIFIED_ZONE_CAPABILITY = _native.QUALIFIED_ZONE_CAPABILITY
COUNTER_QUALIFIED_ZONE_CAPABILITY = _native.COUNTER_QUALIFIED_ZONE_CAPABILITY
QUALIFIED_ZONE_VARIANT = _native.QUALIFIED_ZONE_VARIANT
ATTACHED_PLAYER_CREATURE_ENTRY_VARIANT = _native.ATTACHED_PLAYER_CREATURE_ENTRY_VARIANT
_BATTLEFIELD_CREATURE_EXILE = re.compile(_native.QUALIFIED_ZONE_BATTLEFIELD_EXILE_PATTERN, re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class QualifiedZoneStateSubject:
    characteristic_subject: DirectPermanentTargetSpec
    state_predicate: PermanentStatePredicateSpec

    def __getattr__(self, name):
        return getattr(self.characteristic_subject, name)


def _regex_fullmatch(pattern, text, flags):
    return re.fullmatch(pattern, text, flags)


def noncreature_hand_return_condition():
    return _native.noncreature_hand_return_condition()


def _subject_query(target, *, allow_event_state=False):
    return _native.qualified_zone_subject_query(target, allow_event_state, globals())


def _subject_condition(spec):
    return _native.qualified_zone_subject_condition(spec, globals())


def attached_player_creature_entry_binding_spec(material_line, *, card_name=None):
    return _native.qualified_zone_attached_player_entry(material_line, globals())


def qualified_public_zone_event_binding_spec(material_line, *, card_name=None):
    return _native.qualified_zone_event_binding(material_line, card_name, globals())


def public_binding_from_spec(spec, *, binding_type, event_type):
    return _native.public_zone_binding_from_spec(spec, binding_type, event_type)
