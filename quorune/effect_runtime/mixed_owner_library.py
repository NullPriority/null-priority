"""Move the selected original public object through the canonical zone owner."""
from _quorune_rules_native import native_library_move_choice
from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from ..rules.mixed_owner_library_choice import has_choice_source, runtime_dependencies
from ..zone_trigger_events import ZoneTransitionKind
from .linked_zone_movement import commit_resolved_zone_movement

def apply(host,effect,*,actor,operation,reason):
    if not native_library_move_choice(effect, operation):
        raise GameRuleError('Mixed owner library movement has a malformed choice')
    source=ResolutionEffectSource.from_effect(effect)
    item=next((s for s in host.state.stack if s.ref==source.stack_ref),None)
    program=host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (item is None or item.controller != effect["controller"]
        or item.context.get("currently_resolving") is not True or item.context.get("targets_revalidated") is not True
        or tuple(item.targets) != (effect["target"],) or program is None or not has_choice_source(item, program)
        or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)):
        raise GameRuleError('Mixed owner library movement lost its original resolving target')
    card=host.state.cards.get(effect['object_id'])
    if (card is None or card.ref!=effect['card'] or card.logical_object_id!=effect['logical_object_id']
        or card.zone!=effect['zone'] or card.owner!=effect['player']):return None
    if card.zone=='stack' and not any(s.ref==effect['stack_ref'] and s.card_object_id==card.object_id for s in host.state.stack):return None
    return commit_resolved_zone_movement(host,card,effect,destination='library',reason=reason,transition_kind=ZoneTransitionKind.ORDINARY)
