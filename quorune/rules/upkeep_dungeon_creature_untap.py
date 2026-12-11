"""A scheduled creature untap that becomes a set untap after dungeon completion."""

from ..affected_permanents import AffectedPermanentSetSpec, PermanentControllerRelation
from ..dungeon_progress import DUNGEON_VENTURE_CAPABILITY
from ..initiative_model import DUNGEON_COMPLETED_FACT, dungeon_status_value
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects


TEMPLATE = "opponent-upkeep-dungeon-creature-untap-v1"
MECHANIC = "upkeep-dungeon-creature-untap"
CAPABILITY = "permanent.untap.opponent_upkeep_dungeon"
OPERATION = "choose_untap_creature"
FIELD = "upkeep_dungeon_untap_version"
_CONTROLLED_CREATURES = AffectedPermanentSetSpec(
    ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
    controller_relation=PermanentControllerRelation.ACTOR,
)


def upkeep_dungeon_untap_condition():
    return {"all": [
        {"field": "step", "op": "eq", "value": "upkeep"},
        {"field": "player", "op": "ne", "value": "$source.controller"},
    ]}


def upkeep_dungeon_untap_effect():
    return {"op": OPERATION, "player": "$controller", FIELD: 1}


def upkeep_dungeon_untap_node_capabilities(effects, target_schema, mechanic_ids):
    from .scheduled_player_shapes import SCHEDULED_PLAYER_CAPABILITY, SCHEDULED_PLAYER_MECHANIC

    if (target_schema is not None or len(effects) != 1
            or not {MECHANIC, SCHEDULED_PLAYER_MECHANIC} <= set(mechanic_ids)
            or FrozenMap(effects[0]) != FrozenMap(upkeep_dungeon_untap_effect())
            or type(effects[0].get(FIELD)) is not int):
        return ()
    return (
        CAPABILITY, DUNGEON_VENTURE_CAPABILITY, SCHEDULED_PLAYER_CAPABILITY,
        "permanent.tap_state.fixed_set", "permanent.untap.effect", "trigger.placement.apnap",
    )


def upkeep_dungeon_untap_program_dependencies(program):
    from .scheduled_player_shapes import SCHEDULED_PLAYER_DEPARTURE_COVERAGE

    if (CAPABILITY not in program.capability_dependencies
            and not any(FIELD in effect or effect.get("op") == OPERATION
                        for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    required = upkeep_dungeon_untap_node_capabilities(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(upkeep_dungeon_untap_condition())
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or SCHEDULED_PLAYER_DEPARTURE_COVERAGE not in program.coverage):
        raise ValueError("Dungeon untap requires a single untargeted opponent-upkeep instruction")
    return required


def bind_upkeep_dungeon_untap(host, item, raw_effect):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    context = item.context
    seat = context.get("player")
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not upkeep_dungeon_untap_program_dependencies(program) or tuple(program.effects) != (raw_effect,)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets
            or context.get("currently_resolving") is not True
            or (context.get("event"), context.get("step")) != ("step.begin", "upkeep")
            or type(seat) is not str or seat not in host.state.players
            or item.kind == "triggered_ability" and seat == item.controller):
        raise ValueError("Dungeon untap lost its original opponent upkeep")
    if item.controller not in host.active_seats:
        return None
    if dungeon_status_value(host.state, item.controller, DUNGEON_COMPLETED_FACT, None):
        return {"op": "set_public_tap_state", "source": None,
                "set": _CONTROLLED_CREATURES.to_dict(), "tapped": False}
    return {"op": OPERATION, "schema_version": 1, "player": item.controller}
