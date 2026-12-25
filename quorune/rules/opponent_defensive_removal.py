"""Host adapter for native opponent defensive-ability removal."""
from ..native_rules import native
C10Defensive = native.C10Defensive

CAPABILITY = 'continuous.resolution.opponent_defensive_ability_removal'
MECHANIC = 'opponent-defensive-ability-removal'
LAYER_OPERATION = 'remove_defensive_keyword_families'
KEYWORDS = ('Hexproof', 'Indestructible', 'Protection', 'Shroud', 'Ward')
DEPENDENCIES = (CAPABILITY, 'continuous.resolution.opponent_permanent_keyword_removal',
    'continuous.resolution.fixed_characteristics_until_end_of_turn', 'protection.typed.debt',
    'trigger.keyword.ward.fixed_generic', 'target.protection.hexproof_qualified')


def effect(actor='$controller'):
    return C10Defensive.effect(actor)


uses_defensive_removal = C10Defensive.uses


def matches_effect(value, *, actor='$controller'):
    return C10Defensive.matches(value, actor)


valid_cost = C10Defensive.valid_cost
template = C10Defensive.template
runtime_dependencies = C10Defensive.runtime
apply_layer = C10Defensive.apply_layer
removes_any = C10Defensive.removes_any
is_closed = C10Defensive.closed


def node_capabilities(effects, target_schema, active_zone, cost):
    return C10Defensive.node_capabilities(effects, target_schema, active_zone, cost)
