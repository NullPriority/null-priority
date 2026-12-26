"""Exact combat-damage optional copy with result-use limit."""
from ..native_rules import native
native_combat_enchantment_copy_trigger = native.native_combat_enchantment_copy_trigger
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.source_references import SourceReferenceSpec
from ..rules.combat_enchantment_copy import DEPENDENCIES, EVENT, LIMIT_VERSION, OPTIONAL_RESULT_LIMIT_KIND, TEMPLATE, condition, effect
from .gated_node import build_gated_triggered_node


def combat_enchantment_copy_node(*,node_id,line,material_line,span,card_name,capability_registry,capability_profile,residuals):
    source=native_combat_enchantment_copy_trigger(' '.join(material_line.split()))
    if source is None or not SourceReferenceSpec(card_name).matches(source):return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span,
        dependencies=DEPENDENCIES, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
        event=EVENT, event_condition=condition(), effects=(effect(),),
        reason='Combat copy requires its actual enchanted dealer, once-only result and untargeted token owner',
        template_id=TEMPLATE,
        trigger_limit={"schema_version": LIMIT_VERSION, "kind": OPTIONAL_RESULT_LIMIT_KIND},
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,'fixed_typed_event_effect_trigger'),
        mechanics=('cr-603-handling-triggered-abilities','cr-111-tokens','cr-707-copying-objects'),
    )
