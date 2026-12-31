"""Score visible emergencies, finishes and combat tricks before ordinary development."""
from __future__ import annotations

from .local_ai_clock import wide_finish
from .local_ai_dynamics import DESTROY, EXILE, LIFT, body_value, source, targets
from .local_ai_features import description
from .local_ai_forecast import visible_ops
from .local_ai_exchange import Unit, exchange
from .local_ai_observation import keywords, number, power
from .local_ai_scoring import COUNTERS, immediate_attack
from .local_ai_synergy import payoff_value
from .local_ai_survival import (damage_window, evasion, interrupt_pump, life_delta,
                                rescue, reserve_sacrifice, sacrifice_value)


def _danger(board):
    """Damage actually directed at this seat by visible stack objects."""
    hazards = {}
    for row in board.stack:
        actor = row.get("ctl")
        if actor == board.seat or actor not in board.players:
            continue
        effect = visible_ops(board.cards.get(row["id"], {}))
        amount = number(effect.get("damage_each_opponent")) + number(effect.get("lose_life_each_opponent"))
        if board.seat in row.get("targets", ()):
            amount += number(effect.get("damage")) + number(effect.get("lose_life"))
        if amount > 0:
            hazards[actor] = hazards.get(actor, 0) + amount
    return hazards


def _denial(board, refs, ops):
    """Can removing a sole target or stopping a spell rescue a visible line?"""
    for i, row in enumerate(board.stack):
        actor = row.get("ctl")
        if actor not in board.players or actor == board.seat:
            continue
        aimed = row.get("targets", ())
        counter = bool(COUNTERS.intersection(ops) and row["id"] in refs)
        displaced = len(aimed) == 1 and aimed[0] in refs and LIFT.intersection(ops)
        if not counter and not displaced:
            continue
        card = board.cards.get(row["id"], {})
        facts = description(card)
        gain = number(facts.get("controller_life"))
        if len(aimed) == 1 and board.controller.get(aimed[0]) == actor:
            gain += number(facts.get("life_to_target_controller")) * number(board.cards[aimed[0]].get("p"))
        if gain:
            pending = sum(number(visible_ops(board.cards.get(item["id"], {})).get("damage"))
                          for item in board.stack[i + 1:]
                          if actor in item.get("targets", ()) and item.get("ctl") == board.seat)
            if board.players[actor]["life"] <= pending < board.players[actor]["life"] + gain:
                return 315., "Stop life gain before pending lethal damage"
        if displaced and board.controller.get(aimed[0]) == board.seat:
            effect = visible_ops(card)
            victim = board.cards[aimed[0]]
            fatal = ("damage" in effect and 0 < number(victim.get("q"))
                     <= number(effect["damage"]) + number(victim.get("dmg")))
            if not victim.get("tok") and (fatal or (DESTROY | EXILE).intersection(effect)):
                return 12. + body_value(victim), "Return a threatened permanent before the spell resolves"
    return None


def _lethal_attack(board, victim, ref=None, change=0, keyword=None):
    """Check separate life, poison and per-commander clocks, with known blocks only."""
    combat = board.combat
    life = board.players[victim]
    total = poison = 0
    for attacker, seat in combat.get("atk", {}).items():
        if seat != victim or attacker not in board.cards:
            continue
        card = board.cards[attacker]
        if ref == attacker:
            card = {**card, "p": number(card.get("p")) + change}
            if keyword:
                card["k"] = (*card.get("k", ()), keyword)
        blockers = [Unit.read(board.cards[b]) for b in combat.get("blk", {}).get(attacker, ()) if b in board.cards]
        result = exchange(Unit.read(card), blockers)
        if "infect" in keywords(card):
            poison += result.damage
        else:
            total += result.damage
        total -= result.healed
        if card.get("cmd"):
            received = sum(r.get("amount", 0) for r in life.get("cmd_dmg", ())
                           if r.get("cid") in (card.get("cmd_id"), card.get("cid")))
            if result.damage + received >= 21:
                return True
    return total >= life["life"] or poison + life.get("poison", 0) >= 10


def _combat(board, card, refs, ops, facts):
    change = number(ops.get("modify_stats_until_end_of_turn"))
    keyword = facts.get("granted")
    if change <= 0 and keyword not in ("double strike", "trample", "infect", "first strike"):
        return None
    attacks = board.combat.get("atk", {})
    blocked = board.combat.get("blk", {})
    for ref in refs:
        if board.controller.get(ref) != board.seat or ref not in attacks:
            continue
        rival = attacks[ref]
        if rival not in board.players:
            continue
        if (board.turn.get("step") == "declare_attackers" and not blocked and "Instant" in card.get("t", "")
                and any("p" in c and not c.get("tap") for c in board.boards[rival])):
            return -3., "Wait to see how the defender blocks"
        if _lethal_attack(board, rival, ref, change, keyword) and not _lethal_attack(board, rival):
            return 309., "Turn an attack into lethal damage"
        fighter = board.cards[ref]
        guards = [Unit.read(board.cards[b]) for b in blocked.get(ref, ()) if b in board.cards]
        before = exchange(Unit.read(fighter), guards)
        pumped = {**fighter, "p": number(fighter.get("p")) + change,
                  "q": number(fighter.get("q")) + number(facts.get("toughness"), change),
                  "k": (*fighter.get("k", ()), *([keyword] if keyword else []))}
        after = exchange(Unit.read(pumped), guards)
        if before.lost > after.lost or before.killed < after.killed:
            return 26. + before.lost + after.killed, "Win a favorable combat exchange"
        if after.damage <= before.damage:
            return -2., "Keep a combat trick that changes no damage"
    return None


def tactical_value(board, candidate, ops):
    card = source(board, candidate)
    refs = targets(candidate)
    facts = description(card, candidate.action.get("ability"), candidate.choices.get("modes", ()))
    life = board.me["life"]
    sacrifice = candidate.choices.get("sacrifice_cards", ())
    if set(sacrifice).intersection(refs) and "damage_sacrifice" in facts:
        return -90., "Avoid spending the only target as a cost"
    if "pay_mana_value" in facts:
        paid = sum(number(board.cards.get(ref, {}).get("mv")) for ref in refs) * facts["pay_mana_value"]
        if paid >= life:
            return -90., "Avoid lethal life loss on resolution"
        if ("reanimate" in ops and len(refs) == 1 and not board.stack
                and len(board.players) == 2 and all(board.future_damage[s] < life - paid for s in board.players if s != board.seat)
                and wide_finish(board, board.cards.get(refs[0], {}))):
            return 55., "Bring back enough attackers to get past the visible blockers"
        recovery = max((body_value(board.cards.get(r, {})) +
                        payoff_value(board, board.cards.get(r, {}), spent=card.get("id"))
                        for r in refs), default=0)
        return 12. + recovery - paid * .6, "Recover a useful payoff at a survivable cost"
    hazards = _danger(board)
    incoming = sum(hazards.values())
    emergency = incoming >= life
    if board.stack:
        answer = _denial(board, refs, ops) or interrupt_pump(board, refs, ops)
        if answer is not None:
            return answer
    if candidate.kind == "activate" and facts.get("blockers_require"):
        return evasion(board, card, facts)
    gain = life_delta(board, candidate, refs, ops, facts)
    if gain > 0:
        survive = rescue(board, candidate, refs, ops, gain, incoming)
        if survive is not None:
            return survive
    if emergency and life + gain > incoming:
        sacrificed = sacrifice_value(board, candidate, refs, ops)
        return 330. + min(6, gain) * .25 - sacrificed, "Survive the damage already on the stack"
    hold = reserve_sacrifice(board, candidate, refs, ops, gain)
    if hold is not None:
        return hold
    damage = number(ops.get("damage")) + number(ops.get("lose_life"))
    for ref in refs:
        if ref not in board.players:
            continue
        player = board.players[ref]
        lethal = (damage >= player["life"] or
                  facts.get("target_draws") and number(ops.get("draw")) > player.get("lib_n", 999))
        if ref != board.seat and lethal:
            attackers = immediate_attack(board)
            # A player leaving takes objects they own out of the game, including
            # a creature controlled and currently attacking under another seat.
            saving_block = (sum(attackers.values()) >= life
                            and sum(n for r, n in attackers.items() if board.controller.get(r) != ref
                                    and board.cards.get(r, {}).get("owner") != ref) < life)
            saves = (emergency and incoming - hazards.get(ref, 0) < life) or saving_block
            if saves or len(board.players) == 2:
                return 350., "Remove the source of lethal damage" if saves else "Finish the duel"
            if emergency:
                return 14., "A different opponent still threatens lethal damage"
            return 210., "Take an available elimination"
        if facts.get("target_draws"):
            if lethal or ref != board.seat:
                return -6., "Avoid giving away a fresh hand or lethal life payment"
            return 12. + 3 * number(ops.get("draw")), "Refill our hand at an affordable life cost"
    if "damage_sacrifice" in facts and sacrifice:
        if any(ref in board.players for ref in refs) and not emergency:
            return -6., "Preserve the creature until it can finish the game"
    if board.combat.get("atk"):
        return damage_window(board, refs, ops) or _combat(board, card, refs, ops, facts)
    return None
