"""A fixed graveyard exile activation places its exact simultaneous counter batch."""

from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects


FIELD = "graveyard_exile_cost_counter_batch_version"
CAPABILITY = "counter.producer.graveyard_exile_cost_five_kind_batch"
TEMPLATE = "graveyard-exile-cost-fixed-five-counter-kinds-v1"
PLACEMENTS = (("+1/+1", 4), ("flying", 1), ("vigilance", 1), ("trample", 1), ("lifelink", 1))
DEPENDENCIES = (
    CAPABILITY, "counter.producer.fixed_multikind_effect",
    "counter.characteristic.keyword", "target.revalidate_resolution",
)
_COST = FrozenMap({
    "text": "{5}, Exile this card from your graveyard",
    "mana": {key: 5 if key == "GENERIC" else 0 for key in ("B", "C", "G", "GENERIC", "R", "U", "W")},
    "complex_symbols": [], "tap_source": False, "untap_source": False, "discard_source": False,
    "sacrifice_source": False, "exile_source": True, "life_payment": 0, "energy_payment": 0,
    "loyalty_delta": None, "source_counter_removal_cost": None, "choices": [], "uncompiled_costs": [],
})


def target_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 1}


def effect(card="$target.0", source="$source"):
    return {"op": "place_counter_batch", "card": card, "source": source, FIELD: 1,
            "placements": [{"counter": name, "amount": amount} for name, amount in PLACEMENTS]}


def exact_batch(row, *, card="$target.0", source="$source"):
    return (type(row.get(FIELD)) is int and FrozenMap(row) == FrozenMap(effect(card, source))
            and all(type(entry.get("amount")) is int for entry in row["placements"]))


def node_dependencies(effects, target):
    if (len(effects) != 1 or not exact_batch(effects[0])
            or type((target or {}).get("count")) is not int or FrozenMap(target) != FrozenMap(target_schema())):
        return ()
    return DEPENDENCIES


def _price_matches(ability, cost):
    from ..compiler.activated_costs import activated_ability_cost

    return (ability.zones == ("graveyard",) and ability.sorcery_speed and not ability.mana_ability
            and not ability.activation_conditions and FrozenMap(cost) == _COST
            and FrozenMap(activated_ability_cost(ability)) == _COST)


def compile_activation_result(ability, text, public_timing):
    from ..native_rules import native
    C10Zack = native.C10Zack
    from ..compiler.activated_costs import activated_ability_cost

    if (_price_matches(ability, activated_ability_cost(ability, public_timing=public_timing))
            and C10Zack.graveyard_five_counter_batch_text(text)):
        return TEMPLATE, (effect(),), target_schema(), ("cr-115-targets", "cr-122-counters")
    return None


def program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and not any(
        FIELD in row for row in nested_effects((program.effects, program.handlers))
    )):
        return ()
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    required = node_dependencies(program.effects, program.target_schema)
    abilities = activated_abilities_from_descriptors(program.handlers)
    if (not required or (program.event, program.active_zone) != ("activate", "graveyard")
            or len(abilities) != 1 or program.event_condition is not None
            or program.ability_id != "ability:" + abilities[0].ability_id
            or not _price_matches(abilities[0], program.cost_schema)):
        raise ValueError("Five-kind counter placement requires its original sorcery-timed graveyard exile activation")
    return required
