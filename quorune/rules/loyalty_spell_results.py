"""Exact ordinary loyalty activations using already-owned spell and damage effects."""

from collections.abc import Mapping

from ..announced_damage import ANNOUNCED_DAMAGE_EFFECT_FIELD, DAMAGE_ALLOCATION_FIELD, DamageAllocationSpec
from ..compiler.impulse_access_templates import IMPULSE_ACCESS_CAPABILITY_ID, IMPULSE_ACCESS_MECHANIC_ID
from ..continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec, FixedPublicStateFact
from ..impulse_access_model import TOP_FREE_INSTANT_SORCERY_VERSION, top_free_instant_sorcery_effect
from ..library_search_model import (
    FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID, colorless_nonland_exile_cast_search,
    counted_search_bound_dependencies, is_colorless_nonland_exile_search,
)
from ..next_spell_cost_model import (
    CAPABILITY as NEXT_COST_CAPABILITY, MECHANIC as NEXT_COST_MECHANIC, OPERATION as NEXT_COST_OPERATION,
    NEXT_TURN_SPELL_COST_VERSION, next_turn_spell_cost_effect,
)
from ..public_zone_condition_model import PUBLIC_ZONE_CONDITION_CAPABILITY
from ..replacement.immutable import FrozenMap, immutable_fingerprint, thaw_value
from ..resolution_characteristic_model import (
    CHARACTERISTIC_OPERATION, INDEFINITE_TARGET_SUBTYPE_KEYWORD_VERSION, FixedResolutionSubtypeGrantSpec,
)
from ..resolution_conditions import (
    RESOLUTION_CONDITION_CAPABILITY, RESOLUTION_CONDITION_MECHANIC, RESOLUTION_CONDITION_OPERATION,
    is_other_blue_permanent_draw,
    other_blue_permanent_draw_effect,
)
from .captured_counter_keyword_grant import (
    CAPTURED_COUNTER_FLYING_CAPABILITY, CAPTURED_COUNTER_FLYING_DEPENDENCIES, CAPTURED_COUNTER_FLYING_MECHANICS,
    CAPTURED_COUNTER_FLYING_VERSION, CAPTURED_COUNTER_KEYWORD_OPERATION,
    CAPTURED_COUNTER_TRAMPLE_DEPENDENCIES, CAPTURED_COUNTER_TRAMPLE_MECHANICS,
    CAPTURED_COUNTER_TRAMPLE_VERSION, captured_counter_keyword_instruction,
)
from .conditional_artifact_results import UNTAP_MECHANICS, ordered_untap_artifact_capabilities
from .effect_shape_walkers import nested_effects
from .upkeep_game_win import PLAYER_WIN_CAPABILITY

CAPABILITY = "activation.loyalty.fixed_spell_results"
MECHANIC = "fixed-loyalty-spell-results"
HAND_COUNT_COUNTERS_CAPABILITY = "counter.producer.controller_hand_count_after_draw"
HAND_COUNT_COUNTERS_AMOUNT_KIND = "controller_hand_count_after_draw"
DAMAGE_MECHANICS = ("cr-120-damage", "cr-115-targets")
DRAW_MECHANIC = "cr-121-drawing-a-card"
LOYALTY_IMPULSE_CHOICE_FIELD = "loyalty_removal_impulse_choice"
LOYALTY_IMPULSE_CHOICE_CAPABILITY = "activation.loyalty.committed_removal_impulse"
LOYALTY_IMPULSE_CANDIDATES_FIELD = "_loyalty_removal_impulse_candidates"
LOYALTY_IMPULSE_TEXT = (
    "Remove a loyalty counter from each of any number of permanents you control. "
    "Exile that many cards from the top of your library. You may play them this turn."
)
LOYALTY_COLORED_EXILE_CAPABILITY = "activation.loyalty.announced_colored_exile"
LOYALTY_HAND_DEPLOYMENT_CAPABILITY = "activation.loyalty.gain_draw_hand_deployment"
VAMPIRE_COUNTER_FIELD = "loyalty_granted_vampire_counter_version"
COUNTER_SUBTYPE_KEYWORD_MECHANICS = (MECHANIC, "cr-115-targets", "cr-122-counters",
                                    "cr-611-continuous-effects", "flying")
COLORED_EXILE_TEXT = "Exile each permanent with mana value X or less that's one or more colors."
HAND_DEPLOYMENT_TEXT = "You gain 7 life, draw seven cards, then put up to seven permanent cards from your hand onto the battlefield."
DRAW_EMPTY_LIBRARY_WIN_MECHANICS = (MECHANIC, DRAW_MECHANIC, RESOLUTION_CONDITION_MECHANIC)
_DRAW_EMPTY_LIBRARY_WIN_CAPABILITIES = (
    CAPABILITY, "zone.draw.library_to_hand", RESOLUTION_CONDITION_CAPABILITY,
    PUBLIC_ZONE_CONDITION_CAPABILITY, PLAYER_WIN_CAPABILITY,
)
_DAMAGING_RESULT = {
    "op": "damage_fixed_set", "source": "$source", "amount": 2, ANNOUNCED_DAMAGE_EFFECT_FIELD: True,
}
_DIVIDED_TARGET = {
    "groups": [{
        "categories": ["player", "permanent"], "predicate": "damageable",
        "zones": ["player", "battlefield"], "min": 1, "max": 2,
    }],
    DAMAGE_ALLOCATION_FIELD: DamageAllocationSpec(2).to_dict(),
}
_COST_DEFAULTS = {
    "mana": dict.fromkeys(("GENERIC", *"WUBRGC"), 0),
    "complex_symbols": [], "tap_source": False, "untap_source": False, "discard_source": False,
    "sacrifice_source": False, "exile_source": False, "life_payment": 0, "energy_payment": 0,
    "source_counter_removal_cost": None, "choices": [], "uncompiled_costs": [],
}


def draw_then_empty_library_win_effects():
    condition = FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST,
        schema_version=4, amount=1, fact=FixedPublicStateFact.CONTROLLER_LIBRARY_EMPTY,
    )
    draw = {"op": "draw", "player": "$controller", "count": 7, "private": True}
    win = {
        "op": RESOLUTION_CONDITION_OPERATION,
        "player": "$controller",
        "condition": condition.to_dict(),
        "effects": [{"op": "win_game", "player": "$controller"}],
        "mechanic_ids": ["cr-104-ending-the-game"],
        "prefix_mechanic_ids": [DRAW_MECHANIC],
    }
    return draw, win


def _uses_empty_library_win(effect):
    condition = effect.get("condition")
    return (effect.get("op") == RESOLUTION_CONDITION_OPERATION and isinstance(condition, Mapping)
            and condition.get("fact") == FixedPublicStateFact.CONTROLLER_LIBRARY_EMPTY)


def loyalty_result_cost_is_closed(cost, delta):
    if not isinstance(cost, Mapping):
        return False
    text = cost.get("text")
    if delta == 0:
        allowed = ("0",)
    else:
        allowed = (str(delta), str(delta).replace("-", "−")) if delta < 0 else (f"+{delta}",)
    expected = thaw_value({**_COST_DEFAULTS, "text": text, "loyalty_delta": delta})
    return text in allowed and immutable_fingerprint(cost) == immutable_fingerprint(expected)


def loyalty_colored_exile_effect():
    from ..public_zone_moves import (
        ANNOUNCED_MANA_VALUE_MAX_FIELD, LOYALTY_COLORED_EXILE_QUERY, PUBLIC_LOYALTY_COLORED_EXILE_VERSION,
        PublicZoneDestination, PublicZoneMoveSetSpec, PublicZoneOrigin,
    )
    from ..query_effect_amount_model import CastXAmountSpec

    spec = PublicZoneMoveSetSpec(
        query=LOYALTY_COLORED_EXILE_QUERY, origin=PublicZoneOrigin.BATTLEFIELD,
        destination=PublicZoneDestination.EXILE, schema_version=PUBLIC_LOYALTY_COLORED_EXILE_VERSION,
        announced_mana_value_max=0,
    )
    return {"op": "move_public_zone_set", "source": "$source",
            "set": {**spec.to_dict(), ANNOUNCED_MANA_VALUE_MAX_FIELD: CastXAmountSpec().to_dict()}}


def loyalty_hand_deployment_effects():
    from ..private_hand_entry_model import (
        PRIVATE_HAND_COLLECTION_OPERATION, PrivateHandCollectionSpec, private_hand_collection_query,
    )

    return (
        {"op": "life", "player": "$controller", "delta": 7},
        {"op": "draw", "player": "$controller", "count": 7, "private": True},
        {"op": PRIVATE_HAND_COLLECTION_OPERATION, "player": "$controller",
         "selection": PrivateHandCollectionSpec(private_hand_collection_query("permanent"), maximum=7).to_dict()},
    )


def uses_loyalty_colored_exile(effect):
    from ..public_zone_moves import PUBLIC_LOYALTY_COLORED_EXILE_VERSION

    raw = effect.get("set")
    return (effect.get("op") == "move_public_zone_set" and isinstance(raw, Mapping)
            and raw.get("schema_version") == PUBLIC_LOYALTY_COLORED_EXILE_VERSION)


def loyalty_impulse_choice(player="$controller", source="$source"):
    return {"op": "choose_objects", "player": player, "source": source, LOYALTY_IMPULSE_CHOICE_FIELD: 1}


def is_loyalty_impulse_choice(effect):
    return (isinstance(effect, Mapping) and effect.get("op") == "choose_objects"
            and LOYALTY_IMPULSE_CHOICE_FIELD in effect)


def loyalty_vampire_grant_target_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
            "types_any": ["creature"], "controller_relation": "you"}


def loyalty_vampire_grant_effects():
    return (
        {"op": "grant_keyword_until_end_of_turn", "card": "$target.0", "keyword": "Deathtouch"},
        {"op": "grant_keyword_until_end_of_turn", "card": "$target.0", "keyword": "Lifelink"},
        {"op": "place_counters", "card": "$target.0", "source": "$source", "counter": "+1/+1",
         "amount": 1, VAMPIRE_COUNTER_FIELD: 1},
    )


def bind_loyalty_vampire_counter(host, item, effect):
    from ..effect_runtime.temporary_target_interactions import temporary_target_condition_matches
    from ..object_predicate import ObjectQuerySpec
    from ..selection.target_query import target_identity_matches_snapshot
    from .temporary_target_interactions import TargetConditionSpec

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (type(effect.get(VAMPIRE_COUNTER_FIELD)) is not int
            or FrozenMap(effect) != FrozenMap(loyalty_vampire_grant_effects()[-1])
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed_loyalty_spell_result_program(program)
            or tuple(map(FrozenMap, program.effects)) != tuple(map(FrozenMap, loyalty_vampire_grant_effects()))
            or item.kind != "activated_ability" or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True or len(item.targets) != 1):
        raise ValueError("A Vampire counter requires its original resolving loyalty activation")
    target = item.targets[0]
    if target is None:
        return None
    snapshot = item.context.get("target_snapshots", {}).get(target, {})
    if not target_identity_matches_snapshot(host, target, snapshot):
        return None
    card = host._resolve_object(item.controller, target, zones={"battlefield"})
    vampire = TargetConditionSpec(queries_any=(ObjectQuerySpec(zones=("battlefield",), subtypes_any=("vampire",)),))
    if not temporary_target_condition_matches(host, {"target_condition": vampire.to_dict()}, card):
        return None
    return {field: value for field, value in effect.items() if field != VAMPIRE_COUNTER_FIELD}


def loyalty_counter_subtype_keyword_target():
    return {"zones": ["battlefield"], "categories": ["permanent"], "count": 1, "types_any": ["creature"]}


def loyalty_counter_subtype_keyword_effects():
    characteristics = FixedResolutionSubtypeGrantSpec("Angel", ("Flying",))
    return (
        {"op": "place_counters", "card": "$target.0", "source": "$source", "counter": "+1/+1", "amount": 2},
        {"op": CHARACTERISTIC_OPERATION, "schema_version": INDEFINITE_TARGET_SUBTYPE_KEYWORD_VERSION,
         "card": "$target.0", "characteristics": characteristics.to_dict()},
    )


def _uses_indefinite_subtype_keyword(effect):
    return (effect.get("op") == CHARACTERISTIC_OPERATION
            and effect.get("schema_version") == INDEFINITE_TARGET_SUBTYPE_KEYWORD_VERSION)


def uses_loyalty_spell_result(effect):
    from ..impulse_access_model import is_loyalty_removal_impulse

    from .reanimation_entry_subtype import uses_colored_entry_reanimation

    if (VAMPIRE_COUNTER_FIELD in effect or is_loyalty_impulse_choice(effect)
            or is_loyalty_removal_impulse(effect) or uses_colored_entry_reanimation(effect)
            or _uses_indefinite_subtype_keyword(effect)):
        return True
    from ..private_hand_entry_model import PRIVATE_HAND_COLLECTION_OPERATION, PRIVATE_HAND_SEVEN_PERMANENTS_VERSION

    selection = effect.get("selection")
    if uses_loyalty_colored_exile(effect) or (
        effect.get("op") == PRIVATE_HAND_COLLECTION_OPERATION and isinstance(selection, Mapping)
        and selection.get("schema_version") == PRIVATE_HAND_SEVEN_PERMANENTS_VERSION
    ):
        return True
    version = effect.get("schema_version")
    return (
        (effect.get("op"), version) in (
            (NEXT_COST_OPERATION, NEXT_TURN_SPELL_COST_VERSION),
            ("fixed_impulse_access", TOP_FREE_INSTANT_SORCERY_VERSION),
            (CAPTURED_COUNTER_KEYWORD_OPERATION, CAPTURED_COUNTER_FLYING_VERSION),
            (CAPTURED_COUNTER_KEYWORD_OPERATION, CAPTURED_COUNTER_TRAMPLE_VERSION),
        )
        or is_loyalty_hand_count_counters(effect)
        or is_other_blue_permanent_draw(effect)
        or _uses_empty_library_win(effect)
        or is_colorless_nonland_exile_search(effect)
    )


def is_loyalty_hand_count_counters(effect):
    amount = effect.get("amount")
    return (effect.get("op") == "place_counters_on_set" and isinstance(amount, Mapping)
            and amount.get("kind") == HAND_COUNT_COUNTERS_AMOUNT_KIND)


def hand_count_counter_instructions():
    from ..counter_placement_sets import controlled_counter_subjects

    return (
        {"op": "draw", "player": "$controller", "count": 3, "private": True},
        {"op": "place_counters_on_set", "source": "$source",
         "set": controlled_counter_subjects("creature").to_dict(), "counter": "+1/+1",
         "amount": {"kind": HAND_COUNT_COUNTERS_AMOUNT_KIND, "schema_version": 1}},
    )


def bind_loyalty_hand_count_counters(item, effect, *, amount):
    if (item.kind != "activated_ability" or item.targets
            or immutable_fingerprint(effect) != immutable_fingerprint(hand_count_counter_instructions()[1])):
        raise ValueError("Hand-count counters require the exact untargeted loyalty instruction")
    if amount == 0:
        return None
    return {**thaw_value(effect), "amount": amount}


def loyalty_spell_result_capabilities(*, effects, target_schema, active_zone, cost_schema, mechanics):
    if active_zone != "battlefield" or MECHANIC not in mechanics:
        return ()
    actual = tuple(immutable_fingerprint(effect) for effect in effects)
    if len(effects) == 1 and uses_loyalty_colored_exile(effects[0]):
        from .linked_loyalty_exile_shapes import _linked_loyalty_cost_is_closed
        from ..query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY
        from .linked_loyalty_exile_model import LOYALTY_X_CAPABILITY

        if (target_schema is None and _linked_loyalty_cost_is_closed(cost_schema, "choose")
                and actual == (immutable_fingerprint(loyalty_colored_exile_effect()),)):
            return (CAPABILITY, LOYALTY_COLORED_EXILE_CAPABILITY, LOYALTY_X_CAPABILITY,
                    DECLARED_AMOUNT_CAPABILITY, "zone.move.fixed_public_set", "zone.change.destination_replacement")
        return ()
    delta = (cost_schema or {}).get("loyalty_delta")
    if type(delta) is not int or not loyalty_result_cost_is_closed(cost_schema, delta):
        return ()
    from .reanimation_entry_subtype import COLORED_MECHANIC, entry_subtype_reanimation_node_capabilities

    if any(_uses_indefinite_subtype_keyword(effect) for effect in effects):
        if (delta != -2 or not set(COUNTER_SUBTYPE_KEYWORD_MECHANICS).issubset(mechanics)
                or immutable_fingerprint(target_schema) != immutable_fingerprint(loyalty_counter_subtype_keyword_target())
                or actual != tuple(map(immutable_fingerprint, loyalty_counter_subtype_keyword_effects()))):
            return ()
        from .node_capability_shapes import fixed_counter_placement_node_capabilities
        from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES
        from ..zone_object_subtype_grants import LOCKED_CREATURE_SUBTYPE_CAPABILITY

        placement = fixed_counter_placement_node_capabilities(
            effects=effects[:1], target_schema=target_schema, mechanic_ids=mechanics,
        )
        return (CAPABILITY, *placement, LOCKED_CREATURE_SUBTYPE_CAPABILITY,
                "continuous.resolution.fixed_keyword_zone_object",
                *FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES["Flying"]) if placement else ()
    if delta == -3 and COLORED_MECHANIC in mechanics:
        result = entry_subtype_reanimation_node_capabilities(effects, target_schema)
        return (CAPABILITY, *result) if result else ()
    if delta == -6 and target_schema is None and {DRAW_MECHANIC, "cr-122-counters"}.issubset(mechanics):
        if actual == tuple(immutable_fingerprint(effect) for effect in hand_count_counter_instructions()):
            return (CAPABILITY, HAND_COUNT_COUNTERS_CAPABILITY,
                    "zone.draw.library_to_hand", "counter.producer.fixed_permanent_set_effect")
    if len(effects) == 1 and is_loyalty_impulse_choice(effects[0]):
        if (delta != 0 or target_schema is not None
                or actual != (immutable_fingerprint(loyalty_impulse_choice()),)):
            return ()
        return (CAPABILITY, LOYALTY_IMPULSE_CHOICE_CAPABILITY, IMPULSE_ACCESS_CAPABILITY_ID,
                "counter.removal.fixed_effect", "zone.change.destination_replacement")
    if delta == 0 and set(UNTAP_MECHANICS).issubset(mechanics):
        owned = ordered_untap_artifact_capabilities(effects, target_schema)
        if owned:
            return CAPABILITY, *owned
    if delta == 0 and target_schema is None and set(CAPTURED_COUNTER_FLYING_MECHANICS).issubset(mechanics):
        exact = captured_counter_keyword_instruction(version=CAPTURED_COUNTER_FLYING_VERSION)
        if actual == (immutable_fingerprint(exact),):
            return (CAPABILITY, *CAPTURED_COUNTER_FLYING_DEPENDENCIES)
    if delta == -8 and target_schema is None and set(CAPTURED_COUNTER_TRAMPLE_MECHANICS).issubset(mechanics):
        exact = captured_counter_keyword_instruction(version=CAPTURED_COUNTER_TRAMPLE_VERSION)
        if actual == (immutable_fingerprint(exact),):
            return (CAPABILITY, *CAPTURED_COUNTER_TRAMPLE_DEPENDENCIES)
    if (
        delta == 1 and target_schema is not None and type(target_schema.get("count")) is int
        and FrozenMap(target_schema) == FrozenMap(loyalty_vampire_grant_target_schema())
        and actual == tuple(immutable_fingerprint(effect) for effect in loyalty_vampire_grant_effects())
    ):
        from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES
        from .node_capability_shapes import fixed_target_characteristics_node_capabilities, fixed_counter_placement_node_capabilities

        grants = fixed_target_characteristics_node_capabilities(
            effects=effects[:2], target_schema=target_schema, mechanic_ids=mechanics,
        )
        counter = {field: value for field, value in effects[-1].items() if field != VAMPIRE_COUNTER_FIELD}
        placement = fixed_counter_placement_node_capabilities(
            effects=(counter,), target_schema=target_schema, mechanic_ids=mechanics,
        )
        if grants and placement:
            return (CAPABILITY, *grants, *placement, *FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES["Deathtouch"],
                    *FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES["Lifelink"])
        return ()
    if delta == 1 and target_schema is None and NEXT_COST_MECHANIC in mechanics:
        if actual == (immutable_fingerprint(next_turn_spell_cost_effect()),):
            return CAPABILITY, NEXT_COST_CAPABILITY
    if delta == -8 and target_schema is None and set(DRAW_EMPTY_LIBRARY_WIN_MECHANICS).issubset(mechanics):
        if actual == tuple(immutable_fingerprint(effect) for effect in draw_then_empty_library_win_effects()):
            return _DRAW_EMPTY_LIBRARY_WIN_CAPABILITIES
    if delta == -8 and target_schema is None and IMPULSE_ACCESS_MECHANIC_ID in mechanics:
        if actual == (immutable_fingerprint(top_free_instant_sorcery_effect()),):
            return CAPABILITY, IMPULSE_ACCESS_CAPABILITY_ID
    if delta == -10 and target_schema is None and actual == tuple(
        immutable_fingerprint(effect) for effect in loyalty_hand_deployment_effects()
    ):
        from .private_hand_entry_shapes import private_hand_collection_node_capabilities

        entry = private_hand_collection_node_capabilities(effects=effects[2:], target_schema=None, mechanic_ids=mechanics)
        if entry:
            return (CAPABILITY, LOYALTY_HAND_DEPLOYMENT_CAPABILITY,
                    "life.change.effect", "zone.draw.library_to_hand", *entry)
    if delta == -11 and target_schema is None and FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID in mechanics:
        if actual == (immutable_fingerprint(colorless_nonland_exile_cast_search()),):
            return (CAPABILITY, *counted_search_bound_dependencies(effects[0]))
    if (delta != -2 or target_schema is None
            or immutable_fingerprint(target_schema) != immutable_fingerprint(_DIVIDED_TARGET)
            or not {*DAMAGE_MECHANICS, DRAW_MECHANIC, RESOLUTION_CONDITION_MECHANIC}.issubset(mechanics)):
        return ()
    if actual != tuple(immutable_fingerprint(effect) for effect in (
        _DAMAGING_RESULT, other_blue_permanent_draw_effect(),
    )):
        return ()
    from .damage_capability_shapes import fixed_damage_node_capabilities

    damage = fixed_damage_node_capabilities(effects=effects[:1], target_schema=target_schema, mechanic_ids=DAMAGE_MECHANICS)
    return (CAPABILITY, RESOLUTION_CONDITION_CAPABILITY, "zone.draw.library_to_hand", *damage) if damage else ()


def loyalty_spell_result_runtime_dependencies(program):
    # The ordinary any-graveyard spell shares the entry modifier, not a loyalty price.
    from .reanimation_entry_subtype import entry_subtype_reanimation_node_capabilities
    from .reanimation_followup import QUALITY_CAPABILITY
    if ((program.event, program.active_zone) == ("resolve", "stack")
            and MECHANIC not in program.coverage
            and not {CAPABILITY, CAPTURED_COUNTER_FLYING_CAPABILITY,
                     LOYALTY_IMPULSE_CHOICE_CAPABILITY, HAND_COUNT_COUNTERS_CAPABILITY}.intersection(program.capability_dependencies)
            and QUALITY_CAPABILITY in program.capability_dependencies
            and QUALITY_CAPABILITY in entry_subtype_reanimation_node_capabilities(program.effects, program.target_schema)):
        return ()
    from .activated_draw_loss_empty_library_win import program_dependencies as draw_loss_empty_win_deps
    if draw_loss_empty_win_deps(program):
        return ()
    if (not {CAPABILITY, CAPTURED_COUNTER_FLYING_CAPABILITY,
             LOYALTY_IMPULSE_CHOICE_CAPABILITY, HAND_COUNT_COUNTERS_CAPABILITY}.intersection(program.capability_dependencies)
            and MECHANIC not in program.coverage
            and not any(uses_loyalty_spell_result(effect) for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    required = loyalty_spell_result_capabilities(
        effects=program.effects, target_schema=program.target_schema, active_zone=program.active_zone,
        cost_schema=program.cost_schema, mechanics=program.coverage,
    )
    abilities = activated_abilities_from_descriptors(program.handlers)
    if (not required or program.event != "activate" or program.event_condition is not None
            or program.trigger_limit is not None or program.provenance.get("granted_only")
            or len(program.handlers) != 1 or len(abilities) != 1):
        raise ValueError("Fixed loyalty results require one exact ordinary battlefield activation")
    ability, = abilities
    if (ability.builtin_semantic_key != program.key or ability.zones != ("battlefield",)
            or ability.mana_ability or ability.sorcery_speed or ability.activation_conditions
            or ability.target_schema != (FrozenMap(program.target_schema) if program.target_schema is not None else None)
            or activated_ability_cost(ability) != thaw_value(program.cost_schema)):
        raise ValueError("Fixed loyalty results lost the ordinary activation catalog or exact price")
    return required


def bind_loyalty_removal_impulse(host, item, effect):
    from ..impulse_access_model import is_loyalty_removal_impulse, validate_loyalty_removal_impulse

    if not is_loyalty_removal_impulse(effect):
        return effect
    payload = {key: value for key, value in effect.items()
               if key not in {"reason", "_replacement_selections", "_runtime_source"}}
    actor = "$controller" if payload.get("player") == "$controller" else item.controller
    validate_loyalty_removal_impulse(payload, actor=actor)
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or LOYALTY_IMPULSE_CHOICE_CAPABILITY not in program.capability_dependencies
            or item.context.get("currently_resolving") is not True
            or not is_closed_loyalty_spell_result_program(program)
            or not host.semantic_program_is_current_trusted(program)):
        raise ValueError("The exile count requires its original resolving loyalty counter result")
    return effect


def is_closed_loyalty_spell_result_program(program):
    try:
        required = loyalty_spell_result_runtime_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)
