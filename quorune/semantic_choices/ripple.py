"""Read-only Ripple reveal/cast/bottom choices over existing typed mutation intents."""
from dataclasses import replace
from collections.abc import Mapping
from ..replacement.immutable import FrozenMap
from ..discover_model import discover_options_fingerprint
from ..semantic_runtime.intents import RevealLibraryCardsIntent
from ..rules.library_selection import LibrarySelectionObjectIdentity
from ..rules.ripple import decode_revealed_library_cast,decode_ripple_instruction
from ..rules.revealed_library_cast import (
    ODD_CAST_SOURCE, ATTACK_POWER_LOOK_COUNT, AttackingPowerLibraryLook, EnergyActivationLibraryLook,
)
from ..rules.ripple_resolution_model import (
    RIPPLE_STATE_FIELD,RippleResolutionState,ResolveRippleCastIntent,RippleBottomIntent,
)
from .model import (
    ScalarChoice,
    ReferenceSetChoice,
    CastOrDeclineChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
)
from .model import automatic_preparation, intent_completion, requested_preparation

_OPTIONS='_options_fingerprint'


def _state(effect,actor,stack_ref):
    state=RippleResolutionState.from_effect(effect,actor=actor)
    if state.stack_ref!=stack_ref:raise ValueError('Ripple choice changed its resolving trigger')
    return state


def _bottom_state(state,query):
    return replace(state,looked=state.remaining(query),stage='bottom')


def _revealed_prefix(query, actor, count):
    refs = query.library_refs(actor, top_first=True)[:count]
    identities = []
    for ref in refs:
        row = query.object(ref, zones=("library",))
        if row is None or row.owner != actor:
            raise ValueError("The reveal lost a card from the original library prefix")
        identities.append(LibrarySelectionObjectIdentity(row.object_id, row.logical_object_id, row.ref))
    return tuple(identities)


def _draw_one(actor):
    return (FrozenMap({"op": "draw", "player": actor, "count": 1, "private": True}),)


def _end_public_top(state):
    actor = state.actor
    return RevealLibraryCardsIntent(
        actor, actor, actor, (state.looked[0].ref,), "End the top card reveal",
        public=True, end_public_top_visibility=True, public_top_stack_ref=state.stack_ref,
    )


def _prepare_mandatory_reveal(effect, context, source):
    actor = context.actor
    private = isinstance(source, (AttackingPowerLibraryLook, EnergyActivationLibraryLook))
    odd = source == ODD_CAST_SOURCE
    count = 1 if odd else ATTACK_POWER_LOOK_COUNT if private else source.mana_value
    looked = _revealed_prefix(context.query, actor, count)
    if not looked:
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            prepend_effects=_draw_one(actor) if odd else (),
            reason="The library is empty." if private else "There are no cards to reveal.",
        )
    state = RippleResolutionState(None, source, context.stack_ref, looked, actor=actor)
    reason = "Look at the top six cards" if private else "Reveal the committed mana value"
    reveal = RevealLibraryCardsIntent(
        actor, actor, actor, tuple(i.ref for i in looked), "Reveal the top card" if odd else reason,
        public=not private, announce_public_prefix=not private, retain_public_top_visibility=not private,
        public_top_stack_ref=state.stack_ref if odd else None,
    )
    return automatic_preparation(
        continuation_effect=FrozenMap(effect),
        intent=reveal,
        reason="Inspect the original library prefix before offering a spell." if private else
                                   "Reveal the original library prefix before offering a spell.",
        prepend_effects=(FrozenMap(state.effect()),),
    )


def prepare_ripple(effect,context):
    actor=context.actor
    if actor!=context.stack_controller:raise SemanticChoiceError('Ripple requires its resolving controller')
    if actor not in context.query.active_seats:
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            reason='The Ripple controller is no longer in the game.',
        )
    try:
        if RIPPLE_STATE_FIELD not in effect:
            spec, source = decode_revealed_library_cast(effect, actor=actor, allow_symbolic=False)
            if spec is None:
                return _prepare_mandatory_reveal(effect, context, source)
            refs=context.query.library_refs(actor,top_first=True)
            if spec.count==0 or not refs:
                return automatic_preparation(
                    continuation_effect=FrozenMap(effect),
                    reason='There are no cards for Ripple to reveal.',
                )
            return requested_preparation(
                prompt=f'Reveal the top {min(spec.count,len(refs))} cards of your library for Ripple?',
                choice=ScalarChoice('choice',legal_values=('reveal','decline')),
                public_context=FrozenMap({'stack':context.stack_ref,'operation':'choose_objects'}),
                continuation_effect=FrozenMap(effect),
            )
        state=_state(effect,actor,context.stack_ref)
        if state.stage=='bottom':return _prepare_bottom(state,context)
        remaining=state.remaining(context.query);legal={i.ref for i in remaining}
        options=tuple(context.query.authorized_cast_options())
        if any(row.get('card') not in legal for row in options):
            raise ValueError('A Ripple casting option is outside its original revealed set')
        if state.private_look:
            return _prepare_private_cast(state, context, options)
        if state.odd_cast and not options:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="The revealed card cannot be cast. Draw a card.",
                intent=_end_public_top(state),
                prepend_effects=_draw_one(actor),
            )
        if not options:
            reason = ("No revealed spell can currently be cast." if state.casts_once
                      else "No revealed same-name spell can currently be cast.")
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason=reason,
                prepend_effects=(FrozenMap(_bottom_state(state,context.query).effect()),),
            )
        prompt = ("Cast one revealed spell without paying its mana cost, or decline?"
                  if state.casts_once else 'Cast a revealed spell with the same name without paying its mana cost, or finish Ripple?')
        return requested_preparation(
            prompt=prompt,
            choice=CastOrDeclineChoice(options),
            public_context=FrozenMap({'stack':context.stack_ref,'operation':'choose_objects','cast_options':options}),
            continuation_effect=FrozenMap({**effect,_OPTIONS:discover_options_fingerprint(options)}),
        )
    except (TypeError,ValueError,KeyError) as exc:raise SemanticChoiceError(str(exc)) from exc


def _prepare_private_cast(state, context, options):
    # Both paths acknowledge the private look, so hidden eligibility cannot affect public progress.
    rows = tuple(context.query.object(identity.ref, zones=("library",)) for identity in state.looked)
    if any(row is None or not row.known_to_actor for row in rows):
        raise ValueError("The original privately inspected prefix is unavailable")
    return requested_preparation(
        prompt="Cast one looked-at spell without paying its mana cost, or continue?",
        choice=CastOrDeclineChoice(options),
        public_context=FrozenMap({
            "stack":context.stack_ref, "operation":"choose_objects", "cast_options":options,
            "objects":[{"id":row.ref, "name":row.printed_name} for row in rows],
        }),
        continuation_effect=FrozenMap({**state.effect(), _OPTIONS:discover_options_fingerprint(options)}),
    )


def _prepare_bottom(state,context):
    current=_bottom_state(state,context.query);refs=tuple(i.ref for i in current.looked)
    if current.casts_once or len(refs)<=1:
        return automatic_preparation(
            continuation_effect=FrozenMap(current.effect()),
            intents=(RippleBottomIntent(context.actor,context.stack_ref,current,refs),) if refs else (),
            reason='The remaining revealed cards have no ordering choice.',
        )
    return requested_preparation(
        prompt='Choose the remaining revealed cards in bottom-to-top order.',
        choice=ReferenceSetChoice('order',refs,minimum=len(refs),maximum=len(refs)),
        public_context=FrozenMap({'stack':context.stack_ref,'operation':'choose_objects',
            'objects':[{'id':i.ref,'name':context.query.object(i.ref,zones=('library',)).printed_name} for i in current.looked]}),
        continuation_effect=FrozenMap(current.effect()),
    )


def _cast_response(response):
    choice=response.get('choice');nested=response.get('cast')
    flat={k:v for k,v in response.items() if k not in {'action','action_id','choice_schema','choice','cast'}}
    if choice=='decline' and nested is None and not flat:return None
    if choice!='cast' or nested is not None and not isinstance(nested,Mapping) or nested is not None and nested.keys()&flat.keys():
        raise ValueError('Choose one currently issued Ripple cast option or finish')
    return FrozenMap({**(nested or {}),**flat})


def complete_ripple(continuation,response,query):
    saved=continuation.effect;actor=saved.get('player')
    try:
        if actor not in query.active_seats:raise ValueError('Ripple controller left before completing a choice')
        if RIPPLE_STATE_FIELD not in saved:
            spec,source=decode_ripple_instruction(saved,actor=actor,allow_symbolic=False)
            if set(response)-{'action','action_id','choice_schema','choice'} or response.get('choice') not in ('reveal','decline'):
                raise ValueError('Choose whether to reveal for Ripple')
            if response['choice']=='decline':return SemanticChoiceCompletion()
            identities = _revealed_prefix(query, actor, spec.count)
            if not identities:return SemanticChoiceCompletion()
            state=RippleResolutionState(spec,source,continuation.stack_ref,identities,actor=actor)
            return intent_completion(
                intent=RevealLibraryCardsIntent(actor,actor,actor,tuple(i.ref for i in identities),'Ripple reveal',public=True),
                prepend_effects=(FrozenMap(state.effect()),),
            )
        raw={k:v for k,v in saved.items() if k!=_OPTIONS}
        state=_state(raw,actor,continuation.stack_ref)
        if state.stage=='bottom':
            if set(response)-{'action','action_id','choice_schema','order'} or not isinstance(response.get('order'),(list,tuple)):
                raise ValueError('Choose exactly the current revealed remainder order')
            current=_bottom_state(state,query)
            return intent_completion(intent=RippleBottomIntent(actor,continuation.stack_ref,current,tuple(response['order'])))
        options=tuple(query.authorized_cast_options())
        if _OPTIONS not in saved or discover_options_fingerprint(options)!=saved[_OPTIONS]:
            raise ValueError('Ripple casting choices changed')
        submitted=_cast_response(response)
        if submitted is None:
            if state.odd_cast:
                return intent_completion(intent=_end_public_top(state), prepend_effects=_draw_one(actor))
            return SemanticChoiceCompletion(prepend_effects=(FrozenMap(_bottom_state(state,query).effect()),))
        intent=ResolveRippleCastIntent(actor,continuation.stack_ref,state,saved[_OPTIONS],submitted)
        if state.odd_cast:
            return intent_completion(intent=intent)
        if state.casts_once:
            return intent_completion(
                intent=intent,
                prepend_effects=(FrozenMap(replace(state, stage="bottom").effect()),),
            )
        return intent_completion(intent=intent, repeat_effect=FrozenMap(state.effect()))
    except (TypeError,ValueError,KeyError) as exc:raise SemanticChoiceError(str(exc)) from exc
