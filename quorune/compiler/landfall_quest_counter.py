"""Lower a committed Landfall quest counter and its separately targeted result."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..reflexive_trigger_model import SOURCE_COUNTER_REFLEXIVE_FIELD
from ..replacement.immutable import thaw_value
from ..rules.quest_counter_reflexive import COUNTER, LAND_CONDITION, quest_counter_child
from ..rules.source_counter_reflexive import (
    SOURCE_COUNTER_EFFECT, SOURCE_COUNTER_REFLEXIVE_MECHANICS, source_counter_reflexive_node_capabilities,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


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
    gate = explicit_capabilities_gate(required, capability_registry=capability_registry, capability_profile=capability_profile)
    blocked = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="The Landfall counter requires its original conditional reflexive result", blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(node_id=node_id, kind="triggered_ability", text=line, span=span,
        template_id="landfall-quest-counter-reflexive-v1", active_zone="battlefield", event="land.enter",
        event_condition=thaw_value(LAND_CONDITION), effects=(effect,), mechanics=SOURCE_COUNTER_REFLEXIVE_MECHANICS,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), lowerable=True, exact=not blocked, residual_ids=blocked,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None, capability_fingerprint=closure.fingerprint if closure else None)
