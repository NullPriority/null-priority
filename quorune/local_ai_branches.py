"""Bounded alternatives inside an action. Restrict a menu, then complete the whole form again."""
from __future__ import annotations

from itertools import combinations, islice

from .local_ai_choices import complete
from .local_ai_dynamics import operations, source
from .local_ai_features import description
from .local_ai_next_choices import _aim
from .local_ai_observation import number, value
from .local_ai_scoring import Candidate
from .local_ai_targets import _modes


def _branches(form, initial):
    variants = form.get("variants")
    if not variants or variants.get("when"):
        yield form, None
        return
    field = variants["field"]
    selected = initial.get(field)
    options = sorted(variants["options"], key=lambda opt: opt["value"] != selected)
    for option in options[:8]:
        yield {**form, "variants": {**variants, "default": option["value"], "options": [option]}}, option


def _replace(form, option, fields):
    if option is None:
        return {**form, "fields": fields}
    variants = {**form["variants"], "options": [{**option, "fields": fields}]}
    return {**form, "variants": variants}


def _targets(field, board, ops, threats):
    schema = field["schema"]
    if schema.get("legal_modes"):
        if not schema.get("mode_schemas"):
            return
        for modes in islice(_modes(schema), 10):
            if not modes:
                continue
            reduced = {**schema, "legal_modes": modes, "legal_mode_counts": [len(modes)]}
            if schema.get("legal_mode_pairs"):
                reduced["legal_mode_pairs"] = [modes]
            yield {**field, "schema": reduced}
        return
    groups = schema.get("groups", ())
    if len(groups) != 1 or groups[0].get("max", 1) != 1:
        return
    group = groups[0]
    legal = group.get("legal_refs", ())
    if len(legal) < 2:
        return
    # Keep the most attractive cards and all player finishes in small pods.
    # Friendly rescues and the owners of imminent hazards deserve their own probes.
    aim = {r: _aim(board, ops, threats, r) for r in legal}
    threatened = {r for row in board.stack for r in row.get("targets", ())}
    attackers = board.combat.get("atk", {})
    special = [r for r in legal if r in board.players or r in threatened or r in attackers]
    ranked = sorted(legal, key=lambda r: -aim[r])
    for ref in list(dict.fromkeys([*ranked[:2], *special, *ranked]))[:8]:
        restricted = {**schema, "groups": [{**group, "legal_refs": [ref]}]}
        yield {**field, "schema": restricted}


def _payments(field, board):
    if (field.get("control") != "refs" or field.get("minimum") != 1 or field.get("maximum") != 1
            or field.get("name") not in ("sacrifice_cards", "cost_cards")
            or set(field) - {"control", "name", "minimum", "maximum", "required", "options", "label", "distinct"}):
        return
    choices = [o for o in field.get("options", ()) if o.get("available", True)]
    if len(choices) < 2:
        return
    low = min(choices, key=lambda o: (o["value"] in board.mana_sources, value(board.cards.get(o["value"], {}))))
    high = max(choices, key=lambda o: number(board.cards.get(o["value"], {}).get("p")))
    yield {**field, "options": [low]}
    if high != low:
        yield {**field, "options": [high]}
    # A middle-sized sacrifice can be just enough, preserving a better attacker.
    if len(choices) <= 5:
        for item in choices:
            if item not in (low, high):
                yield {**field, "options": [item]}
    else:
        sturdy = max(choices, key=lambda o: number(board.cards.get(o["value"], {}).get("q")))
        if sturdy not in (low, high):
            yield {**field, "options": [sturdy]}


def _divisions(form, candidate, board, budget):
    """Partition an announced amount over small legal player sets."""
    if not description(source(board, candidate)).get("divided"):
        return
    option_key = (form.get("variants") or {}).get("field")
    for branch, option in _branches(form, candidate.choices):
        if option and option["value"] != candidate.choices.get(option_key):
            continue
        fields = (option or branch).get("fields", ())
        if len(fields) != 1 or fields[0].get("control") != "targets":
            continue
        field = fields[0]
        schema = field["schema"]
        rule = schema.get("damage_allocation", {})
        total = rule.get("total")
        groups = schema.get("groups", ())
        if (len(groups) != 1 or type(total) is not int or not 1 <= total <= 20
                or set(rule) - {"schema_version", "total"} or schema.get("legal_modes")):
            continue
        group = groups[0]
        legal = [r for r in group["legal_refs"] if r in board.players and r != board.seat]
        for count in range(min(total, len(legal), group.get("max", 1)), max(1, group.get("min", 1)) - 1, -1):
            for seats in combinations(legal, count):
                if not budget.expand():
                    return
                limited = {**group, "legal_refs": list(seats), "min": count, "max": count}
                new_field = {**field, "schema": {**schema, "groups": [limited]}}
                restricted = _replace(branch, option, [new_field])
                try:
                    reply = complete(board, {**candidate.action, "form": restricted}, candidate.effects, budget)
                except ValueError:
                    continue
                if set(reply.get("damage_allocation", {})) != set(seats):
                    continue
                amounts = dict.fromkeys(seats, 1)
                remaining = total - count
                for seat in sorted(seats, key=lambda s: board.players[s]["life"]):
                    extra = min(remaining, max(0, board.players[seat]["life"] - 1))
                    amounts[seat] += extra
                    remaining -= extra
                amounts[seats[-1]] += remaining
                reply["damage_allocation"] = amounts
                yield Candidate(candidate.action, reply, candidate.effects)


def _probes(form, candidate, board, threats):
    ops = operations(board, candidate)
    for restricted, option in _branches(form, candidate.choices):
        if option and candidate.choices.get(form["variants"]["field"]) != option["value"]:
            yield restricted
        fields = list((option or form).get("fields", ()))
        target = next((i for i, f in enumerate(fields) if f.get("control") == "targets"), None)
        payments = [(i, choice) for i, f in enumerate(fields) for choice in _payments(f, board)]
        for i, choice in payments:
            yield _replace(restricted, option, fields[:i] + [choice] + fields[i + 1:])
        if target is None:
            continue
        for pref in _targets(fields[target], board, ops, threats):
            narrowed = fields[:target] + [pref] + fields[target + 1:]
            yield _replace(restricted, option, narrowed)
            for i, choice in payments:
                yield _replace(restricted, option, narrowed[:i] + [choice] + narrowed[i + 1:])


def alternatives(board, candidate, threats, budget):
    """The original completion remains available on every exit path."""
    form = candidate.action.get("form")
    if not form or form.get("v") != 1:
        return
    seen = [candidate.choices]
    for allocation in islice(_divisions(form, candidate, board, budget), 8):
        if allocation.choices not in seen:
            seen.append(allocation.choices)
            yield allocation
    for narrowed in islice(_probes(form, candidate, board, threats), 16):
        if not budget.expand():
            return
        try:
            answer = complete(board, {**candidate.action, "form": narrowed}, candidate.effects, budget)
        except ValueError:
            continue
        if answer in seen:
            continue
        seen.append(answer)
        yield Candidate(candidate.action, answer, candidate.effects)
