"""Current count comparisons locked to an opposing end step and trigger controller."""

from __future__ import annotations

from collections.abc import Mapping

from ..continuous_effect_model import Layer
from ..player_maximum import current_player_metric_values
from ..player_maximum_model import PlayerMaximumSpec
from ..replacement.immutable import FrozenMap

CAPABILITY = "trigger.condition.opposing_end_step_permanent_advantage"
COVERAGE = "opposing_end_step_permanent_advantage"
FIELD = COVERAGE + "_v1"
DEFENDING_LAND_CAPABILITY = "trigger.condition.defending_player_land_advantage"
DEFENDING_LAND_COVERAGE = "defending-player-land-advantage"
DEFENDING_LAND_FIELD = "defending_player_land_advantage_v1"
OCCURRENCE_FIELDS = frozenset({FIELD, DEFENDING_LAND_FIELD})
OCCURRENCE_COVERAGE = frozenset({COVERAGE, DEFENDING_LAND_COVERAGE})
DEPENDENCIES = (
    CAPABILITY, "trigger.condition.fixed_public_state", "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def opposing_end_step_advantage_condition(metric):
    if metric not in ("creature_count", "land_count"):
        raise ValueError("An opposing end step requires a closed battlefield comparison metric")
    return {"all": [
        {"field": "step", "op": "eq", "value": "end_step"},
        {"field": "player", "op": "ne", "value": "$source.controller"},
        {"field": FIELD, "op": "eq", "value": metric},
    ]}


def defending_land_advantage_condition():
    return {"all": [
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"field": DEFENDING_LAND_FIELD, "op": "eq", "value": "land_count"},
    ]}


def counted_public_trigger_coverage(condition):
    from .upkeep_other_subtype import condition_coverage as upkeep_subtype_coverage

    for field, coverage in ((FIELD, COVERAGE), (DEFENDING_LAND_FIELD, DEFENDING_LAND_COVERAGE)):
        if uses_opposing_end_step_advantage(condition, field=field):
            return coverage
    return upkeep_subtype_coverage(condition)


def uses_opposing_end_step_advantage(value, *, field=FIELD):
    if isinstance(value, Mapping):
        return value.get("field") == field or any(uses_opposing_end_step_advantage(child, field=field) for child in value.values())
    return isinstance(value, (tuple, list)) and any(uses_opposing_end_step_advantage(child, field=field) for child in value)


def _metric_from_leaf(condition):
    if not isinstance(condition, Mapping):
        raise ValueError("Opposing end-step comparison requires a closed leaf")
    metric = condition.get("value")
    if (metric not in ("creature_count", "land_count")
            or condition != {"field": FIELD, "op": "eq", "value": metric}):
        raise ValueError("Invalid opposing end-step comparison leaf")
    return metric


def opposing_end_step_advantage_value(host, condition, context, controller):
    metric = _metric_from_leaf(condition)
    participant = context.get("player")
    if (context.get("step") != "end_step" or type(participant) is not str or participant not in host.state.players
            or type(controller) is not str or controller not in host.state.players):
        raise ValueError("Count advantage requires the original end-step player and trigger controller")
    return _current_advantage(host, participant, controller, metric)


def _current_advantage(host, participant, controller, metric):
    if participant == controller:
        return None
    counts = dict(current_player_metric_values(
        host.state, PlayerMaximumSpec(metric),
        public_object_resolver=lambda card: host._public_object_query_result(card, _maximum_layer=Layer.COLOR),
    ))
    if participant in counts and controller in counts and counts[participant] > counts[controller]:
        return metric
    return None


def event_count_advantage_value(host, condition, context, controller):
    if condition.get("field") != DEFENDING_LAND_FIELD:
        return opposing_end_step_advantage_value(host, condition, context, controller)
    if FrozenMap(condition) != FrozenMap(defending_land_advantage_condition()["all"][1]):
        raise ValueError("Defending-player advantage requires the original land comparison")
    participant = context.get("defending_player")
    if type(participant) is not str or participant not in host.state.players or controller not in host.state.players:
        raise ValueError("Land advantage lost the original defending player or controller")
    return _current_advantage(host, participant, controller, "land_count")


def _program_metric(program):
    condition = FrozenMap(program.event_condition or {})
    leaves = condition.get("all", ())
    if not isinstance(leaves, (list, tuple)) or len(leaves) != 3:
        raise ValueError("Count advantage requires the single original opposing-end-step occurrence")
    metric = _metric_from_leaf(leaves[2])
    if condition != FrozenMap(opposing_end_step_advantage_condition(metric)):
        raise ValueError("Count advantage changed its opposing-end-step occurrence")
    return metric


def _optional_tapped_basic_search(effect):
    children = effect.get("effects")
    if (set(effect) != {"op", "player", "effects"} or effect.get("player") != "$controller"
            or not isinstance(children, (list, tuple)) or len(children) != 1
            or not isinstance(children[0], Mapping)):
        return False
    child = children[0]
    return _tapped_basic_search(child)


def _tapped_basic_search(child):
    selector = child.get("selector")
    if not isinstance(selector, Mapping):
        return False
    subtypes = selector.get("subtypes_any")
    return (
        isinstance(subtypes, (list, tuple)) and len(subtypes) == 1 and subtypes[0] in ("plains", "island", "swamp", "mountain", "forest")
        and FrozenMap(child) == FrozenMap({
            "op": "search", "zone": "library", "destination": "battlefield",
            "selector": {"types": ["land"], "supertypes": ["basic"], "subtypes_any": subtypes},
            "count": {"minimum": 1, "maximum": 1}, "enters_tapped_override": True, "shuffle_after": True,
        })
    )


def opposing_end_step_runtime_dependencies(program):
    if (DEFENDING_LAND_COVERAGE in program.coverage or DEFENDING_LAND_CAPABILITY in program.capability_dependencies
            or uses_opposing_end_step_advantage(program.event_condition, field=DEFENDING_LAND_FIELD)):
        if ((program.event, program.active_zone) != ("creature.attacks", "battlefield")
                or not {"intervening_condition", DEFENDING_LAND_COVERAGE} <= set(program.coverage)
                or FrozenMap(program.event_condition or {}) != FrozenMap(defending_land_advantage_condition())
                or program.target_schema is not None or program.cost_schema is not None or program.handlers
                or len(program.effects) != 1 or not _tapped_basic_search(program.effects[0])):
            raise ValueError("Defending land advantage requires the source attack and fixed mandatory tapped basic search")
        return (DEFENDING_LAND_CAPABILITY, *DEPENDENCIES[1:], "trigger.event.normalized_public_action")
    present = (uses_opposing_end_step_advantage(program.event_condition)
               or CAPABILITY in program.capability_dependencies or COVERAGE in program.coverage)
    if not present:
        return ()
    metric = _program_metric(program)
    required_op = "create_token" if metric == "creature_count" else "offer_optional_effect"
    if ((program.event, program.active_zone) != ("step.begin", "battlefield")
            or not {"intervening_condition", COVERAGE} <= set(program.coverage)
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or len(program.effects) != 1 or program.effects[0].get("op") != required_op):
        raise ValueError("Opposing-end-step advantage requires its closed nontargeted result and current recheck")
    if metric == "land_count" and not _optional_tapped_basic_search(program.effects[0]):
        raise ValueError("Land comparison requires the original optional tapped basic-typed search")
    return DEPENDENCIES


def recheck_opposing_end_step_advantage(host, program, context, controller):
    if DEFENDING_LAND_COVERAGE in program.coverage:
        if (not opposing_end_step_runtime_dependencies(program) or context.get("event") != "creature.attacks"
                or context.get("intervening_condition_controller") != controller):
            raise ValueError("Land advantage lost its original attacking object occurrence")
        condition = defending_land_advantage_condition()["all"][1]
        return event_count_advantage_value(host, condition, context, controller) == "land_count"
    metric = _program_metric(program)
    if context.get("event") != "step.begin" or context.get("intervening_condition_controller") != controller:
        raise ValueError("Count advantage lost its original occurrence or trigger controller")
    condition = opposing_end_step_advantage_condition(metric)["all"][2]
    return opposing_end_step_advantage_value(host, condition, context, controller) == metric
