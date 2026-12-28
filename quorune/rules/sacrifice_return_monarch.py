"""A resolution payment can return its own public arrivals and confer a title."""

from ..replacement.immutable import FrozenMap, thaw_value
from .activation.paid_characteristic_price import source_tap_sacrifice_price_is_closed

CAPABILITY = "activation.sacrifice_self_optional_sac_creature_return_three_counters_monarch"
OP = "offer_creature_sacrifice_return_monarch"
MECHANIC = "resolution-creature-sacrifice-owner-entry-monarch"
DEPS = (CAPABILITY, "activation.source_zone_change.fixed", "zone.change.destination_replacement",
        "trigger.event.normalized_zone_change", "counter.producer.effect_entry", "variant.monarch.designate")


def instruction(player="$controller"):
    return {"op": OP, "schema_version": 1, "player": player}


def valid_price(cost):
    return (source_tap_sacrifice_price_is_closed(cost, with_mana=True)
            and cost["text"] == "{2}, {T}, Sacrifice this artifact"
            and {key: n for key, n in cost["mana"].items() if n} == {"GENERIC": 2})


def node_capabilities(*, effects, target_schema, mechanics, active_zone, cost_schema):
    if (active_zone != "battlefield" or target_schema is not None or MECHANIC not in mechanics
            or len(effects) != 1 or type(effects[0].get("schema_version")) is not int
            or thaw_value(effects[0]) != instruction() or not valid_price(cost_schema)):
        return ()
    return DEPS


def dependencies(program):
    if (CAPABILITY not in getattr(program, "capability_dependencies", ())
            and MECHANIC not in getattr(program, "coverage", ())
            and not any(row.get("op") == OP for row in program.effects)):
        return ()
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    if (program.event != "activate" or program.event_condition is not None or program.trigger_limit is not None
            or program.provenance.get("granted_only") is True or len(program.handlers) != 1
            or not node_capabilities(effects=program.effects, target_schema=program.target_schema,
                mechanics=program.coverage, active_zone=program.active_zone, cost_schema=program.cost_schema)):
        raise ValueError("Expected one complete untargeted battlefield activation")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.builtin_semantic_key != program.key or ability.mana_ability or ability.sorcery_speed
            or ability.activation_conditions or ability.target_schema is not None or ability.zones != ("battlefield",)
            or activated_ability_cost(ability) != thaw_value(program.cost_schema)):
        raise ValueError("The activation changed its registered payment or controller")
    return DEPS


def committed_result(host, intent, capture):
    """The designation is conditional on payment, independent of a successful return."""
    from .committed_quantity_followups import CommittedQuantityFollowup
    from .counted_sacrifice_tokens import committed_sacrifice_count
    from ..errors import GameRuleError

    if not committed_sacrifice_count(host, ((capture.subject, capture.incarnation),)):
        raise GameRuleError("The chosen creature never departed")
    if capture.parts is None:
        raise GameRuleError("The selected action did not commit a sacrifice")
    effects = []
    if capture.parts:
        effects.append(FrozenMap({**instruction(intent.actor), "stack": intent.receipt["stack"],
                                  "arrivals": [row.to_dict() for row, _ in capture.parts]}))
    effects.append(FrozenMap({"op": "become_monarch", "player": intent.actor}))
    return CommittedQuantityFollowup(tuple(effects))


def prepare_entry(host, intent, cards):
    from ..delayed_object_model import decode_sacrifice_arrivals
    from ..entry_counter_model import EffectEntryCounter
    from ..entry_counters import capture_prospective_entry_characteristics
    from ..errors import GameRuleError
    from ..external_entry_state_model import PERMANENT_CARD_TYPES

    by_id = {row.object_id: row for row in decode_sacrifice_arrivals(intent.receipt["arrivals"])}
    counters = {}
    for card in cards:
        row = by_id.get(card.object_id)
        if row is None or not row.matches(card) or card.owner not in host.active_seats:
            raise GameRuleError("Arrival changed before its return")
        _, type_line = capture_prospective_entry_characteristics(host, card=card, enter_face=None)
        if not host._type_parts(type_line)[0] & PERMANENT_CARD_TYPES:
            raise GameRuleError("Invalid front for a returning permanent")
        counters[card.object_id] = (EffectEntryCounter("+1/+1", 3, card.owner, intent.receipt["stack"], "122.6a"),)
    return counters


def bind(host, item, raw):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (item.kind != "activated_ability" or program is None or not host.semantic_program_is_current_trusted(program)
            or not dependencies(program) or not set(DEPS) <= set(program.capability_dependencies)
            or item.controller not in host.active_seats or type(raw.get("schema_version")) is not int):
        raise ValueError("The resolving creature sacrifice lost its original activation")
    if dict(raw) == instruction():
        return instruction(item.controller)
    if raw.get("stack") != item.ref or raw.get("player") != item.controller:
        raise ValueError("Mismatched resolution payment")
    return dict(raw)
