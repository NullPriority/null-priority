"""Read current declaration membership; delegate occurrences to APNAP trigger owners."""
from ..unblocked_attacker_model import (
    CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION,
    UNBLOCKED_ATTACKER_EVENT,
    UNBLOCKED_ATTACKER_CAPABILITY,
    UNBLOCKED_PLAYER_ATTACK_EVENT,
    UnblockedAttackerOccurrence,
    unblocked_attacker_event_version,
    unblocked_defender_poison_effect,
)


def unblocked_attacker_occurrences(host):
    if unblocked_attacker_event_version(getattr(host.state,'unblocked_attacker_event_version',None)) is None:return ()
    combat=host.state.combat
    if not combat.blockers_declared:raise ValueError('Unblocked occurrences require completed blocker declarations')
    rows=[]
    for object_id,target in combat.attackers.items():
        if object_id in combat.blockers:continue
        card=host.state.cards.get(object_id)
        if card is None or card.zone!='battlefield' or card.phased_out:continue
        if 'creature'not in host._type_parts(str(host._effective_card_data(card).get('type_line')or''))[0]:continue
        defender=host._defending_player_for_attacker(object_id,target)
        if defender not in host.active_seats:continue
        rows.append(UnblockedAttackerOccurrence(
            card.ref, card.object_id, card.logical_object_id, card.controller, defender,
            target_is_player=(target == defender),
        ))
    return tuple(sorted(rows,key=lambda r:(r.reference,r.logical_object_id)))


def unblocked_player_attack_pairs(rows, attack_targets):
    """Group unblocked attackers by controller and actual player recipient."""
    return tuple(sorted({
        (row.controller, row.defending_player)
        for row in rows
        if row.controller != row.defending_player
        and attack_targets.get(row.object_id) == row.defending_player
    }))


def unblocked_attacker_trigger_items(host,*,rows=None):
    if rows is None:rows=unblocked_attacker_occurrences(host)
    if not rows:return [],()
    sources=tuple(host._semantic_event_sources(zones={'battlefield'}));items=[];refs=[]
    for row in rows:refs.extend(host._dispatch_semantic_event(UNBLOCKED_ATTACKER_EVENT,row.semantic_context(),sources=sources,trigger_batch=items))
    if host.state.unblocked_attacker_event_version == CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION:
        for attacker, defender in unblocked_player_attack_pairs(rows, host.state.combat.attackers):
            refs.extend(host._dispatch_semantic_event(
                UNBLOCKED_PLAYER_ATTACK_EVENT, {"attacking_player": attacker, "defender": defender},
                sources=sources, trigger_batch=items,
            ))
    return items,tuple(refs)


def unblocked_attacker_runtime_dependencies(program):
    from .event_subscriptions import FixedEventSubscriptionSet
    subscriptions=FixedEventSubscriptionSet.from_condition(program.event_condition)
    events={s.event.removesuffix('.self') for s in subscriptions.subscriptions} if subscriptions else {program.event.removesuffix('.self')}
    if UNBLOCKED_PLAYER_ATTACK_EVENT in events:
        from .event_player_result_shapes import unblocked_source_control_program_capabilities

        required = unblocked_source_control_program_capabilities(program)
        if not required:
            raise ValueError("Unblocked player combat requires its complete player result and original source")
        return required
    if UNBLOCKED_ATTACKER_EVENT in events:
        from ..unblocked_attacker_model import (
            UNBLOCKED_LIFE_ONE_NO_DAMAGE_CAPABILITIES,
            unblocked_defender_life_one_no_damage_effects,
        )
        if tuple(program.effects) == unblocked_defender_life_one_no_damage_effects():
            return UNBLOCKED_LIFE_ONE_NO_DAMAGE_CAPABILITIES
        return (UNBLOCKED_ATTACKER_CAPABILITY,)
    return ()



def unblocked_poison_recipient_has_left(host, item, raw_effect, effect):
    # Check the exact intrinsic result against its sealed defending player.
    if (item.kind != "triggered_ability" or item.context.get("event") != UNBLOCKED_ATTACKER_EVENT
            or type(raw_effect.get("amount")) is not int
            or raw_effect != unblocked_defender_poison_effect()):
        return False
    defender = item.context.get("defending_player")
    if not isinstance(defender, str) or effect.get("target") != defender:
        return False
    player = host.state.players.get(defender)
    return player is not None and not player.in_game
