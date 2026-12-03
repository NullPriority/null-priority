"""Fix one creature cohort before the ordered counter and keyword instructions."""

from collections.abc import Mapping

from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap, thaw_value
from ..ring_model import RING_MECHANIC, RING_TEMPTATION_CAPABILITY, RING_TEMPTATION_OPERATION
from .repeated_apnap_payment import is_plain_loyalty_removal, is_plain_loyalty_removal_program


VERSION = 4
CAPABILITY = "resolution.effect_program.captured_creature_counter_keyword"
MECHANIC = "captured-creature-counter-and-keyword"
TEMPLATE = MECHANIC + "-v4"
OPERATION = "place_counters_then_grant_captured_keyword"
SCOPES = {"each creature you control": "controlled",
          "each other creature you control": "other_controlled",
          "each creature token you control": "controlled_tokens"}
KEYWORDS = {"Trample": "combat.damage.assignment.trample",
            "Vigilance": "combat.attack.vigilance"}
RING = FrozenMap({"op": RING_TEMPTATION_OPERATION, "player": "$controller"})
_ENTERS_OR_ATTACKS = FrozenMap({"event_subscriptions": [
    {"event": event, "condition": {"field": "card", "op": "eq", "value": "$source.ref"}}
    for event in ("permanent.enter", "creature.attacks")
]})
DEPENDENCIES = (CAPABILITY, "resolution.effect_program.captured_counter_keyword_grant",
                "counter.producer.fixed_permanent_set_effect",
                "continuous.resolution.fixed_characteristics_until_end_of_turn")
_TAP_PRICE = FrozenMap({
    "text": "{2}, {T}", "mana": {**dict.fromkeys("WUBRGC", 0), "GENERIC": 2},
    "complex_symbols": [], "tap_source": True, "untap_source": False,
    "discard_source": False, "sacrifice_source": False, "exile_source": False,
    "life_payment": 0, "energy_payment": 0, "loyalty_delta": None, "source_counter_removal_cost": None,
    "choices": [], "uncompiled_costs": [],
})


def marked(value):
    return (isinstance(value, Mapping) and value.get("op") == OPERATION
            and type(value.get("schema_version")) is int and value["schema_version"] == VERSION)


def instruction(scope, amount, keyword, *, player="$controller"):
    if type(scope) is not str or scope not in SCOPES.values() or type(amount) is not int or not 1 <= amount <= 3:
        raise ValueError("The captured creature set requires its exact scope and counter amount")
    if type(keyword) is not str or keyword not in KEYWORDS:
        raise ValueError("The captured creature set requires one represented temporary keyword")
    if type(player) is not str or not player:
        raise ValueError("The captured creature set requires its resolving controller")
    return {"op": OPERATION, "schema_version": VERSION, "player": player, "scope": scope,
            "amount": amount, "keyword": keyword,
            "query": ObjectQuerySpec(zones=("battlefield",), controller=player, types_all=("creature",),
                                     token=True if scope == "controlled_tokens" else None).canonical_dict()}


def decode(effect, *, player="$controller"):
    if not marked(effect):
        raise ValueError("The captured creature set needs its exact instruction version")
    expected = instruction(effect.get("scope"), effect.get("amount"), effect.get("keyword"), player=player)
    if FrozenMap(effect) != FrozenMap(expected):
        raise ValueError("The captured creature set has an unauthorized field or query")
    return ObjectQuerySpec.from_dict(effect["query"])


def mechanics(effect, *, ring=False):
    return (MECHANIC, "cr-122-counters", "cr-611-continuous-effects",
            effect["keyword"].casefold(), *((RING_MECHANIC,) if ring else ()))


def tap_price_is_closed(cost):
    return (isinstance(cost, Mapping) and FrozenMap(cost) == _TAP_PRICE
            and all(type(value) is int for value in cost["mana"].values())
            and all(type(cost[key]) is bool for key in ("tap_source", "untap_source",
                                                        "discard_source", "sacrifice_source", "exile_source"))
            and all(type(cost[key]) is int for key in ("life_payment", "energy_payment")))


def activation_price_is_closed(cost):
    return is_plain_loyalty_removal(cost) or tap_price_is_closed(cost)


def node_capabilities(*, effects, target_schema, mechanic_ids, cost_schema=None):
    if len(effects) not in {1, 2} or target_schema is not None or not marked(effects[0]):
        return ()
    effect = effects[0]
    try:
        decode(effect)
    except (TypeError, ValueError):
        return ()
    ring = len(effects) == 2
    if (ring and (FrozenMap(effects[1]) != RING or cost_schema is not None)
            or cost_schema is not None and not activation_price_is_closed(cost_schema)
            or not set(mechanics(effect, ring=ring)).issubset(mechanic_ids)):
        return ()
    return (*DEPENDENCIES, KEYWORDS[effect["keyword"]], *((RING_TEMPTATION_CAPABILITY,) if ring else ()))


def _fixed_tap_program(program):
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    if len(program.handlers) != 1 or not tap_price_is_closed(program.cost_schema):
        return False
    abilities = activated_abilities_from_descriptors(program.handlers)
    return (len(abilities) == 1 and (ability := abilities[0]).builtin_semantic_key == program.key
            and program.ability_id == f"ability:{ability.ability_id}" and ability.zones == ("battlefield",)
            and not ability.mana_ability and not ability.sorcery_speed and not ability.activation_conditions
            and ability.activation_limit is None and ability.target_schema is None
            and activated_ability_cost(ability) == thaw_value(program.cost_schema))


def program_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not (program.effects and marked(program.effects[0])):
        return ()
    required = node_capabilities(effects=program.effects, target_schema=program.target_schema,
                                 mechanic_ids=program.coverage, cost_schema=program.cost_schema)
    carrier = (program.event, program.active_zone)
    destinations = {None, "graveyard"} if carrier == ("resolve", "stack") else {None}
    if not required or program.destination not in destinations or program.trigger_limit is not None:
        raise ValueError("The captured counter and keyword result requires its complete original program")
    if carrier == ("activate", "battlefield") and program.event_condition is None:
        if is_plain_loyalty_removal_program(program) or _fixed_tap_program(program):
            return required
    elif (carrier == ("resolve", "stack") and program.event_condition is None and not program.handlers
            and program.cost_schema is None and program.ability_id.startswith("spell:")):
        return required
    elif (carrier == ("permanent.enter", "battlefield") and not program.handlers and program.cost_schema is None
            and len(program.effects) == 1 and FrozenMap(program.event_condition or {}) == _ENTERS_OR_ATTACKS):
        return (*required, "trigger.subscription.fixed_multi_event", "trigger.placement.apnap")
    raise ValueError("The captured counter and keyword result has an unsupported original event or price")


def is_closed_program(program):
    try:
        required = program_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def resolving_keyword(host, item):
    program = host.semantics.get(item.semantic_key)
    if program is None or not is_closed_program(program) or not host.semantic_program_is_current_trusted(program):
        raise ValueError("The captured creatures require their original trusted counter and keyword result")
    kinds = {"activate": {"activated_ability", "activated_ability_copy"},
             "resolve": {"spell", "spell_copy"},
             "permanent.enter": {"triggered_ability", "triggered_ability_copy"}}
    if item.kind not in kinds[program.event]:
        raise ValueError("The captured creatures lost their original stack carrier")
    return program.effects[0]["keyword"]
