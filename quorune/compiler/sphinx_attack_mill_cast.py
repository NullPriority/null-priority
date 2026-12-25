"""Exact Sphinx declaration and its linked simultaneous Mill result."""
from ..native_rules import native
native_sphinx_attack_trigger = native.native_sphinx_attack_trigger
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.sphinx_attack_mill_cast import DEPENDENCIES,MECHANIC,batch_condition,effect
from .gated_node import build_gated_triggered_node


def sphinx_attack_mill_node(*,node_id,line,material_line,span,capability_registry,capability_profile,residuals):
    if not native_sphinx_attack_trigger(' '.join(material_line.split())):return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='creature.attacks',
        reason='Sphinx attack Mill requires a sealed declaration, simultaneous results and resolving free casts',
        template_id='sphinx-declared-attacks-mill-each-free-cast-v1', effects=(effect(),),
        event_condition=batch_condition(), mechanics=('cr-603-handling-triggered-abilities', 'mill', MECHANIC),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, 'one_or_more_event_batch', MECHANIC),
    )
