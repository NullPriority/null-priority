"""Lower an exact player-grouped declared-token attack into its linked exile."""
from ..native_rules import native
native_token_attack_exile_trigger = native.native_token_attack_exile_trigger
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.token_attack_play import DEPENDENCIES,TEMPLATE,condition,effect
from .gated_node import build_gated_triggered_node


def token_attack_play_node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    if not native_token_attack_exile_trigger(' '.join(material_line.split())):return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='creature.attacks',
        reason='Token attack play needs its per-player declaration, recorded token fact and exact exile incarnation',
        template_id=TEMPLATE, effects=(effect(),), event_condition=condition(),
        mechanics=('cr-603-handling-triggered-abilities',),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, 'one_or_more_event_batch'),
    )
