from __future__ import annotations

"""One original entering creature supplies the power for a fixed resolution branch."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..event_counter_reference import event_object_identity
from ..object_query import exact_numeric_characteristic
from ..public_characteristic_aggregates import greatest_power_creatures
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects
from ..trigger_processing import pin_trigger_context_entry


ENTRANT_POWER_BRANCH_CAPABILITY = "resolution.effect.entrant_power_branch"
ENTRANT_GREATEST_POWER_DRAW_CAPABILITY = "resolution.effect.entrant_greatest_power_draw"
ENTRANT_GREATEST_POWER_DRAW_TEMPLATE = "entrant-greatest-power-optional-draw-v2"
ENTRANT_STAT_GAP_LIFE_CAPABILITY = "resolution.effect.entrant_stat_gap_life_loss"
ENTRANT_STAT_GAP_LIFE_TEMPLATE = "entrant-stat-gap-opponent-life-loss-v1"
ENTRANT_STAT_GAP_LIFE_VERSION = 3
ENTRANT_COMPARE_SOURCE_COUNTER_VERSION = 4
ENTRANT_CURRENT_POWER_COUNTERS_VERSION = 5
ENTRANT_CURRENT_POWER_COUNTERS_TEMPLATE = "entrant-current-power-counter-batch-v5"
ENTRANT_CURRENT_POWER_COUNTERS_VARIANT = "controlled_other_entry_current_power_counters"
ENTRANT_CURRENT_POWER_COUNTERS_CAPABILITY = "resolution.effect.entrant_current_power_counters"
ENTRANT_CURRENT_POWER_COUNTERS_DEPENDENCIES = (
    "resolution.effect.public_condition", "trigger.event.normalized_zone_change", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "counter.producer.fixed_event_object", "counter.producer.fixed_effect",
)
ENTRANT_COMPARE_SOURCE_COUNTER_TEMPLATE = "entrant-source-power-counter-v4"
ENTRANT_COMPARE_SOURCE_COUNTER_CAPABILITY = "resolution.effect.entrant_source_power_counter"
ENTRANT_COMPARE_SOURCE_COUNTER_VARIANT = "controlled_other_entry_power_counter"
STARTING_SOURCE_POWER_CONTEXT = "original_entry_counter_source_power"

ENTRANT_POWER_BRANCH_FIELD = "entrant_power_branch_version"
ENTRANT_POWER_CONTEXT = "entrant_power_before_departure"
ENTRANT_CONTROLLER_LKI = "capture_entrant_controller_with_power"
ENTRANT_TOUGHNESS_LKI = "capture_entrant_toughness_with_power"
OPERATION = "apply_if_public_condition"
CONTROLLED_CREATURE_ENTRY = {"field": "controller", "op": "eq", "value": "$source.controller"}
OTHER_CREATURE_ENTRY = {"field": "card", "op": "ne", "value": "$source.ref"}


def uses_entrant_power_branch(effect):
    return isinstance(effect, Mapping) and ENTRANT_POWER_BRANCH_FIELD in effect


def entrant_power_branch_effect(minimum, count):
    return {
        "op": OPERATION, ENTRANT_POWER_BRANCH_FIELD: 1, "player": "$controller",
        "minimum": minimum, "counter_count": count,
    }


def entrant_greatest_power_draw_effect():
    return {"op": OPERATION, ENTRANT_POWER_BRANCH_FIELD: 2, "player": "$controller"}


def entrant_source_power_counter_effect():
    return {"op": OPERATION, ENTRANT_POWER_BRANCH_FIELD: ENTRANT_COMPARE_SOURCE_COUNTER_VERSION,
            "player": "$controller"}


def entrant_current_power_counters_effect():
    return {"op": OPERATION, ENTRANT_POWER_BRANCH_FIELD: ENTRANT_CURRENT_POWER_COUNTERS_VERSION,
            "player": "$controller"}


def _current_power_counter_parts(effect, *, actor="$controller", bound=False):
    expected = {**entrant_current_power_counters_effect(), "player": actor}
    if bound:
        recipient, amount, source = effect.get("recipient"), effect.get("amount"), effect.get("source")
        if (recipient is not None and (type(recipient) is not str or not recipient or recipient.startswith("$"))
                or type(amount) is not int or amount < 0 or recipient is None and amount != 0
                or type(source) is not str or not source or source.startswith("$")):
            raise ValueError("Entrant counters require their bound recipient, source and current amount")
        expected.update(recipient=recipient, amount=amount, source=source)
    if type(effect.get(ENTRANT_POWER_BRANCH_FIELD)) is not int or FrozenMap(effect) != FrozenMap(expected):
        raise ValueError("Entrant counters require the exact closed current-power instruction")


def entrant_source_power_counter_seen(program):
    return any(FrozenMap(effect) == FrozenMap(entrant_source_power_counter_effect()) for effect in program.effects)


def entrant_source_power_counter_condition():
    from .entry_and_death_characteristics import creature_entry_pump_condition

    return creature_entry_pump_condition()


def original_entry_counter_source_power(program, source):
    if not entrant_source_power_counter_seen(program):
        return {}
    if source.zone != "battlefield" or not source.object_id or not source.logical_object_id or not source.ref:
        raise ValueError("Entrant counter requires its original battlefield source")
    return {STARTING_SOURCE_POWER_CONTEXT: {
        "object_id": source.object_id, "logical_object_id": source.logical_object_id, "ref": source.ref, "power": None,
    }}


def _source_counter_parts(effect, *, actor="$controller", bound=False):
    expected = {**entrant_source_power_counter_effect(), "player": actor}
    if bound:
        expected["recipient"] = effect.get("recipient")
        recipient = expected["recipient"]
        if recipient is not None and (type(recipient) is not str or not recipient or recipient.startswith("$")):
            raise ValueError("An entrant counter recipient must be its original public incarnation")
        expected["source"] = effect.get("source")
        if type(expected["source"]) is not str or not expected["source"] or expected["source"].startswith("$"):
            raise ValueError("An entrant counter branch requires the original source reference")
    if type(effect.get(ENTRANT_POWER_BRANCH_FIELD)) is not int or FrozenMap(effect) != FrozenMap(expected):
        raise ValueError("Entrant source-power counters require the complete fixed choice of recipients")


def entrant_stat_gap_life_effect():
    return {"op": OPERATION, ENTRANT_POWER_BRANCH_FIELD: ENTRANT_STAT_GAP_LIFE_VERSION,
            "player": "$controller", "target": "$target.0"}


def entrant_stat_gap_life_target():
    return {"zones": ["player"], "categories": ["player"], "count": 1, "player_relation": "opponent"}


def _stat_gap_life_parts(effect, *, actor="$controller", bound=False):
    expected = {**entrant_stat_gap_life_effect(), "player": actor}
    if bound:
        target, count = effect.get("target"), effect.get("count")
        if type(target) is not str or not target or target.startswith("$") or type(count) is not int or count < 0:
            raise ValueError("Entrant stat difference requires its bound target and nonnegative amount")
        expected.update(target=target, count=count)
    if type(effect.get(ENTRANT_POWER_BRANCH_FIELD)) is not int or effect != expected:
        raise ValueError("Entrant stat difference requires one exact targeted life loss result")


def _greatest_power_draw_parts(effect, *, actor="$controller", bound=False):
    fields = {"op", ENTRANT_POWER_BRANCH_FIELD, "player"}
    if bound:
        fields.add("recipient")
    if (set(effect) != fields or effect["op"] != OPERATION or effect["player"] != actor
            or type(effect[ENTRANT_POWER_BRANCH_FIELD]) is not int or effect[ENTRANT_POWER_BRANCH_FIELD] != 2):
        raise ValueError("Greatest-power draw requires the original entrant's complete optional draw")


def _branch_parts(effect, *, actor="$controller", bound=False):
    fields = {"op", ENTRANT_POWER_BRANCH_FIELD, "player", "minimum", "counter_count"}
    if bound:
        fields |= {"power", "entrant", "source"}
    if (not isinstance(effect, Mapping) or set(effect) != fields
            or effect["op"] != OPERATION or type(effect[ENTRANT_POWER_BRANCH_FIELD]) is not int
            or effect[ENTRANT_POWER_BRANCH_FIELD] != 1 or effect["player"] != actor
            or type(effect["minimum"]) is not int or not 1 <= effect["minimum"] <= 9
            or type(effect["counter_count"]) is not int or not 1 <= effect["counter_count"] <= 3):
        raise ValueError("Entrant power requires the complete fixed draw or counter branch")
    return effect["minimum"], effect["counter_count"]


def entrant_power_branch_capabilities(effect, target_schema=None):
    if effect.get(ENTRANT_POWER_BRANCH_FIELD) == ENTRANT_STAT_GAP_LIFE_VERSION:
        _stat_gap_life_parts(effect)
        if (not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
                or FrozenMap(target_schema) != FrozenMap(entrant_stat_gap_life_target())):
            raise ValueError("Entrant stat difference requires one original opponent target")
        return (
            ENTRANT_STAT_GAP_LIFE_CAPABILITY, "resolution.effect.public_condition",
            "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap",
            "target.revalidate_resolution", "life.change.effect",
        )
    if target_schema is not None:
        raise ValueError("The untargeted entrant-power branches require their original scope")
    if effect.get(ENTRANT_POWER_BRANCH_FIELD) == ENTRANT_CURRENT_POWER_COUNTERS_VERSION:
        _current_power_counter_parts(effect)
        return (ENTRANT_CURRENT_POWER_COUNTERS_CAPABILITY, *ENTRANT_CURRENT_POWER_COUNTERS_DEPENDENCIES)
    if effect.get(ENTRANT_POWER_BRANCH_FIELD) == ENTRANT_COMPARE_SOURCE_COUNTER_VERSION:
        _source_counter_parts(effect)
        return (
            ENTRANT_COMPARE_SOURCE_COUNTER_CAPABILITY, "resolution.effect.public_condition",
            "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap",
            "counter.producer.fixed_event_object", "counter.producer.fixed_effect",
        )
    if effect.get(ENTRANT_POWER_BRANCH_FIELD) == 2:
        _greatest_power_draw_parts(effect)
        return (
            ENTRANT_GREATEST_POWER_DRAW_CAPABILITY, "resolution.effect.public_condition",
            "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap",
            "quantity_expression.public_characteristic_aggregate", "effect.choice.optional_fixed",
            "zone.draw.library_to_hand",
        )
    _branch_parts(effect)
    return (
        ENTRANT_POWER_BRANCH_CAPABILITY, "resolution.effect.public_condition",
        "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap",
        "zone.draw.library_to_hand", "counter.producer.fixed_event_object", "counter.producer.fixed_effect",
    )


def entrant_power_branch_runtime_dependencies(program):
    if not any(uses_entrant_power_branch(effect) for effect in nested_effects((*program.effects, *program.handlers))):
        return ()
    if ((program.event, program.active_zone) != ("creature.enter", "battlefield")
            or program.cost_schema is not None or program.handlers
            or len(program.effects) != 1 or not uses_entrant_power_branch(program.effects[0])):
        raise ValueError("Entrant power requires its original creature entry")
    effect = program.effects[0]
    greatest = effect[ENTRANT_POWER_BRANCH_FIELD] == 2
    scoped = effect[ENTRANT_POWER_BRANCH_FIELD] in {
        ENTRANT_COMPARE_SOURCE_COUNTER_VERSION, ENTRANT_CURRENT_POWER_COUNTERS_VERSION,
    }
    expected = (entrant_source_power_counter_condition() if scoped else
                OTHER_CREATURE_ENTRY if greatest else CONTROLLED_CREATURE_ENTRY)
    if FrozenMap(program.event_condition or {}) != FrozenMap(expected):
        raise ValueError("Entrant power requires its original creature entry predicate")
    stat_gap = effect[ENTRANT_POWER_BRANCH_FIELD] == ENTRANT_STAT_GAP_LIFE_VERSION
    if (greatest or stat_gap or scoped) and CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage:
        raise ValueError("Entrant characteristic results require current source ability discovery")
    return entrant_power_branch_capabilities(effect, program.target_schema)


def _entry_identity(event, facts):
    occurrence = event_object_identity(event, facts)
    identity = occurrence["logical_object_id"]
    object_id, separator, incarnation = identity.rpartition("@")
    counter = facts.get("card_zone_change_counter")
    if (event != "creature.enter" or facts.get("to") != "battlefield"
            or "creature" not in facts.get("types", ()) or not all((object_id, separator, incarnation))
            or type(counter) is not int or counter < 0 or str(counter) != incarnation):
        raise ValueError("Entrant power requires a committed creature entry")
    return object_id, identity, occurrence["reference"]


def entrant_power_trigger_context(program, event, facts):
    effect = next((effect for effect in program.effects if uses_entrant_power_branch(effect)), None)
    if effect is None:
        return {}
    _entry_identity(event, facts)
    if effect[ENTRANT_POWER_BRANCH_FIELD] == ENTRANT_CURRENT_POWER_COUNTERS_VERSION:
        return {}
    context = {ENTRANT_POWER_CONTEXT: None}
    if effect[ENTRANT_POWER_BRANCH_FIELD] == 2:
        context[ENTRANT_CONTROLLER_LKI] = True
    if effect[ENTRANT_POWER_BRANCH_FIELD] == ENTRANT_STAT_GAP_LIFE_VERSION:
        context[ENTRANT_TOUGHNESS_LKI] = True
    return context


def _current_entrant(card, identity, reference):
    return (card is not None and card.zone == "battlefield" and not card.phased_out
            and card.logical_object_id == identity and card.ref == reference)


def _power(host, card):
    value = exact_numeric_characteristic(card, host._effective_card_data(card), "power")
    return value if value is not None else 0


def _entry_creature_power(host, card):
    data = host._effective_card_data(card)
    types, _, _ = host._type_parts(data.get("type_line", ""))
    if "creature" not in types:
        return None
    power = exact_numeric_characteristic(card, data, "power")
    if type(power) is not int:
        raise ValueError("The original creature's public power is unavailable")
    return power


def _entry_creature_stat_pair(host, card):
    data = host._effective_card_data(card)
    types, _, _ = host._type_parts(data.get("type_line", ""))
    if "creature" not in types:
        return 0, 0
    power = exact_numeric_characteristic(card, data, "power")
    toughness = exact_numeric_characteristic(card, data, "toughness")
    if type(power) is not int or type(toughness) is not int:
        raise ValueError("The original creature's effective power and toughness are unavailable")
    return power, toughness


def pin_entrant_power_departures(host, cards, *, error_type):
    departing = {card.object_id: card for card in cards if card.zone == "battlefield" and not card.phased_out}
    if not departing:
        return

    def capture(context):
        object_id, identity, reference = _entry_identity(context.get("event"), context)
        card = departing.get(object_id)
        if _current_entrant(card, identity, reference):
            if context.get(ENTRANT_TOUGHNESS_LKI) is True:
                power, toughness = _entry_creature_stat_pair(host, card)
                return {"logical_object_id": identity, "power": power, "toughness": toughness}
            if context.get(ENTRANT_CONTROLLER_LKI) is True:
                return {"logical_object_id": identity, "power": _entry_creature_power(host, card),
                        "controller": card.controller}
            return {"logical_object_id": identity, "power": _power(host, card)}
        return None

    try:
        pin_trigger_context_entry(host, ENTRANT_POWER_CONTEXT, capture)
        pin_trigger_context_entry(host, STARTING_SOURCE_POWER_CONTEXT, lambda context: _pin_counter_source_power(
            host, departing, context.get(STARTING_SOURCE_POWER_CONTEXT),
        ))
    except (KeyError, TypeError, ValueError) as exc:
        raise error_type(str(exc)) from exc


def _pin_counter_source_power(host, departing, source):
    if (not isinstance(source, Mapping) or set(source) != {"object_id", "logical_object_id", "ref", "power"}
            or any(type(source[key]) is not str or not source[key] for key in ("object_id", "logical_object_id", "ref"))
            or source["power"] is not None and type(source["power"]) is not int):
        raise ValueError("Entrant counter source power snapshot is malformed")
    card = departing.get(source["object_id"])
    if _current_entrant(card, source["logical_object_id"], source["ref"]):
        return {**source, "power": _power(host, card)}
    return None


def _greatest_power_draw_recipient(host, item, card, *, current, identity):
    if item.context.get(ENTRANT_CONTROLLER_LKI) is not True:
        raise ValueError("Greatest-power draw lost its entrant power and controller snapshot contract")
    if current:
        power, controller = _entry_creature_power(host, card), card.controller
    else:
        snapshot = item.context[ENTRANT_POWER_CONTEXT]
        if (not isinstance(snapshot, Mapping) or set(snapshot) != {"logical_object_id", "power", "controller"}
                or snapshot["logical_object_id"] != identity
                or snapshot["power"] is not None and type(snapshot["power"]) is not int
                or type(snapshot["controller"]) is not str or snapshot["controller"] not in host.state.players):
            raise ValueError("Greatest-power draw requires the original entrant's last-known power and controller")
        power, controller = snapshot["power"], snapshot["controller"]
    if power is None or controller not in host.active_seats:
        return None
    others = tuple(
        host._public_object_query_result(other, _maximum_layer=None)
        for other in host.state.cards.values()
        if other.zone == "battlefield" and not other.phased_out and other.logical_object_id != identity
    )
    greatest = greatest_power_creatures(others)
    return controller if not greatest or power > greatest[0].effective_power else None


def _bind_entrant_stat_gap_life(host, effect, item, *, resolve):
    _stat_gap_life_parts(effect)
    target = resolve(effect["target"])
    if (item.kind != "triggered_ability" or tuple(item.targets) != (target,)
            or target == item.controller or target not in host.active_seats
            or item.context.get(ENTRANT_TOUGHNESS_LKI) is not True or ENTRANT_POWER_CONTEXT not in item.context):
        raise ValueError("Entrant stat difference requires its original creature and legal opponent")
    object_id, identity, reference = _entry_identity(item.context.get("event"), item.context)
    card = host.state.cards.get(object_id)
    if _current_entrant(card, identity, reference):
        power, toughness = _entry_creature_stat_pair(host, card)
    else:
        snapshot = item.context[ENTRANT_POWER_CONTEXT]
        if (not isinstance(snapshot, Mapping) or set(snapshot) != {"logical_object_id", "power", "toughness"}
                or snapshot["logical_object_id"] != identity
                or type(snapshot["power"]) is not int or type(snapshot["toughness"]) is not int):
            raise ValueError("Entrant stat difference requires both original last-known characteristics")
        power, toughness = snapshot["power"], snapshot["toughness"]
    return {**effect, "player": item.controller, "target": target, "count": abs(power - toughness)}


def _bind_source_power_counter(host, effect, item):
    from ..native_rules import native
    native_entry_counter_selects_entrant = native.native_entry_counter_selects_entrant

    _source_counter_parts(effect)
    source = item.context.get(STARTING_SOURCE_POWER_CONTEXT)
    _pin_counter_source_power(host, {}, source)
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets
            or source["object_id"] != item.source_object_id
            or source["logical_object_id"] != item.context.get("source_logical_object_id")
            or ENTRANT_POWER_CONTEXT not in item.context):
        raise ValueError("Entrant counter requires the original scoped trigger and source")
    entrant_id, identity, reference = _entry_identity(item.context.get("event"), item.context)
    if identity == source["logical_object_id"] or item.context.get("controller") != item.controller:
        raise ValueError("Entrant counter requires another committed controlled entry")
    entrant = host.state.cards.get(entrant_id)
    live = _current_entrant(entrant, identity, reference)
    if live:
        entrant_power = _power(host, entrant)
    else:
        retained = item.context[ENTRANT_POWER_CONTEXT]
        if (not isinstance(retained, Mapping) or set(retained) != {"logical_object_id", "power"}
                or retained["logical_object_id"] != identity or type(retained["power"]) is not int):
            raise ValueError("Entrant counter requires its original last-known power")
        entrant_power = retained["power"]
    source_card = host.state.cards.get(source["object_id"])
    source_live = _current_entrant(source_card, source["logical_object_id"], source["ref"])
    source_power = _power(host, source_card) if source_live else source["power"]
    if type(source_power) is not int:
        raise ValueError("Entrant counter requires its original source's last-known power")
    entrant_selected = native_entry_counter_selects_entrant(entrant_power, source_power)
    recipient = reference if entrant_selected and live else source["ref"] if not entrant_selected and source_live else None
    return {**effect, "player": item.controller, "recipient": recipient, "source": source["ref"]}


def _bind_current_power_counters(host, effect, item, *, resolve):
    from ..native_rules import native
    native_entrant_current_power_counter_amount = native.native_entrant_current_power_counter_amount

    _current_power_counter_parts(effect)
    if item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets:
        raise ValueError("Entrant counters require the original untargeted entry trigger")
    object_id, identity, reference = _entry_identity(item.context.get("event"), item.context)
    if identity == item.context.get("source_logical_object_id"):
        raise ValueError("Entrant counters exclude the original observing creature")
    card = host.state.cards.get(object_id)
    recipient = reference if _current_entrant(card, identity, reference) else None
    power = _entry_creature_power(host, card) if recipient is not None else None
    amount = native_entrant_current_power_counter_amount(power) if power is not None else 0
    return {**effect, "player": item.controller, "recipient": recipient, "amount": amount, "source": resolve("$source")}


def bind_entrant_power_branch(host, effect, item, *, resolve):
    if effect.get(ENTRANT_POWER_BRANCH_FIELD) == ENTRANT_CURRENT_POWER_COUNTERS_VERSION:
        return _bind_current_power_counters(host, effect, item, resolve=resolve)
    if effect.get(ENTRANT_POWER_BRANCH_FIELD) == ENTRANT_COMPARE_SOURCE_COUNTER_VERSION:
        return _bind_source_power_counter(host, effect, item)
    if effect.get(ENTRANT_POWER_BRANCH_FIELD) == ENTRANT_STAT_GAP_LIFE_VERSION:
        return _bind_entrant_stat_gap_life(host, effect, item, resolve=resolve)
    greatest = effect.get(ENTRANT_POWER_BRANCH_FIELD) == 2
    if greatest:
        _greatest_power_draw_parts(effect)
    else:
        _branch_parts(effect)
    if item.kind != "triggered_ability" or item.targets or ENTRANT_POWER_CONTEXT not in item.context:
        raise ValueError("Entrant power lost its original untargeted ability")
    object_id, identity, reference = _entry_identity(item.context.get("event"), item.context)
    card = host.state.cards.get(object_id)
    current = _current_entrant(card, identity, reference)
    if greatest:
        recipient = _greatest_power_draw_recipient(host, item, card, current=current, identity=identity)
        return {**effect, "player": item.controller, "recipient": recipient}
    if current:
        power = _power(host, card)
    else:
        snapshot = item.context[ENTRANT_POWER_CONTEXT]
        if (not isinstance(snapshot, Mapping) or set(snapshot) != {"logical_object_id", "power"}
                or snapshot["logical_object_id"] != identity or type(snapshot["power"]) is not int):
            raise ValueError("Entrant power requires last-known information for the original object")
        power = snapshot["power"]
    return {**effect, "player": item.controller, "entrant": reference if current else None,
            "power": power, "source": resolve("$source")}


def resolved_entrant_power_branch(effect, actor, stack_controller, *, active_seats=()):
    if effect.get(ENTRANT_POWER_BRANCH_FIELD) == ENTRANT_CURRENT_POWER_COUNTERS_VERSION:
        _current_power_counter_parts(effect, actor=actor, bound=True)
        if actor != stack_controller:
            raise ValueError("Entrant counters must resolve for the original stack controller")
        if not effect["amount"]:
            return ()
        return (FrozenMap({"op": "place_counters", "card": effect["recipient"], "counter": "+1/+1",
                           "amount": effect["amount"], "source": effect["source"]}),)
    if effect.get(ENTRANT_POWER_BRANCH_FIELD) == ENTRANT_COMPARE_SOURCE_COUNTER_VERSION:
        _source_counter_parts(effect, actor=actor, bound=True)
        if actor != stack_controller:
            raise ValueError("Entrant counter must resolve for its original trigger controller")
        if effect["recipient"] is None:
            return ()
        return (FrozenMap({"op": "place_counters", "card": effect["recipient"], "counter": "+1/+1",
                           "amount": 1, "source": effect["source"]}),)
    if effect.get(ENTRANT_POWER_BRANCH_FIELD) == ENTRANT_STAT_GAP_LIFE_VERSION:
        _stat_gap_life_parts(effect, actor=actor, bound=True)
        target = effect["target"]
        if actor != stack_controller or target == actor or target not in active_seats:
            raise ValueError("Entrant stat difference must resolve for its controller and original opponent")
        amount = effect["count"]
        return (FrozenMap({"op": "lose_life", "player": target, "amount": amount}),) if amount else ()
    if effect.get(ENTRANT_POWER_BRANCH_FIELD) == 2:
        _greatest_power_draw_parts(effect, actor=actor, bound=True)
        recipient = effect["recipient"]
        if actor != stack_controller or recipient is not None and recipient not in active_seats:
            raise ValueError("Greatest-power draw requires the resolving controller and eligible entrant controller")
        if recipient is None:
            return ()
        return (FrozenMap({"op": "offer_optional_effect", "player": recipient,
                           "effects": [{"op": "draw", "player": recipient, "count": 1, "private": True}]}),)
    minimum, count = _branch_parts(effect, actor=actor, bound=True)
    entrant, source = effect["entrant"], effect["source"]
    if (actor != stack_controller or type(effect["power"]) is not int
            or entrant is not None and (type(entrant) is not str or not entrant or entrant.startswith("$"))
            or type(source) is not str or not source or source.startswith("$")):
        raise ValueError("Entrant power requires sealed public facts and the resolving controller")
    if effect["power"] >= minimum:
        return (FrozenMap({"op": "draw", "player": actor, "count": 1, "private": True}),)
    if entrant is None:
        return ()
    return (FrozenMap({"op": "place_counters", "card": entrant, "counter": "+1/+1",
                       "amount": count, "source": source}),)
