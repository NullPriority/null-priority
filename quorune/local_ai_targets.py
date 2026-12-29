"""Bounded dependent selection over the same targeting quotes as the table UI."""
from itertools import chain, combinations, combinations_with_replacement

from .target_forms import SharedPermanentTypePair
from .shared_creature_type_model import canonical_creature_types

from .local_ai_scoring import mode_effects, target_score


def _modes(schema):
    modes = schema.get("legal_modes", [])
    if not modes:
        yield []
        return
    counts = schema.get("legal_mode_counts")
    if counts is None:
        upper = min(len(modes), schema.get("max_modes", schema.get("mode_count", 1)))
        counts = range(schema.get("min_modes", schema.get("mode_count", 1)), upper + 1)
    for count in sorted(counts, reverse=True):
        pairs = schema.get("legal_mode_pairs") if count else None
        for group in pairs if pairs is not None else combinations(modes, count):
            if len(group) == count:
                yield list(group)


def _payable(costs, selected, modes, x):
    if not costs:
        return True
    targets = {r for refs in selected.values() for r in refs}
    adjustments = {}
    for clause in costs["clauses"]:
        matched = len(targets.intersection(clause.get("any_target_refs", ())))
        kind = clause.get("counted_targets")
        count = len(targets) if kind == "all" else matched if kind == "creatures" else int(bool(matched))
        if count:
            adjustments[clause["component_id"]] = count * clause.get("generic", 0)
    size = sum(map(len, selected.values()))
    for price in costs["prices"]:
        if (set(price.get("components", ())) != set(adjustments) or
                sorted(price.get("modes", ())) != sorted(modes) or
                size != price.get("target_count", size) or x > price.get("maximum_x", x)):
            continue
        if "generic_adjustments" not in price or adjustments == {
            row["component_id"]: row["generic"] for row in price["generic_adjustments"]
        }:
            return True
    return False


def _bounds(group, values):
    if group.get("count_from"):
        n = values.get(group["count_from"], 0)
        return n, n
    if group.get("maximum_from"):
        return 0, values.get(group["maximum_from"], 0)
    return group.get("min", 1), group.get("max", 1)


def _allocations(schema, x):
    for name in ("damage_allocation", "target_counter_allocation"):
        if name in schema:
            spec = schema[name]
            amount = spec.get("amount") or {}
            total = spec.get("total", 2 * x if amount.get("double_from") == 6 and x >= 6 else x + amount.get("increment", 0))
            return name, total
    return None, None


def _valid_group(board, group, combo):
    cards = [board.cards.get(r, {}) for r in combo]
    if group.get("distinct_controllers") and len({board.controller.get(r, r) for r in combo}) != len(combo):
        return False
    if group.get("same_owner") and len({c.get("owner", board.controller.get(r)) for r, c in zip(combo, cards)}) > 1:
        return False
    if group.get("distinct_mana_values") and len({c.get("mv") for c in cards}) != len(combo):
        return False
    if group.get("shared_creature_type") and len(cards) > 1:
        types = [set(canonical_creature_types(c.get("t", "").partition("—")[2].split())) for c in cards]
        if not set.intersection(*types):
            return False
    cap = group.get("mana_value_budget")
    return not cap or sum(cap["values"][r] for r in combo) <= cap["maximum"]


def _valid_relations(board, schema, groups, selected, modes):
    for group in groups:
        for other in group.get("different_from_groups", ()):
            if set(selected[group["id"]]).intersection(selected.get(other, ())):
                return False
    for left, right in schema.get("same_player_groups", ()):
        controllers = {board.controller.get(r, r) for key in (left, right) for r in selected.get(key, ())}
        if len(controllers) > 1:
            return False
    if "shared_permanent_type_pair" in schema:
        pair = SharedPermanentTypePair.from_mapping(schema["shared_permanent_type_pair"])
        for key in (pair.left, pair.right):
            if not selected.get(key):
                return False
        types = [set(board.cards.get(selected[key][0], {}).get("t", "").lower().split()) for key in (pair.left, pair.right)]
        if not types[0].intersection(types[1], {t.lower() for t in pair.scope.types}):
            return False
    requirement = schema.get("target_choice_requirement")
    if len(modes) == 1:
        child = schema.get("mode_schemas", {}).get(modes[0], {})
        requirement = child.get("target_choice_requirement", requirement)
    for row in schema.get("combined_target_choice_requirements", ()):
        if set(row["modes"]) == set(modes):
            requirement = row
    if requirement:
        counts = requirement.get("when_target_counts", [{}])
        if any(all(lo <= len(selected.get(k, ())) <= hi for k, (lo, hi) in c.items()) for c in counts):
            return any(r in requirement["legal_refs"] for refs in selected.values() for r in refs)
    return True


def _upper_bound(group, refs, board, high):
    # Cap impossible cardinalities before exploring any combinations.
    cap = group.get("mana_value_budget")
    if cap:
        remaining = cap["maximum"]
        for index, cost in enumerate(sorted(cap["values"][ref] for ref in refs)):
            remaining -= cost
            if remaining < 0:
                high = min(high, index)
                break
    if group.get("distinct_controllers"):
        high = min(high, len({board.controller.get(r, r) for r in refs}))
    if group.get("distinct_mana_values"):
        high = min(high, len({board.cards.get(r, {}).get("mv") for r in refs}))
    return high


def _mode_priority(mode, schema, board, effects):
    ops = mode_effects(effects, mode)
    total = 3 * ops.get("draw", 0) + 2 * bool("create_token" in ops)
    if "damage_each_opponent" in ops:
        total += 3 * (len(board.players) - 1)
    for group in schema.get("mode_schemas", {}).get(mode, {}).get("groups", ()):
        scores = (target_score(board, ops, ref) for ref in group["legal_refs"])
        best = max(scores, default=0)
        total += max(0, best) if not group.get("min", 1) else best
    return total


def select_targets(field, values, board, effects, budget):
    schema = field["schema"]
    x = values.get("x", 0)
    allocation, total = _allocations(schema, x)
    if board.enhanced and effects.get("_modes") and schema.get("legal_modes"):
        modes = sorted(schema["legal_modes"], key=lambda m: -_mode_priority(m, schema, board, effects))
        # Select the most useful combination first, retain engine order in the response.
        offered = schema["legal_modes"]
        schema = {**schema, "legal_modes": modes}
    else:
        offered = schema.get("legal_modes", ())
    for modes in _modes(schema):
        modes.sort(key=offered.index)
        per_group = {}
        groups = schema.get("groups", ())
        if schema.get("mode_schemas"):
            groups = []
            for mode in modes:
                for g in schema["mode_schemas"][mode].get("groups", ()):
                    per_group[g["id"]] = mode_effects(effects, mode)
                    groups.append(g)
        selected = {}
        def visit(i):
            if i == len(groups):
                return (_valid_relations(board, schema, groups, selected, modes)
                        and _payable(field.get("target_costs"), selected, modes, x))
            group = groups[i]
            key = group.get("id", "target")
            excluded = {r for other, refs in selected.items() for r in refs
                        if schema.get("globally_distinct") or other in group.get("different_from_groups", ())}
            refs = [ref for ref in group["legal_refs"] if ref not in excluded]
            if "x_bounds_by_ref" in schema and key == schema.get("x_bound_group", "target"):
                bounds = schema["x_bounds_by_ref"]
                refs = [r for r in refs if r in bounds and bounds[r]["minimum"] <= x <= bounds[r]["maximum"]]
            scores = {r: target_score(board, per_group.get(key, effects), r) for r in refs}
            if board.difficulty == 1:
                refs.sort(key=lambda ref: scores[ref] < 0)
            else:
                refs.sort(key=scores.get, reverse=True)
            low, high = _bounds(group, values)
            reuse = group.get("allow_reuse") or group.get("distinct") is False
            if not reuse or not refs:
                high = min(high, len(refs))
            if total is not None:
                high = min(high, total - sum(map(len, selected.values())))
            high = _upper_bound(group, refs, board, high)
            wanted = min(high, max(low, sum(scores[r] > 0 for r in refs)))
            if high < low:
                return False
            # Include the mandatory minimum before exploring intermediate sizes.
            counts = dict.fromkeys((wanted, low, high))
            for count in chain(counts, (n for n in range(low, high + 1) if n not in counts)):
                generate = combinations_with_replacement if reuse else combinations
                # Always try a cheap feasible ordering before investigating alternatives.
                if "mana_value_budget" in group:
                    refs.sort(key=group["mana_value_budget"]["values"].get)
                for combo in generate(refs, count):
                    if not budget.expand():
                        return False
                    if not _valid_group(board, group, combo):
                        continue
                    selected[key] = list(combo)
                    if visit(i + 1):
                        return True
                    del selected[key]
            return False

        if visit(0):
            result = {field["name"]: selected}
            if modes or "legal_mode_counts" in schema:
                result["modes"] = modes
            if allocation:
                refs = [r for group in selected.values() for r in group]
                result[allocation] = {ref: 1 if i else total - len(refs) + 1 for i, ref in enumerate(refs)}
            return result
        if not budget.expand():
            break
    raise ValueError("No payable target assignment within budget")
