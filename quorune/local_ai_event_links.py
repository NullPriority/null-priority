"""Reduce released, closed triggers and activation costs to ordinary event relationships."""
from __future__ import annotations

from collections.abc import Mapping

# Aliases below describe engine events, never individual card names or templates.
_OPPORTUNITIES = {
    "creature.dies": "dies",
    "permanent.sacrificed": "sacrifice",
    "creature.enter": "return",
    "permanent.enter": "return",
    "card.leave_graveyard.lookback.v1": "leave",
}


def _accepts(clause):
    """Return the colors of matching, other, controlled nontoken creatures.

    An empty tuple accepts any color. None rejects unrecognized clauses.
    Only triggers involving a separate object can power this sequence.
    """
    if not isinstance(clause, Mapping):
        return None
    if not clause:
        return ()
    if set(clause) == {"all"} and isinstance(clause["all"], (list, tuple)):
        parts = [_accepts(x) for x in clause["all"]]
        if any(p is None for p in parts) or sum(bool(p) for p in parts) > 1:
            return None
        return next((p for p in parts if p), ())
    if set(clause) == {"any"} and isinstance(clause["any"], (list, tuple)):
        parts = [_accepts(x) for x in clause["any"]]
        known = [p for p in parts if p is not None]
        if not known:
            return None
        return () if () in known else tuple(sorted({c for group in known for c in group}))
    if set(clause) != {"field", "op", "value"}:
        return None
    field, op, value = clause["field"], clause["op"], clause["value"]
    if field in ("owner", "controller") and op == "eq" and value == "$source.controller":
        return ()
    if field == "card" and op == "ne" and value == "$source.ref":
        return ()
    if field == "types" and op == "contains_any" and isinstance(value, (list, tuple)) and "creature" in value:
        return ()
    if field == "colors" and op == "contains_any" and isinstance(value, (list, tuple)) and value:
        if all(c in tuple("WUBRG") for c in value):
            return tuple(value)
    if field == "token" and (op == "eq" and value is False or
                             op == "in" and isinstance(value, (list, tuple)) and False in value):
        return ()
    return None


def _payout(effect):
    amount = effect.get("amount")
    if type(amount) is not int or amount <= 0:
        return None
    op = effect["op"]
    if op in ("drain_each_opponent", "lose_life_each_opponent"):
        return "loss", amount
    if op == "damage_each_opponent":
        return "damage", amount
    if op == "damage_fixed_set" and list(effect.get("groups", ())) == [
            {"kind": "players", "relation": "opponents"}]:
        return "damage", amount
    return None


def _simple_activation(program, data):
    catalog = next((h.get("ability") for h in program.handlers
                    if h.get("handler_id") == "activation.catalog.pinned.v1"), None)
    if not isinstance(catalog, Mapping) or any(catalog.get(k) for k in (
            "complex_symbols", "tap_source", "untap_source", "sacrifice_source", "energy_payment",
            "life_payment", "loyalty_delta", "exile_source", "discard_source", "uncompiled_costs",
            "once_each_turn", "activation_limit", "activation_conditions", "sorcery_speed", "mana_ability")):
        return
    mana = catalog.get("mana") or {}
    if not isinstance(mana, Mapping) or not all(s in ("GENERIC", *"WUBRGC") and type(n) is int and n >= 0 for s, n in mana.items()):
        return
    price = tuple((s, n) for s, n in mana.items() if n)
    zones = tuple(catalog.get("zones") or ())
    choices = catalog.get("choices") or ()
    if zones == ("graveyard",) and price and not choices and len(program.effects) == 1:
        move = program.effects[0]
        if (move.get("op") == "self_zone_move" and move.get("origin") == "graveyard"
                and move.get("destination") == "battlefield" and move.get("source_form") == "card"):
            data["return_price"] = price
    elif (zones == ("battlefield",) and isinstance(choices, (list, tuple))
          and len(choices) == 1 and not price and isinstance(choices[0], Mapping)):
        select = choices[0]
        options = select.get("predicate") or {}
        if (not isinstance(options, Mapping) or select.get("kind") != "sacrifice_one" or select.get("count") != 1
                or select.get("zone") != "battlefield" or options.get("controller") != "$actor"
                or tuple(options.get("types_any", ())) != ("creature",)
                or any(value for k, value in options.items() if k not in (
                    "controller", "types_any", "zones", "known_to_actor"))):
            return
        data["sacrifice_outlet"] = True
        data["sacrifices"] = True
        if len(program.effects) == 1 and not program.target_schema:
            effect, = program.effects
            if (effect.get("op") == "scry" and effect.get("player") == "$controller"
                    or effect.get("op") == "place_counters" and effect.get("counter") == "+1/+1"
                    and effect.get("card") == "$source.zone_object"):
                data["repeatable_sacrifice"] = True


def _trigger_scope(event, condition):
    if event == "creature.dies.self" and not condition:
        return "self"
    if event not in ("permanent.sacrificed", "creature.dies"):
        return None
    if not condition:
        return "any"
    if condition == {"field": "card", "op": "ne", "value": "$source.ref"}:
        return "other"
    owner = "previous_controller" if event == "permanent.sacrificed" else "controller"
    if condition == {"field": owner, "op": "eq", "value": "$source.controller"}:
        return "own"
    return None


def _damage_payout(effect, schema):
    # The projected trigger must allow a single unrestricted damageable
    # target. Confirm the actual player again when its target grant arrives.
    if (not isinstance(schema, Mapping) or set(schema) != {"categories", "zones", "count", "predicate"}
            or "player" not in schema["categories"] or "player" not in schema["zones"]
            or schema["count"] != 1 or schema["predicate"] != "damageable"):
        return None
    if (effect.get("op") == "offer_optional_effect" and effect.get("player") == "$controller"
            and len(effect.get("effects", ())) == 1):
        effect, = effect["effects"]
    if effect.get("op") != "damage" or effect.get("target") != "$target.0" or effect.get("source") != "$source":
        return None
    amount = effect.get("amount")
    if type(amount) is int and amount > 0:
        return "aim", amount
    if (isinstance(amount, Mapping) and amount.get("origin") == "source_characteristic"
            and amount.get("characteristic") == "power" and amount.get("coefficient") == 1):
        return "power", 1
    return None


def _loss_links(program, data):
    """Retain lookback scope and self inclusion, which differ for trades and voluntary costs."""
    if len(program.effects) != 1:
        return
    effect, = program.effects
    condition = getattr(program, "event_condition", None) or {}
    if not isinstance(condition, Mapping):
        return
    subscriptions = condition.get("event_subscriptions") or ({"event": program.event, "condition": condition},)
    for row in subscriptions:
        if not isinstance(row, Mapping):
            continue
        event = row.get("event")
        scope = _trigger_scope(event, row.get("condition"))
        if not scope:
            continue
        sacrifice = event == "permanent.sacrificed"
        if (sacrifice and effect.get("op") == "place_counters" and effect.get("card") == "$source.zone_object"
                and effect.get("counter") == "+1/+1" and not program.target_schema
                and type(effect.get("amount")) is int and effect["amount"] > 0):
            data["sacrifice_growth"] = effect["amount"]
            return
        if program.target_schema:
            payout = _damage_payout(effect, program.target_schema)
        else:
            payout = _payout(effect)
            if payout and effect.get("op") == "drain_each_opponent":
                payout = "drain", payout[1]
        if payout:
            data["loss_trigger"] = ("sacrifice" if sacrifice else "death", scope, *payout)
            return


def event_links(program, data):
    """Annotate only the pilot's already released definitions."""
    if program.event == "activate":
        _simple_activation(program, data)
        return
    if program.active_zone != "battlefield" or not program.effects:
        return
    _loss_links(program, data)
    if program.target_schema:
        return
    effects = [e for e in program.effects if not (e.get("op") == "life" and e.get("player") == "$controller"
                                                  and type(e.get("delta")) is int and e["delta"] > 0)]
    if len(effects) != 1:
        return
    payout = _payout(effects[0])
    if not payout:
        return
    predicate = getattr(program, "event_condition", None) or {}
    rows = predicate.get("event_subscriptions") or (dict(event=program.event, condition=predicate),)
    links = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        kind = _OPPORTUNITIES.get(row.get("event"))
        if not kind:
            continue
        match = _accepts(row.get("condition") or {})
        if match is not None:
            links.append((kind, match, *payout))
    if links:
        data["payoffs"] = tuple(links)
