from __future__ import annotations

"""Closed capability shapes for fixed positive damage instructions."""

from typing import Any, Iterable, Mapping, Sequence
from .spell_closure_common import is_unconditional_direct_spell_program

from ..announced_damage import (
    ANNOUNCED_DAMAGE_CAPABILITY,
    ANNOUNCED_DAMAGE_EFFECT_FIELD,
    DAMAGE_ALLOCATION_FIELD,
    TURN_DAMAGE_MAXIMUM,
    VariableDamageAllocationSpec,
    damage_allocation_spec,
    validate_announced_damage_effect,
    variable_damage_allocation,
)
from ..compiler.direct_target import DirectPermanentTargetSpec
from ..damage_prevention_permission import (
    TEMPORARY_DAMAGE_PROHIBITION_FIELD, UNPREVENTABLE_CAPABILITY,
    validate_temporary_damage_prevention_prohibition,
)
from ..life_gain_permission import LIFE_GAIN_PROHIBITION_CAPABILITY, validate_temporary_life_gain_effect
from ..object_predicate import NEGATIVE_COLOR_QUERY_CAPABILITY
from ..replacement.immutable import FrozenMap, thaw_value
from ..damage_death_exile_model import (
    DAMAGE_DEATH_EXILE_CAPABILITY, DAMAGE_DEATH_EXILE_FIELD, DAMAGE_DEATH_EXILE_MECHANIC,
    DamageDeathExileScope, damage_death_exile_scope,
)
from ..fixed_damage_set_model import (
    FixedDamageSetError,
    FixedDamageSetSpec,
    PermanentControllerRelation,
    PermanentDamageGroup,
    PlayerDamageGroup, DEALT_LIFE_GAIN_FIELD, DEALT_LIFE_GAIN_CAPABILITY,
    TARGETED_DEALT_LIFE_GAIN_VERSION, TargetPlayerDamageGroup, dealt_life_gain_group_is_closed,
)
from .permanent_predicate_capability_shapes import (
    direct_permanent_target_schema_is_closed,
    direct_target_predicate_capabilities,
)
from .rdup_5_common import controller_upkeep_condition


NONCOMBAT_PREVENTION_LIFE_GAIN_CAPABILITY = "damage.prevention.static_noncombat_life_gain"
NONCOMBAT_PREVENTION_LIFE_GAIN_HANDLER = "prevention.damage.noncombat_life_gain.v1"
NONCOMBAT_PREVENTION_LIFE_GAIN_TEMPLATE = "noncombat-prevention-controller-life-gain-v1"
HALF_DAMAGE_PREVENTION_CAPABILITY = "damage.prevention.half_rounded_up_controller"
HALF_DAMAGE_PREVENTION_HANDLER = "prevention.damage.half_rounded_up.v1"
HALF_DAMAGE_PREVENTION_TEMPLATE = "static-half-damage-prevention-rounded-up-v1"


_CORE_DAMAGE_DEPS = ("damage.amount.positive", "damage.source.stack_current_or_lki")
_PLAYER_DAMAGE_DEPS = ("damage.amount.positive", "damage.result.player_life", "damage.source.stack_current_or_lki")


def _template_ids(program) -> list[str]:
    return str(program.provenance.get("template_id") or "").split("+")


def _is_exact_battlefield_handler(program, *, event: str, descriptor: Mapping[str, Any], strict_version: bool = False) -> bool:
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    if ((program.event, program.active_zone) != (event, "battlefield")
            or program.target_schema is not None or program.cost_schema is not None
            or program.event_condition is not None or program.effects
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or len(program.handlers) != 1):
        return False
    handler = program.handlers[0]
    if strict_version:
        return type(handler.get("schema_version")) is int and FrozenMap(handler) == FrozenMap(descriptor)
    return dict(handler) == descriptor


def _is_source_damage_effect(effect: Mapping[str, Any], target: Any, *, positive: bool = False) -> bool:
    return (set(effect) == {"op", "source", "target", "amount"}
            and effect.get("op") == "damage"
            and effect.get("source") == "$source"
            and effect.get("target") == target
            and (not positive or _positive_int(effect.get("amount"))))


def half_damage_prevention_descriptor() -> dict[str, Any]:
    return {
        "handler_id": HALF_DAMAGE_PREVENTION_HANDLER,
        "schema_version": 1,
        "event": "damage",
        "condition": {"recipient": "controller_or_controlled_permanent"},
        "modification": {"amount": "half", "rounding": "up"},
    }


def half_damage_prevention_runtime_dependencies(program):
    if (HALF_DAMAGE_PREVENTION_CAPABILITY not in program.capability_dependencies
            and not any(handler.get("handler_id") == HALF_DAMAGE_PREVENTION_HANDLER for handler in program.handlers)):
        return ()
    if not _is_exact_battlefield_handler(
        program, event="damage", descriptor=half_damage_prevention_descriptor(), strict_version=True,
    ):
        raise ValueError("Rounded-up half prevention requires its exact live battlefield damage component")
    return (HALF_DAMAGE_PREVENTION_CAPABILITY,)


def noncombat_prevention_life_gain_descriptor() -> dict[str, Any]:
    return {
        "handler_id": NONCOMBAT_PREVENTION_LIFE_GAIN_HANDLER,
        "schema_version": 1,
        "event": "damage",
        "condition": {"damage_kind": "noncombat", "recipient": "controller"},
        "modification": {"amount": "all", "life_gain": "prevented_amount"},
    }


def noncombat_prevention_life_runtime_dependencies(program):
    if not (
        NONCOMBAT_PREVENTION_LIFE_GAIN_TEMPLATE in _template_ids(program)
        or any(handler.get("handler_id") == NONCOMBAT_PREVENTION_LIFE_GAIN_HANDLER for handler in program.handlers)
    ):
        return ()
    if not _is_exact_battlefield_handler(
        program, event="damage", descriptor=noncombat_prevention_life_gain_descriptor(),
    ):
        raise ValueError("Intrinsic prevention life gain requires a current battlefield ability and its complete result")
    return (NONCOMBAT_PREVENTION_LIFE_GAIN_CAPABILITY,)


CONTROLLER_DAMAGE_LIFE_FLOOR_HANDLER = "replacement.damage.result.controller_life_floor.v2"
CONTROLLER_DAMAGE_LIFE_FLOOR_TEMPLATE = "damage-result-controller-life-floor-v2"
DAMAGE_RESULT_REPLACEMENT_CAPABILITY = "damage.result.replacement_order"


def controller_damage_result_life_floor_descriptor() -> dict[str, Any]:
    return {
        "handler_id": CONTROLLER_DAMAGE_LIFE_FLOOR_HANDLER, "schema_version": 2,
        "event": "damage.results",
        "condition": {"affected_player_relation": "source_controller", "requires_controlled_creature": False},
        "modification": {"minimum_life": 1},
    }


def controller_damage_result_life_floor_runtime_dependencies(program):
    if not (
        CONTROLLER_DAMAGE_LIFE_FLOOR_TEMPLATE in _template_ids(program)
        or any(handler.get("handler_id") == CONTROLLER_DAMAGE_LIFE_FLOOR_HANDLER for handler in program.handlers)
    ):
        return ()
    if not _is_exact_battlefield_handler(
        program, event="damage.results", descriptor=controller_damage_result_life_floor_descriptor(),
    ):
        raise ValueError("Controller life floor requires its exact current battlefield damage-result ability")
    return (DAMAGE_RESULT_REPLACEMENT_CAPABILITY,)


SOURCE_RELATIVE_DAMAGE_VERSION_FIELD = "source_relative_damage_version"
SOURCE_SELF_DAMAGE_TEMPLATE = "damage-source-self-one-v1"


def source_self_damage_effect() -> dict[str, Any]:
    return {"op": "damage", "source": "$source", "target": "$source.zone_object",
            "amount": 1, SOURCE_RELATIVE_DAMAGE_VERSION_FIELD: 1}


def linked_player_received_damage_effect() -> dict[str, Any]:
    from ..entry_designations import LINKED_RECEIVED_DAMAGE_PLAYER_FIELD
    from ..scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec

    return {
        "op": "damage", "source": "$source", "target": "$context." + LINKED_RECEIVED_DAMAGE_PLAYER_FIELD,
        "amount": ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT).to_dict(),
        SOURCE_RELATIVE_DAMAGE_VERSION_FIELD: 1,
    }


def linked_player_received_damage_condition() -> dict[str, str]:
    return {"field": "target", "op": "eq", "value": "$source.ref"}


def source_relative_damage_role(effect) -> str:
    from ..entry_designations import LINKED_RECEIVED_DAMAGE_PLAYER_FIELD
    from ..scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec

    if type(effect.get(SOURCE_RELATIVE_DAMAGE_VERSION_FIELD)) is not int:
        raise ValueError("Source-relative damage requires an explicit operation version")
    if effect.get("target") == "$source.zone_object" and type(effect.get("amount")) is int:
        if thaw_value(FrozenMap(effect)) == source_self_damage_effect():
            return "source"
    if effect.get("target") == "$context." + LINKED_RECEIVED_DAMAGE_PLAYER_FIELD:
        amount = effect.get("amount")
        if (isinstance(amount, Mapping)
                and ScalarEffectAmountSpec.from_dict(amount) == ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT)
                and thaw_value(FrozenMap(effect)) == linked_player_received_damage_effect()):
            return "linked_player"
    raise ValueError("Source-relative damage requires its complete positive amount and recipient")


def _source_relative_damage_dependencies(role):
    if role == "source":
        return (*_CORE_DAMAGE_DEPS, "damage.result.multitype_permanent")
    from ..entry_designations import ENTRY_DESIGNATION_CAPABILITY
    from ..received_damage_model import RECEIVED_DAMAGE_CAPABILITY
    from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY

    return (*_CORE_DAMAGE_DEPS, "damage.result.player_life",
            ENTRY_DESIGNATION_CAPABILITY, RECEIVED_DAMAGE_CAPABILITY, SCALAR_AMOUNT_CAPABILITY)


def source_relative_damage_runtime_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..entry_designations import LINKED_PLAYER_RECEIVED_DAMAGE_PROGRAM_TEMPLATE
    from .effect_shape_walkers import contains_nested_key

    marked = {SOURCE_SELF_DAMAGE_TEMPLATE, LINKED_PLAYER_RECEIVED_DAMAGE_PROGRAM_TEMPLATE}.intersection(_template_ids(program))
    if not marked and not contains_nested_key((program.effects, program.handlers), SOURCE_RELATIVE_DAMAGE_VERSION_FIELD):
        return _supertype_exclusion_damage_dependencies(program)
    if program.active_zone != "battlefield" or program.target_schema is not None or len(program.effects) != 1:
        raise ValueError("Source-relative damage requires one untargeted battlefield program")
    role = source_relative_damage_role(program.effects[0])
    if role == "source":
        from ..semantic_runtime.activated_abilities import ACTIVATED_ABILITY_CATALOG_HANDLER_ID

        if (
            program.event != "activate" or program.event_condition is not None
            or not isinstance(program.cost_schema, Mapping) or program.cost_schema.get("tap_source") is not True
            or len(program.handlers) != 1 or program.handlers[0].get("handler_id") != ACTIVATED_ABILITY_CATALOG_HANDLER_ID
        ):
            raise ValueError("One source self-damage requires its ordinary battlefield tap activation")
    elif (
        program.event != "damage.received" or program.cost_schema is not None or program.handlers
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or thaw_value(program.event_condition) != linked_player_received_damage_condition()
    ):
        raise ValueError("Linked player damage requires the current original receiving occurrence")
    return _source_relative_damage_dependencies(role)


TARGETED_DEALT_LIFE_GAIN_CAPABILITY = "damage.target.dealt_life_gain"

from .opponent_damage_target import opponent_damage_target_schema


def optional_creature_damage_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"],
            "types_any": ["creature"], "up_to": 1}


def optional_creature_or_planeswalker_damage_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"],
            "types_any": ["creature", "planeswalker"], "up_to": 1}


def damageable_target_schema() -> dict[str, Any]:
    return {
        "zones": ["player", "battlefield"],
        "categories": ["player", "permanent"],
        "predicate": "damageable",
        "count": 1,
    }


_FIXED_DAMAGE_TARGET_SCHEMAS: dict[str, Mapping[str, Any]] = {
    "opponent_or_their_creature_or_planeswalker": opponent_damage_target_schema(),
    "any_target": damageable_target_schema(),
    "creature": {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["creature"],
        "count": 1,
    },
    "creature_or_planeswalker": {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["creature", "planeswalker"],
        "count": 1,
    },
    "optional_creature": optional_creature_damage_schema(),
    "optional_creature_or_planeswalker": optional_creature_or_planeswalker_damage_schema(),
    "player_or_planeswalker": {
        "zones": ["player", "battlefield"],
        "categories": ["player", "permanent"],
        "predicate": "player_or_planeswalker",
        "count": 1,
    },
    "opponent_or_planeswalker": {
        "zones": ["player", "battlefield"],
        "categories": ["player", "permanent"],
        "predicate": "player_or_planeswalker",
        "count": 1,
        "player_relation": "opponent",
    },
    "player": {
        "zones": ["player"],
        "categories": ["player"],
        "count": 1,
    },
    "opponent": {
        "zones": ["player"],
        "categories": ["player"],
        "count": 1,
        "player_relation": "opponent",
    },
}
_PLAYER_DAMAGE_DOMAINS = frozenset(
    {
        "opponent_or_their_creature_or_planeswalker",
        "any_target",
        "player_or_planeswalker",
        "opponent_or_planeswalker",
        "player",
        "opponent",
    }
)
_PERMANENT_DAMAGE_DOMAINS = frozenset(
    {
        "opponent_or_their_creature_or_planeswalker",
        "any_target",
        "creature",
        "creature_or_planeswalker",
        "optional_creature",
        "optional_creature_or_planeswalker",
        "player_or_planeswalker",
        "opponent_or_planeswalker",
    }
)


def _positive_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _fixed_set_damage_capabilities(
    effect: Mapping[str, Any],
    target_schema: Mapping[str, Any] | None,
    mechanics: set[str],
) -> tuple[str, ...] | None:
    from .aggregated_arrival_damage import artifact_arrival_damage_capabilities, uses_artifact_arrival_damage
    from .defending_creature_damage import defending_creature_damage_capabilities, is_defending_creature_damage
    from .combat_player_creature_damage import (
        combat_player_creature_damage_capabilities, uses_combat_player_creature_damage,
    )
    from .paid_exile_creature_power import is_paid_exile_power_damage, paid_exile_power_damage_capabilities
    from .random_opponent_damage import RANDOM_OPPONENT_DAMAGE_FIELD, random_opponent_damage_capabilities

    if is_paid_exile_power_damage(effect):
        return paid_exile_power_damage_capabilities(effect, target_schema)

    if uses_artifact_arrival_damage(effect):
        return artifact_arrival_damage_capabilities(effect, target_schema, mechanics)
    if RANDOM_OPPONENT_DAMAGE_FIELD in effect:
        return random_opponent_damage_capabilities(effect, target_schema)
    if DEALT_LIFE_GAIN_FIELD in effect:
        if (target_schema is not None or type(effect[DEALT_LIFE_GAIN_FIELD]) is not int
                or effect[DEALT_LIFE_GAIN_FIELD] != 1):
            return ()
        try:
            if not dealt_life_gain_group_is_closed(FixedDamageSetSpec.from_dict({"groups": effect.get("groups")})):
                return ()
        except FixedDamageSetError:
            return ()
        plain = {key: value for key, value in effect.items() if key != DEALT_LIFE_GAIN_FIELD}
        base = _fixed_set_damage_capabilities(plain, target_schema, mechanics)
        return (*base, DEALT_LIFE_GAIN_CAPABILITY, "life.change.effect") if base else ()
    if is_defending_creature_damage(effect):
        return defending_creature_damage_capabilities(effect, target_schema)
    if uses_combat_player_creature_damage(effect):
        return combat_player_creature_damage_capabilities(effect, target_schema)
    if not (
        set(effect) == {"op", "source", "amount", "groups"}
        and effect.get("op") == "damage_fixed_set"
        and effect.get("source") == "$source"
        and _positive_int(effect.get("amount"))
    ):
        return None
    try:
        spec = FixedDamageSetSpec.from_dict({"groups": effect.get("groups")})
    except FixedDamageSetError:
        return ()
    targeted = any(
        isinstance(group, TargetPlayerDamageGroup)
        or (
            isinstance(group, PermanentDamageGroup)
            and group.controller_relation is PermanentControllerRelation.TARGET_PLAYER
        )
        for group in spec.groups
    )
    player_targets = (_FIXED_DAMAGE_TARGET_SCHEMAS["player"], _FIXED_DAMAGE_TARGET_SCHEMAS["opponent"])
    valid_target = (
        not targeted and target_schema is None
        or targeted and dict(target_schema or {}) in player_targets
    )
    if not valid_target or targeted and "cr-115-targets" not in mechanics:
        return ()
    dependencies = {*_CORE_DAMAGE_DEPS, "damage.batch.fixed_set"}
    if any(isinstance(group, (PlayerDamageGroup, TargetPlayerDamageGroup)) for group in spec.groups):
        dependencies.add("damage.result.player_life")
    permanent_groups = tuple(
        group for group in spec.groups if isinstance(group, PermanentDamageGroup)
    )
    if permanent_groups:
        dependencies.add("damage.result.multitype_permanent")
    if any(group.query.excluded_supertypes for group in permanent_groups):
        from ..object_predicate import ObjectQuerySpec

        nonlegendary = ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",), excluded_supertypes=("legendary",),
        )
        if spec.groups != (PermanentDamageGroup(nonlegendary),):
            return ()
    if any(group.query.colors_none for group in permanent_groups):
        # The model admits only the standalone, all-controller nonwhite creature set.
        if effect["amount"] != 3 or target_schema is not None:
            return ()
        dependencies.update(("damage.batch.nonwhite_creatures", NEGATIVE_COLOR_QUERY_CAPABILITY))
    if targeted:
        dependencies.add("target.revalidate_resolution")
    if any(_uses_characteristic_predicate(group) for group in permanent_groups):
        dependencies.add("target.permanent.characteristic_predicate")
    if any(group.query.state_predicate is not None for group in permanent_groups):
        dependencies.add("state_query.permanent.public_state_predicate")
    return tuple(sorted(dependencies))


def _supertype_exclusion_damage_dependencies(program):
    """Recheck a printed exclusion from the source instruction even without its declarations."""
    if len(program.effects) != 1 or program.effects[0].get("op") != "damage_fixed_set":
        return ()
    effect, = program.effects
    groups = effect.get("groups")
    if not isinstance(groups, (list, tuple)) or not any(
        isinstance(group, Mapping) and isinstance(group.get("query"), Mapping)
        and group["query"].get("excluded_supertypes") for group in groups
    ):
        return ()
    required = _fixed_set_damage_capabilities(effect, program.target_schema, {"cr-120-damage"})
    if not required or "target.permanent.characteristic_predicate" not in required:
        raise ValueError("Supertype exclusion requires the original nonlegendary creature damage group")
    return required


def _uses_characteristic_predicate(group: PermanentDamageGroup) -> bool:
    query = group.query
    return bool(
        query.excluded_types
        or query.subtypes_any
        or query.excluded_subtypes
        or query.supertypes_all
        or query.excluded_supertypes
        or query.colors_all
        or query.colors_any
        or query.colors_none
        or query.colorless is not None
        or query.minimum_color_count is not None
        or query.keywords_all
        or query.keywords_none
        or query.token is not None
        or group.exclude_source
    )


def _fixed_direct_damage_capabilities(
    effect: Mapping[str, Any],
    target_schema: Mapping[str, Any] | None,
    mechanics: set[str],
) -> tuple[str, ...]:
    if (
        "cr-115-targets" not in mechanics
        or not _is_source_damage_effect(effect, "$target.0", positive=True)
    ):
        return ()
    schema = dict(target_schema or {})
    domain = next(
        (
            name
            for name, expected in _FIXED_DAMAGE_TARGET_SCHEMAS.items()
            if schema == expected
        ),
        None,
    )
    if domain == "opponent_or_their_creature_or_planeswalker" and type(schema.get("count")) is not int:
        return ()
    if domain in {"optional_creature", "optional_creature_or_planeswalker"} and type(schema.get("up_to")) is not int:
        return ()
    direct_target = None
    if domain is None and direct_permanent_target_schema_is_closed(schema):
        direct_target = DirectPermanentTargetSpec.from_target_schema(schema)
    if domain is None and direct_target is None:
        return ()
    dependencies = set(_CORE_DAMAGE_DEPS)
    if domain in _PLAYER_DAMAGE_DOMAINS:
        dependencies.add("damage.result.player_life")
    if domain in _PERMANENT_DAMAGE_DOMAINS or direct_target is not None:
        dependencies.add("damage.result.multitype_permanent")
    if direct_target is not None:
        dependencies.update(direct_target_predicate_capabilities(schema))
        dependencies.add("target.revalidate_resolution")
    else:
        dependencies.add(
            "target.public.player_or_damageable_permanent"
            if domain == "any_target"
            else "target.revalidate_resolution"
        )
    return tuple(sorted(dependencies))


def _targeted_dealt_life_gain_effect(effect):
    return (
        set(effect) == {"op", "source", "target", "amount", DEALT_LIFE_GAIN_FIELD}
        and effect.get(DEALT_LIFE_GAIN_FIELD) == TARGETED_DEALT_LIFE_GAIN_VERSION
        and type(effect[DEALT_LIFE_GAIN_FIELD]) is int
        and effect.get("op") == "damage"
        and effect.get("source") == "$source"
        and effect.get("target") == "$target.0"
    )


def targeted_dealt_life_gain_amount(effect, target_schema):
    """Identify the two typed damage amounts admitted by the targeted result."""
    if not _targeted_dealt_life_gain_effect(effect):
        return None
    from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
    from ..landwalk_vocabulary import BASIC_LAND_TYPES
    from ..object_predicate import ObjectQuerySpec
    from ..query_effect_amount_model import PUBLIC_QUERY_AMOUNT_KIND, PublicQueryAmountSpec
    from ..scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec

    schema = thaw_value(target_schema)
    amount = effect["amount"]
    if not isinstance(amount, Mapping):
        return None
    if schema == _FIXED_DAMAGE_TARGET_SCHEMAS["player_or_planeswalker"]:
        try:
            paid = ScalarEffectAmountSpec.from_dict(thaw_value(amount))
        except ValueError:
            return None
        power = ScalarEffectAmountSpec(
            ScalarAmountOrigin.PAID_SACRIFICE_CREATURE,
            characteristic="power", schema_version=9,
        )
        return paid if paid == power else None
    if schema != _FIXED_DAMAGE_TARGET_SCHEMAS["any_target"]:
        return None
    if amount.get("kind") != PUBLIC_QUERY_AMOUNT_KIND:
        return None
    try:
        count = PublicQueryAmountSpec.from_dict(thaw_value(amount))
    except ValueError:
        return None
    quantity = count.quantity
    if not isinstance(quantity, CharacteristicQuantitySpec) or quantity.query is None:
        return None
    subtypes = quantity.query.subtypes_all
    if len(subtypes) != 1 or subtypes[0] not in BASIC_LAND_TYPES:
        return None
    expected = PublicQueryAmountSpec(CharacteristicQuantitySpec(
        scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
        query=ObjectQuerySpec(zones=("battlefield",), types_all=("land",), subtypes_all=subtypes),
    ))
    return count if count == expected else None


def _targeted_dealt_life_gain_capabilities(effect, target_schema, mechanics):
    if not _targeted_dealt_life_gain_effect(effect) or target_schema not in (
        _FIXED_DAMAGE_TARGET_SCHEMAS["any_target"],
        _FIXED_DAMAGE_TARGET_SCHEMAS["player_or_planeswalker"],
    ):
        return ()
    body = {key: value for key, value in effect.items() if key != DEALT_LIFE_GAIN_FIELD}
    base = _fixed_direct_damage_capabilities(body, target_schema, mechanics)
    return (*base, TARGETED_DEALT_LIFE_GAIN_CAPABILITY, "life.change.effect") if base else ()


def _targeted_dealt_life_gain_runtime_dependencies(program):
    from .casting_additional_costs import fixed_creature_sacrifice_price
    from ..query_effect_amount_model import PublicQueryAmountSpec
    from ..scalar_effect_amount_model import ScalarEffectAmountSpec

    effect = program.effects[0]
    schema = thaw_value(program.target_schema)
    amount = targeted_dealt_life_gain_amount(effect, schema)
    if (
        (program.event, program.active_zone) != ("resolve", "stack")
        or program.handlers
        or not (
            isinstance(amount, PublicQueryAmountSpec) and program.cost_schema is None
            or isinstance(amount, ScalarEffectAmountSpec) and fixed_creature_sacrifice_price(program.cost_schema)
        )
    ):
        raise ValueError("Targeted dealt-damage life gain requires its exact spell price, target and amount")
    return _targeted_dealt_life_gain_capabilities(
        {**effect, "amount": 1}, schema, {"cr-115-targets"},
    )


def excess_trample_damage_capabilities(effect, target_schema):
    from ..excess_damage import EXCESS_TRAMPLE_CAPABILITY, EXCESS_TRAMPLE_FIELD

    if (target_schema != _FIXED_DAMAGE_TARGET_SCHEMAS["creature"]
            or set(effect) != {"op", "source", "target", "amount", EXCESS_TRAMPLE_FIELD}
            or type(effect[EXCESS_TRAMPLE_FIELD]) is not int or effect[EXCESS_TRAMPLE_FIELD] != 1
            or effect["op"] != "damage" or effect["source"] != "$source" or effect["target"] != "$target.0"
            or not _positive_int(effect["amount"])):
        return ()
    return (
        EXCESS_TRAMPLE_CAPABILITY, *_CORE_DAMAGE_DEPS[:1], "damage.result.multitype_permanent",
        _CORE_DAMAGE_DEPS[1], "target.revalidate_resolution",
        "continuous.resolution.fixed_characteristics_until_end_of_turn", "combat.damage.assignment.trample",
    )


def dealt_damage_life_gain_runtime_dependencies(program):
    from .announced_x_damage_protection import program_dependencies as protected_damage_dependencies

    if protected := protected_damage_dependencies(program):
        return protected
    from .effect_shape_walkers import nested_effects
    from ..excess_damage import (
        EXCESS_TRAMPLE_FIELD, bite_excess_elf_program_dependencies, permanent_excess_treasure_program_dependencies,
    )
    from .fight_excess_mana import fight_excess_mana_dependencies

    from .door_excess_life import runtime_dependencies as door_life_dependencies

    if door_life := door_life_dependencies(program):
        return door_life
    if excess_treasure := permanent_excess_treasure_program_dependencies(program):
        return excess_treasure
    if bite := bite_excess_elf_program_dependencies(program):
        return bite
    if fight := fight_excess_mana_dependencies(program):
        return fight

    if any(EXCESS_TRAMPLE_FIELD in effect for effect in nested_effects((program.effects, program.handlers))):
        if ((program.event, program.active_zone) != ("resolve", "stack") or len(program.effects) != 1
                or program.handlers or program.cost_schema is not None or program.event_condition is not None):
            raise ValueError("Committed excess damage requires one complete ordinary resolving spell")
        required = excess_trample_damage_capabilities(program.effects[0], thaw_value(program.target_schema))
        if not required:
            raise ValueError("Committed excess damage lost its original target or complete result")
        return required

    if not any(DEALT_LIFE_GAIN_FIELD in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if len(program.effects) == 1 and program.effects[0].get(DEALT_LIFE_GAIN_FIELD) == TARGETED_DEALT_LIFE_GAIN_VERSION:
        return _targeted_dealt_life_gain_runtime_dependencies(program)
    own_upkeep = controller_upkeep_condition()
    carrier = (program.event, program.active_zone)
    if (len(program.effects) != 1 or program.cost_schema is not None or program.handlers
            or carrier != ("resolve", "stack")
            and (carrier != ("step.begin", "battlefield") or program.event_condition != own_upkeep)):
        raise ValueError("Dealt damage life gain requires its exact ordinary spell or source upkeep")
    required = _fixed_set_damage_capabilities(program.effects[0], program.target_schema, {"cr-120-damage"})
    if not required or DEALT_LIFE_GAIN_CAPABILITY not in required:
        raise ValueError("Dealt damage life gain requires one complete fixed player batch")
    return required


def damage_death_exile_scope_is_closed(effect, target_schema) -> bool:
    try:
        scope = damage_death_exile_scope(effect)
    except ValueError:
        return False
    if effect.get('op') == 'damage_fixed_set':
        return scope is DamageDeathExileScope.DEALT_CREATURES
    if effect.get('op') != 'damage' or effect.get('target') != '$target.0':
        return False
    if scope is DamageDeathExileScope.DEALT_CREATURES:
        return True
    if scope is DamageDeathExileScope.DEALT_PERMANENTS:
        return (isinstance(target_schema, Mapping) and type(target_schema.get("count")) is int
                and FrozenMap(target_schema) == FrozenMap(_FIXED_DAMAGE_TARGET_SCHEMAS["any_target"]))
    if scope is DamageDeathExileScope.TARGET_CREATURE_OR_PLANESWALKER:
        return target_schema == _FIXED_DAMAGE_TARGET_SCHEMAS['creature_or_planeswalker']
    if scope is not DamageDeathExileScope.TARGET:
        return False
    if target_schema == _FIXED_DAMAGE_TARGET_SCHEMAS['creature']:
        return True
    if not direct_permanent_target_schema_is_closed(target_schema):
        return False
    direct = DirectPermanentTargetSpec.from_target_schema(target_schema)
    return 'creature' in direct.types_all or direct.types_any == ('creature',)


def _announced_damage_capabilities(effect, target_schema, mechanics) -> tuple[str, ...]:
    from .allocated_damage_riders import allocated_damage_rider_dependencies

    schema = dict(target_schema or {})
    if set(schema) != {"groups", DAMAGE_ALLOCATION_FIELD}:
        return ()
    try:
        spec = validate_announced_damage_effect(effect)
        if damage_allocation_spec(schema) != spec:
            return ()
        group = dict(schema["groups"][0])
    except (TypeError, ValueError):
        return ()
    minimum, maximum = group.get("min"), group.get("max")
    if "count" in group or type(minimum) is not int or type(maximum) is not int:
        return ()
    if isinstance(spec, VariableDamageAllocationSpec):
        if minimum != 0 or maximum not in (0, 2):
            return ()
        amount = 1
        allocation_capabilities = spec.capability_dependencies
    else:
        if not 0 <= minimum <= maximum <= spec.total or maximum == 0:
            return ()
        amount = spec.total
        allocation_capabilities = (ANNOUNCED_DAMAGE_CAPABILITY,)
    del group["min"], group["max"]
    group["count"] = 1
    if (isinstance(spec, VariableDamageAllocationSpec) and spec.quantity == TURN_DAMAGE_MAXIMUM
            and (maximum != 0 or group != _FIXED_DAMAGE_TARGET_SCHEMAS["creature"])):
        return ()
    direct = {"op": "damage", "source": "$source", "target": "$target.0", "amount": amount}
    base = _fixed_direct_damage_capabilities(direct, group, mechanics)
    if not base:
        return ()
    try:
        riders = allocated_damage_rider_dependencies(effect, group=group, max_targets=maximum)
    except ValueError:
        return ()
    return tuple(sorted({*base, *allocation_capabilities, *riders, "damage.batch.fixed_set", "target.revalidate_resolution"}))


def variable_damage_allocation_program_requirements(program) -> tuple[str, ...]:
    schema = program.target_schema
    if (program.event != "resolve" or not program.ability_id.startswith("spell:")
            or len(program.effects) != 1 or variable_damage_allocation(schema) is None):
        raise ValueError("Variable damage allocation requires one complete cast-time spell result")
    from ..announced_damage import ALLOCATED_DAMAGE_RIDERS_CAPABILITY

    required = _announced_damage_capabilities(program.effects[0], schema, program.coverage)
    if ({ALLOCATED_DAMAGE_RIDERS_CAPABILITY, "damage.allocation.death_populate"}.intersection(required)
            and (program.active_zone != "stack" or program.handlers)):
        raise ValueError("Committed damage riders require their closed resolving spell frame")
    if not required:
        raise ValueError("Variable damage allocation requires matching effect and target totals")
    return required


def _turn_damage_prevention_capabilities(effects, target_schema):
    try:
        if len(effects) == 1 and target_schema is None:
            validate_temporary_damage_prevention_prohibition(effects[0])
            return (UNPREVENTABLE_CAPABILITY,)
        if len(effects) != 3:
            return ()
        life, prohibition, damage = effects
        if validate_temporary_life_gain_effect(life).affected_player_relation != "any":
            return ()
        validate_temporary_damage_prevention_prohibition(prohibition)
    except (TypeError, ValueError):
        return ()
    schema = thaw_value(target_schema)
    if schema not in (_FIXED_DAMAGE_TARGET_SCHEMAS["any_target"], _FIXED_DAMAGE_TARGET_SCHEMAS["player_or_planeswalker"]):
        return ()
    damage_capabilities = _fixed_direct_damage_capabilities(damage, schema, {"cr-115-targets"})
    if not damage_capabilities:
        return ()
    return tuple(sorted({
        *damage_capabilities, UNPREVENTABLE_CAPABILITY, LIFE_GAIN_PROHIBITION_CAPABILITY,
        "life.change.effect", "target.revalidate_resolution",
    }))


def turn_damage_prevention_runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects
    from .prevention_component_shapes import targeted_prevention_result_runtime_dependencies

    if targeted := targeted_prevention_result_runtime_dependencies(program):
        return targeted

    handlers = tuple(getattr(program, "handlers", ()))
    effects = (*program.effects, *handlers)
    if not any(TEMPORARY_DAMAGE_PROHIBITION_FIELD in effect for effect in nested_effects(effects)):
        return ()
    if (program.event, program.active_zone) != ("resolve", "stack") or handlers:
        raise ValueError("Turn damage prevention prohibition requires a complete spell resolution")
    required = _turn_damage_prevention_capabilities(program.effects, program.target_schema)
    if not required and program.effects and any(e.get("op") == "apply_if_public_condition" for e in program.effects):
        if program.effects[-1].get("schema_version") == 10:
            from .kicked_target_shapes import kicked_target_capabilities
            candidate = kicked_target_capabilities(
                effects=program.effects, target_schema=program.target_schema,
                mechanic_ids=program.coverage, cost_schema=program.cost_schema,
            )
        else:
            from .resolution_condition_shapes import resolution_condition_node_capabilities
            if len(program.effects) == 2 and program.effects[0].get("op") == "apply_if_public_condition":
                cond = resolution_condition_node_capabilities(
                    effects=program.effects[:1], target_schema=None,
                    mechanic_ids=program.coverage, cost_schema=program.cost_schema,
                )
                tail = fixed_damage_node_capabilities(
                    effects=program.effects[1:], target_schema=program.target_schema,
                    mechanic_ids=program.coverage,
                )
                candidate = tuple(sorted({*cond, *tail})) if cond and tail else ()
            else:
                candidate = resolution_condition_node_capabilities(
                    effects=program.effects, target_schema=program.target_schema,
                    mechanic_ids=program.coverage, cost_schema=program.cost_schema,
                )
        if UNPREVENTABLE_CAPABILITY in candidate:
            required = candidate
    if not required:
        raise ValueError("Turn damage prevention prohibition requires the exact order and target domain")
    return required


def fixed_damage_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return capabilities only for the closed fixed-damage vocabulary."""
    if isinstance(target_schema, Mapping) and "excluded_player_seat" in target_schema:
        from .event_player_targets import first_cast_other_player_damage_node_capabilities

        return first_cast_other_player_damage_node_capabilities(effects, target_schema, tuple(mechanic_ids))
    # Delegating recognizers may inspect an iterable before declining it.
    # Preserve the same mechanics for every independently owned shape.
    mechanic_ids = tuple(mechanic_ids)
    if any(TEMPORARY_DAMAGE_PROHIBITION_FIELD in effect for effect in effects):
        return _turn_damage_prevention_capabilities(effects, target_schema)
    from ..turn_match_outcome_model import TURN_OUTCOME_FIELD
    from .turn_match_outcome_protection import turn_match_outcome_node_capabilities

    if any(TURN_OUTCOME_FIELD in effect for effect in effects):
        return turn_match_outcome_node_capabilities(effects, target_schema)
    from .event_damage_sources import event_damage_source_node_capabilities
    dealer = event_damage_source_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids)
    if dealer:return dealer
    from .referenced_damage_shapes import referenced_damage_node_capabilities
    referenced=referenced_damage_node_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanic_ids)
    if referenced:return referenced

    mechanics = {str(value).casefold() for value in mechanic_ids}
    if "cr-120-damage" not in mechanics or not effects:
        return ()
    effect = effects[0]
    if "fixed_target_role_damage" in effect:
        from .fixed_damage_roles import fixed_damage_role_node_capabilities
        return fixed_damage_role_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
    if len(effects) != 1:
        return ()
    from .defending_artifact_damage import FIELD as DEFENDING_ARTIFACT_FIELD, damage_capabilities as artifact_damage

    if DEFENDING_ARTIFACT_FIELD in effect:
        return artifact_damage(effect, target_schema)
    from .defending_equipped_damage import FIELD as DEFENDING_EQUIPPED_FIELD, damage_capabilities as equipped_damage

    if DEFENDING_EQUIPPED_FIELD in effect:
        return equipped_damage(effect, target_schema)
    from .announced_x_damage_protection import FIELD as PROTECTED_DAMAGE_FIELD, node_dependencies as protected_damage

    if PROTECTED_DAMAGE_FIELD in effect:
        return protected_damage(effects, target_schema, mechanics)
    from ..excess_damage import (
        EXCESS_TRAMPLE_FIELD, EXCESS_TRAMPLE_MECHANIC, PERMANENT_EXCESS_TREASURE_FIELD,
        permanent_excess_treasure_capabilities,
    )

    from .door_excess_life import FIELD as DOOR_LIFE_FIELD, node_dependencies as door_life_dependencies

    if DOOR_LIFE_FIELD in effect:
        return door_life_dependencies(effect, target_schema, mechanics)
    if PERMANENT_EXCESS_TREASURE_FIELD in effect:
        return permanent_excess_treasure_capabilities(effects, target_schema, mechanics)
    if EXCESS_TRAMPLE_FIELD in effect:
        if EXCESS_TRAMPLE_MECHANIC not in mechanics:
            return ()
        return excess_trample_damage_capabilities(effect, target_schema)
    from .random_activation_target import (
        RANDOM_ACTIVATION_TARGET_CAPABILITY, RANDOM_ACTIVATION_TARGET_FIELD, ordinary_random_activation_damage,
    )
    from . import controlled_creature_damage

    if controlled_creature_damage.FIELD in effect:
        return controlled_creature_damage.node_dependencies(effects, target_schema, mechanics)
    from .announced_three_target_damage import FIELD as SPELL_X_TARGET_FIELD, node_dependencies as spell_x_target_dependencies

    if SPELL_X_TARGET_FIELD in effect:
        return spell_x_target_dependencies(effect, target_schema)
    if RANDOM_ACTIVATION_TARGET_FIELD in effect:
        if target_schema != _FIXED_DAMAGE_TARGET_SCHEMAS["any_target"] or type(target_schema["count"]) is not int:
            return ()
        try:
            ordinary = ordinary_random_activation_damage(effect)
        except ValueError:
            return ()
        required = _fixed_direct_damage_capabilities(ordinary, target_schema, mechanics)
        return (*required, RANDOM_ACTIVATION_TARGET_CAPABILITY) if required else ()
    if SOURCE_RELATIVE_DAMAGE_VERSION_FIELD in effect:
        if target_schema is not None:
            return ()
        try:
            return _source_relative_damage_dependencies(source_relative_damage_role(effect))
        except (TypeError, ValueError):
            return ()
    if 'fixed_target_controller_damage' in effect:
        from .fixed_dual_damage import fixed_dual_damage_node_capabilities
        return fixed_dual_damage_node_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanics)
    from .announced_x_damage_sets import SCALED_ANNOUNCED_TARGET_DAMAGE_FIELD, scaled_announced_target_damage_node_capabilities

    if SCALED_ANNOUNCED_TARGET_DAMAGE_FIELD in effect:
        return scaled_announced_target_damage_node_capabilities(effects, target_schema, mechanics)
    if ANNOUNCED_DAMAGE_EFFECT_FIELD in effect:
        return _announced_damage_capabilities(effect, target_schema, mechanics)
    if DAMAGE_DEATH_EXILE_FIELD in effect:
        if DAMAGE_DEATH_EXILE_MECHANIC not in mechanics or not damage_death_exile_scope_is_closed(effect, target_schema):
            return ()
        body = {key: value for key, value in effect.items() if key != DAMAGE_DEATH_EXILE_FIELD}
        base = fixed_damage_node_capabilities(effects=(body,), target_schema=target_schema, mechanic_ids=mechanics)
        return (*base, DAMAGE_DEATH_EXILE_CAPABILITY) if base else ()
    if (target_schema is None and _is_source_damage_effect(effect, "$event.block_counterpart", positive=True)):
        return (*_CORE_DAMAGE_DEPS[:1], 'damage.result.multitype_permanent',
                _CORE_DAMAGE_DEPS[1], 'trigger.event.block_pair_counterpart')
    if (target_schema is None and isinstance(effect.get('target'),Mapping)
            and effect['target'].get('kind')=='target_controller_information'):
        from ..target_controller_information import controller_reference_index,TARGET_CONTROLLER_INFORMATION_CAPABILITY,TARGET_CONTROLLER_INFORMATION_MECHANIC
        try:index=controller_reference_index(effect['target'])
        except (TypeError,ValueError):return ()
        if (TARGET_CONTROLLER_INFORMATION_MECHANIC not in mechanics or index!=0
                or set(effect)!={'op','source','target','amount'} or effect['op']!='damage'
                or effect['source']!='$source' or not _positive_int(effect['amount'])):return ()
        return (TARGET_CONTROLLER_INFORMATION_CAPABILITY, *_PLAYER_DAMAGE_DEPS)
    from .excess_damage_treasure import EXCESS_TREASURE_FIELD, excess_treasure_base_damage
    if EXCESS_TREASURE_FIELD in effect:
        base = excess_treasure_base_damage(effect, target_schema, mechanics)
        if base is None:
            return ()
        ordinary, extra = base
        required = _fixed_direct_damage_capabilities(ordinary, target_schema, mechanics)
        return (*required, *extra) if required else ()
    if effect.get(DEALT_LIFE_GAIN_FIELD) == TARGETED_DEALT_LIFE_GAIN_VERSION:
        return _targeted_dealt_life_gain_capabilities(effect, target_schema, mechanics)
    fixed_set = _fixed_set_damage_capabilities(
        effect, target_schema, mechanics
    )
    if fixed_set is not None:
        return fixed_set
    if target_schema is None and _is_source_damage_effect(effect, "$controller", positive=True):
        return _PLAYER_DAMAGE_DEPS
    if (
        target_schema is None
        and set(effect) == {"op", "source", "amount"}
        and effect.get("op") == "damage_each_opponent"
        and effect.get("source") == "$source"
        and _positive_int(effect.get("amount"))
    ):
        return _PLAYER_DAMAGE_DEPS
    return _fixed_direct_damage_capabilities(effect, target_schema, mechanics)



def turn_damage_recovery_shape():
    """Use the ordinary life and spell damage owners for the repeated public amount."""
    from ..scalar_effect_amount_model import (
        CONTROLLER_DAMAGE_RECEIVED_FACT, ScalarAmountOrigin, ScalarEffectAmountSpec,
    )

    amount = ScalarEffectAmountSpec(
        ScalarAmountOrigin.HISTORY, history_fact=CONTROLLER_DAMAGE_RECEIVED_FACT,
    )
    effects = (
        {"op": "life", "player": "$controller", "delta": amount.to_dict()},
        {"op": "damage", "source": "$source", "target": "$target.0", "amount": amount.to_dict()},
    )
    target = DirectPermanentTargetSpec(types_any=("creature",), controller_relation="you")
    return effects, target.to_target_schema()


def turn_damage_recovery_runtime_dependencies(program):
    """Require the printed order, exact source, and one controlled creature."""
    from ..scalar_effect_amount_model import (
        CONTROLLER_DAMAGE_RECEIVED_FACT, SCALAR_AMOUNT_CAPABILITY, scalar_amount_specs,
    )
    from ..public_history_query_model import PUBLIC_HISTORY_QUERY_CAPABILITY
    from .fixed_effect_clause_shapes import fixed_effect_clause_sequence_node_capabilities

    values = (program.effects, program.handlers, program.target_schema, program.cost_schema)
    if not any(spec.history_fact == CONTROLLER_DAMAGE_RECEIVED_FACT for spec in scalar_amount_specs(values)):
        return ()
    effects, target = turn_damage_recovery_shape()
    if (
        not is_unconditional_direct_spell_program(program)
        or type(program.target_schema.get("count") if program.target_schema else None) is not int
        or thaw_value(program.target_schema) != target
        or tuple(thaw_value(effect) for effect in program.effects) != effects
    ):
        raise ValueError("Turn damage recovery requires the ordered spell and its exact controlled creature target")
    life, damage = effects
    fixed = ({**life, "delta": 1}, {**damage, "amount": 1})
    owners = fixed_effect_clause_sequence_node_capabilities(
        effects=fixed, target_schema=target, mechanic_ids=program.coverage,
    )
    if not owners:
        raise ValueError("Turn damage recovery requires the closed life and damage sequence")
    return (SCALAR_AMOUNT_CAPABILITY, PUBLIC_HISTORY_QUERY_CAPABILITY, *owners)

__all__ = ["fixed_damage_node_capabilities"]
