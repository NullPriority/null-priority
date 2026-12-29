"""Complete dependent search and persistent resource choices using seat-authorized domains."""
from __future__ import annotations

from collections import Counter

from .entry_designations import ENTRY_DESIGNATION_HANDLER_ID, EXCLUDED_COLOR_ENTRY_HANDLER_ID
from .local_ai_observation import number
from .util import parse_mana_symbols

COLORS = frozenset("WUBRG")


def selection_grant(decision):
    """Restore destination roles after sorted transport without mutating the caller's form."""
    if (decision.get("kind") != "semantic.choice"
            or (decision.get("ctx") or {}).get("operation") != "fixed_library_selection"):
        return decision
    actions = []
    for action in decision["legal_actions"]:
        form = action.get("form") or {}
        fields = list(form.get("fields", ()))
        for i, field in enumerate(fields):
            if field.get("control") != "ordered_partition" or field.get("name") != "cards":
                continue
            groups = field["partitions"]
            selected = next((key for key in ("hand", "battlefield", "top") if key in groups), None)
            if selected is not None and next(iter(groups)) != selected:
                fields[i] = {**field, "partitions": {selected: groups[selected], **groups}}
                action = {**action, "form": {**form, "fields": fields}}
        actions.append(action)
    return {**decision, "legal_actions": actions}


def choose_land_pair(board, candidate):
    """A flat reference list can carry an extra relation in the issued choice schema."""
    rule = candidate.action.get("choice_schema") or {}
    if rule.get("field") != "search_cards" or board.kind != "semantic.search":
        return
    pair = rule.get("pair_constraint") or {}
    original = candidate.choices.get("search_cards", ())
    if pair.get("kind") != "shared_land_type" or len(original) != 2:
        return
    fields = (candidate.action.get("form") or {}).get("fields", ())
    if len(fields) != 1 or fields[0].get("name") != "search_cards":
        return
    offered = set(rule.get("legal_refs", ()))
    refs = [row["value"] for row in fields[0].get("options", ())
            if row.get("available", True) and row["value"] in offered]
    types = pair.get("land_types", {})
    best = None
    first = {}
    for ref in refs:
        score = sum(board.color_need(c) for c in board.cards.get(ref, {}).get("produced_mana", ()))
        for subtype in types.get(ref, ()):
            if subtype in first:
                value, other = first[subtype]
                if ref != other and (best is None or score + value > best[0]):
                    best = score + value, [other, ref]
            if subtype not in first or score > first[subtype][0]:
                first[subtype] = score, ref
    if best:
        candidate.choices["search_cards"] = best[1]
    elif rule.get("minimum", 0) <= 1:
        candidate.choices["search_cards"] = list(original[:1])


def _source(board, ref):
    card = board.cards.get(ref)
    if not card and board.stack and board.stack[0].get("ctl") == board.seat:
        card = board.cards.get(board.stack[0]["id"])
    if not card:
        return None
    return next((row for row in card.get("forecast", {}).values() if row.get("designated_mana")), None)


def _colors(board, chosen):
    if board.kind != "replacement.order" or not isinstance(chosen, str):
        return None
    prefix, _, color = chosen.rpartition(":")
    kind, _, remainder = prefix.partition(":")
    if kind not in (ENTRY_DESIGNATION_HANDLER_ID, EXCLUDED_COLOR_ENTRY_HANDLER_ID) or color not in COLORS:
        return None
    ref = remainder.partition(":")[0]
    if not ref or not _source(board, ref):
        return None
    # Select an actual opaque issued value. Never assemble an identifier.
    choices = {}
    for item in board.context.get("options", ()):
        if item.get("source") != ref or item.get("decline") or not isinstance(item.get("id"), str):
            continue
        before, _, symbol = item["id"].rpartition(":")
        if before == prefix and symbol in COLORS:
            choices[symbol] = item["id"]
    return (ref, choices) if chosen in choices.values() else None


def _need(board, color):
    # A color which unlocks an observed card is stronger evidence than
    # a marginal improvement in access to the remaining unknown cards.
    seen = board.sources[color]
    immediate = board.shortage[color] * 14 + int(not seen) * board.colors[color] * 5
    total = getattr(board, "profile", {}).get("colors", {})
    breadth = total.get(color, 0) / max(1, sum(total.values()))
    return immediate + 9 * breadth / (1 + 8 * seen) + 1 / (1 + seen)


def designate(board, candidate):
    selected = candidate.choices.get("replacement")
    menu = _colors(board, selected)
    if menu is None:
        return
    _, options = menu
    legal = ((candidate.action.get("choice_schema") or {}).get("replacement") or {}).get("legal_values", ())
    domain = [s for s, value in options.items() if value in legal]
    if domain:
        candidate.choices["replacement"] = options[max(domain, key=lambda s: _need(board, s))]


def remember_designation(history, board, reply):
    chosen = reply.choices.get("replacement")
    menu = _colors(board, chosen)
    if menu and not reply.automatic_fallback:
        ref, colors = menu
        color = next(k for k, v in colors.items() if v == chosen)
        history.pending_colors[ref] = color, history.turn


def resource_view(history, board, changed, retry):
    """A designation belongs to this incarnation only, never to a later blink or a different game."""
    if changed:
        history.chosen_colors = {}
        history.pending_colors = {}
    if retry:
        history.pending_colors.clear()
    present = {c["id"]: c for c in board.boards[board.seat]}
    history.chosen_colors = {
        ref: (color, incarnation) for ref, (color, incarnation) in history.chosen_colors.items()
        if ref in present and present[ref].get("incarnation") == incarnation
    }
    for ref, (color, turn) in list(history.pending_colors.items()):
        if ref in present:
            if _source(board, ref):
                history.chosen_colors[ref] = color, present[ref].get("incarnation")
            del history.pending_colors[ref]
        elif history.turn != turn:
            del history.pending_colors[ref]
    # Fresh connections can reconstruct the color from the public object.
    # A current value supersedes the predicted result of our previous choice.
    for ref, permanent in present.items():
        color = permanent.get("chosen_color")
        if isinstance(color, str) and color in COLORS and _source(board, ref):
            history.chosen_colors[ref] = color, permanent.get("incarnation")
    changed_output = False
    for permanent in [*board.hand, *present.values()]:
        if permanent.get("produced_mana"):
            continue
        notes = permanent.get("forecast", {}).values()
        output = {s for note in notes for s in note.get("mana_colors", ())}
        if any(note.get("mana_identity") for note in notes):
            # The color requirements of the submitted deck are a lower bound.
            output.update(k for k in board.profile.get("colors", {}) if k in COLORS)
        if output:
            permanent["produced_mana"] = sorted(output)
            changed_output = True
    if not (history.chosen_colors or changed_output):
        return
    for ref, (color, _) in history.chosen_colors.items():
        descriptor = _source(board, ref)
        if descriptor:
            present[ref]["produced_mana"] = sorted({color, *descriptor.get("fixed_colors", ())})
    board.sources = Counter(c for p in present.values() for c in p.get("produced_mana", ()))
    board.shortage = Counter()
    for card in board.hand:
        if number(card.get("mv")) <= board.lands + 2:
            pips = Counter(s for s in parse_mana_symbols(card.get("m")) if s in COLORS or s == "C")
            board.shortage.update(pips - board.sources)
