from __future__ import annotations

from collections.abc import Mapping
from ..banding_model import AttackBand, BandEligibility, LEGENDARY_BANDING, band_member_ids, normalize_attack_bands
from ..errors import GameRuleError


def _eligibility(host, cards) -> dict[str, BandEligibility]:
    keywords = {ref: host._combat_keywords(card) for ref, card in cards.items()}
    check_types = any(BandEligibility.requires_characteristics(keys) for keys in keywords.values())
    members = {}
    for ref, card in cards.items():
        colors = subtypes = supertypes = ()
        if check_types:
            data = host._effective_card_data(card)
            _, subtypes, supertypes = host._type_parts(str(data.get("type_line") or ""))
            colors = data.get("colors") or ()
        members[ref] = BandEligibility.current(
            keywords[ref], legendary="legendary" in supertypes,
            colors=colors, subtypes=subtypes,
        )
    return members


def banding_offer(host, candidates):
    cards = {row['id']: host._resolve_object(host.state.active_player, row['id'], zones={'battlefield'})
             for row in candidates}
    facts = _eligibility(host, cards)
    qualified = [ref for ref, member in facts.items() if LEGENDARY_BANDING in member.leads]
    eligible = [ref for ref, member in facts.items() if member.can_lead]
    if not eligible:
        return None
    rows = [{'value': ref, 'options': [{'value': leader, 'label': leader} for leader in eligible
                                      if facts[leader].may_lead(facts[ref])]} for ref in cards]
    return {'banding_attackers': eligible, 'maximum_without_banding': 1, 'same_defender': True, 'rows': rows,
            **({'legendary_band_leaders': qualified} if qualified else {})}


def prepare_attack_bands(host, chosen, raw):
    if raw is None:
        return ()
    by_ref = {card.ref: (card, details) for card, details in chosen}
    leaders = {}
    if isinstance(raw, Mapping):
        groups = {}
        for member, leader in raw.items():
            if type(member) is not str or type(leader) is not str:
                raise GameRuleError('Band assignments require attacker references')
            groups.setdefault(leader, []).append(member)
        for leader, members in groups.items():
            if leader not in members or leader not in by_ref:
                raise GameRuleError('Each band leader must be a member with banding')
            leaders[members[0]] = leader
        raw = list(groups.values())
    if not isinstance(raw, (list, tuple)):
        raise GameRuleError('Attack bands must be arrays of attacker references')
    used = set()
    result = []
    for group in raw:
        if not isinstance(group, (list, tuple)) or not group or any(type(ref) is not str for ref in group):
            raise GameRuleError('Each attack band requires current attacker references')
        if len(set(group)) != len(group) or used.intersection(group) or any(ref not in by_ref for ref in group):
            raise GameRuleError('Band members must be distinct declared attackers in only one band')
        cards = [by_ref[ref][0] for ref in group]
        facts = _eligibility(host, {card.ref: card for card in cards})
        members = tuple(facts.values())
        # The mapping is a grouping shortcut. Preserve recorded declarations
        # where another qualified member supplies the group's common quality.
        if leaders:
            selected = facts[leaders[group[0]]]
            if not selected.can_lead:
                raise GameRuleError('Each band leader must be a member with banding')
        if not any(leader.may_lead_group(members) for leader in members):
            raise GameRuleError('Band requires an ordinary leader and at most one nonbander, '
                                'or a qualified leader matching every member')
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
