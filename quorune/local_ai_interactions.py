"""Local consequences of typed triggers, costs and simultaneous effects."""
from __future__ import annotations

from .local_ai_combinations import _price, burn
from .local_ai_dynamics import body_value
from .local_ai_intent import facts, mana_source, matches
from .local_ai_observation import keywords, number
from .local_ai_planning import _fits, _payment, _pool
from .local_ai_scoring import COUNTERS
from .local_ai_roles import response_window


def cast_damage(board, cast):
    amount = 0
    for permanent in board.boards[board.seat]:
        for key, note in permanent.get("forecast", {}).items():
            if note.get("own_cast") and matches(note, cast):
                effect = permanent["effects"].get(key, {})
                amount += number(effect.get("damage_each_opponent")) + number(effect.get("drain_each_opponent"))
    return amount


def _on_death(board, seat):
    group = [c for c in board.boards[seat] if "p" in c and "indestructible" not in keywords(c)]
    damage = 0
    for card in board.boards[seat]:
        for key, note in card.get("forecast", {}).items():
            if note.get("trigger") == "creature.dies" and note.get("controller_event"):
                effect = card.get("effects", {}).get(key, {})
                damage += number(effect.get("drain_each_opponent"))
    return damage * len(group)


def _sacrifice_finish(board, candidate, refs, ops):
    cost = candidate.action.get("cost_summary") or {}
    if cost.get("tap") or cost.get("sac_self"):
        return None
    damage = number(ops.get("damage"))
    if damage <= 0:
        return None
    single = next((r for r in cost.get("choose_cost", ()) if r.get("k") == "sacrifice_one"), {})
    supply = len(set(single.get("legal_refs", ())))
    if not supply:
        return None
    price = sum(number(n) for n in cost.get("m", {}).values())
    if price:
        supply = min(supply, board.available // price)
    for r in refs:
        if (r != board.seat and r in board.players and
                board.players[r]["life"] <= min(8, supply) * damage):
            paid = sum(body_value(board.cards.get(src, {})) for src in candidate.choices.get("cost_cards", ()))
            return 270. - min(12., paid), "Convert expendable permanents into a finishing line"
    return None


def _responses(board, ops, info, refs):
    if "counter_unless_pay" in ops:
        target = next((row for row in board.stack if row["id"] in refs), None)
        if target is None or target.get("ctl") not in board.players:
            return None
        actor = target["ctl"]
        floating = sum(number(n) for n in board.players[actor].get("mana", {}).values())
        untapped = sum(not c.get("tap") and bool(c.get("produced_mana") or mana_source(c))
                       for c in board.boards[actor])
        if actor != board.seat and floating + untapped >= max(1, number(info.get("tax"))):
            # A soft counter might still be the only answer to lethal.
            return 9., "The opposing player appears able to pay the tax"
    return None


def interaction(board, candidate, card, refs, ops, info):
    response = response_window(board, card, refs, ops, info, activated=candidate.kind == "activate")
    if response is not None:
        if candidate.kind == "cast" and response[0] < 0 and len(board.players) == 2:
            enemy = next(s for s in board.players if s != board.seat)
            if cast_damage(board, card) >= board.players[enemy]["life"]:
                return 321., "Finish the duel with a visible cast trigger"
        return response
    if board.stack:
        reaction = _responses(board, ops, info, refs)
        if reaction is not None:
            return reaction
    allocation = candidate.choices.get("damage_allocation", {})
    if allocation and info.get("divided"):
        kills = sum(seat != board.seat and seat in board.players and n >= board.players[seat]["life"]
                    for seat, n in allocation.items())
        if kills:
            return 208. + 38 * kills, "Make the announced damage cover as many lethal targets as possible"
    if candidate.kind == "activate" and not board.stack and candidate.choices.get("cost_cards"):
        finish = _sacrifice_finish(board, candidate, refs, ops)
        if finish is not None:
            return finish
    if candidate.kind != "cast" or not any(s != board.seat for s in board.players):
        return None
    health = min(p["life"] for s, p in board.players.items() if s != board.seat)
    if info.get("power_sweep") and refs:
        amount = max((number(board.cards.get(r, {}).get("p")) for r in refs), default=0)
        if amount >= health:
            return 330. + min(12, amount), "Deal finishing damage with a creature's power"
    if info.get("destroy_creatures"):
        damage = _on_death(board, board.seat)
        enemy = max((_on_death(board, s) for s in board.players if s != board.seat), default=0)
        if damage >= health and board.me["life"] > enemy:
            return 326., "Use visible death triggers to finish the game"
    if "return_graveyard_card_to_owner_hand" in ops:
        pool, free = _pool(board)
        for ref in refs:
            recovered = board.cards.get(ref, {})
            total = sum(pool.values()) + len(free) - sum(_payment(candidate, board).values())
            if (recovered.get("zone") == "gy" and board.controller.get(ref) == board.seat
                    and burn(recovered, total) >= health and _fits(_payment(candidate, board) + _price(recovered), pool, free)):
                return 290., "Recover a spell we can use to finish this turn"
    if refs and not board.stack and "damage" in ops and not COUNTERS.intersection(ops):
        extra = cast_damage(board, card)
        if extra and any(r in board.players and r != board.seat and
                         extra < board.players[r]["life"] <= extra + number(ops["damage"]) for r in refs):
            return 272., "Combine damage with an active cast trigger"
    return None
