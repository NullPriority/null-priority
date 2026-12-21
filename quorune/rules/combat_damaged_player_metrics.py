"""Apply ordered public maxima to the original recipient of combat damage."""

from collections.abc import Mapping
from dataclasses import dataclass, replace

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_effect_model import Layer
from ..fixed_token_production import treasure_token_effect
from ..player_maximum import current_player_metric_values
from ..player_maximum_model import PLAYER_MAXIMUM_CAPABILITY, PlayerMaximumSpec
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import contains_nested_key


CAPABILITY = "resolution.effect.combat_damaged_player_maximum_rewards"
TEMPLATE = "combat-damaged-player-metric-rewards-v1"
FIELD = "combat_damaged_player_maximum"
OBSERVATION = "combat_damaged_player_metrics"
METRICS = ("hand_count", "land_count", "life")
LAND_COUNTER_CAPABILITY = "trigger.combat_damage.player_self_plus_one_counters_per_land_controlled"
LAND_COUNTER_TEMPLATE = "combat-damaged-player-land-counters-v1"


def land_counter_effect():
    return {"op": "place_counters", "card": "$source.zone_object", "source": "$source",
            "counter": "+1/+1", "amount": 1, FIELD: "per_land"}


def _land_counter(effect):
    return (type(effect.get("amount")) is int and FrozenMap(effect) == FrozenMap(land_counter_effect()))


def _ordinary_effect(metric):
    return {
        "hand_count": {"op": "draw", "player": "$controller", "count": 1, "private": True},
        "land_count": treasure_token_effect(1),
        "life": {"op": "life", "player": "$controller", "delta": 3},
    }[metric]


def effects():
    return tuple({**_ordinary_effect(metric), FIELD: PlayerMaximumSpec(metric).to_reference()} for metric in METRICS)


def _effect_metric(effect):
    spec = PlayerMaximumSpec.from_reference(effect.get(FIELD))
    if spec.metric not in METRICS:
        raise ValueError("The combat-damaged player comparison requires one supported public metric")
    ordinary = _ordinary_effect(spec.metric)
    expected = {**ordinary, FIELD: spec.to_reference()}
    if (FrozenMap(effect) != FrozenMap(expected)
            or ("private" in ordinary and effect.get("private") is not True)
            or any(type(effect.get(field)) is not int for field in ("count", "quantity", "delta") if field in ordinary)):
        raise ValueError("The public metric comparison lost its closed result")
    return spec.metric


def node_dependencies(values, target_schema):
    from .token_creation_capability_shapes import fixed_token_creation_node_capabilities

    if target_schema is None and len(values) == 1 and _land_counter(values[0]):
        return (LAND_COUNTER_CAPABILITY, "counter.producer.fixed_effect", "trigger.event.normalized_damage",
                "trigger.event.normalized_public_action", "trigger.placement.apnap")
    if target_schema is not None or len(values) != len(METRICS):
        return ()
    try:
        if tuple(_effect_metric(value) for value in values) != METRICS:
            return ()
    except (TypeError, ValueError):
        return ()
    tokens = fixed_token_creation_node_capabilities(
        effects=(treasure_token_effect(1),), target_schema=None, mechanic_ids={"cr-111-tokens"},
    )
    if not tokens:
        return ()
    return (CAPABILITY, PLAYER_MAXIMUM_CAPABILITY, *tokens, "zone.draw.library_to_hand",
            "life.change.effect", "trigger.event.normalized_damage", "trigger.placement.apnap")


def program_dependencies(program):
    from .event_player_targets import is_source_combat_damage_player_binding

    if (LAND_COUNTER_CAPABILITY not in program.capability_dependencies and CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers), FIELD)):
        return ()
    required = node_dependencies(program.effects, program.target_schema)
    if (not required or set(program.capability_dependencies).intersection(
            {CAPABILITY, LAND_COUNTER_CAPABILITY}) != {required[0]} or not is_source_combat_damage_player_binding(program.event, program.event_condition)
            or program.active_zone != "battlefield" or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or "intervening_condition" in program.coverage or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None):
        raise ValueError("The metrics require one actual source combat damage to a player and its corresponding result")
    return required


@dataclass(frozen=True, slots=True)
class DamagedPlayerMetrics:
    player: str
    event_id: str
    departed: tuple[int, int, int] | None = None

    def __post_init__(self):
        if any(type(value) is not str or not value for value in (self.player, self.event_id)):
            raise ValueError("The metric comparison lost its original damaged player")
        if self.departed is not None and (
            not isinstance(self.departed, tuple) or len(self.departed) != 3
            or any(type(number) is not int for number in self.departed)
            or any(number < 0 for number in self.departed[:2])
        ):
            raise ValueError("The departed player's public metrics are malformed")

    def to_dict(self):
        return {"schema_version": 1, "player": self.player, "event_id": self.event_id,
                "departed": list(self.departed) if self.departed is not None else None}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"schema_version", "player", "event_id", "departed"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1):
            raise ValueError("The combat-damaged player metrics have an invalid schema")
        departed = value["departed"]
        if departed is not None and not isinstance(departed, (list, tuple)):
            raise ValueError("The departed player's metrics require a sealed array")
        return cls(value["player"], value["event_id"], tuple(departed) if departed is not None else None)


def _from_occurrence(event, context):
    player = context.get("target")
    amount = context.get("amount")
    if (event != "damage.dealt" or context.get("combat") is not True or context.get("target_kind") != "player"
            or player != context.get("player") or type(amount) is not int or amount <= 0):
        raise ValueError("The metric comparison requires a committed positive combat-damage occurrence")
    return DamagedPlayerMetrics(player, context.get("event_id"))


def trigger_context(program, event, context):
    if not {CAPABILITY, LAND_COUNTER_CAPABILITY}.intersection(program.capability_dependencies):
        return {}
    program_dependencies(program)
    return {OBSERVATION: _from_occurrence(event, context).to_dict()}


def _observation(context):
    observation = DamagedPlayerMetrics.from_dict(context.get(OBSERVATION))
    original = _from_occurrence(context.get("event"), context)
    if (observation.player, observation.event_id) != (original.player, original.event_id):
        raise ValueError("The original combat-damaged player changed")
    return observation


def _metric_values(host, metric):
    return dict(current_player_metric_values(
        host.state, PlayerMaximumSpec(metric),
        public_object_resolver=lambda card: host._public_object_query_result(card, _maximum_layer=Layer.COLOR),
    ))


def pin_departing_players(host, departing):
    from ..trigger_processing import pin_trigger_context_entry

    values = {}
    def capture(context):
        observation = _observation(context)
        if observation.player not in departing:
            return None
        if observation.departed is not None:
            raise ValueError("The original player's departure was already recorded")
        if not values:
            values.update((metric, _metric_values(host, metric)) for metric in METRICS)
        return replace(observation, departed=tuple(values[metric][observation.player] for metric in METRICS)).to_dict()

    pin_trigger_context_entry(host, OBSERVATION, capture)


def bind_combat_damaged_player_metric(host, item, effect):
    if effect is None or FIELD not in effect:
        return effect
    per_land = _land_counter(effect)
    metric = "land_count" if per_land else _effect_metric(effect)
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True
            or not host.semantic_program_is_current_trusted(program)
            or not set(program_dependencies(program)) <= set(program.capability_dependencies)
            or (LAND_COUNTER_CAPABILITY if per_land else CAPABILITY) not in program.capability_dependencies):
        raise ValueError("The metric comparison lost its original resolving combat trigger")
    observation = _observation(item.context)
    values = _metric_values(host, metric)
    participant = host.state.players.get(observation.player)
    if participant is None or participant.in_game != (observation.departed is None):
        raise ValueError("The combat-damaged player's current or departure metrics are unavailable")
    subject = (values[observation.player] if observation.departed is None
               else observation.departed[METRICS.index(metric)])
    if per_land:
        return {**{key: value for key, value in effect.items() if key != FIELD}, "amount": subject} if subject else None
    if all(subject > value for player, value in values.items() if player != observation.player):
        return _ordinary_effect(metric)
    return None
