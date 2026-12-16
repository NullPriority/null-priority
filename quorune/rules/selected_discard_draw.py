"""Bind one private opponent discard round to its committed draw count."""

from collections.abc import Mapping

from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from .affected_player_discard_capability_shapes import fixed_affected_player_discard_node_capabilities
from .effect_shape_walkers import contains_nested_key


SELECTED_DISCARD_DRAW_FIELD = "selected_discard_draw_result"
SELECTED_DISCARD_DRAW_CAPABILITY = "zone.discard.opponent_choice_committed_draw"
SELECTED_DISCARD_DRAW_MECHANIC = "selected-opponent-discard-draw-result"
GREATEST_DISCARD_VERSION = 3
ATTACK_DISCARD_SHORTFALL_VERSION = 2
_SOURCE_ATTACK_CONDITION = {"field": "card", "op": "eq", "value": "$source.ref"}


def selected_discard_draw_choice(*, actor="$controller", version=1):
    if type(version) is not int or version not in {1, ATTACK_DISCARD_SHORTFALL_VERSION, GREATEST_DISCARD_VERSION}:
        raise ValueError("Unsupported committed discard draw scope")
    return {
        "op": "choose_cards_apnap", "actor": actor, "players": "opponents", "zone": "hand",
        "predicate": ObjectQuerySpec(zones=("hand",)).to_dict(), "count": 1, "then": "discard",
        "hidden": True, "prompt": "Choose the required card(s) to discard.", SELECTED_DISCARD_DRAW_FIELD: version,
    }


def validate_selected_discard_draw_choice(effect, actor):
    if (
        not isinstance(effect, Mapping) or type(effect.get("count")) is not int
        or type(effect.get(SELECTED_DISCARD_DRAW_FIELD)) is not int
        or not isinstance(actor, str) or not actor
        or FrozenMap(effect) != FrozenMap(selected_discard_draw_choice(actor=actor, version=effect[SELECTED_DISCARD_DRAW_FIELD]))
    ):
        raise ValueError("A committed discard draw requires exactly one private choice per opponent")


def selected_discard_draw_node_dependencies(effects, target_schema):
    if len(effects) != 1 or target_schema is not None:
        return ()
    effect, = effects
    try:
        validate_selected_discard_draw_choice(effect, "$controller")
    except (TypeError, ValueError):
        return ()
    base = {key: value for key, value in effect.items() if key != SELECTED_DISCARD_DRAW_FIELD}
    required = fixed_affected_player_discard_node_capabilities(
        effects=(base,), target_schema=None, mechanic_ids=("fixed-affected-player-discard", "cr-402-hand"),
    )
    if effect[SELECTED_DISCARD_DRAW_FIELD] == GREATEST_DISCARD_VERSION:
        return ("life.change.effect", *required) if required else ()
    return (SELECTED_DISCARD_DRAW_CAPABILITY, "zone.draw.library_to_hand", *required) if required else ()


def selected_discard_draw_program_dependencies(program):
    if not (contains_nested_key((program.effects, program.handlers), SELECTED_DISCARD_DRAW_FIELD)
            or SELECTED_DISCARD_DRAW_CAPABILITY in program.capability_dependencies):
        return ()
    required = selected_discard_draw_node_dependencies(program.effects, program.target_schema)
    if not required or program.handlers or program.cost_schema is not None:
        raise ValueError("A committed opponent discard result requires its complete untargeted source")
    if program.effects[0][SELECTED_DISCARD_DRAW_FIELD] == GREATEST_DISCARD_VERSION:
        from .event_player_targets import is_source_combat_damage_player_binding

        if (program.active_zone != "battlefield" or program.trigger_limit is not None
                or not is_source_combat_damage_player_binding(program.event, program.event_condition)):
            raise ValueError("Greatest discard requires combat damage to a player")
        return required
    if program.effects[0][SELECTED_DISCARD_DRAW_FIELD] == ATTACK_DISCARD_SHORTFALL_VERSION:
        if ((program.event, program.active_zone) != ("creature.attacks", "battlefield")
                or FrozenMap(program.event_condition or {}) != FrozenMap(_SOURCE_ATTACK_CONDITION)):
            raise ValueError("Discard shortfall requires the original self-attack occurrence")
    elif (program.event, program.active_zone) != ("resolve", "stack") or program.event_condition is not None:
        raise ValueError("A committed opponent discard result requires its whole untargeted resolving spell")
    return required


def is_closed_selected_discard_draw_program(program):
    try:
        required = selected_discard_draw_program_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def _require_resolving_discard_result(host, item):
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (
        item is None or item.targets
        or item.context.get("currently_resolving") is not True
        or program is None or not host.semantic_program_is_current_trusted(program)
        or not is_closed_selected_discard_draw_program(program)
    ):
        raise ValueError("The committed discard receipt lost its original resolving source")
    version = program.effects[0][SELECTED_DISCARD_DRAW_FIELD]
    if version == GREATEST_DISCARD_VERSION:
        ctx = item.context
        if (item.kind != "triggered_ability" or ctx.get("event") != "damage.dealt"
                or ctx.get("combat") is not True or ctx.get("target_kind") != "player"
                or ctx.get("target") not in host.seats or ctx.get("source_object_id") != item.source_object_id
                or type(ctx.get("amount")) is not int or ctx["amount"] <= 0):
            raise ValueError("Missing combat damage occurrence")
        return version
    if version == ATTACK_DISCARD_SHORTFALL_VERSION:
        if (item.kind != "triggered_ability" or item.context.get("event") != "creature.attacks"
                or item.context.get("card") != host._stack_source_ref(item)):
            raise ValueError("The discard receipt lost its original source attack")
    elif item.kind not in {"spell", "spell_copy"}:
        raise ValueError("The committed discard receipt lost its original resolving spell")
    return version


def validate_resolving_selected_discard_choice(host, item, effect):
    version = _require_resolving_discard_result(host, item)
    validate_selected_discard_draw_choice(effect, item.controller)
    if version != effect[SELECTED_DISCARD_DRAW_FIELD]:
        raise ValueError("The resolving discard changed its committed result scope")


def selected_discard_draw_followup(host, item, effect, selected_refs, player_order=()):
    if SELECTED_DISCARD_DRAW_FIELD not in effect:
        return ()
    version = effect[SELECTED_DISCARD_DRAW_FIELD]
    shortfall = version == ATTACK_DISCARD_SHORTFALL_VERSION
    if not selected_refs and not shortfall:
        return ()
    validate_resolving_selected_discard_choice(host, item, effect)
    cards = tuple(host._resolve_object(item.controller, ref, zones={"hand"}) for ref in selected_refs)
    members = tuple(sorted((card.owner, card.logical_object_id) for card in cards))
    if len({owner for owner, _ in members}) != len(members) or any(
        owner not in host.active_seats or owner == item.controller or not identity for owner, identity in members
    ):
        raise ValueError("The discard receipt must seal one current hand incarnation per opponent")
    if shortfall and (tuple(player_order) != tuple(seat for seat in host.apnap_order() if seat != item.controller)
            or any(owner not in player_order for owner, _ in members)):
        raise ValueError("Discard shortfall requires the original APNAP opponent cohort")
    extra = {}
    if version == GREATEST_DISCARD_VERSION:
        from ..public_quantity_reductions import public_mana_value

        by_owner = {card.owner: public_mana_value(host._effective_card_data(card)) for card in cards}
        extra["values"] = tuple(by_owner[seat] for seat, _ in members)
    return ({"op": "draw", SELECTED_DISCARD_DRAW_FIELD: {
        "schema_version": version, "stack_ref": item.ref, "controller": item.controller,
        "history_cursor": len(tuple(host._current_turn_history("card_discarded"))), "members": members,
        **extra,
        **({"opponents": tuple(player_order)} if shortfall else {}),
    }},)


def bind_selected_discard_draw(host, item, effect):
    from .discard_results import committed_discard_members

    version = _require_resolving_discard_result(host, item)
    shortfall = version == ATTACK_DISCARD_SHORTFALL_VERSION
    raw = effect[SELECTED_DISCARD_DRAW_FIELD]
    fields = {"schema_version", "stack_ref", "controller", "history_cursor", "members"}
    if version == GREATEST_DISCARD_VERSION:
        fields.add("values")
    if (set(effect) != {"op", SELECTED_DISCARD_DRAW_FIELD} or effect["op"] != "draw"
            or not isinstance(raw, Mapping)
            or set(raw) != fields | ({"opponents"} if shortfall else set())
            or type(raw["schema_version"]) is not int or raw["schema_version"] != version
            or raw["stack_ref"] != item.ref or raw["controller"] != item.controller):
        raise ValueError("The committed discard receipt has an invalid stack frame")
    members = raw["members"]
    events = tuple(host._current_turn_history("card_discarded"))
    cursor = raw["history_cursor"]
    if (
        type(cursor) is not int or not 0 <= cursor <= len(events)
        or not isinstance(members, (list, tuple)) or not members and not shortfall
        or any(not isinstance(pair, (list, tuple)) or len(pair) != 2
               or any(type(value) is not str or not value for value in pair)
               or pair[0] not in host.seats or pair[0] == item.controller for pair in members)
        or len({pair[0] for pair in members}) != len(members)
        or tuple(map(tuple, members)) != tuple(sorted(map(tuple, members)))
    ):
        raise ValueError("The committed discard receipt has malformed opponent identities")
    committed = committed_discard_members(events[cursor:], members)
    if version == GREATEST_DISCARD_VERSION:
        from ..native_rules import native

        values = raw["values"]
        if (not isinstance(values, (list, tuple)) or len(values) != len(members)
                or any(type(value) is not int or value < 0 for value in values)
                or native is None or not hasattr(native, "greatest_committed_discard")):
            raise ValueError("Invalid committed discard mana values or missing native owner")
        rows = [(seat, value) for (seat, identity), value in zip(members, values)
                if (seat, identity) in committed]
        amount, players = native.greatest_committed_discard(rows)
        ordered = [seat for seat in host.apnap_order() if seat in players]
        if not amount or not ordered:
            return None
        return {"op": "commit_apnap_object_choices", "greatest_discard_loss": amount,
                "players": ordered, "actor": item.controller}
    if shortfall:
        from ..native_rules import native

        opponents = raw["opponents"]
        if (not isinstance(opponents, (list, tuple))
                or any(type(seat) is not str or seat not in host.seats or seat == item.controller for seat in opponents)
                or any(seat not in opponents for seat, _ in members)):
            raise ValueError("The discard shortfall receipt changed its affected cohort")
        if native is None or not hasattr(native, "discard_shortfall_count"):
            raise ValueError("The native committed discard shortfall owner is unavailable")
        count = native.discard_shortfall_count(list(opponents), sorted(seat for seat, _ in committed))
    else:
        count = len(committed)
    return {"op": "draw", "player": item.controller, "count": count, "private": True} if count else None
