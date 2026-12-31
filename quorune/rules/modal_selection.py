from __future__ import annotations

"""Runtime normalization for closed modal choices."""

from typing import Any, Mapping, Sequence

from ..replacement.immutable import FrozenMap


COMMANDER_CAST_BOTH_MODES_CAPABILITY = "choice.modal.commander_cast_both"
COMMANDER_CAST_MODE_LIMIT_FIELD = "cast_mode_limit"
COMMANDER_CAST_MODE_LIMIT = FrozenMap({"schema_version": 1, "condition": "controls_commander"})
WIZARD_CAST_TWO_MODES_CAPABILITY = "choice.modal.wizard_cast_two"
WIZARD_CAST_MODE_LIMIT = FrozenMap({"schema_version": 2, "condition": "controls_wizard"})


def commander_cast_mode_limit_matches(schema: Mapping[str, Any]) -> bool:
    """Recognize the fixed one-mode or both-while-controlling-a-commander form."""
    condition = schema.get(COMMANDER_CAST_MODE_LIMIT_FIELD)
    return (
        isinstance(condition, Mapping)
        and type(condition.get("schema_version")) is int
        and FrozenMap(condition) == COMMANDER_CAST_MODE_LIMIT
        and (schema.get("min_modes"), schema.get("max_modes")) == (1, 2)
        and isinstance(schema.get("modes"), Mapping)
        and len(schema["modes"]) == 2
    )


def wizard_cast_mode_limit_matches(schema: Mapping[str, Any]) -> bool:
    condition = schema.get(COMMANDER_CAST_MODE_LIMIT_FIELD)
    return (
        isinstance(condition, Mapping)
        and type(condition.get("schema_version")) is int
        and FrozenMap(condition) == WIZARD_CAST_MODE_LIMIT
        and all(type(schema.get(key)) is int for key in ("mode_count", "min_modes", "max_modes"))
        and (schema["mode_count"], schema["min_modes"], schema["max_modes"]) == (1, 1, 2)
        and isinstance(schema.get("modes"), Mapping)
        and len(schema["modes"]) == 3
    )


def conditional_cast_mode_capability(schema: Mapping[str, Any]) -> str | None:
    if commander_cast_mode_limit_matches(schema):
        return COMMANDER_CAST_BOTH_MODES_CAPABILITY
    if wizard_cast_mode_limit_matches(schema):
        return WIZARD_CAST_TWO_MODES_CAPABILITY
    return None


def controls_wizard(host, seat: str) -> bool:
    from ..object_predicate import ObjectQuerySpec
    from ..object_query import object_matches_query

    query = ObjectQuerySpec(zones=("battlefield",), controller=seat, subtypes_any=("wizard",))
    return any(
        object_matches_query(host._public_object_query_result(card), query)
        for card in host.state.cards.values()
        if card.zone == "battlefield" and card.controller == seat and not card.phased_out
    )


OPTIONAL_COMBAT_TRIGGER_MODAL_CAPABILITY = "choice.modal.optional_combat_trigger"
OPTIONAL_CAST_TRIGGER_MODAL_CAPABILITY = "choice.modal.optional_single_cast_trigger"
_CONTROLLER_CAST_CONDITION = FrozenMap({
    "field": "controller", "op": "eq", "value": "$source.controller",
})
DISTINCT_TURN_TRIGGER_MODES_CAPABILITY = "choice.modal.distinct_trigger_modes_this_turn"
DISTINCT_TURN_TRIGGER_MODES_FIELD = "distinct_trigger_modes_this_turn_version"
DISTINCT_TURN_GRAVEYARD_MODES_VERSION = 2
DISTINCT_TURN_PIRATE_ATTACK_MODES_VERSION = 3
DISTINCT_TURN_PIRATE_ATTACK_PREFIX = "whenever a pirate you control attacks, "
_OWNER_GRAVEYARD_DEPARTURE = FrozenMap({"field": "owner", "op": "eq", "value": "$source.controller"})
_OTHER_CONTROLLED_CREATURE_ENTRY = FrozenMap({"all": [
    {"field": "controller", "op": "eq", "value": "$source.controller"},
    {"field": "card", "op": "ne", "value": "$source.ref"},
]})
_CONTROLLER_DISCARD = FrozenMap({"field": "previous_controller", "op": "eq", "value": "$source.controller"})
_DISTINCT_MODE_OCCURRENCES = FrozenMap({
    "creature.enter": _OTHER_CONTROLLED_CREATURE_ENTRY, "card.discarded": _CONTROLLER_DISCARD,
})
_DISTINCT_TURN_MODES = ("mode_1", "mode_2", "mode_3")
_SELF_COMBAT_PLAYER_CONDITION = FrozenMap({"all": [
    {"field": "target_kind", "op": "eq", "value": "player"},
    {"field": "combat", "op": "truthy", "value": True},
    {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
]})


PLAYER_PAIR_CAPABILITY = "trigger.begin_combat.modal_two_distinct_players"
PLAYER_PAIR_TEMPLATE = "controller-combat-optional-distinct-player-pair-v1"
PLAYER_PAIR_FIELD = "distinct_player_pair_version"
PLAYER_PAIR_DEPENDENCIES = (
    PLAYER_PAIR_CAPABILITY, "choice.modal.fixed_nonrepeating", "target.revalidate_resolution",
    "token.creation.fixed_definition", "zone.draw.library_to_hand", "life.change.effect",
    "counter.producer.fixed_permanent_set_effect", "trigger.event.normalized_public_action",
    "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def player_pair_condition():
    return {"all": [
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": "step", "op": "eq", "value": "beginning_combat"},
    ]}


def distinct_player_pair_schema():
    """One mandatory player per selected mode, with local target slots (CR 700.2)."""
    from ..affected_permanents import target_player_creature_snapshot_spec, target_player_creature_snapshot_target_schema
    from ..fixed_token_production import fixed_creature_token_characteristics, fixed_ordinary_token_name

    def mode(index, mechanics, *effects):
        return {
            "groups": [{"id": f"mode_{index}_target_1", **target_player_creature_snapshot_target_schema()}],
            "mechanics": ["cr-115-targets", *mechanics],
            "effects": [{PLAYER_PAIR_FIELD: 1, **effect} for effect in effects],
        }

    recipient = "$target.0"
    token = fixed_creature_token_characteristics(("Creature",), "Inkling", ["W", "B"], "2", "1")
    return {
        "mode_count": 0, "min_modes": 0, "max_modes": 2,
        "legal_mode_counts": [0, 2], "globally_distinct": True,
        "modes": {
            "mode_1": mode(1, ("cr-111-tokens", "flying"), {
                "op": "create_token", "target": recipient, "name": fixed_ordinary_token_name("Inkling"),
                "quantity": 1, "characteristics": {**token, "keywords": ["Flying"]},
            }),
            "mode_2": mode(2, ("cr-121-drawing-a-card", "cr-119-life"),
                           {"op": "draw", "player": recipient, "count": 1, "private": True},
                           {"op": "lose_life", "player": recipient, "amount": 1}),
            "mode_3": mode(3, ("cr-122-counters",), {
                "op": "place_counters_on_set", "source": "$source", "counter": "+1/+1", "amount": 1,
                "set": target_player_creature_snapshot_spec(recipient).to_dict(),
            }),
        },
    }


def distinct_player_pair_matches(schema):
    # A copy continuation can wrap frozen mode definitions in a mutable schema.
    # Normalize the entire tree before the type-sensitive JSON comparison.
    from ..replacement.immutable import freeze_value, thaw_value
    from ..util import stable_json

    return (isinstance(schema, Mapping) and "legal_mode_counts" in schema
            and isinstance(schema.get("modes"), Mapping) and tuple(schema["modes"]) == _DISTINCT_TURN_MODES
            and stable_json(thaw_value(freeze_value(schema))) == stable_json(distinct_player_pair_schema()))


def bind_player_pair_instruction(host, item, raw_effect):
    """Preserve illegal slots under CR 608.2b. Never default a missing player to the actor."""
    from ..errors import GameRuleError
    from ..replacement.immutable import thaw_value
    from ..targets import mode_effects
    from ..util import stable_json

    schema = distinct_player_pair_schema()
    effect = thaw_value(raw_effect)
    if (len(item.targets) != 2 or len(item.modes) != 2
            or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True
            or item.targets[0] is not None and item.targets[0] == item.targets[1]
            or canonical_modes(schema, item.modes) != tuple(item.modes)
            or not any(stable_json(effect) == stable_json(step) for step in mode_effects(schema, item.modes))):
        raise GameRuleError("A distinct-player instruction requires its announced mode and target slot")
    reference = effect.get("target") or effect.get("player") or effect["set"]["target_controller"]
    if host._semantic_value(reference, item) not in host.active_seats:
        return None
    if effect["op"] != "place_counters_on_set":
        del effect[PLAYER_PAIR_FIELD]
    return host._semantic_value(effect, item)


def player_pair_counter_actor(effect, context):
    """The chosen player both controls the affected set and places its counters."""
    from ..errors import GameRuleError
    from ..affected_permanents import target_player_creature_snapshot_spec
    from ..replacement.immutable import thaw_value
    from ..util import stable_json

    spec = effect.get("set")
    player = spec.get("target_controller") if isinstance(spec, Mapping) else None
    if (context.source is None or context.source.card_ref != effect.get("source")
            or effect.get("op") != "place_counters_on_set"
            or type(player) is not str or not player or type(effect[PLAYER_PAIR_FIELD]) is not int
            or effect[PLAYER_PAIR_FIELD] != 1 or effect.get("counter") != "+1/+1"
            or type(effect.get("amount")) is not int or effect["amount"] != 1
            or stable_json(thaw_value(spec)) != stable_json(target_player_creature_snapshot_spec(player).to_dict())):
        raise GameRuleError("Malformed distinct-player creature counter placement")
    return player


def has_optional_trigger_modes(schema):
    return (isinstance(schema, Mapping) and isinstance(schema.get("modes"), Mapping)
            and type(schema.get("min_modes")) is int and schema["min_modes"] == 0)


def optional_trigger_mode_capability(schema):
    if not has_optional_trigger_modes(schema):
        return None
    from .ertai_entry_modes import FIELD as ERTAI_FIELD
    from .effect_shape_walkers import contains_nested_key
    from .optional_saga_death_returns import CAPABILITY as SAGA_DEATH, matches_schema as saga_death_schema
    if distinct_player_pair_matches(schema):
        return PLAYER_PAIR_CAPABILITY
    if saga_death_schema(schema):
        return SAGA_DEATH
    if contains_nested_key(schema,ERTAI_FIELD):return 'choice.modal.optional_entry_target'
    if type(schema.get("max_modes")) is int and schema["max_modes"] == 1:
        return OPTIONAL_CAST_TRIGGER_MODAL_CAPABILITY
    return OPTIONAL_COMBAT_TRIGGER_MODAL_CAPABILITY


def optional_cast_trigger_context_matches(*, event, active_zone, event_condition):
    return ((event, active_zone) == ("spell.cast", "battlefield")
            and isinstance(event_condition, Mapping)
            and FrozenMap(event_condition) == _CONTROLLER_CAST_CONDITION)


def optional_trigger_mode_context_dependencies(schema, *, event, active_zone, event_condition):
    context = {"event": event, "active_zone": active_zone, "event_condition": event_condition}
    capability = optional_trigger_mode_capability(schema)
    from .optional_saga_death_returns import CAPABILITY as SAGA_DEATH
    zone_events = {
        'choice.modal.optional_entry_target': 'permanent.enter.self',
        SAGA_DEATH: 'creature.dies.self',
    }
    if (capability == PLAYER_PAIR_CAPABILITY and (event, active_zone) == ("step.begin", "battlefield")
            and isinstance(event_condition, Mapping) and FrozenMap(event_condition) == FrozenMap(player_pair_condition())):
        return PLAYER_PAIR_DEPENDENCIES
    if (event == zone_events.get(capability) and active_zone == 'battlefield' and event_condition is None):
        event_capability='trigger.event.normalized_zone_change'
    elif capability == OPTIONAL_CAST_TRIGGER_MODAL_CAPABILITY and optional_cast_trigger_context_matches(**context):
        event_capability = "trigger.event.normalized_spell_cast"
    elif capability == OPTIONAL_COMBAT_TRIGGER_MODAL_CAPABILITY and optional_combat_trigger_context_matches(**context):
        event_capability = "trigger.event.normalized_damage"
    else:
        return ()
    return (capability, event_capability, "trigger.effect.fixed_event", "trigger.placement.apnap")


def optional_combat_trigger_context_matches(*, event, active_zone, event_condition):
    return ((event, active_zone) == ("damage.dealt.self", "battlefield")
            and isinstance(event_condition, Mapping)
            and FrozenMap(event_condition) == _SELF_COMBAT_PLAYER_CONDITION)


def has_distinct_turn_trigger_modes(schema):
    return isinstance(schema, Mapping) and DISTINCT_TURN_TRIGGER_MODES_FIELD in schema


def valid_distinct_turn_trigger_modes(schema):
    if (
        not has_distinct_turn_trigger_modes(schema)
        or type(schema[DISTINCT_TURN_TRIGGER_MODES_FIELD]) is not int
        or any(type(schema.get(key)) is not int or schema[key] != 1
               for key in ("mode_count", "min_modes", "max_modes"))
        or not isinstance(schema.get("modes"), Mapping)
        or tuple(schema["modes"]) != _DISTINCT_TURN_MODES
        or any(not isinstance(mode, Mapping) for mode in schema["modes"].values())
    ):
        return False
    version = schema[DISTINCT_TURN_TRIGGER_MODES_FIELD]
    groups = tuple(schema["modes"][mode].get("groups") for mode in _DISTINCT_TURN_MODES)
    from .p2_b39 import DRAGON_MODES_VERSION, exact_dragon_combat_modes

    if version == DRAGON_MODES_VERSION:
        return exact_dragon_combat_modes(schema)
    if version == DISTINCT_TURN_PIRATE_ATTACK_MODES_VERSION:
        untargeted_first, targeted, untargeted_third = groups
        expected_target = {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
                           "types_any": ["creature"], "id": "mode_2_target_1"}
        return (untargeted_first in ([], ()) and untargeted_third in ([], ())
                and isinstance(targeted, (list, tuple)) and len(targeted) == 1
                and isinstance(targeted[0], Mapping) and type(targeted[0].get("count")) is int
                and FrozenMap(targeted[0]) == FrozenMap(expected_target))
    return (version in (1, DISTINCT_TURN_GRAVEYARD_MODES_VERSION)
            and all(group in ([], ()) for group in groups))


def uses_distinct_turn_pirate_attack_modes(schema):
    return (has_distinct_turn_trigger_modes(schema)
            and type(schema[DISTINCT_TURN_TRIGGER_MODES_FIELD]) is int
            and schema[DISTINCT_TURN_TRIGGER_MODES_FIELD] == DISTINCT_TURN_PIRATE_ATTACK_MODES_VERSION)


def uses_distinct_turn_graveyard_modes(schema):
    return (has_distinct_turn_trigger_modes(schema)
            and type(schema[DISTINCT_TURN_TRIGGER_MODES_FIELD]) is int
            and schema[DISTINCT_TURN_TRIGGER_MODES_FIELD] == DISTINCT_TURN_GRAVEYARD_MODES_VERSION)


def distinct_turn_trigger_context_matches(*, event, active_zone, event_condition, schema):
    from .p2_b39 import uses_dragon_combat_modes

    if uses_dragon_combat_modes(schema):
        from .controlled_subtype_damage_batch import COMBAT_EVENT, opposing_subtype_combat_condition

        return ((event, active_zone) == (COMBAT_EVENT, "battlefield")
                and isinstance(event_condition, Mapping)
                and FrozenMap(event_condition) == FrozenMap(opposing_subtype_combat_condition("dragon")))
    if uses_distinct_turn_pirate_attack_modes(schema):
        from ..qualified_attack_model import ATTACK_FACT_PREFIX

        expected = {"all": [
            {"field": ATTACK_FACT_PREFIX + "version", "op": "eq", "value": 1},
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": ATTACK_FACT_PREFIX + "types", "op": "contains_any", "value": ["creature"]},
            {"field": ATTACK_FACT_PREFIX + "subtypes", "op": "contains_any", "value": ["pirate"]},
        ]}
        return ((event, active_zone) == ("creature.attacks", "battlefield")
                and isinstance(event_condition, Mapping) and FrozenMap(event_condition) == FrozenMap(expected))
    if uses_distinct_turn_graveyard_modes(schema):
        from .event_subscriptions import GRAVEYARD_DEPARTURE_LOOKBACK_EVENT

        return (
            (event, active_zone) == (GRAVEYARD_DEPARTURE_LOOKBACK_EVENT, "battlefield")
            and isinstance(event_condition, Mapping)
            and FrozenMap(event_condition) == _OWNER_GRAVEYARD_DEPARTURE
        )
    return (
        active_zone == "battlefield" and type(event) is str and isinstance(event_condition, Mapping)
        and FrozenMap(event_condition) == _DISTINCT_MODE_OCCURRENCES.get(event)
    )


def _distinct_trigger_mode_choices(state, item):
    from ..errors import GameRuleError
    from ..turn_history import current_turn_history_events
    from ..turn_history_model import TRIGGER_MODE_CHOSEN_EVENT

    incarnation = item.context.get("source_logical_object_id")
    if (
        item.kind != "triggered_ability"
        or not item.semantic_key
        or not isinstance(incarnation, str)
        or incarnation.rpartition("@")[0] != item.source_object_id
        or not incarnation.rpartition("@")[2].isascii()
        or not incarnation.rpartition("@")[2].isdecimal()
        or state.turn_history is None
    ):
        raise GameRuleError("Distinct trigger mode selection lacks its original source and turn history")
    used = frozenset(
        event.amount for event in current_turn_history_events(
            state.turn_history, turn_sequence=state.turn_sequence, kind=TRIGGER_MODE_CHOSEN_EVENT
        )
        if event.object_incarnation == incarnation and event.target == item.semantic_key
    )
    return incarnation, tuple(mode for index, mode in enumerate(_DISTINCT_TURN_MODES, 1) if index not in used)


def bind_distinct_turn_trigger_modes(state, item, schema):
    from .p2_b39 import uses_dragon_combat_modes

    if uses_dragon_combat_modes(schema):
        from .event_player_targets import bound_event_player_controller_schema

        modes = dict(schema["modes"])
        if "mode_1" in modes:
            destroy = modes["mode_1"]
            groups = [bound_event_player_controller_schema(group, item.context) for group in destroy["groups"]]
            modes["mode_1"] = {**destroy, "groups": groups}
        schema = {**schema, "modes": modes}
    if not has_distinct_turn_trigger_modes(schema) or not item.context.get("trigger_target_selection_pending"):
        return schema
    _, available = _distinct_trigger_mode_choices(state, item)
    return {**schema, "modes": {mode: schema["modes"][mode] for mode in available}}


def commit_distinct_turn_trigger_mode(host, item, schema):
    if not has_distinct_turn_trigger_modes(schema):
        return
    from ..errors import GameRuleError
    from ..turn_history_model import TRIGGER_MODE_CHOSEN_EVENT

    incarnation, available = _distinct_trigger_mode_choices(host.state, item)
    if len(item.modes) != 1 or item.modes[0] not in available:
        raise GameRuleError("Choose exactly one unused mode for this trigger")
    host._record_turn_history(
        TRIGGER_MODE_CHOSEN_EVENT, actor=item.controller, object_incarnation=incarnation,
        target=item.semantic_key, target_kind="ability_program", amount=_DISTINCT_TURN_MODES.index(item.modes[0]) + 1,
    )


def canonical_modes(
    schema: Mapping[str, Any],
    modes: Sequence[str] = (),
    *,
    require_modes: bool = True,
) -> tuple[str, ...]:
    """Validate one modal selection and return it in printed order."""

    selected_modes = tuple(str(mode) for mode in modes)
    mode_definitions = schema.get("modes")
    if not isinstance(mode_definitions, Mapping):
        return selected_modes
    minimum_modes = int(schema.get("min_modes", schema.get("mode_count", 1)))
    maximum_modes = int(schema.get("max_modes", schema.get("mode_count", 1)))
    if require_modes and "legal_mode_counts" in schema and (
        not distinct_player_pair_matches(schema) or len(selected_modes) not in (0, 2)
    ):
        raise ValueError("Choose zero or exactly two different modes")
    if require_modes and not (
        minimum_modes <= len(selected_modes) <= maximum_modes
    ):
        raise ValueError(
            f"Action requires between {minimum_modes} and {maximum_modes} mode(s)"
        )
    if len(set(selected_modes)) != len(selected_modes):
        raise ValueError("The same mode cannot be selected twice")
    mode_order = {str(mode): index for index, mode in enumerate(mode_definitions)}
    if any(mode not in mode_order for mode in selected_modes):
        unknown = next(mode for mode in selected_modes if mode not in mode_order)
        raise ValueError(f"Unknown target mode {unknown!r}")
    return tuple(sorted(selected_modes, key=mode_order.__getitem__))


__all__ = ["canonical_modes"]
