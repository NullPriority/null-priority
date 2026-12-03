"""Closed effect instructions for turn rules whose scope is every player."""

from collections.abc import Mapping

from ..all_player_turn_rule_model import (
    ALL_PLAYER_TURN_RULE_KIND, TURN_LAND_MANA_TRIGGER_CAPABILITY, AllPlayerTurnRule, TurnLandManaTriggerSpec,
)
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import nested_effects


CONTROLLER_TURN_HEXPROOF_CAPABILITY = "rule.player.turn_controller_hexproof"
CONTROLLER_AND_PERMANENTS_HEXPROOF_MECHANIC = "controller-and-permanents-turn-hexproof"
CONTROLLER_AND_PERMANENTS_HEXPROOF_TEMPLATE = "controller-and-permanents-turn-hexproof-v1"
ALL_PLAYER_TURN_RULE_MECHANIC = "turn-all-player-rules"
ALL_PLAYER_TURN_RULE_CAPABILITIES = {
    AllPlayerTurnRule.HEXPROOF: "rule.player.turn_all_players_hexproof",
    AllPlayerTurnRule.NO_LIFE_LOSS: "life.loss.prohibition.all_players_until_end_of_turn",
    AllPlayerTurnRule.NO_GAME_OUTCOME: "rule.player.turn_all_players_match_outcome_prohibition",
}


TURN_LAND_MANA_TRIGGER_VERSION = 3
TURN_LAND_MANA_TRIGGER_DEPENDENCIES = (TURN_LAND_MANA_TRIGGER_CAPABILITY,)


def turn_land_mana_trigger_instruction(spec, *, source="$stack"):
    return {"op": ALL_PLAYER_TURN_RULE_KIND, "schema_version": TURN_LAND_MANA_TRIGGER_VERSION,
            "source": source, "mana_trigger": spec.to_dict()}


def uses_turn_land_mana_trigger(effect):
    return effect.get("op") == ALL_PLAYER_TURN_RULE_KIND and (
        "mana_trigger" in effect or effect.get("schema_version") == TURN_LAND_MANA_TRIGGER_VERSION
    )


def decode_turn_land_mana_trigger(effect, *, source="$stack"):
    if (set(effect) != {"op", "schema_version", "source", "mana_trigger"}
            or type(effect["schema_version"]) is not int or effect["schema_version"] != TURN_LAND_MANA_TRIGGER_VERSION
            or effect["op"] != ALL_PLAYER_TURN_RULE_KIND or effect["source"] != source):
        raise ValueError("Turn mana trigger requires its fixed payload and resolving source")
    return TurnLandManaTriggerSpec.from_dict(effect["mana_trigger"])


def all_player_turn_rule_instruction(rule: AllPlayerTurnRule, source="$stack") -> dict:
    return {"op": ALL_PLAYER_TURN_RULE_KIND, "schema_version": 1, "source": source, "rule": rule.value}


def controller_turn_hexproof_instruction(*, source="$stack", player="$controller") -> dict:
    return {
        "op": ALL_PLAYER_TURN_RULE_KIND, "schema_version": 2,
        "source": source, "rule": AllPlayerTurnRule.HEXPROOF.value, "player": player,
    }


def controller_and_permanents_hexproof_effects():
    return (
        controller_turn_hexproof_instruction(),
        {
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "predicate": ObjectQuerySpec(zones=("battlefield",), controller="$controller").to_dict(),
            "power": 0,
            "toughness": 0,
            "keywords": ["Hexproof"],
        },
    )


def _controller_and_permanents_hexproof_capabilities(effects, target_schema, mechanics):
    if (
        target_schema is not None
        or CONTROLLER_AND_PERMANENTS_HEXPROOF_MECHANIC not in mechanics
        or len(effects) != 2
        or tuple(thaw_value(effects)) != controller_and_permanents_hexproof_effects()
        or type(effects[0]["schema_version"]) is not int
    ):
        return ()
    from .fixed_resolution_characteristic_shapes import fixed_resolution_characteristic_set_node_capabilities

    permanent = fixed_resolution_characteristic_set_node_capabilities(
        effects=(thaw_value(effects[1]),), target_schema=None, mechanic_ids=mechanics,
    )
    if not permanent:
        return ()
    return (CONTROLLER_TURN_HEXPROOF_CAPABILITY, *permanent, "target.protection.hexproof_permanent")


def is_closed_controller_and_permanents_hexproof_program(program):
    if (
        (program.event, program.active_zone) != ("resolve", "stack")
        or program.provenance.get("template_id") != CONTROLLER_AND_PERMANENTS_HEXPROOF_TEMPLATE
        or program.event_condition is not None or program.cost_schema is not None
        or getattr(program, "handlers", ())
    ):
        return False
    required = _controller_and_permanents_hexproof_capabilities(
        program.effects, program.target_schema, program.coverage,
    )
    return bool(required) and set(required).issubset(program.capability_dependencies)


def decode_controller_turn_hexproof(effect, *, source="$stack", player="$controller") -> None:
    if (not isinstance(effect, Mapping) or type(effect.get("schema_version")) is not int
            or dict(effect) != controller_turn_hexproof_instruction(source=source, player=player)):
        raise ValueError("Controller hexproof requires its resolving spell and current controller")


def decode_all_player_turn_rule(effect: Mapping, source="$stack") -> AllPlayerTurnRule:
    if (
        not isinstance(effect, Mapping) or set(effect) != {"op", "schema_version", "source", "rule"}
        or effect["op"] != ALL_PLAYER_TURN_RULE_KIND
        or type(effect["schema_version"]) is not int or effect["schema_version"] != 1
        or type(effect["source"]) is not str or not effect["source"] or effect["source"] != source
    ):
        raise ValueError("An all-player turn rule requires its complete instruction and resolving source")
    return AllPlayerTurnRule(effect["rule"])


def all_player_turn_rule_node_capabilities(*, effects, target_schema, mechanic_ids) -> tuple[str, ...]:
    if CONTROLLER_AND_PERMANENTS_HEXPROOF_MECHANIC in mechanic_ids:
        return _controller_and_permanents_hexproof_capabilities(effects, target_schema, mechanic_ids)
    if not effects or target_schema is not None or ALL_PLAYER_TURN_RULE_MECHANIC not in mechanic_ids:
        return ()
    if any(uses_turn_land_mana_trigger(effect) for effect in effects):
        try:
            if len(effects) != 1:
                return ()
            decode_turn_land_mana_trigger(effects[0])
        except (TypeError, ValueError):
            return ()
        return TURN_LAND_MANA_TRIGGER_DEPENDENCIES
    try:
        rules = tuple(decode_all_player_turn_rule(effect) for effect in effects)
    except (TypeError, ValueError):
        return ()
    if len(set(rules)) != len(rules):
        return ()
    return tuple(ALL_PLAYER_TURN_RULE_CAPABILITIES[rule] for rule in rules)


def all_player_turn_rule_runtime_dependencies(program) -> tuple[str, ...]:
    if (CONTROLLER_AND_PERMANENTS_HEXPROOF_MECHANIC in program.coverage
            or program.provenance.get("template_id") == CONTROLLER_AND_PERMANENTS_HEXPROOF_TEMPLATE):
        from ..compiler.program_composition import composed_spell_family_runtime_dependencies

        if ((program.event, program.active_zone) != ("resolve", "stack")
                or program.event_condition is not None or program.cost_schema is not None
                or program.target_schema is not None or program.handlers):
            raise ValueError("Controller and permanent hexproof requires ordinary untargeted spell resolution")
        composed = composed_spell_family_runtime_dependencies(
            program, capability=CONTROLLER_TURN_HEXPROOF_CAPABILITY,
            mechanic=CONTROLLER_AND_PERMANENTS_HEXPROOF_MECHANIC,
        )
        if composed is not None:
            if not composed:
                raise ValueError("Composed protection lacks its exact controller rule")
            return composed
        if not is_closed_controller_and_permanents_hexproof_program(program):
            raise ValueError("Controller and permanent hexproof requires both closed ordered grants")
        return _controller_and_permanents_hexproof_capabilities(
            program.effects, program.target_schema, program.coverage,
        )
    effects = tuple(effect for effect in nested_effects((*program.effects, *program.handlers))
                    if effect.get("op") == ALL_PLAYER_TURN_RULE_KIND)
    if not effects:
        return ()
    if (
        (program.event, program.active_zone) != ("resolve", "stack") or program.event_condition is not None
        or program.target_schema is not None or program.handlers
        or any(effect not in program.effects for effect in effects)
    ):
        raise ValueError("An all-player turn rule requires a direct unqualified spell resolution")
    if any(uses_turn_land_mana_trigger(effect) for effect in effects):
        if len(effects) != 1 or len(program.effects) != 1 or program.cost_schema is not None:
            raise ValueError("Turn mana trigger requires its exact untargeted spell")
        decode_turn_land_mana_trigger(effects[0])
        return TURN_LAND_MANA_TRIGGER_DEPENDENCIES
    dependencies = set()
    for effect in effects:
        if effect.get("schema_version") == 2:
            decode_controller_turn_hexproof(effect)
            dependencies.add(CONTROLLER_TURN_HEXPROOF_CAPABILITY)
        else:
            dependencies.add(ALL_PLAYER_TURN_RULE_CAPABILITIES[decode_all_player_turn_rule(effect)])
    return tuple(sorted(dependencies))


def is_closed_turn_land_mana_trigger_program(program):
    if not any(uses_turn_land_mana_trigger(effect) for effect in program.effects):
        return False
    try:
        required = all_player_turn_rule_runtime_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)
