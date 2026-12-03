"""Version and authority identifiers for the inherent rad ability."""

from collections.abc import Mapping


RAD_COUNTER = "rad"
RADIATION_CAUSE = "radiation"
RAD_VERSION_FIELD = "rad_trigger_version"
RAD_TRIGGER_VERSION = 1
RAD_EFFECT_FIELD = "inherent_rad"
RAD_PRODUCER_FIELD = "rad_producer_version"
RAD_CAPABILITY = "variant.rad.inherent_resolution"
ENTRY_RAD_CHOICE_FIELD = "entry_tapped_rad_choice"
ENTRY_RAD_COUNTER_CHILD = "entry_player_rad_counter"
ENTRY_RAD_CHOICE_HANDLER = "replacement.zone.entry-tapped-rad.v1"
ENTRY_RAD_CHOICE_CAPABILITY = "zone.entry.optional_tapped_rad_counters"
ENTRY_RAD_CHOICE_DEPENDENCIES = (
    ENTRY_RAD_CHOICE_CAPABILITY, "zone.entry.tapped_state", "counter.producer.fixed_player_effect",
    RAD_CAPABILITY, "zone.change.destination_replacement",
)


def entry_rad_choice_descriptor():
    return {
        "handler_id": ENTRY_RAD_CHOICE_HANDLER, "schema_version": 1, "event": "zone.change",
        "source_relation": "affected_object", "subject": {"types_all": ["land"]}, "amount": 2,
    }


def rad_trigger_version(value: object) -> int | None:
    if value is not None and (type(value) is not int or value != RAD_TRIGGER_VERSION):
        raise ValueError("Unsupported inherent rad trigger version")
    return value


def read_rad_trigger_version(data: Mapping) -> int | None:
    if RAD_VERSION_FIELD not in data:
        return None
    version = data[RAD_VERSION_FIELD]
    if version is None:
        raise ValueError("Unsupported inherent rad trigger version")
    return rad_trigger_version(version)


def rad_player_counter_effect(effect: Mapping) -> bool:
    name = effect.get("counter")
    return (
        effect.get("op") == "place_player_counters"
        and isinstance(name, str)
        and " ".join(name.casefold().split()) == RAD_COUNTER
    )


def versioned_rad_player_counter_effect(effect: Mapping) -> bool:
    if RAD_PRODUCER_FIELD not in effect:
        return False
    version = effect[RAD_PRODUCER_FIELD]
    if type(version) is not int or version != RAD_TRIGGER_VERSION or not rad_player_counter_effect(effect):
        raise ValueError("A rad producer needs its exact player-counter descriptor")
    return True


def uses_announced_rad_sweep(effects):
    from .query_effect_amount_model import CAST_X_AMOUNT_KIND

    return any(
        rad_player_counter_effect(effect) and isinstance(effect.get("amount"), Mapping)
        and effect["amount"].get("kind") == CAST_X_AMOUNT_KIND
        for effect in effects
    )


def project_announced_rad_sweep(effects, target_schema):
    """Project the two sealed X operands to the existing fixed clause owners."""
    from .object_predicate import ObjectQuerySpec
    from .query_effect_amount_model import CastXAmountSpec
    from .replacement.immutable import thaw_value

    if target_schema is not None or len(effects) != 2:
        raise ValueError("An announced rad sweep requires two untargeted instructions")
    stats, counters = effects
    query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
    if (
        set(stats) != {"op", "predicate", "power", "toughness"}
        or stats["op"] != "modify_all_matching_permanents_until_end_of_turn"
        or thaw_value(stats["predicate"]) != query.to_dict()
    ):
        raise ValueError("An announced rad sweep modifies the complete creature set")
    power = CastXAmountSpec.from_dict(stats["power"])
    toughness = CastXAmountSpec.from_dict(stats["toughness"])
    if power != toughness or power.coefficient not in {-2, -3}:
        raise ValueError("An announced rad sweep requires equal supported negative coefficients")
    if (
        set(counters) != {"op", "subjects", "counter", "amount", "source", RAD_PRODUCER_FIELD}
        or counters["op"] != "place_player_counters"
        or counters["subjects"] != "each-player"
        or counters["counter"] != RAD_COUNTER
        or counters["source"] != "$source"
        or not versioned_rad_player_counter_effect(counters)
        or CastXAmountSpec.from_dict(counters["amount"]) != CastXAmountSpec()
    ):
        raise ValueError("An announced rad sweep requires one unscaled rad amount for each player")
    fixed_delta = 2 * power.coefficient
    return (
        {**stats, "power": fixed_delta, "toughness": fixed_delta},
        {**counters, "amount": 2},
    )


def prepare_announced_rad_sweep(item, effects):
    """Require a persisted cast declaration before either result can run."""
    if not uses_announced_rad_sweep(effects):
        return effects
    project_announced_rad_sweep(effects, None)
    if item.kind not in {"spell", "spell_copy"} or type(item.x_value) is not int or item.x_value < 0:
        raise ValueError("An announced rad sweep requires a nonnegative X on its spell")
    return [] if item.x_value == 0 else effects
