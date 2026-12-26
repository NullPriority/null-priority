"""Lower a committed Landfall quest counter and its separately targeted result."""

from ..reflexive_trigger_model import SOURCE_COUNTER_REFLEXIVE_FIELD
from ..replacement.immutable import thaw_value
from ..rules.quest_counter_reflexive import COUNTER, LAND_CONDITION, quest_counter_child
from ..rules.source_counter_reflexive import (
    SOURCE_COUNTER_EFFECT, SOURCE_COUNTER_REFLEXIVE_MECHANICS, source_counter_reflexive_node_capabilities,
)
from .gated_node import build_gated_triggered_node


_PRINTED = (
    "whenever a land you control enters, put a quest counter on this enchantment. when you do, "
    "if it has four or more quest counters on it, put a +1/+1 counter on target creature you control. "
    "it gains trample until end of turn."
)


def landfall_quest_counter_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    text = " ".join(material_line.split()).casefold().removeprefix("landfall — ")
    if text != _PRINTED:
        return None
    effect = {**SOURCE_COUNTER_EFFECT, "counter": COUNTER, SOURCE_COUNTER_REFLEXIVE_FIELD: quest_counter_child().to_dict()}
    required = source_counter_reflexive_node_capabilities(
        effects=(effect,), target_schema=None, mechanic_ids=SOURCE_COUNTER_REFLEXIVE_MECHANICS,
    )
    if not required:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span,
        dependencies=required, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
        event="land.enter", event_condition=thaw_value(LAND_CONDITION),
        reason="The Landfall counter requires its original conditional reflexive result",
        template_id="landfall-quest-counter-reflexive-v1",
        effects=(effect,), mechanics=SOURCE_COUNTER_REFLEXIVE_MECHANICS,
    )
