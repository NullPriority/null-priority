"""Compare scarce answers by the clocks they actually change for this seat."""
from __future__ import annotations

from .local_ai_dynamics import DESTROY, EXILE, LIFT
from .local_ai_exchange import Unit, intercept
from .local_ai_features import description
from .local_ai_forecast import visible_ops
from .local_ai_observation import keywords, number, power
from .local_ai_outlook import _hits


def life_delta(board, candidate, refs, ops, info):
    """Only guaranteed fixed changes and a visible target's known power."""
    delta = number(info.get("controller_life")) - number(info.get("life_payment"))
    delta -= number((candidate.action.get("cost_summary") or {}).get("life"))
    if "paid_life_stat" in info:
        stat = "q" if info["paid_life_stat"] == "toughness" else "p"
        paid = candidate.choices.get("cost_cards") or candidate.choices.get("sacrifice_cards") or ()
        if len(paid) == 1:
            delta += max(0, number(board.cards.get(paid[0], {}).get(stat))) * number(info.get("paid_life_factor"), 1)
    for ref in refs:
        if board.controller.get(ref) == board.seat:
            delta += number(info.get("life_to_target_controller")) * max(0, number(board.cards[ref].get("p")))
        if ref == board.seat:
            delta -= number(ops.get("damage")) + number(ops.get("lose_life"))
    return delta


def _active_attack(board):
    return [board.cards[ref] for ref, seat in board.combat.get("atk", {}).items()
            if seat == board.seat and ref in board.cards]


def rescue(board, candidate, refs, ops, delta, pending):
    """After declarations, compare surviving with this action to keeping the current blocks."""
    if board.turn.get("step") != "declare_blockers" or delta <= 0:
        return None
    attack = _active_attack(board)
    if not attack or len(attack) > 24:
        return None
    assigned = board.combat.get("blk", {})
    guards = [c for c in board.boards[board.seat] if "p" in c]
    fatal, _ = _hits(board, board.seat, attack, guards, assigned=assigned, life_change=-pending)
    if not fatal:
        return None
    gone = set(candidate.choices.get("sacrifice_cards", ())) | set(candidate.choices.get("cost_cards", ()))
    if (candidate.action.get("cost_summary") or {}).get("sac_self"):
        gone.add(candidate.action.get("source"))
    if (DESTROY | EXILE | LIFT).intersection(ops):
        gone.update(refs)
    guards = [c for c in guards if c["id"] not in gone]
    attack = [c for c in attack if c["id"] not in gone]
    after, _ = _hits(board, board.seat, attack, guards, assigned=assigned, life_change=delta - pending)
    if not after:
        loss = sum(Unit.read(board.cards[r]).cost for r in gone if r in board.cards)
        return 322. + min(5, delta) - min(15, loss), "Gain enough life to survive the declared attack"
    return None


def evasion(board, card, info):
    """An activated blocking exception helps only a live attacker before blockers."""
    key = info.get("blockers_require")
    if not key:
        return None
    ref = card["id"]
    seat = board.combat.get("atk", {}).get(ref)
    if (board.turn.get("active") != board.seat or board.turn.get("step") != "declare_attackers"
            or seat not in board.players or board.stack):
        return -5., "Keep mana until evasion can change a block"
    attacker = Unit.read(card)
    guards = [c for c in board.boards[seat] if "p" in c and intercept(Unit.read(c), attacker)]
    if not guards or all(key in keywords(g) for g in guards):
        return -4., "The current blockers are unaffected"
    units = [board.cards[r] for r, target in board.combat["atk"].items()
             if target == seat and r in board.cards]
    if len(units) <= 14 and len(guards) <= 14 and not any(key in keywords(g) for g in guards):
        all_guards = [c for c in board.boards[seat] if "p" in c]
        before, n = _hits(board, seat, units, all_guards)
        after, m = _hits(board, seat, units, all_guards, free=(ref,))
        if before or m <= n and not after:
            return -3., "Keep mana when evasion adds no damage"
        if after:
            return 301., "Prevent the last available block"
    return 9. + attacker.hit, "Reduce the available blocks on a declared attacker"


def flexibility_cost(candidate, ops, refs):
    # When two comparable removals answer the same body, prefer spending
    # the narrower one. Count only the exposed, currently offered domain.
    if candidate.kind != "cast" or len(refs) != 1 or not (DESTROY | EXILE | LIFT).intersection(ops):
        return 0.
    quote = next((o for o in candidate.action.get("cost_options", ())
                  if o.get("id") == candidate.choices.get("cost_option")), {})
    spec = quote.get("target_schema") or candidate.action.get("target_schema") or {}
    groups = spec.get("groups", ())
    if len(groups) != 1:
        return 0.
    options = groups[0].get("legal_refs", ())
    return min(1.5, .35 * max(0, len(options) - 1))


def sacrifice_value(board, candidate, refs, ops):
    """Value the actual price when several responses already save us."""
    gone = set(candidate.choices.get("sacrifice_cards", ())) | set(candidate.choices.get("cost_cards", ()))
    if (candidate.action.get("cost_summary") or {}).get("sac_self"):
        gone.add(candidate.action.get("source"))
    if EXILE.intersection(ops):
        gone.update(ref for ref in refs if board.controller.get(ref) == board.seat)
    lost = sum(Unit.read(board.cards[r]).cost for r in gone if r in board.cards)
    if len(board.players) == 2 and gone and len(board.boards[board.seat]) <= 12:
        rival = next(seat for seat in board.players if seat != board.seat)
        guards = [c for c in board.boards[rival] if "p" in c]
        bodies = [c for c in board.boards[board.seat] if c["id"] not in gone and "p" in c
                  and "defender" not in keywords(c)]
        if bodies and len(guards) <= 12 and _hits(board, rival, bodies, guards)[0]:
            lost -= 11.
    return min(19., lost * .8)


def damage_window(board, refs, ops):
    """Compare a point of direct damage to freeing trample and removing lifelink."""
    if (board.stack or board.turn.get("step") != "declare_blockers"
            or board.turn.get("active") != board.seat or len(refs) != 1):
        return None
    target = refs[0]
    amount = number(ops.get("damage"))
    if amount <= 0:
        return None
    blockers = board.combat.get("blk", {})
    face = target in board.players
    seat = target if face else board.controller.get(target)
    if seat not in board.players or seat == board.seat:
        return None
    if not face:
        guard = board.cards.get(target, {})
        if (not any(target in group for group in blockers.values())
                or amount < number(guard.get("q")) - number(guard.get("dmg"))
                or "indestructible" in keywords(guard)):
            return None
    attackers = [board.cards[ref] for ref, defender in board.combat.get("atk", {}).items()
                 if defender == seat and ref in board.cards]
    guards = [c for c in board.boards[seat] if "p" in c]
    if not attackers or len(attackers) > 18 or len(guards) > 18:
        return None
    if _hits(board, seat, attackers, guards, assigned=blockers)[0]:
        return None
    remaining = [c for c in guards if c["id"] != target]
    if _hits(board, seat, attackers, remaining, assigned=blockers, life_change=-amount if face else 0)[0]:
        return (310., "Combine damage with the unblocked attack" if face else
                "Remove a blocker so combat damage finishes the attack")
    return None


def interrupt_pump(board, refs, ops):
    """A damage answer may expire when an opposing stat change resolves."""
    if not board.stack or len(refs) != 1 or not number(ops.get("damage")):
        return None
    ref = refs[0]
    target = board.cards.get(ref, {})
    enemy = board.controller.get(ref)
    if (enemy not in board.players or enemy == board.seat or "p" not in target
            or "indestructible" in keywords(target)):
        return None
    now = number(target.get("q")) - number(target.get("dmg"))
    for obj in board.stack:
        if ref not in obj.get("targets", ()) or obj.get("ctl") != enemy:
            continue
        spell = board.cards.get(obj["id"], {})
        change = number(visible_ops(spell).get("modify_stats_until_end_of_turn"))
        extra = number(description(spell).get("toughness"), change)
        if change <= 0 or not now <= number(ops["damage"]) < now + extra:
            continue
        danger = (power(target) + change >= board.me["life"]
                  or board.combat.get("atk", {}).get(ref) == board.seat)
        return (150. if danger else 36.), "Remove the target while the damage can still stop it"
    return None


def reserve_sacrifice(board, candidate, refs, ops, gain):
    if gain <= 0 or set(ops) - {"life"}:
        return None
    paid = set(candidate.choices.get("cost_cards", ())) | set(candidate.choices.get("sacrifice_cards", ()))
    if (candidate.action.get("cost_summary") or {}).get("sac_self"):
        paid.add(candidate.action.get("source"))
    if not paid or refs:
        return None
    if any(paid.intersection(obj.get("targets", ())) for obj in board.stack if obj.get("ctl") != board.seat):
        return 12., "Gain life before the threatened permanent leaves"
    if board.combat.get("atk") and board.turn.get("step") == "declare_attackers":
        return -4., "Decide on sacrifice after blockers have been declared"
    if board.turn.get("step") == "declare_blockers":
        for attack, group in board.combat.get("blk", {}).items():
            attacker = board.cards.get(attack, {})
            if (attack not in board.cards or not paid.intersection(group) or
                    "trample" in keywords(attacker) or board.combat.get("atk", {}).get(attack) != board.seat):
                continue
            if any(number(board.cards.get(r, {}).get("p")) > 0 for r in paid):
                continue
            if any(number(board.cards.get(r, {}).get("q"), 100) <= power(attacker) for r in paid):
                return 11., "Turn a doomed blocker into life without reopening combat damage"
    return -2., "Keep the permanent until the life matters"
