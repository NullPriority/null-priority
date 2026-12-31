"""Bounded native search over projected, already completed spell choices.

The optional accelerator only receives small numeric arrays. Its output is
an ordering of offer indices, never a command, a target or a rules result.
"""
from __future__ import annotations

from itertools import chain, combinations
from time import perf_counter

from .local_ai_budget import resources
from .local_ai_dynamics import source
from .local_ai_horizon import _event_value, _resources_lost
from .local_ai_planning import _compatible
from .local_ai_preview import payable

SYMBOLS = "WUBRGC"


def _kernel():
    import _quorune_rules_native as native

    return getattr(native, "navigator_search", None)


def _hundredths(value):
    return round(100 * min(500., max(-500., value)))


def search_input(board, offers, prices):
    """Build a local dependency graph. Nodes and directed edges have no stable card identifiers."""
    funds = resources(board)
    cards = [source(board, p.candidate) for p in offers]
    flags = [0] * len(cards)
    costs = []
    for i, play in enumerate(offers):
        cost = prices[id(play)]
        if set(cost) - set(SYMBOLS) - {"GENERIC"} or any(type(n) is not int or not 0 <= n <= 65535
                                                          for n in cost.values()):
            return None
        costs.append([cost.get(k, 0) for k in (*SYMBOLS, "GENERIC")])
        for j, other in enumerate(offers[:i]):
            if not _compatible(play, other):
                flags[i] |= 1 << j
                flags[j] |= 1 << i
    silenced = any(note.get("silences_entry") or note.get("silences_creature_events")
                   for group in board.boards.values() for c in group for note in c.get("forecast", {}).values())
    immediate = [[_hundredths(_event_value(c, partner, silenced)) for partner in cards] for c in cards]
    # Delaying a known enabling play is worth only a fraction of using it now.
    future = [[v * 58 // 100 for v in row] for row in immediate]
    pool = [funds.pool.get(k, 0) for k in SYMBOLS]
    sources = [sum(1 << i for i, k in enumerate(SYMBOLS) if k in s.colors) for s in funds.now]
    return [_hundredths(p.score - 6.) for p in offers], costs, pool, sources, flags, immediate, future


def _indices(groups, n, limit):
    """Bound the result independently of the extension and ignore invalid duplicate steps."""
    result = []
    if not isinstance(groups, (tuple, list)) or len(groups) > limit:
        return []
    for row in groups:
        if not isinstance(row, (tuple, list)) or len(row) != 2:
            continue
        path = row[0]
        if (not isinstance(path, (tuple, list)) or not 2 <= len(path) <= 5
                or any(type(i) is not int or not 0 <= i < n for i in path) or len(set(path)) != len(path)):
            continue
        result.append(tuple(path))
    return list(dict.fromkeys(result))


def rank(board, offers, prices, budget, planner):
    """Return a small frontier. Older installations retain the previous whole-choice planner."""
    if (not planner.native or not 2 <= len(offers) <= 12 or len(resources(board).now) > 40
            or any(p.candidate.kind != "cast" for p in offers)):
        return []
    kernel = _kernel()
    left = budget.limit - budget.expansions
    if not kernel or left < 100 or perf_counter() + .004 >= budget.deadline:
        return []
    if not budget.expand():
        return []
    payload = search_input(board, offers, prices)
    if not payload:
        return []
    cap = min(left // 2, 1024)
    start = perf_counter()
    if start + .002 >= budget.deadline:
        return []
    try:
        rows, nodes, pruned = kernel(*payload, cap, min(5, len(offers)), 32, 12)
    except (ValueError, OverflowError, TypeError, RuntimeError):
        planner.native_skipped = True
        return []
    if type(nodes) is not int or not 0 <= nodes <= cap:
        planner.native_skipped = True
        return []
    planner.native_ms = (perf_counter() - start) * 1000
    planner.native_nodes = nodes
    planner.native_pruned = bool(pruned)
    budget.expansions += nodes
    if not budget.expand():
        return []
    return [tuple(offers[i] for i in path) for path in _indices(rows, len(offers), 12)]


def sequences(board, offers, prices, budget, planner, enabled):
    proposals = rank(board, offers, prices, budget, planner) if enabled else []
    if proposals:
        # Reconsider orders that differ in which spell goes first. Price the
        # concrete sacrifices, taps and target dependencies on the Python side.
        yield from ((plan, True) for plan in proposals)
        return
    for plan in chain(combinations(offers, 2), combinations(offers, 3)):
        yield plan, False


def verify(board, plan, price, planner):
    spent, tapped = _resources_lost(plan)
    answer = payable(resources(board), price, spent | tapped)
    if answer is not None:
        planner.mana_previews += 1
    return answer is not False
