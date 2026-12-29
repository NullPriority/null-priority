"""Rank projected card selections, available hands and complete simple targets."""
from __future__ import annotations

from collections import Counter
from itertools import combinations

from .local_ai_combinations import burn_line, finishes_from_hand
from .local_ai_dynamics import LIFT, body_value, operations
from .local_ai_disruption import bounce_value, target_effect, target_impact
from .local_ai_forecast import payment_value, visible_ops
from .local_ai_intent import gear_value, mana_source
from .local_ai_objectives import tutor_priority
from .local_ai_routes import hand_opportunity, send_to_grave
from .local_ai_observation import keywords, number, power, value
from .local_ai_scoring import COUNTERS, REMOVAL, target_score
from .local_ai_targets import select_targets
from .local_ai_strategy import goals
from .local_ai_synergy import payoff_value
from .util import parse_mana_symbols


def _pips(card):
    return Counter(k for k in parse_mana_symbols(card.get("m")) if k in {"W", "U", "B", "R", "G", "C"})


def _curve(cards, commanders):
    lands = [c for c in cards if "Land" in c.get("t", "")]
    colors = Counter(color for land in lands for color in land.get("produced_mana", ()))
    live = early = pressure = 0
    total = 0.
    for card in (*cards, *commanders):
        if "Land" in card.get("t", ""):
            continue
        price = number(card.get("mv"))
        ops = visible_ops(card)
        action = "Creature" in card.get("t", "") or bool(ops.keys() & {"search", "draw", "create_token"})
        missing = sum((_pips(card) - colors).values())
        if not missing and price <= len(lands):
            live += 1
            early += int(price <= 2)
            pressure += int(action and price <= 3)
        total += min(6., .38 * value(card)) + bool(ops.keys() & (COUNTERS | REMOVAL)) * 1.3
        total -= 1.8 * missing + max(0, price - len(lands) - 1) * 1.4
    return len(lands), live, early, pressure, total


def mulligan(board):
    """Treat a cheap mana rock as a play only when the observed hand can pay for it."""
    ctx = board.context
    if ctx.get("mulligan_reason_required", True) or not board.hand:
        return None
    taken = ctx.get("mulligans_taken", 0)
    free = taken < ctx.get("free_mulligans", 0)
    paid = max(0, taken - ctx.get("free_mulligans", 0))
    commanders = [board.cards[c["id"]] for c in board.me.get("cmd", ()) if c.get("id") in board.cards]
    lands, live, early, pressure, _ = _curve(board.hand, commanders)
    if paid >= 2:
        return not lands and paid < 3
    if lands < 2:
        if lands == 1 and not free:
            land = next(c for c in board.hand if "Land" in c.get("t", ""))
            colors = Counter(land.get("produced_mana", ()))
            if early >= 2 and any(mana_source(c) and "Land" not in c.get("t", "")
                                  and number(c.get("mv")) <= 1 and not (_pips(c) - colors)
                                  for c in board.hand):
                return False
        return not (lands and early and paid)
    if lands > 5:
        return True
    if paid:
        return False
    if lands in (2, 3) and not pressure and live == 1:
        # A castable mana artifact is not a plan if all of our actual plays
        # remain stranded even after it enters. A functioning fixer is fine.
        available = Counter(s for c in board.hand if "Land" in c.get("t", "")
                            for s in c.get("produced_mana", ()))
        rocks = [c for c in board.hand if "Land" not in c.get("t", "") and mana_source(c)
                 and number(c.get("mv")) <= lands and not (_pips(c) - available)]
        if rocks and all(c.get("produced_mana") for c in rocks):
            available.update(s for c in rocks for s in c["produced_mana"])
            if not any(number(c.get("mv")) <= lands + 1 and not (_pips(c) - available)
                       for c in (*board.hand, *commanders) if c not in rocks and "Land" not in c.get("t", "")):
                return True
    if not live and (free or lands >= 3):
        return True
    if free and live and hand_opportunity(board, board.hand, commanders, lands) >= 3:
        return False
    if free and (lands == 5 and not pressure or not early and not pressure):
        return True
    if lands == 2 and not early:
        return True
    return False


def _keep(board, chosen):
    cards = [c for c in board.hand if c["id"] not in chosen]
    commanders = [board.cards[c["id"]] for c in board.me.get("cmd", ()) if c.get("id") in board.cards]
    lands, live, early, pressure, value_sum = _curve(cards, commanders)
    return (value_sum + hand_opportunity(board, cards, commanders, lands) + 2 * min(live, 3) + 2 * min(early, 2) + 2 * min(pressure, 2)
            - 14 * max(0, 2 - lands) - 3 * abs(lands - min(3, (len(cards) + 1) // 2)))


def _search_score(board, card, destination):
    if "Land" in card.get("t", ""):
        colors = card.get("produced_mana", ())
        needs = [board.color_need(c) for c in colors]
        return (10 if board.lands <= 2 else 2) + max(needs, default=0) + .4 * len(colors)
    if destination == "hand" and finishes_from_hand(board, card):
        return 300.
    worth = body_value(card) + gear_value(board, card) + goals(board).affinity(card) + payoff_value(board, card)
    ops = visible_ops(card)
    worth += tutor_priority(board, card, destination)
    if destination == "battlefield":
        return worth + (5 if "_engine" in ops else 0)
    live = max(board.available, board.lands) + 1
    price = number(card.get("mv"))
    worth -= 4 * max(0, price - live) + 3 * sum((_pips(card) - board.sources).values())
    if (REMOVAL | COUNTERS).intersection(ops):
        danger = max((p for s, p in board.future_damage.items() if s != board.seat), default=0)
        worth += 17 if danger >= board.me["life"] else min(8, danger)
    if "draw" in ops:
        worth += max(0, 6 - len(board.hand))
    return worth


def _look(board, candidate, budget):
    """Exchange one selected card with one alternative in a plain hand/bottom partition."""
    field, *rest = (candidate.action.get("form") or {}).get("fields", ()) or [{}]
    chosen = candidate.choices.get("cards")
    if (rest or field.get("control") != "ordered_partition" or not isinstance(chosen, dict)
            or set(chosen) != {"hand", "bottom"} or len(chosen["hand"]) != 1
            or set(field) - {"name", "label", "control", "partitions", "options", "required", "complete", "distinct"}
            or not budget.expand()):
        return
    options = chosen["hand"] + chosen["bottom"]
    if any(r not in board.cards for r in options):
        return
    best = max(options, key=lambda ref: _search_score(board, board.cards[ref], "hand"))
    if best != chosen["hand"][0]:
        candidate.choices["cards"] = {"hand": [best], "bottom": [r for r in options if r != best]}


def _order_library(board, candidate, budget):
    form = candidate.action.get("form") or {}
    fields = form.get("fields", ())
    if len(fields) != 1 or form.get("variants") or fields[0].get("name") != "cards":
        return
    field = fields[0]
    result = candidate.choices.get("cards")
    options = [o["value"] for o in field.get("options", ()) if o.get("available", True)]
    if (not options or len(options) != len(set(options)) or any(r not in board.cards for r in options)
            or not budget.expand()):
        return
    scores = {r: _search_score(board, board.cards[r], "hand") for r in options}
    options.sort(key=lambda r: -scores[r])
    if board.context.get("operation") == "put_hand_cards_on_library_top":
        if (not isinstance(result, list) or field.get("control") != "refs"
                or set(field) - {"name", "label", "required", "control", "options", "minimum",
                                 "maximum", "distinct", "ordered", "order"}):
            return
        # Preserve spells that win now. Return the best of the surplus cards first.
        if result:
            candidate.choices["cards"] = options[-len(result):]
        return
    if not isinstance(result, dict) or "top" not in result or len(result) != 2:
        return
    other = next(k for k in result if k != "top")
    if (other not in ("bottom", "graveyard") or field.get("control") != "ordered_partition"
            or not field.get("complete") or set(result["top"] + result[other]) != set(options)):
        return
    if any("minimum" in p or "maximum" in p for p in field["partitions"].values()):
        return
    top = [r for r in options if scores[r] >= 3 or (
        "Land" in board.cards[r].get("t", "") and board.lands < goals(board).target_mana)]
    if other == "graveyard":
        top = [r for r in top if send_to_grave(board, board.cards[r], board.hand) < 5.]
    keep = set(top)
    candidate.choices["cards"] = {"top": top, other: [r for r in options if r not in keep]}


def card_selection(board, candidate, budget):
    """Only independent, fixed-domain choices. Keep any dependent payment intact."""
    if board.kind == "semantic.choice" and board.context.get("operation") in (
            "scry", "surveil", "put_hand_cards_on_library_top"):
        _order_library(board, candidate, budget)
        return
    if board.kind == "semantic.choice" and board.context.get("operation") == "fixed_library_selection":
        _look(board, candidate, budget)
        return
    if board.kind not in {"semantic.search", "mulligan.bottom", "choice.apnap", "cleanup.discard"}:
        return
    form = candidate.action.get("form") or {}
    fields = form.get("fields", ())
    if (not fields or form.get("variants") or any(f.get("name") != "entry_pay_life" for f in fields[1:])):
        return
    field = fields[0]
    name = field.get("name")
    if name not in {"search_cards", "search_card", "cards"} or set(field) - {
        "name", "label", "required", "control", "options", "minimum", "maximum", "default"
    }:
        return
    original = candidate.choices.get(name)
    if not original or "options" not in field:
        return
    options = [o["value"] for o in field["options"] if o.get("available", True)]
    if not options or any(r not in board.cards for r in options):
        return
    if board.kind in ("choice.apnap", "cleanup.discard"):
        if (name == "cards" and isinstance(original, list)
                and all(board.cards[r].get("zone") == "hand" for r in options)
                and budget.expand()):
            protected = burn_line(board)
            if protected:
                options.sort(key=lambda r: (r in protected, payment_value(board, r)))
                candidate.choices[name] = options[:len(original)]
        return
    if board.kind == "mulligan.bottom":
        if name == "cards" and isinstance(original, list) and len(options) <= 8:
            best = _keep(board, original)
            for chosen in combinations(options, len(original)):
                if not budget.expand():
                    break
                score = _keep(board, chosen)
                if score > best:
                    candidate.choices[name], best = list(chosen), score
    else:
        destination = (board.context.get("search_spec") or {}).get("destination")
        if destination not in ("hand", "battlefield", "library_top") or not budget.expand():
            return
        options.sort(key=lambda ref: -_search_score(board, board.cards[ref], destination))
        candidate.choices[name] = options[:len(original)] if isinstance(original, list) else options[0]


def _counters(card):
    counters = card.get("ctr") or {}
    return number(counters.get("+1/+1")) - number(counters.get("-1/-1"))


def _friendly(ops):
    return ({"search", "double_counters_on_targets", "place_counters", "attach", "unblockable",
             "grant_keyword_until_end_of_turn", "add_counter_selected", "untap", "draw"} & ops.keys()
            and not REMOVAL.intersection(ops))


def _aim(board, ops, threats, ref):
    card = board.cards.get(ref, {})
    owner = board.controller.get(ref, ref)
    self_target = owner == board.seat
    if _friendly(ops):
        if "draw" in ops and ref in board.players and ops["draw"] > board.players[ref].get("lib_n", 999):
            return -500 if self_target else 500
        if not self_target:
            return -100
        if "double_counters_on_targets" in ops:
            return 6 * _counters(card) + bool(_counters(card)) * power(card)
        if "attach" in ops or "unblockable" in ops or "place_counters" in ops:
            turn = board.turn
            soon = turn.get("active") == board.seat and turn.get("phase") != "postcombat_main"
            haste = ops.get("_haste") and card.get("summoning_sick")
            ready = not (card.get("tap") or (card.get("summoning_sick") and not haste) or "defender" in keywords(card))
            keys = keywords(card)
            bonus = sum(3 for k in ("double strike", "lifelink", "trample", "hexproof") if k in keys)
            bonus += (3 if "unblockable" not in ops else -3) * ("flying" in keys)
            if soon and ready and haste:
                bonus += 7 + power(card)
            return bonus + (9 if soon and ready else 0) + .6 * power(card) + 2 * bool(card.get("cmd"))
        if "untap" in ops and not card.get("tap"):
            return -5
    score = target_score(board, ops, ref)
    if self_target or score >= 100 or not REMOVAL.intersection(ops):
        return score
    score += 10 * threats.get(owner, 0)
    if ref in board.players:
        damage = number(ops.get("damage")) + number(ops.get("lose_life"))
        life = board.players[ref]["life"]
        if damage and life <= damage + board.future_damage[board.seat] and not any(
            "p" in c and not c.get("tap") for c in board.boards[ref]
        ):
            score += 8
        return score
    if not card:
        return score
    if "destroy" in ops and "indestructible" in keywords(card):
        return -100
    if card.get("zone") == "bf":
        score += 3 * bool(keywords(card) & {"lifelink", "double strike", "deathtouch", "trample"})
        score += 4 * bool(card.get("cmd")) + 2 * bool(card.get("at")) + target_impact(board, ref)
        if LIFT.intersection(ops):
            score += bounce_value(board, card)
        if any(ref in item.get("targets", ()) and REMOVAL.intersection(visible_ops(board.cards[item["id"]]))
               for item in board.stack):
            score -= 60
    return score


def target_alternative(board, candidate, threats, budget):
    """Re-run the existing typed solver on a narrower preference, preserving its relations and price."""
    original = candidate.choices.get("targets") or {}
    if (not original or len(original) > 2 or any(len(v) != 1 for v in original.values())
            or set(candidate.choices) - {"targets", "cost_option", "x"}):
        return
    ops = operations(board, candidate)
    if board.kind == "semantic.target":
        stack = board.context.get("stack")
        effect = board.cards.get(stack, {}) if isinstance(stack, str) else {}
        if any(tag.get("granted") == "haste" for tag in effect.get("forecast", {}).values()):
            ops = {**ops, "_haste": True}
        if op := target_effect(board):
            ops = {op: 1}
    if not (_friendly(ops) or REMOVAL.intersection(ops)) or COUNTERS.intersection(ops):
        return
    form = candidate.action.get("form") or {}
    if form.get("variants") or any(f.get("name") not in {"targets", "cost_option", "x"}
                                   for f in form.get("fields", ())):
        return
    field = next((f for f in form.get("fields", ()) if f.get("name") == "targets"), None)
    if field is None and board.kind == "semantic.target":
        field = {"name": "targets", "schema": board.context.get("target_schema", {})}
    if not field:
        return
    schema = field["schema"]
    groups = schema.get("groups", ())
    if (len(groups) != len(original) or schema.get("legal_modes")
            or any(g.get("id", "target") not in original or not g.get("legal_refs") for g in groups)):
        return
    narrowed = []
    fighter = 0
    for group in groups:
        if not budget.expand():
            return
        refs = group["legal_refs"]
        def priority(ref):
            card = board.cards.get(ref, {})
            if "creature_power_damage" in ops and card:
                if board.controller.get(ref) == board.seat:
                    return 3 * number(card.get("p")) + 20 * ("deathtouch" in keywords(card))
                if fighter < number(card.get("q")) - number(card.get("dmg")):
                    return -80
            return _aim(board, ops, threats, ref)
        preferred = max(refs, key=priority)
        if "creature_power_damage" in ops and board.controller.get(preferred) == board.seat:
            user = board.cards[preferred]
            fighter = 100 if "deathtouch" in keywords(user) else number(user.get("p"))
        narrowed.append({**group, "legal_refs": [preferred]})
    if all(g["legal_refs"] == original[g.get("id", "target")] for g in narrowed):
        return
    restricted = {**field, "schema": {**schema, "groups": narrowed}}
    try:
        replacement = select_targets(restricted, candidate.choices, board, ops, budget)
    except ValueError:
        return
    if set(replacement) == {"targets"} and all(len(v) == 1 for v in replacement["targets"].values()):
        candidate.choices.update(replacement)


def useful_benefit(board, ops, refs):
    if not refs or not _friendly(ops):
        return None
    if "draw" in ops and any(r in board.players and ops["draw"] > board.players[r].get("lib_n", 999) for r in refs):
        return None
    if all(board.controller.get(r, r) != board.seat for r in refs):
        return -8, "Avoid developing an opponent's resources"
    if "double_counters_on_targets" in ops:
        extra = max((_counters(board.cards.get(r, {})) for r in refs), default=0)
        return (8 + 4 * extra if extra > 0 else -6), "Grow an existing counter investment"
    if "search" in ops and all(r in board.players for r in refs):
        return 14 - board.lands, "Direct the search to our own seat"
    return None
