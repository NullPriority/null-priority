"""Current same-name revealed-library casting through canonical offer/payment owners."""
from contextlib import nullcontext

from ..discover_model import discover_options_fingerprint
from ..errors import GameRuleError,StateInvariantError
from ..replacement.immutable import thaw_value
from ..ripple_model import RippleSpec
from .ripple import RIPPLE_FIELD,RIPPLE_CAST_CONTEXT,ripple_program_dependencies
from .ripple_resolution_model import RIPPLE_STATE_FIELD,RippleResolutionState
from .casting.face_queries import current_printed_cast_mana_cost, offered_cast_methods, prospective_cast_card, selected_cast_card_view
from .revealed_library_cast import (
    ATTACK_POWER_LOOK_EVENT, MANA_VALUE_CAST_CONTEXT, MANA_VALUE_CAST_FIELD,
    uses_attacking_power_library_look,
    MatchingTopCastSnapshot, decode_matching_top_cast, matching_top_cast_dependencies, uses_matching_top_cast,
)
from .casting.proposal import build_cast_offer
from .resolving_cast_payments import commit_resolving_cast


def _live_item(host,actor,stack_ref,state):
    item=next((i for i in host.state.stack if i.ref==stack_ref),None)
    if state.matching_top:
        if state.stack_ref != stack_ref or state.actor != actor:
            raise GameRuleError("The matching top cast lost its resolving actor")
        return _require_matching_top_trigger(host, item, actor, state.source)
    context_field = MANA_VALUE_CAST_CONTEXT if state.casts_once else RIPPLE_CAST_CONTEXT
    if (item is None or actor not in host.active_seats or item.controller != actor
            or (state.casts_once and item.kind != "triggered_ability"
                and not (state.private_look and item.kind == "triggered_ability_copy"))
            or not item.context.get('currently_resolving')
            or state.stack_ref != stack_ref or state.actor != actor
            or (not state.private_look and item.context.get(context_field) != state.source.to_dict())):
        raise GameRuleError("The revealed-library cast lost its original trigger or cast facts")
    program = host.semantics.get(item.semantic_key)
    if program is None or not host.semantic_program_is_current_trusted(program) or not ripple_program_dependencies(program):
        raise GameRuleError("The revealed-library cast permission is no longer current and trusted")
    effect, = program.effects
    if state.private_look:
        correct_scope = (uses_attacking_power_library_look(effect)
                         and item.context.get("event") == ATTACK_POWER_LOOK_EVENT)
    elif state.casts_once:
        correct_scope = MANA_VALUE_CAST_FIELD in effect and not uses_attacking_power_library_look(effect)
    else:
        correct_scope = RIPPLE_FIELD in effect and RippleSpec.from_dict(effect[RIPPLE_FIELD]) == state.spec
    if not correct_scope:
        raise GameRuleError("The revealed-library cast changed its original instruction")
    return item


def _require_matching_top_trigger(host, item, actor, snapshot):
    try:
        if (item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
                or item.controller != actor or actor not in host.active_seats or item.targets
                or item.context.get("currently_resolving") is not True
                or MatchingTopCastSnapshot.from_trigger(item) != snapshot
                or item.kind == "triggered_ability" and actor == snapshot.caster):
            raise ValueError("The matching top cast lost its original opponent cast")
        program = host.semantics.get(item.semantic_key)
        if (program is None or not host.semantic_program_is_current_trusted(program)
                or not matching_top_cast_dependencies(program)):
            raise ValueError("The matching top cast requires its trusted original trigger")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    return item


def _qualifies_mana_value(host, card, record, face, maximum):
    from ..selection.exile_cast import mana_value_of_cost

    view = prospective_cast_card(host, card, face)
    cost = current_printed_cast_mana_cost(host, view, record)
    return mana_value_of_cost(cost, x_value=0) <= maximum


def current_attacking_power_maximum(host, actor):
    powers = []
    for object_id in host.state.combat.attackers:
        card = host.state.cards.get(object_id)
        if card is None or card.zone != "battlefield" or card.phased_out or card.controller != actor:
            continue
        view = host._public_object_query_result(card, _maximum_layer=None)
        if "creature" in view.types:
            powers.append(view.effective_power if view.effective_power is not None else 0)
    return max(powers, default=0)


def _require_original_private_prefix(host, state):
    library = host.state.players[state.actor].zones["library"]
    current = tuple(reversed(library[-state.reveal_count:]))
    if current != tuple(identity.object_id for identity in state.looked):
        raise GameRuleError("The cast permission requires the original privately inspected library prefix")
    for identity in state.looked:
        card = host.state.cards[identity.object_id]
        if (card.ref != identity.ref or card.logical_object_id != identity.logical_object_id
                or state.actor not in card.known_to or not card.is_card_object or card.face_down):
            raise GameRuleError("The original inspected card is unavailable to its resolving controller")


def _option_pairs(host,actor,state):
    from ..carddb_characteristics import public_revealed_library_rules_names
    maximum = state.reveal_count
    if state.private_look:
        _require_original_private_prefix(host, state)
        maximum = current_attacking_power_maximum(host, actor)
    pairs=[]
    if state.matching_top:
        library = host.state.players[actor].zones["library"]
        if not library or library[-1] != state.looked[0].object_id:
            raise GameRuleError("The originally revealed library top changed")
    for identity in state.looked:
        card=host.state.cards.get(identity.object_id)
        if (card is None or card.zone!='library' or card.ref!=identity.ref
                or card.logical_object_id!=identity.logical_object_id):
            continue
        if card.owner!=actor:raise GameRuleError('Ripple cannot cast another player library card')
        record=host.card_record(card)
        if record is None:
            continue
        if state.matching_top:
            if (not card.is_card_object or card.face_down or not set(host.seats) <= set(card.known_to)):
                raise GameRuleError("The matching cast requires the original public reveal")
        elif state.casts_once:
            if not state.private_look and (
                not card.is_card_object or card.face_down or not set(host.seats) <= set(card.revealed_to)
            ):
                raise GameRuleError("The selected library choice needs the original publicly revealed card")
        elif not state.source.matches_names(tuple(sorted(set(public_revealed_library_rules_names(card, record))))):
            continue
        for method,face in offered_cast_methods(host,card):
            if state.matching_top:
                if method not in (None, "prototype"):
                    continue
                from ..selection.exile_cast import mana_value_of_cost

                view = selected_cast_card_view(host, card, face, method)
                cost = current_printed_cast_mana_cost(host, view, host.card_record(view))
                if mana_value_of_cost(cost, x_value=0) != state.source.mana_value:
                    continue
            elif state.casts_once:
                if method is not None or not _qualifies_mana_value(host, card, record, face, maximum):
                    continue
            elif method not in (None,'fuse'):
                continue
            offered=build_cast_offer(host,actor,card,cast_method=method,face_name=face,
                resolving_payment='free',resolving_origin='library')
            if offered.offer is None:continue
            offer=offered.offer.to_dict(include_fingerprint=False)
            for price in offer['cost_options']:
                canonical={**price,'face':offer.get('face'),'cast_method':method}
                fingerprint=discover_options_fingerprint(({'logical_object_id':card.logical_object_id,'price':canonical},))
                prefix = "revealed-library-cast" if state.casts_once else "ripple"
                public={**canonical,'id':f'{prefix}:{card.ref}:{fingerprint}','card':card.ref,
                    'label':f"{card.printed_name} — {price.get('label',offer['label'])}"}
                if state.matching_top and method == "prototype":
                    public["label"] += " (prototype)"
                pairs.append((public,canonical,card))
    return tuple(pairs)


def ripple_cast_options(host,*,item,actor,effect):
    if RIPPLE_STATE_FIELD not in effect:
        if uses_matching_top_cast(effect):
            snapshot = decode_matching_top_cast(effect, actor=actor, allow_symbolic=False)
            _require_matching_top_trigger(host, item, actor, snapshot)
        return ()
    raw={k:v for k,v in effect.items() if k!='_options_fingerprint'}
    state=RippleResolutionState.from_effect(raw,actor=actor)
    if item is None:raise GameRuleError('Ripple casting requires its resolving trigger')
    _live_item(host,actor,item.ref,state)
    if state.stage!='cast':return ()
    return tuple(public for public,_,_ in _option_pairs(host,actor,state))


def execute_ripple_cast(host,intent):
    item=_live_item(host,intent.actor,intent.stack_ref,intent.state)
    pairs=_option_pairs(host,intent.actor,intent.state)
    if discover_options_fingerprint(tuple(public for public,_,_ in pairs))!=intent.options_fingerprint:
        raise GameRuleError('Ripple casting choices changed before payment')
    response=thaw_value(intent.response);option_id=response.get('cost_option')
    matches=[(option,card) for public,option,card in pairs
        if option_id in (None,public['id']) and response.get('card',card.ref)==card.ref
        and response.get('face') in (None,option['face'])
        and response.get('cast_method') in (None,option['cast_method'])]
    if len(matches)!=1 or response.get('from','library')!='library':
        raise GameRuleError('Select one currently issued revealed-library spell and price')
    option,card=matches[0];original=card.logical_object_id
    response.update(card=card.ref,cost_option=option['id'],auto_pay=True)
    response['from']='library'
    for field in ('face','cast_method'):
        if option[field] is not None:response[field]=option[field]
    prefix = "revealed-library-cast" if intent.state.casts_once else "ripple"
    with host.transaction() if intent.state.matching_top else nullcontext():
        commit_resolving_cast(host,actor=intent.actor,response=response,origin='library',
            payment_id=f'{item.ref}:{prefix}:{original}',replacement_selections=intent.replacement_selections)
        current=host.state.cards[card.object_id]
        spell = next((value for value in host.state.stack
                      if value.kind == "spell" and value.card_object_id == current.object_id), None)
        if (current.zone!='stack' or current.controller!=intent.actor or current.logical_object_id==original
                or spell is None):
            raise StateInvariantError('Ripple created no actual spell from its revealed library card')
        if intent.state.matching_top:
            from ..selection.exile_cast import mana_value_of_cost

            cost = host._effective_card_data(current)["mana_cost"]
            if mana_value_of_cost(cost, x_value=int(spell.x_value or 0)) != intent.state.source.mana_value:
                raise StateInvariantError("The committed spell no longer matches the original opponent cast")
    return current.ref
