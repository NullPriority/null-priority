"""Current advertised {3} companion special action over one setup-bound card."""
from collections.abc import Mapping
from dataclasses import replace
from ..errors import GameRuleError
from ..mana_undo import clear_mana_undo_stack
from ..rules.action_proposals import ActionOffer, freeze_json
from .activated_companion import CAPABILITY, REQUIREMENTS, ROLE_ACTION, ROLE_FIELD, runtime_dependencies


def _role(host,seat):
    if seat not in host.state.players:return None
    raw=host.state.players[seat].stats.get(ROLE_FIELD)
    fields={'schema_version','object_id','ref','outside_identity','program_key','used'}
    if (not isinstance(raw,Mapping) or set(raw)!=fields or type(raw.get('schema_version')) is not int
            or raw['schema_version']!=1 or type(raw.get('used')) is not bool
            or any(type(raw.get(key)) is not str or not raw[key] for key in fields-{'schema_version','used'})):
        return None
    return raw


def _is_dungeon_record(record) -> bool:
    if not isinstance(getattr(record, "type_line", None), str):
        return False
    from ..characteristic_evaluation import type_parts

    return (
        getattr(record, "layout", None) == "dungeon"
        or any("dungeon" in type_parts(line.partition("—")[0])[0] for line in record.type_line.split("//"))
        or any("dungeon" in type_parts((face.get("type_line") or "").partition("—")[0])[0] for face in (getattr(record, "faces", None) or ()))
    )


def paid_companion_entry(host, card, destination):
    """The action marks exactly this outside incarnation used after successful payment."""
    role = _role(host, card.owner)
    if not (role and role["used"] and destination == "hand" and card.owner == card.controller
            and role["object_id"] == card.object_id and role["outside_identity"] == card.logical_object_id
            and role["ref"] == card.ref):
        return False
    # CR 309.2d: only venturing into the dungeon can bring a dungeon card into the game.
    card_db = getattr(host, "card_db", None)
    if card_db is not None and _is_dungeon_record(card_db.by_oracle_id(card.oracle_id)):
        return False
    return True


def _current_card_and_program(host,seat):
    role=_role(host,seat)
    if role is None or role['used']:return None
    card=host.state.cards.get(role['object_id']);program=host.semantics.get(role['program_key'])
    if (card is None or card.ref!=role['ref'] or card.logical_object_id!=role['outside_identity']
            or card.owner!=seat or card.controller!=seat or card.zone!='outside' or not card.is_card_object
            or program is None
            or program.oracle_id!=card.oracle_id or not host.semantic_program_is_current_trusted(program)):
        return None
    try:required=runtime_dependencies(program)
    except (TypeError,ValueError,KeyError):return None
    if CAPABILITY not in required or not set(required)<=set(program.capability_dependencies):return None
    from .commander_companion_roles import companion_available_by_name
    if not companion_available_by_name(host, seat, card):
        return None
    card_db = getattr(host, "card_db", None)
    if card_db is not None and _is_dungeon_record(card_db.by_oracle_id(card.oracle_id)):
        return None

    return card,program


def _current_offer(host,seat):
    try:
        host._check_priority(seat)
    except GameRuleError:
        return None
    if (seat not in host.active_seats or host.state.active_player!=seat
            or (host.state.phase,host.state.step) not in {('precombat_main','main'),('postcombat_main','main')}
            or host.state.stack or _role(host,seat) is None
            or not host._cost_is_affordable(seat,REQUIREMENTS,spend_context=None)):
        return None
    selected = _current_card_and_program(host,seat)
    if selected is None:
        return None
    card, _ = selected
    offer = ActionOffer(action_id=f'{ROLE_ACTION}:{card.ref}',action=ROLE_ACTION,seat=seat,
        label=f'Put companion {card.printed_name} into your hand — {{3}}',expiry_revision=host.state.revision,
        payload=freeze_json({'kind':ROLE_ACTION,'card':card.ref,
                             'requirements':dict(REQUIREMENTS),'auto_pay':True}))


    return offer, card


def companion_action_offer(host,seat):
    selected = _current_offer(host, seat)
    return selected[0] if selected is not None else None


def commit_companion_action(host,*,seat,response):
    selected = _current_offer(host, seat)
    if selected is None:raise GameRuleError('The companion action is not currently legal')
    offer, card = selected
    if response.get('card')!=card.ref:
        raise GameRuleError('Companion action changed its original card')
    supplied=response.get('proposal_fingerprint')
    if supplied is not None:
        expiry=response.get('expiry_revision',offer.expiry_revision)
        if (type(expiry) is not int or host.state.revision not in {expiry,expiry+1}
                or str(supplied)!=replace(offer,expiry_revision=expiry).fingerprint):
            raise GameRuleError('The advertised companion action is stale')
    if '_mana_replacement_selections' not in response:
        journal={}
    else:
        journal=response['_mana_replacement_selections']
        if not isinstance(journal,Mapping):raise GameRuleError('Companion replacement journal is malformed')
    from ..mana_mode_effects import mana_damage_event_belongs_to_payment, mana_result_event_belongs_to_payment
    from .mana_life_result import mana_life_event_belongs_to_payment
    from .mana_point_result import mana_counter_event_belongs_to_payment
    payment_id=response.get('_mana_payment_id')
    has_payment=type(payment_id) is str and bool(payment_id)
    rows=[]
    for key,value in journal.items():
        if type(key) is not str:
            raise GameRuleError('Companion replacement journal is malformed')
        if key.startswith('zone.change:'):
            parts=key.split(':')
            if (len(parts)!=4 or not (parts[1].isascii() and parts[1].isdigit())
                    or not (parts[2].isascii() and parts[2].isdigit())
                    or parts[3]!=card.ref or not isinstance(value,(tuple,list))):
                raise GameRuleError('Companion movement replacement journal is malformed')
            rows.append(value)
        elif not (has_payment and (
                mana_result_event_belongs_to_payment(key,payment_id)
                or mana_life_event_belongs_to_payment(key,payment_id)
                or mana_counter_event_belongs_to_payment(key,payment_id)
                or mana_damage_event_belongs_to_payment(key,payment_id))):
            raise GameRuleError('Companion replacement journal contains an unexpected event')
    if len(rows)>1:
        raise GameRuleError('Companion movement replacement journal is malformed')
    clear_mana_undo_stack(host.state.players[seat].stats)
    paid=host._pay_for_cost(seat,REQUIREMENTS,response,spend_context=None)
    host.state.players[seat].stats[ROLE_FIELD]={**dict(_role(host,seat)),'used':True}
    host.move_card(card.object_id,'hand',reason='Companion special action',semantic_events=True,
                   replacement_selections=tuple(rows[0]) if rows else ())
    host._log(seat,'companion.to_hand',f'{seat} used the companion special action.',
        {'card':card.ref,'destination':card.zone,'requirements':dict(REQUIREMENTS),
         'payment':{key:value for key,value in paid.spent.items() if value},
         'mana_sources':[value.get('source_ref') or value.get('source') for value in paid.activations]},
        importance=2,changed_objects=[card.object_id],changed_players=[seat])
    host.turn_priority.complete_special_action(seat)
