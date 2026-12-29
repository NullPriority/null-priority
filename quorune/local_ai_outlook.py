"""Rank immediate changes to combat with the battlefield visible to this seat.

A future block is an estimate, not a grant. The actual declaration is always
rebuilt from the next engine offer by the combat solver.
"""
from __future__ import annotations

from .local_ai_dynamics import DESTROY, EXILE, LIFT
from .local_ai_features import description
from .local_ai_forecast import visible_ops
from .local_ai_intent import facts
from .local_ai_exchange import Unit, exchange, intercept
from .local_ai_observation import keywords, number, power


def _ready(card):
    return ("p" in card and not card.get("tap") and "defender" not in keywords(card)
            and (not card.get("summoning_sick") or "haste" in keywords(card)))


def _threat(unit, amount, player, cards):
    if unit.commander:
        previous = sum(x.get("amount", 0) for x in player.get("cmd_dmg", ())
                       if x.get("cid") == cards[unit.ref].get("cmd_id"))
        if amount + previous >= 21:
            return 1000
    return amount * (3 if "infect" in unit.abilities else 1)


def _hits(board, seat, attackers, guards, *, free=(), assigned=None, life_change=0):
    units = [Unit.read(c, board) for c in attackers]
    pieces = [Unit.read(c, board) for c in guards if assigned is not None or not c.get("tap")]
    player = board.players[seat]
    blocks = {}
    if assigned is not None:
        blocks = {r: [c for c in pieces if c.ref in group] for r, group in assigned.items()}
    else:
        # Cover the heaviest exposed damage first. Use the least flexible
        # blocker that can do the job, retaining reach for another lane.
        options = {a.ref: [g for g in pieces if intercept(g, a)] for a in units if a.ref not in free}
        used = set()
        for unit in sorted(units, key=lambda u: (-_threat(u, u.hit, player, board.cards), len(options.get(u.ref, ())))):
            available = [g for g in options.get(unit.ref, ()) if g.ref not in used]
            count = 2 if "menace" in unit.abilities else 1
            if len(available) < count:
                continue
            available.sort(key=lambda g: (-g.health if "trample" in unit.abilities else 0,
                                          sum(g in group for group in options.values()), g.cost))
            chosen = available[:count]
            used.update(g.ref for g in chosen)
            blocks[unit.ref] = chosen
    damage = poison = 0
    lethal = False
    for card, unit in zip(attackers, units, strict=True):
        group = blocks.get(unit.ref, [])
        # Removing the last blocker does not undo the fact of being blocked.
        if assigned and assigned.get(unit.ref) and not group and "trample" not in unit.abilities:
            continue
        hit = exchange(unit, group)
        if "infect" in unit.abilities:
            poison += hit.damage
        else:
            damage += hit.damage
        damage -= hit.healed
        if unit.commander:
            prior = sum(r["amount"] for r in player.get("cmd_dmg", ())
                        if r["cid"] in (card.get("cmd_id"), card.get("cid")))
            lethal |= prior + hit.damage >= 21
    lethal |= damage >= player["life"] + life_change or poison + player.get("poison", 0) >= 10
    return lethal, damage + 3 * poison


def _grant(card, gear, lands, group=(), *, detach=False):
    power_gain = toughness = 0
    keys = set(keywords(card))
    for note in facts(gear):
        matching = note.get("per_types")
        count = sum(bool(set(matching).intersection(unit.get("t", "").lower().split())) for unit in group) if matching else 0
        power_gain += number(note.get("add_power")) + lands * number(note.get("per_land"))
        power_gain += count * number(note.get("type_power"))
        toughness += number(note.get("add_toughness")) + count * number(note.get("type_health"))
        if detach:
            keys.difference_update(set(note.get("adds", ())) - set(card.get("printed_keywords", ())))
        else:
            keys.update(note.get("adds", ()))
    if not any(c.get("at") == card["id"] and c["id"] != gear["id"] and "Equipment" in c.get("t", "")
               for c in group):
        for owner in group:
            for note in facts(owner):
                power_gain += number(note.get("equipped_power"))
                toughness += number(note.get("equipped_health"))
    factor = -1 if detach else 1
    return {**card, "k": sorted(keys), "p": number(card.get("p")) + factor * power_gain,
            "q": number(card.get("q")) + factor * toughness}


def _commander_clock(board, seat, units, guards):
    clock = 99
    for unit in units:
        if not unit.get("cmd") or not power(unit):
            continue
        if any(intercept(Unit.read(g), Unit.read(unit)) for g in guards):
            continue
        prior = sum(n["amount"] for n in board.players[seat].get("cmd_dmg", ())
                    if n.get("cid") in (unit.get("cmd_id"), unit.get("cid")))
        clock = min(clock, (21 - prior + power(unit) - 1) // power(unit))
    return clock


def risky_arrival(board, toughness):
    """Do not promise a surviving body through an ambiguous entry-damage trigger."""
    harm = 0
    for seat, group in board.boards.items():
        for permanent in group:
            for step, note in permanent.get("forecast", {}).items():
                if note.get("silences_creature_events") or note.get("silences_entry"):
                    return False
                if (note.get("trigger") == "creature.enter" and not note.get("targets_players")
                        and not (note.get("controller_event") and seat != board.seat)):
                    harm += number(permanent.get("effects", {}).get(step, {}).get("damage"))
    return 0 < toughness <= harm


def _cast_without(board, candidate):
    gone = set(candidate.choices.get("cost_cards", ())) | set(candidate.choices.get("sacrifice_cards", ()))
    cost = candidate.action.get("cost_summary") or {}
    if cost.get("tap") or cost.get("sac_self"):
        gone.add(candidate.action.get("source"))
    return [c for c in board.boards[board.seat] if c["id"] not in gone and "p" in c]


def _defend(board, candidate, refs, ops, life_change):
    if not (DESTROY | EXILE | LIFT).intersection(ops):
        return None
    attacked = board.combat.get("atk", {})
    removed = {r for r in refs if attacked.get(r) == board.seat}
    if not removed or any("indestructible" in keywords(board.cards.get(r, {}))
                          for r in removed if DESTROY.intersection(ops)):
        return None
    units = [board.cards[r] for r in attacked if attacked[r] == board.seat and r in board.cards]
    guards = _cast_without(board, candidate)
    if len(units) > 15 or len(guards) > 15:
        return None
    if board.stack:
        # Only one opposing combat trick, aimed at one declared attacker.
        # Re-evaluate the remaining attack with the trick still in flight.
        top = board.stack[0]
        if len(board.stack) != 1 or len(top.get("targets", ())) != 1:
            return None
        ref = top["targets"][0]
        if attacked.get(ref) != board.seat or top.get("ctl") != board.controller.get(ref):
            return None
        trick = board.cards.get(top["id"], {})
        info = description(trick)
        amount = number(visible_ops(trick).get("modify_stats_until_end_of_turn"))
        granted = info.get("granted")
        if amount <= 0 and granted not in ("double strike", "first strike", "trample", "infect"):
            return None
        units = [{**u, "p": number(u.get("p")) + amount, "q": number(u.get("q")) + number(info.get("toughness"), amount),
                  "k": keywords(u).union((granted,) if granted else ())}
                 if u["id"] == ref else u for u in units]
    assigned = board.combat.get("blk", {}) if board.turn.get("step") == "declare_blockers" else None
    if not _hits(board, board.seat, units, guards, assigned=assigned)[0]:
        return None
    fatal, after = _hits(board, board.seat, [u for u in units if u["id"] not in removed], guards,
                         assigned=assigned, life_change=life_change)
    if not fatal:
        return 320. - min(16, after), "Remove the attacker our remaining defenders cannot stop"
    return 48. - min(24, after), "Reduce the uncovered attack"


def combat_change(board, candidate, card, refs, ops, info, life_change=0):
    """Compare before/after attack coverage when a target or cost changes a lane."""
    if board.turn.get("active") != board.seat:
        return _defend(board, candidate, refs, ops, life_change) if refs else None
    if board.stack:
        return None
    if (candidate.kind == "cast" and "haste" in keywords(card) and _ready(card)
            and board.turn.get("phase") == "precombat_main" and len(board.players) == 2
            and not any(f.get("enters_tapped") for f in facts(card))
            and ("indestructible" in keywords(card) or not risky_arrival(board, number(card.get("q"))))):
        rival = next(s for s in board.players if s != board.seat)
        # A mana creature used for the spell cannot attack as well.
        used = set(board.mana_sources)
        for field in ("convoke_cards", "improvise_cards", "tap_cost_cards"):
            used.update(candidate.choices.get(field, ()))
        allies = [u for u in _cast_without(board, candidate) if _ready(u) and u["id"] not in used]
        guards = [g for g in board.boards[rival] if "p" in g and not g.get("tap")]
        if (max(len(allies), len(guards)) <= 10 and not _hits(board, rival, allies, guards)[0]
                and _hits(board, rival, [*allies, card], guards)[0]):
            return 301., "Use haste to end the game before the return attack"
    if not refs:
        return None
    step = board.turn.get("step")
    if board.turn.get("phase") == "postcombat_main" or step in ("end_step", "combat_damage", "end_combat"):
        return None
    own = _cast_without(board, candidate)
    if len(own) > 14:
        return None
    current = board.combat.get("atk", {})
    assigned = board.combat.get("blk", {}) if step == "declare_blockers" else None
    equipment = "attach" in ops and candidate.kind == "activate"
    if equipment and card.get("at") in refs:
        return None
    free = "unblockable" in ops
    takeover = "gain_control" in ops and "untap" in ops and info.get("granted") == "haste"
    restricted = info.get("restriction") == "cant_block"
    removal = bool((DESTROY | LIFT | EXILE).intersection(ops))
    if not (equipment or free or takeover or restricted or removal):
        return None
    if free and assigned is not None:
        return -5., "Grant evasion before blockers are declared"
    gain = 0.
    for seat in board.players:
        if seat == board.seat:
            continue
        guards = [c for c in board.boards[seat] if "p" in c and not c.get("tap")]
        if len(guards) > 14:
            continue
        if current:
            units = [c for c in own if current.get(c["id"]) == seat]
        else:
            units = [c for c in own if _ready(c)]
        if not units and not (takeover or equipment):
            continue
        if removal or restricted or takeover:
            if not any(g["id"] in refs for g in guards):
                continue
            if DESTROY.intersection(ops) and any("indestructible" in keywords(g) for g in guards if g["id"] in refs):
                continue
        before, amount = _hits(board, seat, units, guards, assigned=assigned)
        if before:
            continue
        if equipment:
            previous_clock = _commander_clock(board, seat, units, guards)
            units = [_grant(c, card, board.lands, board.boards[board.seat], detach=c["id"] not in refs)
                     if c["id"] in refs or c["id"] == card.get("at") else c for c in own]
            units = [c for c in units if _ready(c) and number(c.get("q")) > 0]
        if takeover:
            units.extend({**g, "tap": False, "summoning_sick": False} for g in guards if g["id"] in refs)
        if removal or restricted or takeover:
            guards = [g for g in guards if g["id"] not in refs]
        lethal, after = _hits(board, seat, units, guards, free=refs if free else (), assigned=assigned)
        if lethal:
            return 301., "Open an attack that can end the game"
        if equipment:
            new_clock = _commander_clock(board, seat, units, guards)
            recent = getattr(board, "gained", {}).get(seat, 0)
            # Life gain cannot erase prior commander damage. Compare the
            # alternative clock only on a lane the visible blockers cannot cover.
            if new_clock <= 2 and previous_clock > new_clock and (
                    2 * amount < board.players[seat]["life"] + recent or after >= amount):
                return 44., "Set up an evasive commander finish through life gain"
        gain = max(gain, after - amount)
    if equipment:
        unit = board.cards.get(refs[0], {})
        bonus = 5 if _ready(unit) and "double strike" in keywords(unit) else 0
        if gain > 0:
            granted = _grant(unit, card, board.lands, board.boards[board.seat])
            if "lifelink" in keywords(granted) - keywords(unit):
                bonus += min(14, 2 * power(granted))
            if card.get("cid") and card.get("cid") == getattr(board, "commitment", None):
                bonus += 5
            return 14 + gain * 2 + bonus, "Equip the creature that adds the most pressure"
        if card.get("at") and _ready(board.cards.get(card["at"], {})):
            return -4., "Keep the current attacker equipped without an improved attack"
    if free or restricted:
        if gain <= 0:
            return -2., "Avoid paying for evasion without a useful attack"
        return 7 + gain, "Get past a likely blocker"
    if takeover:
        return (8 + 2 * gain if gain > 0 else -3.), "Turn a blocker into an attacker"
    return None
