from __future__ import annotations

"""Choose current controlled creatures and commit their untap after mana."""

from .model import ActivationProposalError
from ..selected_untap_price import selected_untap_choice
from ..untap_permissions import untap_is_permitted
from ...tap_state import STUN_COUNTER_NAME, set_permanent_tapped, untap_permanents_as_cost


def _can_pay_untap(host, actor, card):
    if card is None or card.zone != "battlefield" or card.controller != actor or card.phased_out:
        return False
    effective = host._effective_card_data(card)
    types, _, _ = host._type_parts(str(effective.get("type_line") or ""))
    return "creature" in types and untap_is_permitted(host, card)


def source_tap_can_follow_untap(host, actor, source, ability):
    return (selected_untap_choice(ability) is not None and _can_pay_untap(host, actor, source)
            and not source.counters.get(STUN_COUNTER_NAME, 0))


def selected_untap_candidates(host, actor, source):
    from ...mana_source_discovery import available_mana_sources

    possible_taps = {
        provider.object_id for provider in available_mana_sources(host, actor, include_unspendable=True)
        if any(mode.tap_source and not mode.consumes_source for mode in provider.modes)
    }
    result = []
    for object_id in host.state.players[actor].zones["battlefield"]:
        card = host.state.cards[object_id]
        if (_can_pay_untap(host, actor, card)
                and (card.tapped or card is source or object_id in possible_taps)
                and not (card is source and card.tapped and card.counters.get(STUN_COUNTER_NAME, 0))):
            result.append(card.ref)
    return tuple(result)


def announce_selected_untaps(host, actor, source, choice, response):
    first = response.get("cost_cards")
    second = response.get("cost_objects")
    refs = second if second is not None else first
    if (not isinstance(refs, (tuple, list)) or len(refs) != choice.count
            or any(type(ref) is not str or not ref for ref in refs) or len(set(refs)) != len(refs)
            or first is not None and second is not None and (not isinstance(first, (tuple, list))
                                                            or tuple(first) != tuple(second))):
        raise ActivationProposalError("Choose the exact number of distinct creature cost objects")
    owned = {host.state.cards[object_id].ref: host.state.cards[object_id]
             for object_id in host.state.players[actor].zones["battlefield"]}
    cards = tuple(owned.get(ref) for ref in refs)
    if any(not _can_pay_untap(host, actor, card) for card in cards):
        raise ActivationProposalError("Creature costs require current controlled creatures")
    if source.tapped and source not in cards:
        raise ActivationProposalError("A tapped activation source must also pay a legal selected untap")
    return tuple((card.object_id, card.logical_object_id) for card in cards)


def selected_untap_source_reservation(source, selections):
    if any(object_id == source.object_id for object_id, _ in selections):
        return {"preserve_source_id": source.object_id}
    return {"exclude_sources": {source.object_id}}


def pay_selected_untaps(host, actor, source, ability, selections, *, source_incarnation):
    cards = tuple(host.state.cards.get(object_id) for object_id, _ in selections)
    if any(not _can_pay_untap(host, actor, card) or card.logical_object_id != incarnation
           for card, (_, incarnation) in zip(cards, selections, strict=True)):
        raise ActivationProposalError("An announced creature cost is no longer present")
    if (source.zone != "battlefield" or source.controller != actor or source.phased_out
            or source.logical_object_id != source_incarnation):
        raise ActivationProposalError("The original activation source is unavailable for its tap cost")
    source_must_tap_first = source in cards and not source.tapped
    if any(not card.tapped for card in cards if not (card is source and source_must_tap_first)):
        raise ActivationProposalError("Creature costs must be tapped after paying mana")
    if source.tapped and (source not in cards or source.counters.get(STUN_COUNTER_NAME, 0)):
        raise ActivationProposalError("The original source cannot become ready to pay its tap cost")

    reason = f"{ability.ability_id} activation cost"
    if source_must_tap_first:
        set_permanent_tapped(host, source.ref, actor=actor, tapped=True, reason=reason, log=False)
    if any(not _can_pay_untap(host, actor, card) for card in cards):
        raise ActivationProposalError("A creature became unavailable during activation payment")
    untap_permanents_as_cost(host, cards, actor=actor, reason=reason)
    if not source_must_tap_first:
        if source.tapped or source.zone != "battlefield" or source.controller != actor:
            raise ActivationProposalError("The source cannot pay its tap cost after the selected untaps")
        set_permanent_tapped(host, source.ref, actor=actor, tapped=True, reason=reason, log=False)
    return [card.object_id for card in cards]
