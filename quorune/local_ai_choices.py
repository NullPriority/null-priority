"""Complete issued v1 forms without interpreting card text or constructing commands."""
from __future__ import annotations

from .local_ai_forecast import payment_value
from .local_ai_combat import damage, declaration
from .local_ai_observation import number, value
from .local_ai_targets import select_targets


def _options(field, choices):
    options = [o["value"] for o in field.get("options", ()) if o.get("available", True)]
    if "options_by_event" in field:
        allowed = field["options_by_event"].get(choices.get("replacement_event"), ())
        options = [o for o in options if o in allowed]
    if "legal_refs_by_target" in field:
        targets = [r for refs in choices.get("targets", {}).values() for r in refs]
        options = list(field["legal_refs_by_target"].get(targets[0], ())) if len(targets) == 1 else []
    return options


def _refs(board, action, field, options, choices, retry):
    name = field["name"]
    if field.get("options_from_map"):
        return [k for k, v in choices[field["options_from_map"]].items() if v == field["required_value"]]
    if field.get("count_from"):
        low = high = choices[field["count_from"]]
    else:
        low = field.get("minimum", int(field.get("required", False)))
        high = field.get("maximum", 1 if low == 1 and "minimum" not in field else len(options))
    if "payment_refs" in field:
        suggested = field["payment_refs"]
        if (isinstance(suggested, list) and low <= len(suggested) <= high
                and len(set(suggested)) == len(suggested) and set(suggested).issubset(options)):
            return list(suggested)
    if "eligible_refs" in field:
        options = [r for r in options if r in field["eligible_refs"]]
    paying = (board.kind == "choice.apnap" and name == "cards" and
              any(board.cards.get(r, {}).get("zone") == "hand" for r in options))
    paying = paying or (board.kind in {"cleanup.discard", "mulligan.bottom"} or
              name in {"exile_cards", "cost_cards", "discard", "sacrifice", "discard_cards", "sacrifice_cards"})
    options.sort(key=board.keep_value, reverse=not paying)
    if board.enhanced and name == "cards" and (paying or board.kind == "choice.apnap"):
        options.sort(key=lambda r: payment_value(board, r))
    if name in {"cost_cards", "delve_cards", "improvise_cards", "convoke_cards"}:
        options.sort(key=lambda r: value(board.cards.get(r, {})))
    if retry:
        options.reverse()
    if name == "keep" and "creature_powers" in board.context and "power_limit" in board.context:
        powers = board.context["creature_powers"]
        remaining = board.context["power_limit"]
        keep = []
        for ref in sorted(options, key=lambda r: powers[r] > 0):
            if powers[ref] <= remaining:
                keep.append(ref)
                remaining -= powers[ref]
        return keep
    subsets = [(set(s["refs"]), s["maximum"]) for s in field.get("subset_maxima", ())]
    cap = field.get("mana_value_budget", {})
    amounts = cap.get("values", {})
    remaining = cap.get("maximum", float("inf"))
    crew = max((c.get("minimum_total_power", 0) for c in
                (action.get("cost_summary") or {}).get("choose_cost", ())), default=0) if name == "cost_cards" else 0
    if crew:
        options.sort(key=lambda r: -number(board.cards.get(r, {}).get("p")))
    if field.get("maximal_refs"):
        maximal = set(field["maximal_refs"])
        options.sort(key=lambda r: r not in maximal)
    if cap:
        options.sort(key=lambda r: amounts[r])
    take_all = board.context.get("operation") == "fixed_library_selection" or board.kind in {"untap.optional_source", "opening.hand"} or name in {"search_cards", "keep", "objects"} or field.get("maximal_refs")
    wanted = high if take_all and not paying and not retry else low
    # The advertised generic mana price already accounts for hypothetical
    # alternative payments. A zero field minimum need not be affordable.
    if name in {"delve_cards", "improvise_cards", "convoke_cards"}:
        reserved = {r for k in ("delve_cards", "improvise_cards", "convoke_cards", "tap_cost_cards")
                    for r in choices.get(k, ())}
        options = [r for r in options if r not in reserved]
        if name != "delve_cards":
            # Reserve potential colored mana sources if an old offer lacks a quote.
            non_mana = [r for r in options if r not in board.mana_sources]
            if non_mana:
                options = non_mana
        wanted = high
    if board.context.get("payment_kind") and board.context.get("payable") and name == "cards":
        options.sort(key=lambda r: value(board.cards.get(r, {})))
        wanted = high if not retry else low
    selected = []
    for ref in options:
        if len(selected) >= high or (len(selected) >= wanted and crew <= 0):
            break
        if any(ref in group and len(group.intersection(selected)) >= limit for group, limit in subsets):
            continue
        if "eligible_slots" in field:
            from .semantic_choices.fixed_library_selection_windows import _slot_assignment_exists
            if not _slot_assignment_exists((*selected, ref), field["eligible_slots"]):
                continue
        if amounts.get(ref, 0) > remaining:
            continue
        remaining -= amounts.get(ref, 0)
        selected.append(ref)
        if crew > 0:
            crew -= number(board.cards.get(ref, {}).get("p"))
    allowed = field.get("allowed_cardinalities")
    if allowed is not None:
        size = max((n for n in allowed if low <= n <= len(selected)), default=-1)
        if size < 0:
            raise ValueError("Unreachable cardinality")
        selected = selected[:size]
    if len(selected) < low or crew > 0:
        raise ValueError("Insufficient eligible selections")
    return selected


def _partition(board, field, options):
    rules = field["partitions"]
    first, second = sorted(rules, key=lambda k: rules[k].get("order") != "top_to_bottom")
    options.sort(key=board.keep_value, reverse=True)
    low = max(rules[first].get("minimum", 0), len(options) - rules[second].get("maximum", len(options)))
    high = min(rules[first].get("maximum", len(options)), len(options) - rules[second].get("minimum", 0))
    if low > high:
        raise ValueError("Inconsistent partition")
    split = min(high, max(low, sum(board.keep_value(ref) >= 3 for ref in options)))
    if first in ("hand", "battlefield", "top") and board.context.get("operation") == "fixed_library_selection":
        selected = _refs(board, {}, {**field, "minimum": low, "maximum": high}, options, {}, False)
        keep = set(selected)
        return {first: selected, second: [r for r in options if r not in keep]}
    return {first: options[:split], second: options[split:]}


def _quantities(field):
    remaining = field.get("exact_total", field.get("maximum_total", 0))
    result = {}
    minimum = max(1, field.get("minimum_each", 0))
    for option in field["options"]:
        limit = field.get("maximum_each")
        amount = min(remaining, option.get("maximum", remaining), limit if limit is not None else remaining)
        if 0 < remaining - amount < minimum and remaining >= minimum * 2:
            amount = remaining - minimum
        if amount >= minimum:
            result[option["value"]] = amount
            remaining -= amount
    if remaining and "exact_total" in field:
        raise ValueError("Cannot satisfy the exact total")
    return result


def _map(board, field, options):
    result = {}
    count = field.get("maximum", len(field["keys"]))
    for key in field["keys"]:
        if not options or len(result) >= count:
            break
        preferred = "top" if board.keep_value(key) >= 3 else "bottom"
        choice = preferred if preferred in options else options[0]
        result[key] = choice
        if field.get("distinct_options"):
            options.remove(choice)
    if len(result) < field.get("minimum", 0):
        raise ValueError("Not enough objects")
    return result


def _optional_draw(board, name, options):
    # Consult only the active request and the visible stack object. Declining
    # is meaningful even when a different instruction drew cards previously.
    context = board.context
    if context.get("drawer", board.seat) != board.seat:
        return None
    if context.get("operation") == "offer_draw":
        count = number(context.get("count"), 1)
    elif context.get("operation") == "offer_optional_effect" and context.get("stack"):
        effects = board.effects({})
        if "draw" not in effects:
            return None
        count = max(1, effects["draw"])
    else:
        return None
    safe = board.me.get("lib_n", 0) >= count and board.me.get("life", 0) > number(context.get("life_cost"))
    if name == "count":
        counts = [n for n in options if type(n) is int and n <= board.me.get("lib_n", 0)]
        return max(counts) if counts else None
    if name != "choice" or "decline" not in options:
        return None
    if not safe:
        return "decline"
    return next((s for s in ("draw", "apply", "accept", "pay") if s in options), None)


def _choose_scalar(board, field, options, retry):
    name = field["name"]
    if not options:
        if field.get("required"):
            raise ValueError("No available scalar choice")
        return None
    if not retry and (draw := _optional_draw(board, name, options)) is not None:
        return draw
    if name in {"choice", "color", "mana_output"} and all(v in ("W", "U", "B", "R", "G", "C") for v in options):
        return max(options, key=board.color_need)
    if name in {"exile_card", "discard_card", "sacrifice"}:
        return min(options, key=board.keep_value)
    if retry:
        return options[-1]
    if name == "replacement":
        return next((o for o in options if str(o).startswith("command")), options[0])
    if field.get("default") in options:
        return field["default"]
    if field["control"] == "ref":
        return max(options, key=board.keep_value)
    if all(isinstance(o, str) and o in board.players for o in options):
        return max(options, key=lambda o: -1 if o == board.seat else board.pressure(o))
    return options[0]


def _single(board, action, field, choices, budget):
    name, control = field["name"], field["control"]
    options = _options(field, choices)
    if control == "boolean":
        legal = field.get("legal_values", [True, False])
        desired = name in {"accept", "yes", "may", "use", "draw", "apply", "optional", "pay"}
        if name == "pay" and board.context.get("payable") is False:
            desired = False
        if name == "pay" and board.context.get("operation") in {"counter_unless_pay", "ward_counter_unless_pay"}:
            desired = bool(board.context.get("payable", board.context.get("can_pay", False)))
        if budget.retry:
            desired = not desired
        life = number(board.context.get("life_payment", board.context.get("life_cost")))
        if name == "pay" and life and life >= board.me.get("life", 0) and False in legal:
            return False
        return desired if desired in legal else legal[0]
    if control == "integer":
        low = field.get("minimum", 0)
        high = field.get("maximum", low)
        if name == "x":
            if type(field.get("payment_x")) is int and low <= field["payment_x"] <= high:
                return field["payment_x"]
            option = next((o for o in action.get("cost_options", ()) if o["id"] == choices.get("cost_option")), {})
            spec = (option.get("choice_schema") or {}).get("x", {})
            if spec.get("payment") == "life":
                return max(low, min(high, board.me["life"] // 3))
            if not budget.retry:
                return high
        return low
    if control in ("select", "ref"):
        return _choose_scalar(board, field, options, budget.retry)
    if control == "refs":
        return _refs(board, action, field, options, choices, budget.retry)
    if control == "ordered_partition":
        return _partition(board, field, options)
    if control == "quantity_map":
        return _quantities(field)
    if control == "object_map":
        return _map(board, field, options)
    if control == "assignment_map" and name in ("attackers", "blocks"):
        return declaration(board, field, budget)
    if control == "damage_assignments":
        return damage(field)
    if control == "copy_targets":
        copies = [([{"retain": i} for i in range(len(c["default_targets"]))]
                   if field.get("may_retain_each_default") else list(c["default_targets"]))
                  for c in field["copies"]]
        return copies[0] if field.get("single_copy") else copies
    if control == "mana_modes":
        if options:
            return max(options, key=lambda o: sum(n * board.color_need(c) for c, n in o.items()))
        count = field.get("total", choices.get("x", 0))
        return {max(field["allowed_colors"], key=board.color_need): count} if count else {}
    if control == "text" and field.get("required"):
        if "type" in name:
            types = [c["t"].split("—", 1)[1].strip().split()[0] for c in board.hand
                     if "Creature" in c.get("t", "") and "—" in c["t"]]
            return types[0] if types else "Human"
        for card in sorted(board.cards.values(), key=value, reverse=True):
            if card.get("n") and "Land" not in card.get("t", "") and not card.get("tok"):
                return card["n"].split(" // ")[0]
    if field.get("required"):
        raise ValueError("Unhandled required form control: " + control)
    return None


def _fields(board, action, fields, choices, budget, effects):
    for field in fields:
        if "by_replacement" in field:
            branch = field["by_replacement"].get(choices.get("replacement"))
            if branch is None:
                continue
            field = {**field, **branch}
        if field["control"] == "targets":
            choices.update(select_targets(field, choices, board, effects, budget))
            continue
        answer = _single(board, action, field, choices, budget)
        if answer is not None:
            choices[field["name"]] = answer


def _hand_credit_fields(board, action, fields, choices, budget):
    """Reserve the selected hand payment before X-dependent targets are chosen."""
    if action.get("action") != "cast" or not any(f["name"] == "exile_cards" for f in fields):
        return fields
    quote = next((o for o in action.get("cost_options", ()) if o["id"] == choices.get("cost_option")), {})
    schema = quote.get("choice_schema") or {}
    payment = schema.get("exile_cards") or {}
    if "generic_credit_per_card" not in payment or "x" not in schema:
        return fields
    credit = payment["generic_credit_per_card"]
    exile, = (f for f in fields if f["name"] == "exile_cards" and f["control"] == "refs")
    x, = (f for f in fields if f["name"] == "x" and f["control"] == "integer")
    eligible = payment.get("legal_refs", ())
    if (type(credit) is not int or credit <= 0 or payment.get("zone") != "hand"
            or payment.get("payment") != "exile" or payment.get("minimum") != 0
            or payment.get("maximum") != len(eligible) or len(set(eligible)) != len(eligible)
            or exile.get("maximum") != len(eligible) or exile.get("minimum") != 0
            or type(x.get("maximum")) is not int or x["maximum"] != schema["x"].get("maximum")):
        raise ValueError("Inconsistent hand credit quote")
    # The quoted maximum includes every eligible card. A negative remainder
    # means even the minimum X needs help paying the fixed part of the cost.
    base = x["maximum"] - credit * len(eligible)
    needed = max(0, (x.get("minimum", 0) - base + credit - 1) // credit)
    options = [ref for ref in _options(exile, choices) if ref in eligible]
    refs = _refs(board, action, {**exile, "minimum": needed}, options, choices, budget.retry)
    choices["exile_cards"] = refs
    choices["x"] = _single(board, action, {**x, "maximum": base + credit * len(refs)}, choices, budget)
    return [f for f in fields if f is not exile and f is not x]


def complete(board, action, effects, budget):
    form = action.get("form")
    if not form:
        if board.kind == "semantic.target" and board.context.get("target_schema"):
            field = {"name": "targets", "schema": board.context["target_schema"]}
            return select_targets(field, {}, board, effects, budget)
        if (action.get("choice_schema") or {}).get("field"):
            raise ValueError("Missing form for an issued choice")
        return {}
    if form["v"] != 1:
        raise ValueError("Unknown action form version")
    choices = {}
    _fields(board, action, form["fields"], choices, budget, effects)
    variants = form.get("variants") or {}
    when = variants.get("when")
    if not variants or when and choices.get(when["field"]) != when["value"]:
        return choices
    options = sorted(variants["options"], key=lambda o: o["value"] != variants.get("default"), reverse=budget.retry)
    for option in options:
        if not budget.expand():
            break
        result = {**choices, variants["field"]: option["value"]}
        try:
            fields = _hand_credit_fields(board, action, option["fields"], result, budget)
            _fields(board, action, fields, result, budget, effects)
            return result
        except ValueError:
            continue
    raise ValueError("No complete quoted cost")
