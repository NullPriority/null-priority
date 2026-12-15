"""One opponent upkeep loss with an optional creature of that player."""

from ..replacement.immutable import FrozenMap


CAPABILITY = "trigger.result.upkeep_player_loss_optional_counter"
TEMPLATE = "opponent-upkeep-life-loss-optional-minus-counter-v1"
_REQUIREMENTS = (
    CAPABILITY, "trigger.event.scheduled_player_result", "trigger.placement.apnap",
    "life.change.effect", "counter.producer.fixed_effect", "target.revalidate_resolution",
)


def upkeep_player_loss_condition():
    return {"all": [
        {"field": "step", "op": "eq", "value": "upkeep"},
        {"field": "player", "op": "ne", "value": "$source.controller"},
    ]}


def upkeep_player_loss_targets():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
            "up_to": 1, "controller_seat": "$context.player"}


def upkeep_player_loss_effects():
    return (
        {"op": "lose_life", "player": "$context.player", "amount": 1},
        {"op": "place_counters", "card": "$target.0", "counter": "-1/-1", "amount": 1, "source": "$source"},
    )


def upkeep_player_loss_node_capabilities(effects, target_schema, mechanics):
    from .scheduled_player_shapes import SCHEDULED_PLAYER_MECHANIC

    if (not target_schema or len(effects) != 2
            or tuple(FrozenMap(effect) for effect in effects) != tuple(map(FrozenMap, upkeep_player_loss_effects()))
            or FrozenMap(target_schema) != FrozenMap(upkeep_player_loss_targets())
            or type(target_schema["up_to"]) is not int or any(type(effect.get("amount")) is not int for effect in effects)
            or not {SCHEDULED_PLAYER_MECHANIC, "cr-119-life", "cr-122-counters", "cr-115-targets"} <= set(mechanics)):
        return ()
    return _REQUIREMENTS


def upkeep_player_loss_program_dependencies(program):
    from .scheduled_player_shapes import SCHEDULED_PLAYER_DEPARTURE_COVERAGE

    if CAPABILITY not in program.capability_dependencies and program.provenance.get("template_id") != TEMPLATE:
        return ()
    required = upkeep_player_loss_node_capabilities(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(upkeep_player_loss_condition())
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or SCHEDULED_PLAYER_DEPARTURE_COVERAGE not in program.coverage):
        raise ValueError("The upkeep loss and counter require the originally scheduled opponent and their optional creature")
    return required
