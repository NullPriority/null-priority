"""Host adapter for native paid-source counter and Equipment inheritance."""
from ..native_rules import native
C10Zack = native.C10Zack

CAPABILITY = 'activation.sacrificed_source.counter_equipment_inheritance'
MECHANIC = 'sacrificed-source-counter-equipment-inheritance'
OPERATION = 'sacrificed_source_counter_equipment_inheritance'
CONTEXT = 'sacrificed_source_counter_equipment_v1'
DEPENDENCIES = (CAPABILITY, 'activation.source_zone_change.fixed', 'counter.producer.fixed_effect',
    'continuous.resolution.fixed_characteristics_until_end_of_turn', 'attachment.action.targeted_equipment',
    'target.revalidate_resolution')

target_schema = C10Zack.target_schema
effect = C10Zack.effect
valid_cost = C10Zack.valid_cost
runtime_dependencies = C10Zack.runtime
capture = C10Zack.capture
bound_facts = C10Zack.bound_facts
bind = C10Zack.bind
candidates = C10Zack.candidates


def template(ability, text, *, source_name, public_timing):
    return C10Zack.template(ability, text, source_name, public_timing)


def node_capabilities(*, effects, target_schema, mechanics, active_zone, cost_schema):
    return C10Zack.node_capabilities(effects, target_schema, mechanics, active_zone, cost_schema)
