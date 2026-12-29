"""Estimate what matters now from visible relationships between cards."""
from __future__ import annotations

from collections import Counter

from .local_ai_dynamics import body_value
from .local_ai_forecast import visible_ops
from .local_ai_exchange import Unit, intercept
from .local_ai_observation import keywords, number, power
from .local_ai_scoring import COUNTERS, REMOVAL


def facts(card):
    return card.get("forecast", {}).values()


def mana_source(card):
    return any(note.get("mana_source") for note in facts(card))


def _words(card):
    return set(card.get("t", "").lower().replace("—", " ").split())


def matches(note, card):
    if note.get("noncreature") and "Creature" in card.get("t", ""):
        return False
    types = note.get("cast_types")
    return not types or bool(_words(card).intersection(types))


def _shield(card):
    return any(note.get("can_protect") and (not note.get("tap_required") or not (
        card.get("tap") or card.get("summoning_sick"))) for note in facts(card))


def _boost(card):
    return any(note.get("granted") in {"double strike", "trample"} or note.get("add_power")
               for note in facts(card))


def gear_value(board, card):
    """Value an equipment search by the attacker it could improve, including equip cost."""
    if "Equipment" not in card.get("t", ""):
        return 0.
    tags = list(facts(card))
    free = any(row.get("free_attach") for row in tags)
    price = min((n["equip"] for n in tags if "equip" in n), default=2)
    extra = sum(number(n.get("add_power")) + number(n.get("per_land")) * board.lands for n in tags)
    bonuses = {k for row in tags for k in row.get("adds", ())}
    bodies = [unit for unit in board.boards[board.seat] if "p" in unit]
    attack = max((power(unit) for unit in bodies), default=1) + extra
    value = extra * 1.6 + .7 * sum(number(n.get("add_toughness")) for n in tags)
    value += 3 * len(bonuses & {"flying", "trample", "first strike", "haste", "hexproof"})
    value += attack * (1.4 * ("double strike" in bonuses) + .9 * ("lifelink" in bonuses))
    if free:
        value += 4
    cast = number(card.get("mv"))
    equip = 0 if free else price
    ready = sum(number(n) for n in board.me.get("mana", {}).values()) + sum(
        not c.get("tap") and ("Land" in c.get("t", "") or mana_source(c))
        for c in board.boards[board.seat])
    next_turn = board.lands + sum(mana_source(c) and "Land" not in c.get("t", "")
                                  for c in board.boards[board.seat])
    if any("Land" in c.get("t", "") for c in board.hand):
        next_turn += 1
    if cast + equip <= ready:
        value += 6
    elif cast <= ready and equip <= next_turn:
        value += 5
    elif cast + equip > next_turn:
        value -= 5 + min(12, 2 * (cast + equip - next_turn))
    return value


def _cast_penalty(board, chosen):
    drain = 0
    for seat, group in board.boards.items():
        if seat == board.seat:
            continue
        for permanent in group:
            for note in facts(permanent):
                if (note.get("opponent_cast") and note.get("drain_caster") and matches(note, chosen)):
                    drain += note["drain_caster"]
    return drain


def punishable_cast(board, card):
    """A spell can be legal yet lose its caster the game before resolution."""
    if not hasattr(board, "_drain"):
        board._drain = {}
    key = card.get("t", "")
    if key not in board._drain:
        board._drain[key] = _cast_penalty(board, card)
    return board._drain[key]


def growth(board, card):
    """Recurring payoffs matter more while cheap spells can still trigger them."""
    worth = 0.
    for ability, note in card.get("forecast", {}).items():
        ops = card.get("effects", {}).get(ability, {})
        if note.get("own_cast") and {"draw", "create_token", "place_counters", "damage_each_opponent"} & ops.keys():
            # The continuation evaluator prices individual partners after
            # allocating a line's mana. This term is the reusable engine.
            worth += 5
        if note.get("trigger") == "land.enter" and {"draw", "create_token"} & ops.keys():
            worth += 5
        if note.get("trigger") == "cast.cost.modify":
            worth += 3
    if mana_source(card) and "Land" not in card.get("t", "") and board.lands <= 4:
        worth += max(0, 9 - 2 * number(card.get("mv")))
    if any(n.get("free_attach") for n in facts(card)):
        worth += max(0., gear_value(board, card)) * .7
    return worth


def target_value(board, ref, ops):
    """Recognize visible engines, shields and removal already pending on this object."""
    target = board.cards.get(ref, {})
    owner = board.controller.get(ref)
    if owner not in board.players or owner == board.seat or target.get("zone") != "bf":
        return 0.
    score = 0.
    if _shield(target):
        score += 15
    elif "p" in target and any(_shield(guard) for guard in board.boards[owner]):
        # A visible, ready protector may intercept removal aimed at a different creature.
        score -= 24
    for note in facts(target):
        if note.get("drain_caster") and note.get("opponent_cast"):
            exposed = sum(matches(note, c) and "Land" not in c.get("t", "") for c in board.hand)
            score += 8 + min(14, 2 * exposed)
        elif note.get("own_cast") and visible_ops(target).get("_engine"):
            score += 6
        elif note.get("trigger") == "land.enter" and visible_ops(target).get("_engine"):
            score += 6
        elif note.get("trigger") == "cast.cost.modify":
            score += 3
        elif note.get("self_attack"):
            others = [c for c in board.boards[owner]
                      if "p" in c and number(c["p"]) >= note.get("minimum_power", 0)]
            score += len(others) * (number(note.get("team_power")) + 2 * ("trample" in note.get("team", ())))
    if "restrict_attached" in ops:
        score -= 7 * any(note.get("trigger") == "spell.cast" for note in facts(target))
    if any(a.get("at") == ref and "restrict_attached" in visible_ops(a)
           for group in board.boards.values() for a in group):
        score -= 13
    return score


def reserve_flexible_damage(board, candidate, card, refs, ops):
    """Keep a flexible answer when a visible commander could exploit spending it early."""
    if candidate.kind != "cast" or not refs or number(ops.get("damage")) <= 0 or board.stack:
        return False
    schema = candidate.action.get("target_schema") or {}
    attack = number(ops["damage"])
    if "permanent" not in schema.get("categories", ()) or "player" not in schema.get("categories", ()):
        return False
    if any(note.get("own_cast") and matches(note, card) for c in board.boards[board.seat] for note in facts(c)):
        return False
    if any(r in board.players and board.players[r]["life"] <= attack * 2 + board.future_damage[board.seat]
           for r in refs):
        return False
    for r in refs:
        target = board.cards.get(r, {})
        if (r not in board.players and (power(target) >= 2 or target.get("cmd") or mana_source(target)
                or visible_ops(target).get("_engine") or _shield(target))):
            return False
    for seat, player in board.players.items():
        if seat == board.seat:
            continue
        sources = sum("Land" in c.get("t", "") or mana_source(c) for c in board.boards[seat])
        for obj in player.get("cmd", ()):
            general = board.cards.get(obj.get("id"), {})
            if (0 < number(general.get("q")) <= attack and number(general.get("mv")) + number(general.get("cmd_tax")) <= sources + 1
                    and not keywords(general).intersection({"indestructible", "hexproof", "shroud"})
                    and (power(general) >= 3 or any(
                        f.get("drain_caster") or f.get("own_cast") or f.get("trigger") == "creature.attacks"
                        for f in facts(general)))):
                return True
    return False


def _colors(card):
    colors = card.get("colors")
    if colors:
        return tuple(colors)
    return ("colorless",)


def _attacking(board, ref):
    return board.combat.get("atk", {}).get(ref)


def _threats(board, refs):
    return [board.cards.get(row["id"], {}) for row in board.stack
            if row.get("ctl") != board.seat and any(r in row.get("targets", ()) for r in refs)]


def _interceptors(board, ref):
    blocked = board.combat.get("blk", {})
    if ref in blocked:
        return [board.cards[b] for b in blocked[ref] if b in board.cards]
    if (defender := _attacking(board, ref)) in board.players and board.turn.get("step") == "declare_attackers":
        card = board.cards.get(ref, {})
        if "p" not in card:
            return []
        attacker = Unit.read(card)
        return [c for c in board.boards[defender] if "p" in c and intercept(Unit.read(c), attacker)]
    return [board.cards[a] for a, row in blocked.items() if ref in row and a in board.cards]


def protection(board, card, info, refs, ops):
    """Commit ordinary protective effects in response to a concrete threat or profitable combat."""
    granted = info.get("granted")
    if not refs or granted not in ("protection", "hexproof", "indestructible", "shroud"):
        return None
    friendly = tuple(r for r in refs if board.controller.get(r) == board.seat)
    if not friendly:
        return None
    danger = _threats(board, friendly)
    if danger:
        impact = max(body_value(board.cards.get(r, {})) for r in friendly)
        return 42. + impact, "Protect the target of an opposing effect"
    if "modify_stats_until_end_of_turn" in ops or "place_counters" in ops:
        return None
    for ref in friendly:
        body = board.cards[ref]
        guards = _interceptors(board, ref)
        if not guards:
            continue
        if granted == "protection" and _attacking(board, ref) and board.turn.get("step") == "declare_attackers":
            groups = Counter(color for c in guards for color in _colors(c)
                             if color in info.get("protection_colors", ()))
            if groups and max(groups.values()) >= len(guards):
                return 15. + power(body), "Get past blockers that share a color"
        elif (granted != "hexproof" and board.turn.get("step") == "declare_blockers"
              and (sum(power(c) for c in guards) >= number(body.get("q"))
                   or any("deathtouch" in keywords(c) for c in guards))):
            return 18. + body_value(body), "Protect a creature facing lethal combat damage"
    if "draw" not in ops and not _boost(card):
        return -8., "Reserve protection until it changes an outcome"
    return None


def protection_choice(board, candidate):
    """Use the actual threatening color, preserving all other menu choices."""
    choice = candidate.choices.get("choice")
    if not isinstance(choice, str) or choice not in (*"WUBRG", "colorless"):
        return
    context = board.context
    ref = context.get("stack") or context.get("source")
    if not isinstance(ref, str):
        return
    source = board.cards.get(ref, {})
    if not any(note.get("granted") == "protection" for note in facts(source)):
        return
    fields = (candidate.action.get("form") or {}).get("fields", ())
    if len(fields) != 1 or fields[0].get("name") != "choice":
        return
    options = [o["value"] for o in fields[0].get("options", ()) if o.get("available", True)]
    refs = source.get("targets", ())
    threats = _threats(board, refs)
    if not threats:
        threats = [c for r in refs for c in _interceptors(board, r)]
    colors = Counter(color for c in threats for color in _colors(c) if color in options)
    if colors:
        candidate.choices["choice"] = max(colors, key=colors.get)


def spends_critical_guard(board, card, cost, info, ops, refs):
    """Keep a real blocker through a declaration when there is no immediate need to spend it."""
    ref = card.get("id")
    if (not ref or "p" not in card or card.get("tap") or _threats(board, (ref,))
            or ref in board.combat.get("atk", {}) or "defender" in keywords(card) and not cost.get("tap")):
        return False
    step = board.turn.get("step")
    if step in ("declare_blockers", "combat_damage", "end_combat", "end_step"):
        return False
    removal = cost.get("remove_source_counter") or {}
    if (isinstance(removal, dict) and removal.get("counter_name") == "+1/+1"
            and number(card.get("q")) - number(card.get("dmg")) <= number(removal.get("amount"))
            and info.get("controller_life", 0) > 0 and not board.stack):
        return True
    if not cost.get("tap") or not refs or not {"double_counters_on_targets", "place_counters"}.intersection(ops):
        return False
    if any(power(board.cards.get(r, {})) * 2 >= min((p["life"] for s, p in board.players.items()
                                                    if s != board.seat), default=1000) for r in refs):
        return False
    guards = sum("p" in c and not c.get("tap") for c in board.boards[board.seat])
    for seat, cards in board.boards.items():
        attackers = sorted((power(c) for c in cards if "p" in c and "defender" not in keywords(c)), reverse=True)
        if seat != board.seat and sum(attackers[max(0, guards - 1):]) >= board.me["life"]:
            return True
    return False


def wait_on_stack(board, card, ops, refs):
    if not board.stack or COUNTERS.intersection(ops):
        return False
    top = board.stack[0]
    # Do not spend two removal spells before the opponent even has to respond.
    if top.get("ctl") == board.seat:
        if any(r in top.get("targets", ()) for r in refs) and REMOVAL.intersection(ops):
            return True
        if not _threats(board, refs) and not _threats(board, (card.get("id"),)):
            return True
    return False


def result_reward(board, info, refs):
    kind = info.get("reward_for")
    if not kind or not refs:
        return None
    types = _words(board.cards.get(refs[0], {}))
    success = ("creature" in types if kind == "creature" else
               bool(types & {"creature", "artifact", "enchantment", "land", "planeswalker", "battle"}))
    if not success:
        return -2., "Wait for a card that yields a benefit"
    return 17., "Choose an eligible card for the extra reward"
