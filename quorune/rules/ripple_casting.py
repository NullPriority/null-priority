"""Current revealed-library casting through canonical offer and payment owners."""
from collections.abc import Mapping

from ..discover_model import discover_options_fingerprint
from ..errors import GameRuleError,StateInvariantError
from ..replacement.immutable import thaw_value
from ..ripple_model import RippleSpec
from .ripple import RIPPLE_FIELD,RIPPLE_CAST_CONTEXT,ripple_program_dependencies
from .ripple_resolution_model import RIPPLE_STATE_FIELD,RippleResolutionState
from .casting.face_queries import current_printed_cast_mana_cost, prospective_cast_card
from .option_pairs_common import fingerprinted_cast_option_pairs
from .revealed_library_cast import (
    ATTACK_POWER_LOOK_EVENT, MANA_VALUE_CAST_CONTEXT, MANA_VALUE_CAST_FIELD,
    ODD_CAST_DEPENDENCIES, uses_odd_library_cast, uses_attacking_power_library_look, uses_energy_library_look,
)
from .resolving_cast_payments import commit_resolving_cast


def _source_attack_matches(item, actor):
    from ..attack_transition_model import AttackTransitionEvent

    if (item.context.get("event") != "creature.attacks" or item.targets
            or item.context.get("currently_resolving") is not True
            or MANA_VALUE_CAST_CONTEXT in item.context or RIPPLE_CAST_CONTEXT in item.context):
        return False
    # A stack copy can keep the trigger's original kind. CR 707.10 preserves
    # the declaration, but the copy resolves for its own controller.
    parent = item.context.get("copied_from_stack")
    copied = item.kind == "triggered_ability_copy" or "copied_from_stack" in item.context
    if copied and (type(parent) is not str or not parent.strip() or parent == item.ref):
        return False
    attack = AttackTransitionEvent.from_dict(item.context.get("attack_transition"))
    source = next((row for row in attack.participants if row.object_id == item.source_object_id), None)
    return (source is not None and source.reference == item.context.get("card")
            and attack.transition_id == item.context.get("event_id")
            and source.controller == item.context.get("controller")
            and item.controller == actor and (copied or source.controller == actor)
            and any(row.attacker_object_id == source.object_id for row in attack.assignments))


def _live_item(host,actor,stack_ref,state):
    # A copied trigger can share cast facts with its siblings, never its stack identity.
    matches = [i for i in host.state.stack if i.ref == stack_ref]
    if len(matches) != 1:
        raise GameRuleError("The revealed-library cast requires one resolving stack identity")
    item, = matches
    context_field = MANA_VALUE_CAST_CONTEXT if state.casts_once else RIPPLE_CAST_CONTEXT
    kinds = ({"activated_ability", "activated_ability_copy"} if state.energy_look else
             {"triggered_ability", "triggered_ability_copy"} if state.odd_cast or state.private_look or not state.casts_once else {"triggered_ability"})
    if (actor not in host.active_seats or item.controller != actor
            or item.kind not in kinds
            or not item.context.get('currently_resolving')
            or state.stack_ref != stack_ref or state.actor != actor
            or (not state.private_look and not state.odd_cast and item.context.get(context_field) != state.source.to_dict())):
        raise GameRuleError("The revealed-library cast lost its original trigger or cast facts")
    program = host.semantics.get(item.semantic_key)
    if program is None or not host.semantic_program_is_current_trusted(program) or not ripple_program_dependencies(program):
        raise GameRuleError("The revealed-library cast permission is no longer current and trusted")
    effect, = program.effects
    if state.odd_cast:
        reveal = item.context.get("retained_public_top")
        correct_scope = (uses_odd_library_cast(effect)
                         and isinstance(reveal, Mapping) and reveal.get("actor") == actor
                         and reveal.get("ref") == state.looked[0].ref
                         and set(ODD_CAST_DEPENDENCIES) <= set(program.capability_dependencies)
                         and _source_attack_matches(item, actor))
    elif state.energy_look:
        correct_scope = uses_energy_library_look(effect)
    elif state.private_look:
        correct_scope = (uses_attacking_power_library_look(effect)
                         and item.context.get("event") == ATTACK_POWER_LOOK_EVENT)
    elif state.casts_once:
        correct_scope = MANA_VALUE_CAST_FIELD in effect and "cast_snapshot" in effect
    else:
        correct_scope = RIPPLE_FIELD in effect and RippleSpec.from_dict(effect[RIPPLE_FIELD]) == state.spec
    if not correct_scope:
        raise GameRuleError("The revealed-library cast changed its original instruction")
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


def _odd_library_card_qualifies(host, state):
    identity, = state.looked
    library = host.state.players[state.actor].zones["library"]
    card = host.state.cards.get(identity.object_id)
    if (not library or library[-1] != identity.object_id or card is None or card.zone != "library"
            or card.owner != state.actor or card.ref != identity.ref
            or card.logical_object_id != identity.logical_object_id or not card.is_card_object
            or card.face_down or not set(host.seats) <= set(card.revealed_to)
            or not set(host.seats) <= set(card.known_to) or host.card_record(card) is None):
        raise GameRuleError("The original publicly revealed top card is unavailable")
    # Check the combined split card or front face in the library before
    # proposing any spell face. X has its non-stack value here.
    value = host._effective_card_data(card).get("mana_value")
    if type(value) not in (int, float) or value < 0 or (type(value) is float and not value.is_integer()):
        raise GameRuleError("The revealed card needs a known integral mana value")
    return value % 2 == 1


def _option_pairs(host,actor,state):
    from ..carddb_characteristics import public_revealed_library_rules_names
    if state.odd_cast and not _odd_library_card_qualifies(host, state):
        return ()
    maximum = state.reveal_count
    if state.private_look:
        _require_original_private_prefix(host, state)
        if not state.energy_look:
            maximum = current_attacking_power_maximum(host, actor)
    pairs=[]
    for identity in state.looked:
        card=host.state.cards.get(identity.object_id)
        if (card is None or card.zone!='library' or card.ref!=identity.ref
                or card.logical_object_id!=identity.logical_object_id):
            continue
        if card.owner!=actor:raise GameRuleError('Ripple cannot cast another player library card')
        record=host.card_record(card)
        if record is None:
            continue
        if state.casts_once:
            if not state.private_look and (
                not card.is_card_object or card.face_down or not set(host.seats) <= set(card.revealed_to)
            ):
                raise GameRuleError("The selected library choice needs the original publicly revealed card")
        elif not state.source.matches_names(tuple(sorted(set(public_revealed_library_rules_names(card, record))))):
            continue
        pairs.extend(fingerprinted_cast_option_pairs(
            host, actor, card, origin="library",
            id_prefix="revealed-library-cast" if state.casts_once else "ripple",
            method_filter=(
                (lambda method, face, _card=card, _record=record: method is None and (
                    state.odd_cast or state.energy_look or _qualifies_mana_value(host, _card, _record, face, maximum)
                ))
                if state.casts_once
                else (lambda method, _face: method in (None, "fuse"))
            ),
            include_card_ref_in_id=True, label_from_offer=False,
        ))
    return tuple(pairs)


def ripple_cast_options(host,*,item,actor,effect):
    if RIPPLE_STATE_FIELD not in effect:return ()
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
    if intent.state.odd_cast and (not isinstance(option_id, str)
                                  or response.get("auto_pay", True) is not True
                                  or response.get("pay", "auto") != "auto"
                                  or type(response.get("x", 0)) is not int or response.get("x", 0) != 0):
        raise GameRuleError("Choose the issued revealed spell and price with X equal to zero")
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
    commit_resolving_cast(host,actor=intent.actor,response=response,origin='library',
        payment_id=f'{item.ref}:{prefix}:{original}',replacement_selections=intent.replacement_selections)
    current=host.state.cards[card.object_id]
    if (current.zone!='stack' or current.controller!=intent.actor or current.logical_object_id==original
            or not any(i.kind=='spell' and i.card_object_id==current.object_id for i in host.state.stack)):
        raise StateInvariantError('Ripple created no actual spell from its revealed library card')
    return current.ref
