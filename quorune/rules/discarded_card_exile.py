from __future__ import annotations

"""Track and exile only the occurrence created by a controller's discard."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..fixed_top_exile import CHOSEN_IMPULSE_CAPABILITY
from ..discard_effect_origin import (
    DISCARD_BATCH_CAPABILITY, DISCARD_BATCH_COUNTER_AMOUNT, DISCARD_BATCH_DAMAGE_AMOUNT, DISCARD_BATCH_EVENT,
    DISCARD_BATCH_TOKEN_QUANTITY,
)
from ..impulse_access_model import ImpulseAccessDuration
from ..replacement.immutable import thaw_value


DISCARD_EVENT = "card.discarded"
DISCARD_EXILE_CAPABILITY = "zone.exile.own_discard_occurrence"
DISCARD_EXILE_MECHANIC = "discarded-card-graveyard-exile"
DISCARD_EXILE_VERSION = "discarded_card_exile_version"
DISCARD_PLAY_VERSION = "discarded_card_play_version"
DISCARD_PLAY_CAPABILITY = "zone.impulse_access.own_discard_occurrence"
NEXT_TURN_DISCARD_PLAY_VERSION = 2
NEXT_TURN_DISCARD_PLAY_CAPABILITY = "trigger.discard.may_exile_from_graveyard_play_until_next_turn"
DISCARD_BATCH_COUNTER_CAPABILITY = "counter.producer.controller_discard_batch"
DISCARD_BATCH_TOKEN_CAPABILITY = "token.creation.controller_discard_batch"
DISCARD_BATCH_DAMAGE_DEPENDENCIES = (
    DISCARD_BATCH_CAPABILITY, "damage.source.stack_current_or_lki", "damage.amount.positive", "damage.result.player_life",
)
MADNESS_ARRIVAL = "discarded_card_madness_arrival"
DISCARD_EXILE_DEPENDENCIES = (
    DISCARD_EXILE_CAPABILITY,
    "casting.madness.fixed_mana",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "zone.discard.typed_cause",
)


DISCARD_PLAY_DEPENDENCIES = (
    *DISCARD_EXILE_DEPENDENCIES, DISCARD_PLAY_CAPABILITY, CHOSEN_IMPULSE_CAPABILITY, "effect.choice.optional_fixed",
)


def controller_discard_condition():
    return {"field": "previous_controller", "op": "eq", "value": "$source.controller"}


LAND_DISCARD_TEMPLATE = "controller-land-discard-batch-opponent-life-loss-v1"
LAND_DISCARD_DEPENDENCIES = (
    DISCARD_BATCH_CAPABILITY, "zone.discard.typed_cause", "trigger.event.normalized_zone_change",
    "trigger.effect.fixed_event", "trigger.placement.apnap", "life.change.effect",
)


def land_discard_condition():
    return {"all": [controller_discard_condition(), {"field": "discarded_land", "op": "eq", "value": True}]}


def discard_batch_counter_effect():
    return {"op": "place_counters", "card": "$source.zone_object", "counter": "+1/+1",
            "amount": DISCARD_BATCH_COUNTER_AMOUNT, "source": "$source"}


def discard_batch_counter_capabilities(effects, target_schema, mechanics):
    if (target_schema is None and "cr-122-counters" in mechanics
            and tuple(map(thaw_value, effects)) == (discard_batch_counter_effect(),)):
        return (DISCARD_BATCH_CAPABILITY, "counter.producer.fixed_effect", DISCARD_BATCH_COUNTER_CAPABILITY)
    return ()


def discard_batch_damage_effect():
    return {"op": "damage_each_opponent", "source": "$source", "amount": DISCARD_BATCH_DAMAGE_AMOUNT}


def discard_batch_damage_capabilities(effects, target_schema, mechanics):
    if (target_schema is None and "cr-120-damage" in mechanics
            and tuple(map(thaw_value, effects)) == (discard_batch_damage_effect(),)):
        return DISCARD_BATCH_DAMAGE_DEPENDENCIES
    return ()


def read_controller_discard_damage_count(item):
    return read_controller_discard_count_or_copy(item)


def read_controller_discard_count_or_copy(item):
    if item.kind != "triggered_ability_copy":
        return read_controller_discard_count(item)
    count = item.context.get("discard_count")
    if item.context.get("event") != DISCARD_BATCH_EVENT or type(count) is not int or count < 1:
        raise ValueError("Discard-group result requires the original committed count")
    return count


def discard_batch_token_effect():
    from ..compiler.token_templates import fixed_token_creation_effect_template

    token = fixed_token_creation_effect_template("Create a tapped 2/2 black Zombie creature token.")
    return {**token.effect, "quantity": DISCARD_BATCH_TOKEN_QUANTITY}


def discard_batch_tapped_zombies_result(binding, body):
    from ..native_rules import native

    if (binding.event.value != DISCARD_BATCH_EVENT or body != binding.body
            or binding.event_condition != controller_discard_condition()
            or not native.native_controller_discard_tapped_zombies_body(body)):
        return None
    return ("controller-discard-batch-tapped-zombies-v1", (discard_batch_token_effect(),),
            None, ("cr-111-tokens",))


def discard_batch_token_capabilities(effects, target_schema, mechanics):
    if (target_schema is None and "cr-111-tokens" in mechanics
            and tuple(map(thaw_value, effects)) == (discard_batch_token_effect(),)):
        return (DISCARD_BATCH_CAPABILITY, "token.creation.fixed_definition", DISCARD_BATCH_TOKEN_CAPABILITY)
    return ()


def read_controller_discard_count(item):
    count = item.context.get("discard_count")
    if (item.context.get("event") != DISCARD_BATCH_EVENT
            or item.context.get("previous_controller") != item.controller
            or type(count) is not int or count < 1):
        raise ValueError("Discard-group counters require the original controller's committed count")
    return count


def discarded_card_exile_effect():
    return {
        "op": "move_if_in_zone",
        DISCARD_EXILE_VERSION: 1,
        "card": "$context.card",
        "discard_destination": "$context.to",
        "discard_zone_change_counter": "$context.card_zone_change_counter",
        "discard_owner": "$context.owner",
        MADNESS_ARRIVAL: "$context." + MADNESS_ARRIVAL,
        "from": "graveyard",
        "destination": "exile",
    }


def discarded_card_play_duration(version):
    if type(version) is not int or version not in (1, NEXT_TURN_DISCARD_PLAY_VERSION):
        raise ValueError("Discarded-card play requires its exact scoped version")
    return (ImpulseAccessDuration.END_OF_TURN if version == 1 else ImpulseAccessDuration.END_OF_NEXT_TURN)


def discarded_card_play_effect(*, version=1):
    discarded_card_play_duration(version)
    move = discarded_card_exile_effect()
    del move[DISCARD_EXILE_VERSION]
    move[DISCARD_PLAY_VERSION] = version
    return {"op": "offer_optional_effect", "player": "$controller", "effects": [move]}


def uses_discarded_card_play(effect):
    if isinstance(effect, Mapping):
        return DISCARD_PLAY_VERSION in effect or any(uses_discarded_card_play(value) for value in effect.values())
    return isinstance(effect, (list, tuple)) and any(uses_discarded_card_play(value) for value in effect)


def uses_discarded_card_exile(effect):
    from .nonland_discard_cast import uses_nonland_discard_cast

    return isinstance(effect, Mapping) and (
        DISCARD_EXILE_VERSION in effect or MADNESS_ARRIVAL in effect
        or uses_discarded_card_play(effect) or uses_nonland_discard_cast(effect)
    )


def graveyard_arrival_exile_effect():
    return {
        "op": "move_if_in_zone",
        "graveyard_arrival_exile_v1": 1,
        "card": "$context.card",
        "arrival_identity": "$context.card_object_identity",
        "from": "graveyard",
        "destination": "exile",
    }


def is_graveyard_arrival_exile(effect):
    return isinstance(effect, Mapping) and "graveyard_arrival_exile_v1" in effect


def graveyard_arrival_exile_node_capabilities(*, effects, target_schema, cost_schema):
    if (target_schema is not None or cost_schema is not None or len(effects) != 1
            or not isinstance(effects[0], Mapping)
            or type(effects[0].get("graveyard_arrival_exile_v1")) is not int
            or thaw_value(effects[0]) != graveyard_arrival_exile_effect()):
        return ()
    return ("card.exile.public_graveyard", "trigger.event.normalized_anywhere_graveyard")


def discarded_card_exile_node_capabilities(*, effects, target_schema, mechanics, cost_schema):
    from .nonland_discard_cast import (
        NONLAND_DISCARD_CAST_FIELD,
        NONLAND_DISCARD_DEPENDENCIES,
        nonland_discard_cast_effect,
        uses_nonland_discard_cast,
    )

    if any(uses_nonland_discard_cast(effect) for effect in effects):
        if (
            DISCARD_EXILE_MECHANIC not in mechanics
            or target_schema is not None
            or cost_schema is not None
            or len(effects) != 1
            or thaw_value(effects[0]) != nonland_discard_cast_effect()
            or type(effects[0].get(NONLAND_DISCARD_CAST_FIELD)) is not int
        ):
            return ()
        return NONLAND_DISCARD_DEPENDENCIES
    if any(uses_discarded_card_play(effect) for effect in effects):
        if (DISCARD_EXILE_MECHANIC not in mechanics or target_schema is not None or cost_schema is not None
                or len(effects) != 1 or not isinstance(effects[0], Mapping)):
            return ()
        children = effects[0].get("effects")
        if not isinstance(children, (tuple, list)) or len(children) != 1 or not isinstance(children[0], Mapping):
            return ()
        version = children[0].get(DISCARD_PLAY_VERSION)
        try:
            expected = discarded_card_play_effect(version=version)
        except ValueError:
            return ()
        if thaw_value(effects[0]) != expected:
            return ()
        if version == NEXT_TURN_DISCARD_PLAY_VERSION:
            return (*DISCARD_PLAY_DEPENDENCIES, NEXT_TURN_DISCARD_PLAY_CAPABILITY)
        return DISCARD_PLAY_DEPENDENCIES
    if (
        DISCARD_EXILE_MECHANIC not in mechanics or target_schema is not None or cost_schema is not None
        or len(effects) != 1 or not isinstance(effects[0], Mapping)
        or type(effects[0].get(DISCARD_EXILE_VERSION)) is not int
        or thaw_value(effects[0]) != discarded_card_exile_effect()
    ):
        return ()
    return DISCARD_EXILE_DEPENDENCIES


def discarded_card_exile_runtime_dependencies(program):
    from ..card_programs.admission import program_has_declared_complete_source_admission

    if NEXT_TURN_DISCARD_PLAY_CAPABILITY in getattr(program, "capability_dependencies", ()):
        expected = discarded_card_play_effect(version=NEXT_TURN_DISCARD_PLAY_VERSION)
        if len(program.effects) != 1 or thaw_value(program.effects[0]) != expected:
            raise ValueError("Next-turn discard access requires its original optional exile")

    if any(is_graveyard_arrival_exile(effect) for effect in program.effects):
        caps = graveyard_arrival_exile_node_capabilities(
            effects=program.effects, target_schema=program.target_schema, cost_schema=program.cost_schema,
        )
        if (not caps or program.event != "card.enter_graveyard" or program.active_zone != "battlefield"
                or program.handlers or program.trigger_limit is not None):
            raise ValueError("Graveyard-arrival exile requires a battlefield card.enter_graveyard trigger")
        return caps
    if (getattr(program, "provenance", None) or {}).get("template_id") == LAND_DISCARD_TEMPLATE:
        from .dependency_validators import require_exact_trigger_effects

        require_exact_trigger_effects(
            program, DISCARD_BATCH_EVENT, land_discard_condition(), ({"op": "lose_life_each_opponent", "amount": 2},),
            "A controlled discard group must contain a land and cause one life loss per opponent",
        )
        if (program.event_condition["all"][1]["value"] is not True or type(program.effects[0]["amount"]) is not int
                or {"intervening_condition", "one_or_more_event_batch"}.intersection(program.coverage)):
            raise ValueError("The original discard batch cannot be regrouped or rechecked")
        return LAND_DISCARD_DEPENDENCIES
    if program.event == DISCARD_BATCH_EVENT:
        from .nonland_discard_cast import nonland_discard_cast_program_dependencies, uses_nonland_discard_cast

        if any(uses_nonland_discard_cast(effect) for effect in program.effects):
            return nonland_discard_cast_program_dependencies(program)
        if (program.active_zone != 'battlefield' or program.handlers or program.cost_schema is not None
                or program.target_schema is not None or thaw_value(program.event_condition) != controller_discard_condition()
                or len(program.effects) != 1):
            raise ValueError("Grouped discards require one untargeted result bound to the controller")
        caps = (discard_batch_counter_capabilities(program.effects, program.target_schema, program.coverage)
                or discard_batch_damage_capabilities(program.effects, program.target_schema, program.coverage)
                or discard_batch_token_capabilities(program.effects, program.target_schema, program.coverage))
        if caps:
            return caps
        expected = {'op': 'fixed_impulse_access', 'player': '$controller', 'count': 1,
                    'duration': ImpulseAccessDuration.NEXT_END_STEP.value}
        effect = program.effects[0]
        if thaw_value(effect) != expected or type(effect['count']) is not int:
            raise ValueError("The grouped discard requires a closed result")
        return (DISCARD_BATCH_CAPABILITY,)
    if any(effect.get("amount") in (DISCARD_BATCH_COUNTER_AMOUNT, DISCARD_BATCH_DAMAGE_AMOUNT) for effect in program.effects):
        raise ValueError("Discard-group results require the original discard event")
    if any(effect.get("quantity") == DISCARD_BATCH_TOKEN_QUANTITY for effect in program.effects):
        raise ValueError("Discard-group tokens require the original discard event")
    if not any(uses_discarded_card_exile(effect) for effect in program.effects):
        return ()
    if (
        program.event != DISCARD_EVENT or program.active_zone != "battlefield"
        or thaw_value(program.event_condition) != controller_discard_condition()
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage or program.handlers
        or not program_has_declared_complete_source_admission(program)
    ):
        raise ValueError("Discarded-card exile requires the controller's committed discard occurrence")
    dependencies = discarded_card_exile_node_capabilities(
        effects=program.effects, target_schema=program.target_schema,
        mechanics={DISCARD_EXILE_MECHANIC}, cost_schema=program.cost_schema,
    )
    if not dependencies:
        raise ValueError("Discarded-card exile requires its closed nontargeted result")
    if NEXT_TURN_DISCARD_PLAY_CAPABILITY in dependencies and program.trigger_limit is not None:
        raise ValueError("Each discard requires its own unrestricted trigger")
    return dependencies


def discarded_card_exile_trigger_context(program, event):
    from .currency_converter_linked import uses_linked_discard_exile

    if event == DISCARD_EVENT and any(
        uses_discarded_card_exile(effect) or uses_linked_discard_exile(effect)
        for effect in program.effects
    ):
        return {MADNESS_ARRIVAL: None}
    return {}


def pin_discarded_madness_arrival(host, card, exile_counter):
    """Retain only the successor created when the native Madness choice declines."""
    if card.zone != "graveyard" or card.zone_change_counter != exile_counter + 1:
        return

    def capture(context):
        if (
            context.get("event") == DISCARD_EVENT and context.get("card") == card.ref
            and context.get("owner") == card.owner and context.get("to") == "exile"
            and context.get("card_zone_change_counter") == exile_counter
        ):
            return card.zone_change_counter
        return None

    from ..trigger_processing import pin_trigger_context_entry

    pin_trigger_context_entry(host, MADNESS_ARRIVAL, capture)


def discarded_card_play_movement(effect, *, actor):
    """Validate a resolved optional result using the committed discard owner."""
    discarded_card_play_duration(effect.get(DISCARD_PLAY_VERSION))
    if DISCARD_EXILE_VERSION in effect:
        raise ValueError("Discarded-card play cannot mix mandatory and optional exile")
    legacy = {key: value for key, value in effect.items() if key != DISCARD_PLAY_VERSION}
    return discarded_card_exile_movement({**legacy, DISCARD_EXILE_VERSION: 1}, actor=actor)


def discarded_card_play_choice(effect, *, actor):
    """Validate one optional choice and the single discard-linked result it owns."""
    values = effect.get("effects")
    if (set(effect) != {"op", "player", "effects"} or effect["op"] != "offer_optional_effect"
            or effect["player"] != actor or not isinstance(values, (list, tuple))
            or len(values) != 1 or not isinstance(values[0], Mapping)):
        raise ValueError("Discarded-card play requires the resolving controller's exact optional effect")
    discarded_card_play_movement(values[0], actor=actor)
    return values[0]


def discarded_card_play_available(effect, *, actor, query):
    movement = discarded_card_play_movement(effect, actor=actor)
    if movement is None:
        return False
    card = query.object(movement["card"], zones=("graveyard",))
    return (card is not None and card.owner == actor
            and card.logical_object_id == f"{card.object_id}@{movement['expected_zone_change_counter']}")


def discarded_card_exile_movement(effect, *, actor):
    """Select the exact public graveyard incarnation for the canonical zone mover."""
    expected = discarded_card_exile_effect()
    identities = {"card", "discard_destination", "discard_zone_change_counter", "discard_owner", MADNESS_ARRIVAL}
    extras = {"_replacement_selections", "_runtime_source"}
    if (
        not identities <= effect.keys() or type(effect.get(DISCARD_EXILE_VERSION)) is not int
        or {key: value for key, value in effect.items() if key not in identities | extras}
        != {key: value for key, value in expected.items() if key not in identities}
    ):
        raise ValueError("Resolved discarded-card exile has unexpected fields")
    counter = effect["discard_zone_change_counter"]
    destination = effect["discard_destination"]
    madness = effect[MADNESS_ARRIVAL]
    if (
        type(counter) is not int or counter < 1
        or any(type(effect[key]) is not str or not effect[key] or effect[key].startswith("$")
               for key in ("card", "discard_owner", "discard_destination"))
        or madness is not None and (type(madness) is not int or madness != counter + 1 or destination != "exile")
    ):
        raise ValueError("Discarded-card exile requires its exact committed arrival")
    if effect["discard_owner"] != actor:
        return None
    graveyard_counter = counter if destination == "graveyard" else madness
    if graveyard_counter is None:
        return None
    return {
        "op": "move_if_in_zone",
        "card": effect["card"],
        "from": "graveyard",
        "destination": "exile",
        "expected_zone_change_counter": graveyard_counter,
        "_replacement_selections": effect.get("_replacement_selections", ()),
    }
