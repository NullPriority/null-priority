"""Validate activated and triggered instructions exiling the controller's current top."""

from collections.abc import Mapping

from ..replacement.immutable import thaw_value
from ..util import stable_json
from .effect_shape_walkers import nested_effects
from .owner_library_position_shapes import has_exact_tap_price
from .rdup_5_common import is_closed_typed_program


CONTROLLER_TOP_EXILE_CAPABILITY = "activation.resolution.controller_top_exile"
CONTROLLER_TOP_EXILE_MECHANIC = "activation-controller-top-exile"
_TOP_EXILE_OPERATION = "exile_top_library_card"
LATEST_EXILE_TEMPLATE = "tap-energy-exile-until-next-linked-exile-v1"
LATEST_EXILE_FIELD = "play_until_next_exile_by_actor"
LATEST_EXILE_CAPABILITY = "activation.energy.exile_top_play_until_next_exile"
LATEST_PLAY_CAPABILITY = "zone.exile.latest_linked_normal_play"
LATEST_EXILE_REQUIRED = (
    LATEST_EXILE_CAPABILITY, LATEST_PLAY_CAPABILITY, "activation.energy.fixed_payment",
    "activation.tap_untap_cost.haste", "zone.exile.linked_ability_pair", "zone.change.destination_replacement",
)


def controller_top_exile_effect():
    return {"op": _TOP_EXILE_OPERATION, "player": "$controller"}


def latest_exile_effect():
    return {**controller_top_exile_effect(), LATEST_EXILE_FIELD: 1}


CAST_LATEST_TEMPLATE = "controller-cast-mv-four-optional-latest-exile-v1"
CAST_LATEST_CAPABILITY = "trigger.cast_mv_four_or_more.optional_exile_top_play_until_next_exile"
CAST_LATEST_FIELD = "optional_latest_cast_exile_version"
CAST_LATEST_REQUIRED = (
    CAST_LATEST_CAPABILITY, "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "effect.choice.optional_fixed", LATEST_PLAY_CAPABILITY,
    "zone.exile.linked_ability_pair", "zone.change.destination_replacement",
)


def cast_latest_condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "mana_value", "op": "gte", "value": 4},
    ]}


def cast_latest_offer(player="$controller"):
    # The activation retains v1. The new child can only follow a cast choice.
    child = {**controller_top_exile_effect(), "player": player, LATEST_EXILE_FIELD: 2}
    return {"op": "offer_optional_effect", "player": player, CAST_LATEST_FIELD: 1, "effects": [child]}


def cast_latest_node_dependencies(effects, target_schema):
    if (target_schema is not None or len(effects) != 1
            or stable_json(thaw_value(effects)) != stable_json([cast_latest_offer()])):
        return ()
    return CAST_LATEST_REQUIRED


def _cast_latest_requirements(program):
    from .dependency_validators import require_exact_trigger_effects

    require_exact_trigger_effects(
        program, "spell.cast", cast_latest_condition(), (cast_latest_offer(),),
        "Latest exile needs one optional top after its controller casts a spell of mana value four or greater",
    )
    required = cast_latest_node_dependencies(program.effects, program.target_schema)
    if (not required or program.provenance.get("template_id") != CAST_LATEST_TEMPLATE
            or "fixed-optional-effect-choice" not in program.coverage
            or type(program.event_condition["all"][1]["value"]) is not int
            or {"intervening_condition", "one_or_more_event_batch"}.intersection(program.coverage)
            or LATEST_EXILE_CAPABILITY in program.capability_dependencies):
        raise ValueError("The optional library top must retain its original ungrouped cast and permission")
    return required


def require_latest_cast(host, item, actor):
    import math

    facts = item.context if item is not None else {}
    amount = facts.get("mana_value")
    if (item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != actor or actor not in host.active_seats or item.targets or item.modes
            or facts.get("currently_resolving") is not True or facts.get("event") != "spell.cast"
            or not facts.get("source_logical_object_id") or not item.source_object_id or not facts.get("stack")
            or type(amount) not in (int, float) or not math.isfinite(amount) or amount < 4
            or item.kind == "triggered_ability" and facts.get("controller") != actor):
        raise ValueError("The original cast, controller or source incarnation is unavailable")
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not set(_cast_latest_requirements(program)) <= set(program.capability_dependencies)):
        raise ValueError("The optional exile lost its original cast permission")
    return program


def _latest_exile_price(cost):
    if (not isinstance(cost, Mapping) or cost.get("text") != "{T}, Pay {E}{E}"
            or type(cost.get("energy_payment")) is not int or cost["energy_payment"] != 2):
        return False
    # Delegate every other cost fact, including tap, to the ordinary closed price.
    return has_exact_tap_price({**cost, "text": "{T}", "energy_payment": 0})


def _has_exact_controller_exile_price(cost):
    from ..native_rules import native

    if not isinstance(cost, Mapping) or not isinstance(cost.get("text"), str):
        return False
    expected = native.controller_top_exile_price(cost["text"])
    if expected is None or not isinstance(cost.get("mana"), Mapping):
        return False
    tap, life, generic = expected
    if (cost.get("tap_source") is not tap or type(cost.get("life_payment")) is not int
            or cost["life_payment"] != life or type(cost["mana"].get("GENERIC")) is not int
            or cost["mana"]["GENERIC"] != generic):
        return False
    return has_exact_tap_price({
        **cost, "text": "{T}", "tap_source": True, "life_payment": 0,
        "mana": {**cost["mana"], "GENERIC": 0},
    })


def controller_top_exile_activation_dependencies(effects, target_schema, active_zone, cost_schema):
    if len(effects) == 1 and LATEST_EXILE_FIELD in effects[0]:
        if (target_schema is not None or active_zone != "battlefield" or not _latest_exile_price(cost_schema)
                or stable_json(thaw_value(effects)) != stable_json([latest_exile_effect()])):
            return ()
        return LATEST_EXILE_REQUIRED
    if (
        active_zone != "battlefield" or target_schema is not None
        or not _has_exact_controller_exile_price(cost_schema)
        or thaw_value(effects) != [controller_top_exile_effect()]
    ):
        return ()
    return (CONTROLLER_TOP_EXILE_CAPABILITY,)


def controller_top_exile_runtime_dependencies(program):
    # Legacy Ingest is a triggered occurrence with a different player operand.
    # Inspect effect data as well as declarations so omission cannot bypass binding.
    from .linked_exile_play import LINKED_EXILE_PLAY_FIELD
    from .linked_landfall_play import EXPLORE_EXILE_FIELD

    if (CAST_LATEST_CAPABILITY in program.capability_dependencies
            or (getattr(program, "provenance", None) or {}).get("template_id") == CAST_LATEST_TEMPLATE
            or any(CAST_LATEST_FIELD in effect for effect in program.effects)):
        return _cast_latest_requirements(program)
    carries_result = any(
        effect.get("op") == _TOP_EXILE_OPERATION
        and (
            program.event == "activate"
            or (
                effect.get("player") == "$controller"
                and EXPLORE_EXILE_FIELD not in effect
                and LINKED_EXILE_PLAY_FIELD not in effect
            )
        )
        for effect in nested_effects((program.effects, program.handlers))
    )
    latest = ((getattr(program, "provenance", None) or {}).get("template_id") == LATEST_EXILE_TEMPLATE
              or LATEST_EXILE_CAPABILITY in program.capability_dependencies
              or LATEST_PLAY_CAPABILITY in program.capability_dependencies
              or any(LATEST_EXILE_FIELD in e for e in nested_effects((program.effects, program.handlers))))
    if not carries_result and not latest and CONTROLLER_TOP_EXILE_CAPABILITY not in program.capability_dependencies:
        return ()

    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    required = controller_top_exile_activation_dependencies(
        program.effects, program.target_schema, program.active_zone, program.cost_schema,
    )
    if latest and (required != LATEST_EXILE_REQUIRED or program.provenance.get("template_id") != LATEST_EXILE_TEMPLATE
                   or CONTROLLER_TOP_EXILE_MECHANIC not in program.coverage):
        raise ValueError("Latest-exile play requires the complete paid top-card instruction")
    if (
        not required or program.event != "activate" or program.event_condition is not None
        or program.trigger_limit is not None or program.provenance.get("granted_only")
        or len(program.handlers) != 1
    ):
        raise ValueError("Controller top exile requires the complete targetless paid activation")
    abilities = activated_abilities_from_descriptors(program.handlers)
    if len(abilities) != 1:
        raise ValueError("Controller top exile requires one typed activated ability")
    ability, = abilities
    if (
        ability.builtin_semantic_key != program.key or ability.zones != ("battlefield",)
        or ability.mana_ability or ability.sorcery_speed or ability.activation_conditions
        or ability.target_schema is not None or activated_ability_cost(ability) != thaw_value(program.cost_schema)
    ):
        raise ValueError("Controller top exile lost its ordinary catalog price or scope")
    return required


def is_closed_controller_top_exile_program(program):
    return is_closed_typed_program(controller_top_exile_runtime_dependencies, program)


PAID_TOP_EXILE_COUNTER_CAPABILITY = "activation.library_top_exile.source_mana_value_counters"
PAID_TOP_EXILE_COUNTER_MECHANIC = "activation-paid-library-top-exile-counters"
PAID_TOP_EXILE_COUNT = "paid_library_top_exile_mana_value"
PAID_TOP_EXILE_EFFECT_FIELD = "use_paid_library_top_exile_mana_value"
PAID_TOP_EXILE_COST_REF = "_paid_library_top_exile_ref"


def has_only_library_top_exile_price(ability):
    return (
        ability.exile_library_top is True and ability.zones == ("battlefield",)
        and ability.target_schema is None and ability.loyalty_delta is None
        and not any(ability.mana.values())
        and not any((
            ability.mana_ability, ability.sorcery_speed, ability.activation_conditions, ability.activation_limit,
            ability.tap_source, ability.untap_source, ability.discard_source, ability.sacrifice_source,
            ability.exile_source, ability.uncompiled_costs, ability.choices, ability.complex_symbols,
            ability.life_payment, ability.energy_payment, ability.random_discard_payment,
            ability.mana_cost_options, ability.waterbend, ability.source_counter_removal_cost,
            ability.source_counter_placement_cost, ability.source_library_bottom, ability.mill_library_cost,
            ability.announced_x_symbols, ability.announced_energy_reanimation, ability.ability_local_mana_reduction,
            ability.variable_colored_reveal_price, ability.granting_attachment_payment, ability.forecast,
            ability.boast, ability.power_up, ability.crew_threshold is not None, ability.saddle_threshold is not None,
            ability.reconfigure, ability.library_search_types, ability.fixed_mana_result, ability.fixed_mana_outputs,
            ability.color_set_mana_output, ability.generic_reduction_per_legendary_creature,
        ))
    )


def paid_top_exile_counter_effect():
    return {
        "op": "place_counters", "source": "$source", "card": "$source.zone_object",
        "amount": "$context." + PAID_TOP_EXILE_COUNT, "counter": "+1/+1",
        PAID_TOP_EXILE_EFFECT_FIELD: True,
    }


def paid_top_exile_counter_dependencies(effects, target_schema, active_zone, cost_schema):
    from ..activated_ability_descriptor import TOP_LIBRARY_EXILE_FIELD

    expected = {
        "mana": dict.fromkeys((*"WUBRGC", "GENERIC"), 0),
        "tap_source": False, "untap_source": False, "discard_source": False,
        "sacrifice_source": False, "exile_source": False, "life_payment": 0, "energy_payment": 0,
        "loyalty_delta": None, "source_counter_removal_cost": None,
        "complex_symbols": [], "choices": [], "uncompiled_costs": [],
        TOP_LIBRARY_EXILE_FIELD: True,
    }
    if not isinstance(cost_schema, Mapping):
        return ()
    price = {key: thaw_value(value) for key, value in cost_schema.items() if key != "text"}
    if (
        active_zone != "battlefield" or target_schema is not None
        or stable_json(price) != stable_json(expected)
        or stable_json(thaw_value(effects)) != stable_json([paid_top_exile_counter_effect()])
    ):
        return ()
    return (PAID_TOP_EXILE_COUNTER_CAPABILITY, "counter.producer.fixed_effect")


def paid_top_exile_runtime_dependencies(program):
    from ..activated_ability_descriptor import TOP_LIBRARY_EXILE_FIELD

    marked = (
        TOP_LIBRARY_EXILE_FIELD in (program.cost_schema or {})
        or any(TOP_LIBRARY_EXILE_FIELD in handler.get("ability", {}) for handler in program.handlers
               if isinstance(handler.get("ability"), Mapping))
        or any(PAID_TOP_EXILE_EFFECT_FIELD in effect for effect in nested_effects((program.effects, program.handlers)))
        or PAID_TOP_EXILE_COUNTER_CAPABILITY in program.capability_dependencies
    )
    if not marked:
        return ()
    required = paid_top_exile_counter_dependencies(
        program.effects, program.target_schema, program.active_zone, program.cost_schema,
    )
    if (
        not required or program.event != "activate" or program.event_condition is not None
        or program.trigger_limit is not None or program.provenance.get("granted_only")
        or len(program.handlers) != 1
    ):
        raise ValueError("Paid library-top counters require the complete ordinary activation")

    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    abilities = activated_abilities_from_descriptors(program.handlers)
    if len(abilities) != 1:
        raise ValueError("Paid library-top counters require one typed activated ability")
    ability, = abilities
    if (
        ability.builtin_semantic_key != program.key or not has_only_library_top_exile_price(ability)
        or stable_json(activated_ability_cost(ability)) != stable_json(thaw_value(program.cost_schema))
    ):
        raise ValueError("Paid library-top counters lost their exact catalog price or scope")
    return required


def is_closed_paid_top_exile_counter_program(program):
    return is_closed_typed_program(paid_top_exile_runtime_dependencies, program)


def lower_paid_top_exile_counters(handler, effect, context):
    from ..semantic_runtime.context import SemanticNodeError
    from ..semantic_runtime.intents import IntentPlan

    amount = effect.get("amount")
    subject = effect.get("card")
    if (
        type(amount) is not int or amount < 0 or effect.get(PAID_TOP_EXILE_EFFECT_FIELD) is not True
        or effect.get("counter") != "+1/+1" or context.source is None
    ):
        raise SemanticNodeError("Library-top counters require an exact captured mana value")
    if not amount or subject is None:
        return IntentPlan(operation=handler.operation, handler_id=handler.handler_id, intents=(), result_shape="by_player")
    if subject != context.source.card_ref or effect.get("source") != subject:
        raise SemanticNodeError("Library-top counters belong to the original resolving source")
    return handler.lower({key: value for key, value in effect.items() if key != PAID_TOP_EXILE_EFFECT_FIELD}, context)


def current_library_top_exile_cost_object(host, seat):
    player = host.state.players[seat]
    library = player.zones["library"]
    return host.state.cards[library[-1]] if library else None


def pay_library_top_exile_activation_cost(host, seat, response):
    from ..errors import GameRuleError
    from ..public_quantity_reductions import public_mana_value
    from .activation_zone_change_costs import counted_activation_replacement_selections

    top = current_library_top_exile_cost_object(host, seat)
    sealed = response.get(PAID_TOP_EXILE_COST_REF)
    if top is None or (sealed is not None and sealed != top.ref):
        raise GameRuleError("The activation requires its current top library card")
    if response.get("cost_cards") or response.get("cost_objects"):
        raise GameRuleError("The library-top exile cost does not select an object")
    try:
        amount = public_mana_value(host._effective_card_data(top))
    except ValueError as exc:
        raise GameRuleError("The library-top card has no supported mana value") from exc
    selections = counted_activation_replacement_selections(response, (top.ref,))
    host.move_card(
        top.object_id, "exile", reason="activated ability cost", semantic_events=True,
        replacement_selections=selections,
    )
    return PAID_TOP_EXILE_COUNT, amount


def freeze_library_top_exile_cost(host, seat, response, required):
    from ..errors import GameRuleError
    from ..activated_ability_descriptor import TOP_LIBRARY_EXILE_FIELD

    summary = response.get("cost_summary")
    if not isinstance(summary, Mapping) or summary.get(TOP_LIBRARY_EXILE_FIELD) is not True:
        return response
    top = current_library_top_exile_cost_object(host, seat)
    events = required.batch.events
    if top is None or len(events) != 1 or events[0].kind != "zone.change":
        raise GameRuleError("The library-top exile continuation lost its original zone event")
    candidate = {**response, PAID_TOP_EXILE_COST_REF: top.ref}
    event = events[0]
    if not library_top_exile_cost_reference(
        candidate, origin=event.payload.get("origin"), destination=event.payload.get("destination"),
        object_ref=event.payload.get("object_ref"),
    ):
        raise GameRuleError("The library-top exile continuation lost its original cost object")
    return candidate


def library_top_exile_cost_reference(response, *, origin, destination, object_ref):
    from ..activated_ability_descriptor import TOP_LIBRARY_EXILE_FIELD

    summary = response.get("cost_summary")
    return object_ref if (
        isinstance(summary, Mapping) and summary.get(TOP_LIBRARY_EXILE_FIELD) is True
        and response.get("from") == "battlefield" and (origin, destination) == ("library", "exile")
        and type(object_ref) is str and object_ref and response.get(PAID_TOP_EXILE_COST_REF) == object_ref
    ) else None
