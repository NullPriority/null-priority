"""Navigator estimates for cast options that change what remains on the battlefield."""
from __future__ import annotations

from .local_ai_observation import keywords, number


def temporary_cast(board, choice):
    """Marks belong to Navigator's current view and to one selected alternative, never the card."""
    marked = getattr(board, "_temporary_casts", ())
    if not marked:
        return False
    option = choice.choices.get("cost_option")
    return isinstance(option, str) and (choice.action.get("id"), option) in marked


def _evoke(board, choice, card):
    option = choice.choices.get("cost_option")
    if not isinstance(option, str) or "evoke" not in keywords(card):
        return None
    index = option.removeprefix("evoke-hybrid-")
    if option != "evoke" and not (index != option and index.isascii() and index.isdigit() and not index.startswith("0")):
        return None
    if not any(q.get("id") == option and q.get("kind") == "alternate"
               for q in choice.action.get("cost_options", ())):
        return None
    # The sacrifice is itself an entry trigger. Don't predict it under known suppression.
    if any(f.get("silences_entry") or f.get("silences_creature_events")
           for group in board.boards.values() for unit in group for f in unit.get("forecast", {}).values()):
        return None
    if not hasattr(board, "_temporary_casts"):
        board._temporary_casts = set()
    board._temporary_casts.add((choice.action["id"], option))

    from .local_ai_disruption import entry_window
    from .local_ai_synergy import _trigger_reward

    answer = entry_window(board, card)
    if answer is not None:
        return answer
    weakest = min((p["life"] for seat, p in board.players.items() if seat != board.seat), default=40)
    gain = 0.
    for key, note in card.get("forecast", {}).items():
        if note.get("trigger") != "permanent.enter.self":
            continue
        effects = card.get("effects", {}).get(key, {})
        if not note.get("targets_players") and number(effects.get("draw")) > board.me.get("lib_n", 99):
            return -90., "Avoid drawing more cards than remain in the library"
        gain += _trigger_reward(effects, note, weakest)
    if gain > 0:
        return gain, "Use the entry effect before the evoke sacrifice"
    return -1., "Save the card until its temporary effect can help"


def _clear_exposed_board(board, ops, info, life_change):
    """Compare the same return attack with and without the exposed creatures."""
    if ("destroy_all" not in ops or set(ops) - {"destroy_all", "life"}
            or not info.get("destroy_creatures") or info.get("limited_destruction")
            or board.stack or len(board.players) != 2 or board.turn.get("active") != board.seat
            or board.turn.get("phase") not in ("precombat_main", "postcombat_main")
            or any(len(group) > 16 for group in board.boards.values())
            or any("p" in unit for unit in board.boards[board.seat])):
        return None
    rival = next(s for s in board.players if s != board.seat)
    enemies = board.boards[rival]
    victims = {u["id"] for u in enemies if "p" in u and not (u.get("ctr") or {}).get("shield")
               and not keywords(u).intersection({"indestructible", "persist", "undying"})}
    if len(victims) < 2 or any(note.get("trigger") == "creature.dies"
                               for u in enemies for note in u.get("forecast", {}).values()):
        return None
    from .local_ai_race import next_attack

    if not next_attack(board)[0]:
        return None
    fatal, damage = next_attack(board, excluded=victims)
    if fatal or damage >= board.me["life"] + min(0, life_change):
        return None
    return 136. - min(24, damage) + min(4, len(victims) - 1), "Clear multiple threats before the lethal return attack"


def cast_outcome(board, choice, card, ops, info, life_change):
    if choice.kind != "cast":
        return None
    return _evoke(board, choice, card) or _clear_exposed_board(board, ops, info, life_change)
