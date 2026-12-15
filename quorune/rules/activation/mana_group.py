"""Activate exact, equivalent tap-for-mana offers as one priority command."""

from collections.abc import Mapping, Sequence
from copy import deepcopy

from ...characteristic_read_frames import characteristic_read_frame
from ...errors import GameRuleError
from ...replacement.ordering import ReplacementChoiceRequired

GROUP_REFS = "mana_group_refs"


def is_plain_tap_offer(offer: Mapping) -> bool:
    return (
        offer.get("action") == "activate"
        and offer.get("from") == "battlefield"
        and offer.get("mana_ability") is True
        and offer.get("cost_summary") == {"tap": 1}
        and not any(offer.get(field) for field in ("choice_schema", "cost_options", "target_schema"))
    )


def fixed_output(host, seat, card, offer: Mapping):
    if (
        card is None or card.zone != "battlefield" or card.controller != seat
        or card.tapped or card.phased_out or card.face_down or card.is_commander
        or card.attached_to or card.attachments or card.attacking or card.blocking
        or not is_plain_tap_offer(offer)
    ):
        return None
    ability = next((row for row in host._activated_abilities(card) if row.ability_id == offer.get("ability")), None)
    if (
        ability is None or not ability.tap_source or not ability.mana_ability
        or len(ability.fixed_mana_outputs) != 1
        or ability.dynamic_mana_output or ability.color_set_mana_output
        or ability.mana_spend_restriction or ability.fixed_mana_result
        or ability.activation_limit
    ):
        return None
    return ability.fixed_mana_outputs[0]


def _source_profile(card):
    return (
        card.oracle_id, card.printing, card.owner, card.active_face, card.object_kind,
        card.counters, card.marked_damage, card.temporary_keywords, card.annotations,
        card.regeneration_shields, card.goaded_by, card.suspected_at, card.monstrous_value,
        card.renowned, card.harnessed, card.class_level, card.unearthed, card.permanent_composition,
    )


def commit_mana_group(host, decision, seat: str, response: Mapping) -> None:
    refs = response.get(GROUP_REFS)
    if (
        not isinstance(refs, list) or len(refs) < 2
        or any(type(ref) is not str or not ref for ref in refs)
        or len(set(refs)) != len(refs) or refs[0] != response.get("source")
    ):
        raise GameRuleError("Choose distinct sources from the current mana group.")
    ability = response.get("ability")
    legal = decision.payload_by_actor.get(seat, {}).get("legal", {})
    offers_by_ref = {
        row["source"]: row for row in legal.get("actions", ())
        if row.get("ability") == ability and is_plain_tap_offer(row)
    }
    sources = {card.ref: card for card in host.state.cards.values() if card.zone == "battlefield"}
    if any(ref not in sources or ref not in offers_by_ref for ref in refs):
        raise GameRuleError("A chosen source was not offered for this mana ability.")
    first = sources[refs[0]]
    signature = deepcopy(_source_profile(first))
    with host.transaction():
        with characteristic_read_frame(host):
            output = fixed_output(host, seat, first, offers_by_ref[first.ref])
        if output is None:
            raise GameRuleError("This mana ability must be activated individually.")
        previous_stack = tuple(item.ref for item in host.state.stack)
        for ref in refs:
            card = sources[ref]
            with characteristic_read_frame(host):
                if (
                    _source_profile(card) != signature
                    or fixed_output(host, seat, card, offers_by_ref[ref]) != output
                ):
                    raise GameRuleError("The selected sources no longer have equivalent mana abilities.")
            try:
                host._activate(seat, {"source": ref, "ability": ability, "from": "battlefield"})
            except ReplacementChoiceRequired as exc:
                raise GameRuleError("A chosen source needs a mana choice. Activate it individually.") from exc
            if host.state.pending_decision is not None or tuple(item.ref for item in host.state.stack) != previous_stack:
                raise GameRuleError("The group was interrupted. Activate its sources individually.")


def annotate_mana_offers(host, seat: str, actions: Sequence[dict]) -> None:
    """Decorate the authorized pilot's wire actions without changing the rules catalog."""
    offers = [offer for offer in actions if is_plain_tap_offer(offer) and not offer.get("form")]
    if len(offers) < 2:
        return
    cards = {card.ref: card for card in host.state.cards.values() if card.zone == "battlefield"}
    candidates = {}
    for offer in offers:
        card = cards.get(offer.get("source"))
        if card is not None:
            candidates.setdefault((card.oracle_id, offer.get("ability")), []).append((card, offer))
    for rows in candidates.values():
        if len(rows) < 2:
            continue
        payable = [(card, offer) for card, offer in rows if fixed_output(host, seat, card, offer) is not None]
        if len(payable) >= 2:
            for _, offer in payable:
                offer["bulk_mana"] = True
