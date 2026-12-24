"""Resolve an authorized Mutate alternative through the physical merge owner."""

from collections.abc import Mapping
from dataclasses import replace

from ..continuous_effect_model import ContinuousObjectIdentity
from ..continuous_effect_state import active_resolution_effects
from ..errors import GameRuleError
from ..spell_resolution_names import finish_spell_resolution_names
from ..mutate_model import MutateSpec,MUTATE_PAYMENT_FIELD,MUTATE_EVENT
from ..semantic_runtime.mutate_intent import SelectMutateMergeIntent
from ..replacement.immutable import FrozenMap
from ..target_source import stack_targeting_source
from ..targets import target_plan
from ..zone_transitions import ZoneTransitionOwner
from .composition_merge import prepare_composition_merge


def mutating_spell_spec(item):
    if MUTATE_PAYMENT_FIELD not in item.context:return None
    try:spec=MutateSpec.from_dict(item.context[MUTATE_PAYMENT_FIELD])
    except (ValueError,TypeError) as exc:raise GameRuleError(str(exc)) from exc
    if (item.kind not in {'spell','spell_copy'}
            or len(item.targets)!=1
            or item.context.get('cost_option') not in {o['id'] for o in spec.cast_cost_options()}
            or not isinstance(item.context.get('target_schema_override'), Mapping)
            or FrozenMap(item.context['target_schema_override'])!=FrozenMap(spec.target_schema())
            or item.context.get('cast_option_effects')!=[{'op':'mutate_merge','target':'$target.0'}]):
        raise GameRuleError('Mutate resolution requires its announced alternative cost and target contract')
    return spec


def _redirect_spell_effects(state, source, root):
    """Redirect live recipients before departure expiry, leaving provenance intact."""
    effects = active_resolution_effects(state, source)
    if not effects:
        return
    incoming = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
    merged = ContinuousObjectIdentity(root.object_id, root.logical_object_id)
    for index, effect in enumerate(state.continuous_effects):
        # Follow all active locked stack recipients across the merge, including
        # combinations outside the stack characteristic projection whitelist.
        if (effect in effects and effect.applies is not None
                and {"stack", "battlefield"}.issubset(effect.applies.zones)):
            recipients = tuple(dict.fromkeys(
                merged if identity == incoming else identity
                for identity in effect.locked_objects
            ))
            state.continuous_effects[index] = replace(effect, locked_objects=recipients)


def commit_mutate_merge(host,intent):
    if not isinstance(intent,SelectMutateMergeIntent):raise GameRuleError('Mutate completion requires its typed selection')
    item=host.state.stack[-1] if host.state.stack else None
    if (item is None or item.ref!=intent.stack_ref or item.controller!=intent.actor
            or item.context.get('currently_resolving') is not True
            or item.context.get('targets_revalidated') is not True):
        raise GameRuleError('Mutate completion lost its current resolving spell')
    from ..stack_resolution import require_live_resolution_item, dispatch_resolution_completed
    require_live_resolution_item(host, item)
    source=host.state.cards.get(item.card_object_id or '')
    root=host.state.cards.get(intent.target.object_id)
    if (source is None or root is None or source.object_id!=intent.source.object_id
            or source.logical_object_id!=intent.source.logical_object_id
            or root.logical_object_id!=intent.target.logical_object_id or source.owner!=root.owner):
        raise GameRuleError('Mutate completion has stale source, target or spell ownership')
    spec=mutating_spell_spec(item)
    if spec is None or item.targets!=[root.ref]:
        raise GameRuleError('Mutate completion changed its announced target')
    plan=target_plan(spec.target_schema())
    candidates=host._target_candidate_map(item.controller,plan,source_ref=host._stack_source_ref(item),
        acting_source=stack_targeting_source(host,item))
    if root.ref not in candidates[plan.groups[0].group_id]:
        raise GameRuleError('Mutate completion target is no longer legal')
    with host.transaction():
        prepared=prepare_composition_merge(host,target=intent.target,source=intent.source,
            stack_ref=item.ref,position=intent.position)
        _redirect_spell_effects(host.state, source, root)
        storage=ZoneTransitionOwner(host).commit_composition_merge(prepared)
        host._dispatch_semantic_event(MUTATE_EVENT,{'card':root.ref,'object_ref':root.ref,'object_id':root.object_id,
            'logical_object_id':root.logical_object_id,'controller':root.controller,
            'mutation_count':storage.topology.mutation_count})
        host._log(item.controller,'stack.resolve',f'Resolved {item.ref} {item.label}.',
            {'stack':item.ref,'merged_permanent':root.ref},importance=2)
        finish_spell_resolution_names(host, item)
        dispatch_resolution_completed(host, item)
        if not host._stabilize():host._grant_priority(host.state.active_player)
        return storage
