from __future__ import annotations

from collections.abc import Mapping
from ..banding_model import AttackBand, LEGENDARY_BANDING, band_member_ids, normalize_attack_bands
from ..errors import GameRuleError


def _legendary(host, card):
    data = host._effective_card_data(card)
    return "legendary" in host._type_parts(str(data.get("type_line") or ""))[2]


def banding_offer(host, candidates):
    cards = {row['id']: host._resolve_object(host.state.active_player, row['id'], zones={'battlefield'})
             for row in candidates}
    keywords = {ref: host._combat_keywords(card) for ref, card in cards.items()}
    ordinary = [ref for ref, abilities in keywords.items() if 'banding' in abilities]
    has_qualified = any(LEGENDARY_BANDING in abilities for abilities in keywords.values())
    legendary = {ref for ref, card in cards.items() if _legendary(host, card)} if has_qualified else set()
    qualified = [ref for ref, abilities in keywords.items() if ref in legendary and LEGENDARY_BANDING in abilities]
    eligible = [ref for ref in cards if ref in ordinary or ref in qualified]
    if not eligible:
        return None
    rows = [{'value': ref, 'options': [{'value': leader, 'label': leader} for leader in eligible
                                      if leader in ordinary or ref in legendary]} for ref in cards]
    return {'banding_attackers': eligible, 'maximum_without_banding': 1, 'same_defender': True, 'rows': rows,
            **({'legendary_band_leaders': qualified} if qualified else {})}


def prepare_attack_bands(host, chosen, raw):
    if raw is None:
        return ()
    if isinstance(raw, Mapping):
        groups = {}
        for member, leader in raw.items():
            if type(member) is not str or type(leader) is not str:
                raise GameRuleError('Band assignments require attacker references')
            groups.setdefault(leader, []).append(member)
        by_ref = {card.ref: card for card, _details in chosen}
        for leader, members in groups.items():
            if leader not in members or leader not in by_ref:
                raise GameRuleError('Each band leader must be a member with banding')
            card = by_ref[leader]
            keywords = host._combat_keywords(card)
            if 'banding' not in keywords and not (LEGENDARY_BANDING in keywords and _legendary(host, card)):
                raise GameRuleError('Each band leader must be a member with banding')
        raw = list(groups.values())
    if not isinstance(raw, (list, tuple)):
        raise GameRuleError('Attack bands must be arrays of attacker references')
    by_ref = {card.ref: (card, details) for card, details in chosen}
    used = set()
    result = []
    for group in raw:
        if not isinstance(group, (list, tuple)) or not group or any(type(ref) is not str for ref in group):
            raise GameRuleError('Each attack band requires current attacker references')
        if len(set(group)) != len(group) or used.intersection(group) or any(ref not in by_ref for ref in group):
            raise GameRuleError('Band members must be distinct declared attackers in only one band')
        cards = [by_ref[ref][0] for ref in group]
        keywords = [host._combat_keywords(card) for card in cards]
        banding = ['banding' in abilities for abilities in keywords]
        if not any(banding) or banding.count(False) > 1:
            if not any(LEGENDARY_BANDING in abilities for abilities in keywords):
                raise GameRuleError('Ordinary attack bands require banding and at most one member without banding')
            if not all(_legendary(host, card) for card in cards):
                raise GameRuleError('A legendary attack band requires every member to be legendary')
        if len({by_ref[ref][1]['target'] for ref in group}) != 1:
            raise GameRuleError('All members of an attack band must attack the same defender')
        result.append(AttackBand(tuple((card.object_id, card.logical_object_id) for card in cards)))
        used.update(group)
    return normalize_attack_bands(tuple(result))


def expanded_block_pairs(host, chosen):
    if not host.state.combat.attack_bands:
        return tuple(chosen)
    result = {}
    for blocker, attacker in chosen:
        for oid in band_member_ids(host.state.combat, host.state.cards, attacker.object_id):
            result[(blocker.object_id, oid)] = (blocker, host.state.cards[oid])
    return tuple(sorted(result.values(), key=lambda pair: (pair[1].ref, pair[0].ref,
        pair[1].object_id, pair[0].object_id)))
