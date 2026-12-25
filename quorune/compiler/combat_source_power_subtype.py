"""Printed source-power combat subtype result ingress."""
from ..native_rules import native
native_combat_source_power_subtype_body = native.native_combat_source_power_subtype_body
from ..replacement.immutable import FrozenMap
from ..rules.source_references import SourceReferenceSpec
from ..counter_placement_sets import SOURCE_POWER_COMBAT_COUNTER_CONDITION
from ..rules.combat_source_power_subtype import MECHANIC, TEMPLATE, effects, target_schema


def combat_source_power_subtype_result(binding, body, *, card_name):
    source = native_combat_source_power_subtype_body(' '.join(body.split()).replace('’', "'"))
    if (source is None or body != binding.body or (binding.event.value, binding.active_zone) != ('step.begin','battlefield')
            or FrozenMap(binding.event_condition or {}) != FrozenMap(SOURCE_POWER_COMBAT_COUNTER_CONDITION)
            or not SourceReferenceSpec(card_name).matches(source)):
        return None
    return ((TEMPLATE, effects(), target_schema(),
             ('cr-122-counters','declared-effect-amount','scalar-effect-amount','cr-115-targets', MECHANIC)), True)
