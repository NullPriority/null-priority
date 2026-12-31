"""One return attack from known resources. Never sample an opposing hand or future draw."""
from __future__ import annotations

from .local_ai_dynamics import DESTROY, EXILE, LIFT
from .local_ai_intent import facts, mana_source
from .local_ai_exchange import on_attack
from .local_ai_observation import keywords, number, power
from .local_ai_outlook import _grant, _hits


def _attackers(board, enemy, excluded):
    return [c for c in board.boards[enemy] if c.get("id") not in excluded and "p" in c
            and "defender" not in keywords(c) and not any(
                row.get("match") == "can't attack or block" and row.get("duration") != "until_end_of_turn"
                for row in (c.get("display_v1") or {}).get("changes", ()))]


def _unattached(gear, card):
    if gear.get("at") != card.get("id"):
        return card
    annotations = list(facts(gear))
    p = sum(number(n.get("add_power")) for n in annotations)
    q = sum(number(n.get("add_toughness")) for n in annotations)
    grants = {k for n in annotations for k in n.get("adds", ())}
    return {**card, "k": tuple(keywords(card) - grants),
            "p": number(card.get("p")) - p, "q": number(card.get("q")) - q}


def _repriced_attack(board, enemy, guards, excluded):
    """Try no investment, then up to two affordable equips on three plausible carriers."""
    attack = _attackers(board, enemy, excluded)
    if not attack:
        return False, 0
    for gear in board.boards[enemy]:
        if gear["id"] in excluded and gear.get("at"):
            attack = [_unattached(gear, body) for body in attack]
    best = _hits(board, board.seat, on_attack(attack), guards)
    if best[0]:
        return best
    mana = sum("Land" in c.get("t", "") or mana_source(c) for c in board.boards[enemy] if c["id"] not in excluded)
    adjustment = sum(number(n.get("equip_adjustment")) for source in board.boards[enemy]
                     if source["id"] not in excluded for n in facts(source))
    gear_options = []
    for gear in board.boards[enemy]:
        if gear["id"] in excluded or gear.get("at") or "Equipment" not in gear.get("t", ""):
            continue
        cheapest = min((t["equip"] + max(-number(t.get("equip_generic")), adjustment)
                        for t in facts(gear) if "equip" in t), default=99)
        if cheapest <= mana:
            gear_options.append(gear)
    for gear in gear_options[:2]:
        for body in sorted(attack, key=power, reverse=True)[:3]:
            if "shroud" in keywords(body):
                continue
            changed = [_grant(c, gear, mana, board.boards[enemy]) if body["id"] == c["id"] else c for c in attack]
            best = max(best, _hits(board, board.seat, on_attack(changed), guards))
            if best[0]:
                return best
    return best


def next_attack(board, *, excluded=frozenset(), new_guard=None):
    key = frozenset(excluded), new_guard.get("id") if new_guard else None
    if not hasattr(board, "_return_attacks"):
        board._return_attacks = {}
    if key in board._return_attacks:
        return board._return_attacks[key]
    guards = [c for c in board.boards[board.seat] if "p" in c and not c.get("tap") and c["id"] not in excluded]
    if new_guard:
        guards.append(new_guard)
    worst = max((_repriced_attack(board, enemy, guards, excluded) for enemy in board.players if enemy != board.seat),
                default=(False, 0))
    board._return_attacks[key] = worst
    return worst


def covers_return(board, gear, ref):
    """An otherwise idle equip can open the only safe block next turn."""
    if (len(board.players) != 2 or board.stack or board.turn.get("active") != board.seat
            or board.turn.get("phase") not in ("precombat_main", "postcombat_main")
            or "Equipment" not in gear.get("t", "") or gear.get("at") == ref
            or any(len(group) > 16 for group in board.boards.values())
            or not next_attack(board)[0]):
        return False
    enemy = next(s for s in board.players if s != board.seat)
    own = board.boards[board.seat]
    guards = []
    for unit in own:
        if "p" not in unit or unit.get("tap"):
            continue
        if unit["id"] in (ref, gear.get("at")):
            unit = _grant(unit, gear, board.lands, own, detach=unit["id"] != ref)
        if number(unit.get("q")) > number(unit.get("dmg")):
            guards.append(unit)
    return not _repriced_attack(board, enemy, guards, frozenset())[0]


def preserve_life(board, candidate, card, refs, ops, life_change=0):
    """Use an available answer before ordinary development would strand it."""
    if (len(board.players) != 2 or board.stack or board.turn.get("active") != board.seat
            or board.turn.get("phase") not in ("precombat_main", "postcombat_main")
            or any(len(group) > 16 for group in board.boards.values())):
        return None
    fatal, damage = next_attack(board)
    if not fatal and (life_change >= 0 or board.me["life"] + life_change > damage):
        return None
    excluded = set(candidate.choices.get("sacrifice_cards", ()))
    excluded.update(candidate.choices.get("cost_cards", ()))
    if (candidate.action.get("cost_summary") or {}).get("tap"):
        excluded.add(card.get("id"))
    victim = False
    hit = number(ops.get("damage_fixed_set"))
    if hit > 0 and ops.get("_creature_sweep"):
        for seat, group in board.boards.items():
            if seat == board.seat and ops.get("_opponents_only"):
                continue
            for unit in group:
                if ("p" in unit and hit >= number(unit.get("q")) - number(unit.get("dmg"))
                        and not keywords(unit).intersection({"indestructible", "protection"})):
                    excluded.add(unit["id"])
                    victim |= seat != board.seat
    if (DESTROY | EXILE | LIFT | {"restrict_attached", "creature_power_damage", "damage"}).intersection(ops):
        for ref in refs:
            target = board.cards.get(ref, {})
            if target.get("zone") != "bf" or board.controller.get(ref) == board.seat:
                continue
            if "indestructible" in keywords(target) and not (EXILE | LIFT | {"restrict_attached"}).intersection(ops):
                continue
            if "damage" in ops and number(ops["damage"]) < number(target.get("q")) - number(target.get("dmg")):
                continue
            if "creature_power_damage" in ops:
                hit = max((number(board.cards[r].get("p")) for r in refs if board.controller.get(r) == board.seat),
                          default=0)
                if hit < number(target.get("q")) - number(target.get("dmg")):
                    continue
            excluded.add(ref)
            victim = True
    guard = card if candidate.kind == "cast" and "Creature" in card.get("t", "") else None
    if not victim and not guard:
        if life_change < 0 and damage >= board.me["life"] + life_change:
            return -8., "Avoid paying life into the next visible attack"
        return None
    lethal, after = next_attack(board, excluded=excluded, new_guard=guard)
    if life_change < 0 and after >= board.me["life"] + life_change:
        if not lethal:
            return -4., "The remaining attack is lethal after the life payment"
        return None
    if not lethal and fatal:
        return 136. - min(24, after), "Keep the next visible attack below lethal damage"
    return None
