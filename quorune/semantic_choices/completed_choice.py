from __future__ import annotations
from ..rules.opponent_blight import OpponentBlightBatchIntent

"""Replay-pinned remaining intents after an already committed choice intent."""

from dataclasses import fields, is_dataclass
from enum import Enum
from typing import Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.graveyard_card_targets import GraveyardReturnScope
from ..semantic_runtime import intents as typed
from ..semantic_runtime.domain_intent import DomainEffectIntent
from ..semantic_runtime.life_gain_cost_intent import LifeGainCostBatchIntent
from ..semantic_runtime.exploit_intent import ExploitSacrificeIntent
from ..semantic_runtime.graveyard_exile_result_intent import GraveyardExileLifeResultIntent
from ..zone_trigger_events import ZoneTransitionKind
from .model import SemanticChoiceCompletion, SemanticChoiceError


# The host derives movement provenance again from the live resolving stack item.
_HOST_INTENT_FIELDS = frozenset({"triggered_movement_cause"})


def _intent_types():
    from ..semantic_runtime.graveyard_library_cost_intent import GraveyardLibraryCostBatchIntent
    from ..semantic_runtime.zone_move_intent import MultiownerFrontFaceGraveyardReturnIntent
    from ..semantic_runtime.zone_move_intent import OpposingHandCreatureExileIntent
    from ..targeted_graveyard_cast_model import GraveyardCastIntent
    from .linked_resolution_intents import LINKED_RESOLUTION_INTENT_TYPES
    from ..rules.graveyard_copy_cast_model import ExileGraveyardCopiesIntent
    from ..rules.ripple_resolution_model import ResolveRippleCastIntent,RippleBottomIntent
    return {cls.__name__:cls for cls in (
        GraveyardCastIntent, *LINKED_RESOLUTION_INTENT_TYPES,
        GraveyardLibraryCostBatchIntent, GraveyardExileLifeResultIntent,
        MultiownerFrontFaceGraveyardReturnIntent,
        OpposingHandCreatureExileIntent,
        ExileGraveyardCopiesIntent,
        ResolveRippleCastIntent,RippleBottomIntent,typed.ResolvingSharedTypeLibraryPlayIntent,
        typed.ResolveQualifiedLibraryCastIntent, typed.SettleNamedCardCopyIntent,
        LifeGainCostBatchIntent, typed.LifeChangeIntent, typed.ZoneMoveIntent, typed.MoveObjectsSimultaneouslyIntent,
        typed.DestroyPermanentIntent, typed.ExilePermanentIntent, typed.ReturnPermanentToOwnerHandIntent,
        typed.ReturnGraveyardCardToOwnerHandIntent,
        typed.RecordChoiceIntent, typed.ExploreCompletedIntent, typed.ConniveCompletedIntent,
        typed.SetPermanentTappedIntent, typed.SetPermanentsTappedIntent, typed.ProhibitNextUntapIntent, DomainEffectIntent, ExploitSacrificeIntent,
        typed.PlaceCountersIntent,typed.PlacePlayerCountersIntent,typed.PlaceCounterBatchIntent,typed.RemoveCountersIntent,
        OpponentBlightBatchIntent,
        typed.QueueReflexiveTriggerIntent,
        typed.AscendIntent, typed.CopyStackItemIntent,
    )}


def _value_types():
    from ..graveyard_exile_result_model import GraveyardExileLifeResultSpec
    from ..rules.sphinx_attack_mill_cast import SphinxMillFollowup
    from ..fixed_hand_putback_model import FixedHandPutbackOrder
    from ..ripple_model import RippleSpec,RippleCastSnapshot
    from ..rules.ripple_resolution_model import RippleResolutionState
    from ..connive import ConnivingObject
    from ..rules.library_selection import LibrarySelectionObjectIdentity
    from ..library_order_model import DepartedLibraryArrivalOrder, LibraryArrivalOrder
    from ..semantic_runtime.intents import CounterPlacementAmount
    from ..stack_spell_copy_model import PermanentSpellCopySpec
    from ..entry_counter_model import EffectEntryCounter
    from ..reflexive_trigger_model import ReflexivePaidCreatureSnapshot
    from ..scalar_effect_amount_model import PaidCreatureStatSnapshot
    return {cls.__name__:cls for cls in (SphinxMillFollowup, RippleSpec,RippleCastSnapshot,RippleResolutionState,FixedHandPutbackOrder, ConnivingObject, CounterPlacementAmount, EffectEntryCounter, LibraryArrivalOrder,
                                         DepartedLibraryArrivalOrder, LibrarySelectionObjectIdentity,
                                         ReflexivePaidCreatureSnapshot, PaidCreatureStatSnapshot, GraveyardExileLifeResultSpec, PermanentSpellCopySpec)}


def _data(value):
    if isinstance(value,FrozenMap):return thaw_value(value)
    if isinstance(value,Enum):return value.value
    if is_dataclass(value):
        if _value_types().get(type(value).__name__) is not type(value):
            raise SemanticChoiceError('Completed choice contains an unknown typed value')
        return {'value_kind':type(value).__name__,'fields':{field.name:_data(getattr(value,field.name)) for field in fields(value)}}
    if isinstance(value,Mapping):return {key:_data(child) for key,child in value.items()}
    if isinstance(value,(list,tuple)):return [_data(child) for child in value]
    if value is None or type(value) in (str,int,float,bool):return value
    raise SemanticChoiceError('Completed choice contains an unsupported data value')


def _restore(value):
    if isinstance(value,Mapping) and set(value)=={'value_kind','fields'}:
        cls=_value_types().get(value['value_kind']);data=value['fields']
        if cls is None or not isinstance(data,Mapping) or set(data)!={field.name for field in fields(cls)}:
            raise SemanticChoiceError('Completed choice typed value is malformed')
        return cls(**{key:_restore(child) for key,child in data.items()})
    if isinstance(value,Mapping):return {key:_restore(child) for key,child in value.items()}
    if isinstance(value,(list,tuple)):return tuple(_restore(child) for child in value)
    return value


def _intent_data(intent):
    values = {field.name: getattr(intent, field.name) for field in fields(intent)
              if field.name not in _HOST_INTENT_FIELDS}
    if isinstance(intent, typed.PlaceCountersIntent) and intent.effect_generated:
        values.pop("effect_generated")
    if isinstance(intent, typed.QueueReflexiveTriggerIntent):
        for name in ("paid_creature", "paid_mana", "paid_energy", "payment_receipts"):
            if values[name] is None:
                values.pop(name)
    if isinstance(intent, typed.MoveObjectsSimultaneouslyIntent):
        if intent.library_order is None:
            values.pop("library_order")
        if not intent.entry_life_payment_refs:
            values.pop("entry_life_payment_refs")
    if isinstance(intent, typed.GraveyardCastIntent) and intent.assist_payment is None:
        values.pop("assist_payment")
    if isinstance(intent, typed.ReturnPermanentToOwnerHandIntent) and not intent.draw_if_previously_controlled:
        values.pop("draw_if_previously_controlled")
    if isinstance(intent, typed.ReturnPermanentToOwnerHandIntent) and not intent.offer_plains_search:
        values.pop("offer_plains_search")
    if isinstance(intent, typed.ReturnGraveyardCardToOwnerHandIntent) and intent.scope is GraveyardReturnScope.OWN:
        values.pop("scope")
    return _data(values)


def _check_cast_parent(intent, continuation, actor):
    if isinstance(intent, (typed.GraveyardCastIntent, typed.ResolveRippleCastIntent,
                           typed.SettleNamedCardCopyIntent, typed.ResolveQualifiedLibraryCastIntent,
                           typed.ResolvingSharedTypeLibraryPlayIntent)):
        if intent.stack_ref != continuation.stack_ref or getattr(intent, "actor", actor) != actor:
            raise SemanticChoiceError("Saved cast changed its resolving parent or chooser")


def encode_remaining_completion(continuation, actor, response, completion, next_index):
    intents=[]
    for intent in completion.intents[next_index:]:
        if not is_dataclass(intent) or _intent_types().get(type(intent).__name__) is not type(intent):
            raise SemanticChoiceError('Completed choice has an unrepresented remaining intent')
        _check_cast_parent(intent, continuation, actor)
        intents.append({'kind':type(intent).__name__,'fields':_intent_data(intent)})
    return {'schema_version':1,'kind':'completed_semantic_choice','continuation':continuation.to_dict(),
        'actor':actor,'response':_data(response),'intents':intents,
        'prepend_effects':_data(completion.prepend_effects),'repeat_effect':_data(completion.repeat_effect)}


def encode_preparation_after_commit(continuation,actor,preparation,intents,results):
    if preparation.auto_continue is not None and preparation.auto_continue.player_draws_from_result is not None:
        if preparation.auto_continue.player_draws_from_result.intent_index not in results:
            raise SemanticChoiceError('Discard preparation requires its committed per-player result')
    if preparation.auto_continue is not None and preparation.auto_continue.amount_from_result is not None:
        binding=preparation.auto_continue.amount_from_result
        if binding.intent_index not in results:
            raise SemanticChoiceError('Conditional preparation requires its remaining result-bound intents')
    if preparation.auto_continue is not None and preparation.auto_continue.objects_from_result is not None:
        if preparation.auto_continue.objects_from_result.intent_index not in results:
            raise SemanticChoiceError('Conditional preparation requires its committed object result')
    if preparation.auto_continue is not None:
        completion=SemanticChoiceCompletion(intents=tuple(intents),
            prepend_effects=preparation.auto_continue.resolved_effects(results))
        return encode_remaining_completion(continuation,actor,{},completion,0)
    if intents:
        raise SemanticChoiceError('Request preparation has unrepresented remaining intents')
    return {'schema_version':1,'kind':'prepared_semantic_request','continuation':continuation.to_dict(),
        'actor':actor,'payload':_data(preparation.request.payload())}


def decode_remaining_completion(value):
    from .defaults import default_semantic_choice_registry
    if isinstance(value,Mapping) and value.get('kind')=='prepared_semantic_request':
        if set(value)!={'schema_version','kind','continuation','actor','payload'} or type(value['schema_version']) is not int or value['schema_version']!=1:
            raise SemanticChoiceError('Prepared semantic request has a closed schema')
        _handler,continuation=default_semantic_choice_registry().decode_continuation(value['continuation'])
        if type(value['actor']) is not str or not value['actor'] or not isinstance(value['payload'],Mapping):
            raise SemanticChoiceError('Prepared semantic request actor or payload is invalid')
        return continuation,value['actor'],{},None
    expected={'schema_version','kind','continuation','actor','response','intents','prepend_effects','repeat_effect'}
    if not isinstance(value,Mapping) or set(value)!=expected or type(value['schema_version']) is not int or value['schema_version']!=1 or value['kind']!='completed_semantic_choice':
        raise SemanticChoiceError('Completed semantic choice has a closed schema')
    _handler,continuation=default_semantic_choice_registry().decode_continuation(value['continuation'])
    if type(value['actor']) is not str or not value['actor'] or not isinstance(value['response'],Mapping):
        raise SemanticChoiceError('Completed semantic choice actor or response is invalid')
    if not isinstance(value['intents'],(list,tuple)) or not isinstance(value['prepend_effects'],(list,tuple)):
        raise SemanticChoiceError('Completed semantic choice sequences are invalid')
    intents=[]
    for encoded in value['intents']:
        if not isinstance(encoded,Mapping) or set(encoded)!={'kind','fields'}:
            raise SemanticChoiceError('Completed choice intent shape is invalid')
        cls=_intent_types().get(encoded['kind']);values=encoded['fields']
        if cls is None or not isinstance(values, Mapping):
            raise SemanticChoiceError('Completed choice intent has unknown kind or fields')
        expected_fields = {field.name for field in fields(cls)} - _HOST_INTENT_FIELDS
        if cls is typed.GraveyardCastIntent and "assist_payment" not in values:
            expected_fields.remove("assist_payment")
        if cls is typed.PlaceCountersIntent and "effect_generated" not in values:
            expected_fields.remove("effect_generated")
        if cls is typed.QueueReflexiveTriggerIntent:
            expected_fields -= {"paid_creature", "paid_mana", "paid_energy", "payment_receipts"} - values.keys()
        if issubclass(cls, typed.MoveObjectsSimultaneouslyIntent):
            from ..semantic_runtime.zone_move_intent import MultiownerFrontFaceGraveyardReturnIntent
            from ..public_zone_moves import PublicBattlefieldController

            expected_fields -= {"library_order", "entry_life_payment_refs"} - values.keys()
            if cls is MultiownerFrontFaceGraveyardReturnIntent:
                controller = values.get("battlefield_controller")
                if controller not in (PublicBattlefieldController.OWNER.value, PublicBattlefieldController.ACTOR.value):
                    raise SemanticChoiceError("Saved multiowner return needs its physical owner or resolving actor")
                values = {**values, "battlefield_controller": PublicBattlefieldController(controller)}
            if "entry_life_payment_refs" in values:
                if values.get("battlefield_controller") != PublicBattlefieldController.ACTOR.value:
                    raise SemanticChoiceError("Saved entry payment must be for entries under the actor")
                values = {**values, "battlefield_controller": PublicBattlefieldController.ACTOR}
        if cls is typed.ReturnPermanentToOwnerHandIntent and "draw_if_previously_controlled" not in values:
            expected_fields.remove("draw_if_previously_controlled")
        if cls is typed.ReturnPermanentToOwnerHandIntent and "offer_plains_search" not in values:
            expected_fields.remove("offer_plains_search")
        if cls is typed.ReturnGraveyardCardToOwnerHandIntent and "scope" not in values:
            expected_fields.remove("scope")
        if set(values) != expected_fields:
            raise SemanticChoiceError('Completed choice intent has unknown kind or fields')
        values={key:_restore(child) for key,child in values.items()}
        if 'transition_kind' in values:values['transition_kind']=ZoneTransitionKind(values['transition_kind'])
        if cls is typed.ReturnGraveyardCardToOwnerHandIntent and "scope" in values:
            if values["scope"] != GraveyardReturnScope.PUBLIC.value:
                raise SemanticChoiceError("Completed choice has an invalid graveyard-return scope")
            values["scope"] = GraveyardReturnScope.PUBLIC
        if cls is typed.ResolveRippleCastIntent:
            if not isinstance(values['response'],Mapping):raise SemanticChoiceError('Ripple cast response is malformed')
            values['response']=FrozenMap(values['response'])
        if cls is typed.SettleNamedCardCopyIntent:
            # This intent carries ref/price, never a library effect. None is
            # the distinct decline response, including an uncastable copy.
            if values["response"] is not None:
                if not isinstance(values["response"], Mapping):
                    raise SemanticChoiceError("Saved card-copy cast response is malformed")
                values["response"] = FrozenMap(values["response"])
        if cls in (typed.ResolvingSharedTypeLibraryPlayIntent, typed.ResolveQualifiedLibraryCastIntent):
            if not isinstance(values["effect"], Mapping) or not isinstance(values["response"], Mapping):
                raise SemanticChoiceError("Revealed library play proof is malformed")
            values["effect"] = FrozenMap(values["effect"])
            values["response"] = FrozenMap(values["response"])
        intent=cls(**values)
        _check_cast_parent(intent, continuation, value["actor"])
        if _intent_data(intent) != _data(encoded['fields']):
            raise SemanticChoiceError('Completed choice intent data are not canonical')
        intents.append(intent)
    queued_triggers = [intent for intent in intents if isinstance(intent, typed.QueueReflexiveTriggerIntent)]
    if queued_triggers:
        # A completed payment creates one final queue intent. Ordinary repeated
        # events are folded by the occurrence owner, never replayed as payments.
        trigger = queued_triggers[0]
        if (len(queued_triggers) != 1 or intents[-1] is not trigger
                or value["prepend_effects"] or value["repeat_effect"] is not None
                or trigger.parent_stack_ref != continuation.stack_ref
                or trigger.controller != continuation.semantic_frame.controller
                or trigger.controller != value["actor"]):
            raise SemanticChoiceError("Saved reflexive payment lost its unique parent or payer")
        if trigger.paid_mana is None:
            effect = continuation.effect
            if (effect.get("_choice_actor") != trigger.controller
                    or effect.get("_parent_stack_ref") != trigger.parent_stack_ref
                    or not isinstance(effect.get("reflexive_program"), Mapping)
                    or FrozenMap(effect["reflexive_program"]) != trigger.program):
                raise SemanticChoiceError("Saved reflexive consequence changed after payment")
    if queued_triggers and queued_triggers[0].paid_mana is not None:
        from dataclasses import replace
        from .entrant_x_reflexive import quoted_entrant_completion

        # Only the final queue operation can remain after the mana commit.
        expected = quoted_entrant_completion(continuation, value["response"], value["actor"])
        if not expected.intents or len(intents) != 1:
            raise SemanticChoiceError("Saved entrant payment disagrees with its single accepted choice")
        queued = expected.intents[-1]
        if intents[0].payment_receipts is None:
            queued = replace(queued, payment_receipts=None)
        if intents[0] != queued:
            raise SemanticChoiceError("Saved entrant consequence changed after payment")
    return continuation,value['actor'],dict(value['response']),SemanticChoiceCompletion(
        intents=tuple(intents),prepend_effects=tuple(value['prepend_effects']),repeat_effect=value['repeat_effect'])


def validated_remaining_completion(value, *, continuation, actor, response, intent_kind, intent):
    """Bind frozen unpaid work to the same parent, payer, response and intent."""
    from .intent_replacement import semantic_intent_identity
    saved, saved_actor, saved_response, completion=decode_remaining_completion(value)
    if (saved.to_dict()!=dict(continuation) or saved_actor!=actor or saved_response!=dict(response)
            or completion is None or not completion.intents
            or semantic_intent_identity(completion.intents[0])!=(intent_kind,dict(intent))):
        raise SemanticChoiceError('Saved remaining completion changed its parent, payer or suspended intent')
    return completion


def choice_parent(host, continuation):
    """Use the original controller even for choices answered by another seat."""
    from ..errors import StateInvariantError
    from ..stack_resolution import live_resolution_item

    try:
        item = live_resolution_item(host, continuation.stack_ref)
    except StateInvariantError as exc:
        raise SemanticChoiceError(str(exc)) from exc
    frame = continuation.semantic_frame
    if frame.controller != item.controller:
        raise SemanticChoiceError("Semantic continuation controller changed")
    host._validate_semantic_frame(frame.to_dict(), item)
    return item


def resume_completed_choice(host,value):
    from .counter_coordination import continue_semantic_completion
    continuation,actor,response,completion=decode_remaining_completion(value)
    from .engine_coordination import require_saved_trigger_choice

    item = choice_parent(host, continuation)
    require_saved_trigger_choice(host, item, continuation, actor, saved=value)
    if value['kind']=='prepared_semantic_request':
        decision=host.permissions.issue(kind='semantic.choice',role='pilot',actors=[actor],allowed_actions=['choose'],
            payload_by_actor={actor:dict(value['payload'])},continuation=continuation.to_dict())
        decision.continuation=continuation.with_pending_choice(decision.decision_id).to_dict()
        return
    continue_semantic_completion(host,item=item,continuation=continuation,actor=actor,
        response=response,completion=completion)


def validate_completed_choice_parent(host,value):
    continuation,_actor,_response,_completion=decode_remaining_completion(value)
    from .engine_coordination import require_saved_trigger_choice

    require_saved_trigger_choice(host, choice_parent(host, continuation), continuation, _actor, saved=value)


def finish_choice_intent_returns(host, waiting, saved):
    from ..conditional_exile_return import (
        return_deferred_source_departures, ConditionalReturnChoiceRequired, ConditionalReturnAuraChoiceRequired,
        issue_conditional_return_choice,issue_conditional_aura_choice,
    )
    try:return_deferred_source_departures(host,waiting)
    except ConditionalReturnChoiceRequired as required:
        issue_conditional_return_choice(host,required,saved);return True
    except ConditionalReturnAuraChoiceRequired as required:
        issue_conditional_aura_choice(host,required,saved);return True
    return False
