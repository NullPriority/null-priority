"""Small opportunity costs for successive land drops and keeping interaction available."""
from __future__ import annotations

from .local_ai_budget import resources
from .local_ai_combinations import _price
from .local_ai_forecast import visible_ops
from .local_ai_observation import keywords, number
from .local_ai_planning import _fits, _payment
from .local_ai_scoring import COUNTERS, REMOVAL


def develop_colors(board, card, tapped, pool, flexible, checked_tap):
    """Can a slow land use an otherwise idle turn to fix a real next-turn play?"""
    if not tapped or board.stack or board.lands > 2 or len(board.hand) > 12:
        return 0.
    if any(board.future_damage[s] >= board.me["life"] for s in board.players if s != board.seat):
        return 0.
    colors = set(card.get("produced_mana", ()))
    missing = colors - set(board.sources)
    drops = [d for d in board.hand if "Land" in d.get("t", "") and d["id"] != card["id"]
             and d.get("produced_mana") and not checked_tap(board, d)]
    if not missing or not drops:
        return 0.
    spells = [c for c in board.hand if c.get("m") and "Land" not in c.get("t", "")]
    spells.extend(board.cards[c["id"]] for c in board.me.get("cmd", ()) if c.get("id") in board.cards)
    # The current grant need not include future spells. Never plan for a
    # particular draw or assume one flexible source produces both colors.
    held = [(c, _price(c)) for c in spells if c.get("m")]
    newly_live = False
    for drop in drops[:4]:
        fast = set(drop["produced_mana"])
        now = [*flexible, fast]
        for other, price in held:
            if not _fits(price, pool, now) or _fits(price, pool, flexible):
                continue
            ops = visible_ops(other)
            if (COUNTERS.intersection(ops) or "Equipment" in other.get("t", "") and not any(
                    "p" in c for c in board.boards[board.seat])):
                continue
            # A tangible affordable play is worth more than a marginal color improvement.
            return 0.
        if any(any(price[c] for c in missing - fast) and _fits(price, pool, [*now, colors])
               for _, price in held):
            newly_live = True
    if not newly_live:
        return 0.
    return 5. + float(bool(visible_ops(card).keys() & {"scry", "surveil", "draw"}))


def spare_response(board, play, card):
    """Tie-break competing development plays with the value of an unspent answer."""
    if (board.stack or board.turn.get("active") != board.seat or board.lands < 3 or len(board.hand) > 14
            or play.kind != "cast" or "Creature" not in card.get("t", "")):
        return 0.
    rivals = [p for seat, p in board.players.items() if seat != board.seat]
    threatened = max((v for s, v in board.future_damage.items() if s != board.seat), default=0)
    score = 0.
    if threatened and "vigilance" in keywords(card) and "defender" not in keywords(card):
        score += 1.5
    funds = resources(board)
    # Floating mana expires. A late response also cannot count a permanent
    # spent or tapped to cover an additional cost of the first spell.
    if funds.pool or any(play.choices.get(k) for k in (
            "cost_cards", "sacrifice_cards", "discard_cards", "convoke_cards", "improvise_cards", "delve_cards")):
        return score
    price = _payment(play, board)
    tax = max(0, sum(number(r.get("noncreature_cost")) for r in card.get("forecast", {}).values()
                     if r.get("cost_relation") in ("all_players", "source_controller")))
    for answer in board.hand:
        if (answer["id"] == card.get("id") or "Instant" not in answer.get("t", "")
                or not answer.get("m") or "X" in answer.get("m", "")):
            continue
        ops = visible_ops(answer)
        counter = bool(ops.keys() & COUNTERS)
        if not (counter and any(p.get("hand_n") for p in rivals) or threatened and REMOVAL.intersection(ops)):
            continue
        follow = _price(answer)
        follow["GENERIC"] += tax
        if funds.pay(price + follow) is not None:
            # Do not represent this as a concrete save. In particular, a
            # counterspell cannot remove a creature already on the table.
            return score + (2. if counter and threatened >= board.me["life"] else 4.)
    return score


def guard_bonus(board, card, increase):
    """When under pressure, prefer the blocker that can live through another attack."""
    if (board.stack or board.turn.get("active") != board.seat or board.combat.get("atk")
            or "Creature" not in card.get("t", "") or len(board.players) > 4
            or any(len(rows) > 18 for rows in board.boards.values())
            or any(n.get("enters_tapped") for n in card.get("forecast", {}).values())):
        return 0.
    attackers = [s for s, n in board.future_damage.items() if s != board.seat and n * 1.5 >= board.me["life"]]
    if not attackers:
        return 0.
    from .local_ai_exchange import Unit, exchange, intercept, on_attack

    guard = Unit.read({**card, "p": number(card.get("p")) + increase,
                       "q": number(card.get("q")) + increase}, board)
    best = 0.
    for seat in attackers:
        for creature in on_attack([c for c in board.boards[seat] if "p" in c]):
            enemy = Unit.read(creature, board)
            if not enemy.hit or enemy.abilities & {"defender", "menace"} or not intercept(guard, enemy):
                continue
            estimate = exchange(enemy, [guard])
            if not estimate.killed:
                saved = enemy.hit - estimate.damage
                if saved > 0:
                    urgency = min(1., board.future_damage[seat] / max(1, board.me["life"]))
                    best = max(best, min(12., 1. + 3 * saved) * urgency)
    return best


def compensation_cost(board, creature, size):
    """Discount removal that replaces the target with another immediate threat."""
    p, q = size
    if (not p or "p" not in creature or board.controller.get(creature["id"]) == board.seat
            or creature.get("cmd") or board.combat.get("atk") or board.stack):
        return 0.
    if number(creature.get("p")) > p or number(creature.get("q")) > q:
        return 0.
    if any("p" in ally and not ally.get("tap") and number(ally.get("q")) > p
           for ally in board.boards[board.seat]):
        return 0.
    return min(9., 2 * p)


def scarce_land(board, card):
    """Durable mana helps recover when ordinary land drops have dried up."""
    if (board.can_play_land or board.lands >= 4 or board.turn.get("active") != board.seat or board.stack
            or any(board.future_damage[s] >= board.me["life"] for s in board.players if s != board.seat)):
        return 0.
    if not any("land_ramp" in note.get("plan_signals", ()) for note in card.get("forecast", {}).values()):
        return 0.
    if any(c["id"] != card.get("id") and (number(c.get("mv")) > board.lands or "X" in (c.get("m") or ""))
           for c in board.hand):
        return 5.
    return 0.
