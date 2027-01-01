from __future__ import annotations

"""Full child-shape closure for controller-bound conditional programs."""

from importlib import import_module
from typing import Any, Iterable, Mapping, Sequence

from ..cast_origin_replacement import (
    CREATURE_TARGET, CAST_REPLACEMENT_VERSIONS, GRAVEYARD_CAST_COPY_REPLACEMENT_VERSION,
    MAIN_PHASE_CAST_ADDITIVE_VERSION, MAIN_PHASE_CAST_DISCARD_VERSION, MAIN_PHASE_CAST_UNTAP_VERSION,
    is_main_phase_cast_replacement, validate_cast_origin_replacement, validate_main_phase_cast_replacement,
)
from ..graveyard_cast_reanimation_copy import (
    GRAVEYARD_REANIMATION_COPY_CAPABILITY, GRAVEYARD_REANIMATION_COPY_VERSION,
    is_graveyard_reanimation_copy_target,
)
from ..resolution_conditions import (
    PUBLIC_SELF_REPLACEMENT_CAPABILITY,
    GREATEST_POWER_TARGET_DISCARD_VERSION,
    CONTROLLED_ARTIFACT_TAP_EXILE_VERSION,
    CONDITIONAL_COPY_REFERENCE_SCHEMA_VERSION,
    RESOLUTION_ALTERNATIVE_SCHEMA_VERSION,
    RESOLUTION_CONDITION_CAPABILITY,
    RESOLUTION_CONDITION_MECHANIC,
    RESOLUTION_CONDITION_OPERATION,
    validate_resolution_condition_instruction,
)
from ..continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateFact
from ..ability_resolution_ordinal import (
    is_first_ability_counter, is_first_ability_reveal,
    is_second_ability_draw, is_second_ability_reveal, is_second_ability_scry_replacement,
    is_second_ability_counter_replacement,
    is_third_ability_result,
)
from ..other_spell_history_model import is_other_spell_draw
from .other_spell_history_shapes import other_spell_draw_node_capabilities, other_spell_draw_runtime_dependencies
from .ability_resolution_ordinal_shapes import (
    first_ability_counter_node_capabilities, first_ability_counter_runtime_dependencies,
    first_ability_reveal_node_capabilities, first_ability_reveal_runtime_dependencies,
    second_ability_draw_node_capabilities, second_ability_draw_runtime_dependencies,
    second_ability_reveal_node_capabilities, second_ability_reveal_runtime_dependencies,
    second_ability_scry_replacement_node_capabilities, second_ability_scry_replacement_runtime_dependencies,
    second_landfall_counter_node_capabilities, second_landfall_counter_runtime_dependencies,
    third_ability_result_node_capabilities, third_ability_result_runtime_dependencies,
)
from ..replacement.immutable import thaw_value
from ..paid_sacrifice_conditions import (
    PAID_SACRIFICE_CONDITION_CAPABILITY, PAID_SACRIFICE_CONDITION_MECHANIC, PAID_SACRIFICE_CONDITION_VERSION,
    ACTIVATION_PAID_LEGENDARY_AMASS_CAPABILITY, ACTIVATION_PAID_SUBTYPE_CAPABILITY, ACTIVATION_PAID_THRULL_COUNTERS_CAPABILITY,
    is_activation_paid_creature_reference, activation_paid_legendary_amass_result_is_closed,
    ACTIVATION_PAID_SUSPECTED_DRAW_CAPABILITY, PAID_SUSPECTED_CONDITION_KIND, activation_paid_suspected_draw_is_closed,
    activation_paid_subtype_result_is_closed, activation_paid_thrull_counters_result_is_closed,
)
from .closed_effect_program_shapes import _contains_target_reference


def _same_target_result_closed(effects):
    if not 1<=len(effects)<=3:
        return False
    first=effects[0]
    if first.get('op')=='damage':
        return len(effects)==1 and first.get('target')=='$target.0' and first.get('source')=='$source'
    if first.get('op')=='choose_cards_apnap':
        return len(effects)==1 and first.get('then')=='discard' and first.get('target')=='$target.0'
    if first.get('op')=='modify_all_matching_permanents_until_end_of_turn':
        return len(effects)==1 and isinstance(first.get('predicate'), Mapping) and first['predicate'].get('controller')=='$target.0'
    return (first.get('op')=='modify_stats_until_end_of_turn'
        and all(effect.get('op')=='grant_keyword_until_end_of_turn' for effect in effects[1:])
        and all(effect.get('card')=='$target.0' for effect in effects))


def _plain_target_copy_token():
    from ..token_copy_recipes import TokenCopyRecipeSpec

    return {
        "op": "create_token", "controller": "$controller", "quantity": 1,
        "copy_spec": TokenCopyRecipeSpec("target").to_dict(),
    }


def _same_target_copy_count_closed(conditional, otherwise):
    if len(conditional) != 1 or len(otherwise) != 1:
        return False

    normal = _plain_target_copy_token()
    kicked_count = conditional[0].get("quantity")
    return (
        type(kicked_count) is int and 2 <= kicked_count <= 5
        and thaw_value(otherwise[0]) == normal
        and thaw_value(conditional[0]) == {**normal, "quantity": kicked_count}
    )


def _same_target_condition_branches_closed(wrapper, conditional, otherwise, target_schema):
    if wrapper.get("schema_version") == 8:
        from ..public_replacement_model import public_replacement_target_closed

        return thaw_value(wrapper["target_binding"]) == thaw_value(target_schema) and all(
            public_replacement_target_closed(branch, target_schema) for branch in (conditional, otherwise)
        )
    if wrapper.get("schema_version") == 5:
        from ..compiler.bound_effect_programs import BOUND_EFFECT_PROGRAM_MECHANIC, CLOSED_EFFECT_PROGRAM_MECHANIC
        from ..compiler.direct_target import DirectPermanentTargetSpec

        schema = DirectPermanentTargetSpec(types_any=("creature",)).to_target_schema()
        if thaw_value(target_schema) == schema and _same_target_copy_count_closed(conditional, otherwise):
            return True
        gy_schema = {"zones": ["graveyard"], "categories": ["card"], "owner_relation": "you",
                     "types_any": ["creature"], "count": 1}
        if (thaw_value(target_schema) == gy_schema
                and type(target_schema.get("count")) is int
                and len(otherwise) == 1
                and thaw_value(otherwise[0]) == {"op": "return_graveyard_card_to_owner_hand", "card": "$target.0"}
                and len(conditional) == 1
                and thaw_value(conditional[0]) in (
                    {"op": "reanimate", "card": "$target.0", "controller": "$controller", "tapped": False},
                    {"op": "reanimate", "card": "$target.0", "controller": "$controller", "tapped": True},
                )):
            return True
        ordered = {BOUND_EFFECT_PROGRAM_MECHANIC, CLOSED_EFFECT_PROGRAM_MECHANIC}
        scoped = all(ordered <= set(wrapper[field]) for field in ("mechanic_ids", "otherwise_mechanic_ids"))
        if target_schema == schema and scoped and all(
            len(branch) == 2 and branch[0] == {"op": "untap", "card": "$target.0"}
            and branch[1].get("op") == "modify_stats_until_end_of_turn" and branch[1].get("card") == "$target.0"
            for branch in (conditional, otherwise)
        ):
            return True
        if (
            len(otherwise) == 1 and len(conditional) == 1
            and otherwise[0].get("card") == "$target.0" and conditional[0].get("card") == "$target.0"
            and (
                otherwise[0].get("op") == "bounce"
                or (otherwise[0].get("op") == "move" and otherwise[0].get("destination") == "hand")
            )
            and conditional[0].get("op") == "move" and conditional[0].get("destination") == "library"
            and conditional[0].get("position") in {"top", "bottom"}
        ):
            return True
    return _same_target_result_closed(conditional) and _same_target_result_closed(otherwise)


def _greatest_power_otherwise_counter(branch, condition, conditional, target_schema, prefix):
    from ..counter_placement_targets import controlled_creature_counter_choice_dependencies

    if (condition.fact is not FixedPublicStateFact.CONTROLS_A_GREATEST_POWER_CREATURE
            or target_schema is not None or prefix or len(branch) != 1
            or tuple(conditional) != ({"op": "draw", "player": "$controller", "count": 1, "private": True},)):
        return ()
    try:
        return controlled_creature_counter_choice_dependencies(branch[0])
    except (TypeError, ValueError):
        return ()


def _ordinary_targeted_branches(wrapper, prefix, branches):
    target_copy_prefix = (
        wrapper.get("schema_version") is None and len(prefix) == 1
        and prefix[0].get("op") == "create_token" and thaw_value(prefix[0]) == _plain_target_copy_token()
    )
    return tuple(
        branch for branch, _ids in branches
        if _contains_target_reference(branch) or (branch is prefix and target_copy_prefix)
    )


def _paid_sacrifice_instruction_scope_is_closed(cost_schema, condition, reference, prefix, children, otherwise, target_schema):
    if reference == condition.reference():
        from .casting_additional_costs import fixed_sacrifice_price_matches_subject

        return fixed_sacrifice_price_matches_subject(cost_schema, condition.subject)
    from .activation.paid_characteristic_price import activation_paid_creature_choice, activation_paid_suspected_choice

    if condition.kind == PAID_SUSPECTED_CONDITION_KIND:
        return (activation_paid_suspected_choice(cost_schema) is not None
                and activation_paid_suspected_draw_is_closed(condition, reference, prefix, children, otherwise, target_schema))

    legendary = condition.trait == "legendary"
    if activation_paid_creature_choice(cost_schema, legendary=legendary) is None:
        return False
    if legendary:
        return activation_paid_legendary_amass_result_is_closed(condition, reference, prefix, children, target_schema)
    return target_schema is None and (
        activation_paid_subtype_result_is_closed(condition, reference, prefix, children)
        or cost_schema.get("activation_limit") == "once_per_turn"
        and activation_paid_thrull_counters_result_is_closed(condition, reference, prefix, children)
    )


def _paid_sacrifice_capability(condition, reference, prefix, children):
    if not is_activation_paid_creature_reference(reference):
        return PAID_SACRIFICE_CONDITION_CAPABILITY
    if condition.kind == PAID_SUSPECTED_CONDITION_KIND:
        return ACTIVATION_PAID_SUSPECTED_DRAW_CAPABILITY
    if condition.trait == "legendary":
        return ACTIVATION_PAID_LEGENDARY_AMASS_CAPABILITY
    if activation_paid_thrull_counters_result_is_closed(condition, reference, prefix, children):
        return ACTIVATION_PAID_THRULL_COUNTERS_CAPABILITY
    return ACTIVATION_PAID_SUBTYPE_CAPABILITY


def _cast_replacement_capabilities(effects, target_schema, mechanics):
    from .capabilities import capability_dependencies_for_node

    if len(effects) != 1 or RESOLUTION_CONDITION_MECHANIC not in mechanics:
        return ()
    wrapper = effects[0]
    if is_main_phase_cast_replacement(wrapper):
        return _main_phase_cast_replacement_capabilities(wrapper, target_schema, mechanics)
    try:
        _condition, alternate = validate_cast_origin_replacement(wrapper)
        if wrapper["schema_version"] == GRAVEYARD_REANIMATION_COPY_VERSION:
            if not is_graveyard_reanimation_copy_target(target_schema) or not set(wrapper["mechanic_ids"]) <= set(mechanics):
                return ()
            movement = capability_dependencies_for_node(
                effects=tuple(wrapper["otherwise_effects"]), target_schema=target_schema,
                mechanic_ids=wrapper["otherwise_mechanic_ids"],
            )
            if not movement:
                return ()
            return tuple(sorted({
                RESOLUTION_CONDITION_CAPABILITY, GRAVEYARD_REANIMATION_COPY_CAPABILITY,
                "target.revalidate_resolution", *movement,
            }))
        target = CREATURE_TARGET if alternate[0]["op"] == "place_counters" else None
        if wrapper["schema_version"] == GRAVEYARD_CAST_COPY_REPLACEMENT_VERSION:
            from ..stack_spell_copy_model import FixedStackSpellCopySpec

            target = FixedStackSpellCopySpec(controlled_only=True).target_schema
        if thaw_value(target_schema) != target or not set(wrapper["mechanic_ids"]) <= set(mechanics):
            return ()
        required = {RESOLUTION_CONDITION_CAPABILITY, PUBLIC_SELF_REPLACEMENT_CAPABILITY}
        for result in (*alternate, *wrapper["otherwise_effects"]):
            owned = capability_dependencies_for_node(
                effects=(result,), target_schema=target_schema, mechanic_ids=wrapper["mechanic_ids"],
            )
            if not owned:
                return ()
            required.update(owned)
        return tuple(sorted(required))
    except (TypeError, ValueError, KeyError):
        return ()


def _main_phase_cast_replacement_capabilities(wrapper, target_schema, mechanics):
    from .capabilities import capability_dependencies_for_node

    try:
        _condition, alternate, expected_target = validate_main_phase_cast_replacement(wrapper)
        result_mechanics = wrapper["mechanic_ids"]
        if thaw_value(target_schema) != expected_target or not set(result_mechanics) <= set(mechanics):
            return ()
        required = {RESOLUTION_CONDITION_CAPABILITY, PUBLIC_SELF_REPLACEMENT_CAPABILITY}
        from ..cast_origin_replacement import MAIN_PHASE_OPTIONAL_EXILE_VERSION

        if wrapper["schema_version"] == MAIN_PHASE_OPTIONAL_EXILE_VERSION:
            owned = _main_phase_optional_target_exile_capabilities(wrapper)
            return tuple(sorted(required.union(owned))) if owned else ()
        base = wrapper["otherwise_effects"]
        if wrapper["schema_version"] in (MAIN_PHASE_CAST_ADDITIVE_VERSION, MAIN_PHASE_CAST_UNTAP_VERSION):
            bonus = alternate[len(base):]
            bonus_target = None if bonus[0]["op"] in ("life", "draw") else target_schema
            branches = ((base, target_schema, wrapper["otherwise_mechanic_ids"]),
                        (bonus, bonus_target, result_mechanics))
        else:
            branches = ((base, target_schema, wrapper["otherwise_mechanic_ids"]),
                        (alternate, target_schema, result_mechanics))
        for branch, schema, branch_mechanics in branches:
            if wrapper["schema_version"] == MAIN_PHASE_CAST_DISCARD_VERSION:
                from .affected_player_discard_capability_shapes import fixed_affected_player_discard_node_capabilities

                owned = fixed_affected_player_discard_node_capabilities(
                    effects=branch, target_schema=thaw_value(schema), mechanic_ids=branch_mechanics,
                    allow_targeted_four=True,
                )
            else:
                owned = capability_dependencies_for_node(
                    effects=branch, target_schema=schema, mechanic_ids=branch_mechanics,
                )
            if not owned:
                return ()
            required.update(owned)
        return tuple(sorted(required))
    except (TypeError, ValueError, KeyError):
        return ()


def _main_phase_optional_target_exile_capabilities(wrapper):
    from ..cast_origin_replacement import (
        EXILE_MECHANICS, MAIN_PHASE_OPTIONAL_EXILE_CAPABILITY, OPTIONAL_EXILE_MECHANICS,
        artifact_or_enchantment_exile_schema, main_phase_exile_instruction, optional_exile_instruction,
    )
    from .capabilities import capability_dependencies_for_node
    from .fixed_effect_clause_shapes import fixed_optional_effect_node_capabilities

    if (tuple(wrapper["mechanic_ids"]) != OPTIONAL_EXILE_MECHANICS
            or tuple(wrapper["otherwise_mechanic_ids"]) != EXILE_MECHANICS):
        return ()
    singleton = artifact_or_enchantment_exile_schema()
    original = capability_dependencies_for_node(
        effects=(main_phase_exile_instruction("$target.0"),), target_schema=singleton, mechanic_ids=EXILE_MECHANICS,
    )
    optional = fixed_optional_effect_node_capabilities(
        effects=(optional_exile_instruction("$target.0"),), target_schema=singleton, mechanic_ids=OPTIONAL_EXILE_MECHANICS,
    )
    return (MAIN_PHASE_OPTIONAL_EXILE_CAPABILITY, *original, *optional) if original and optional else ()


def _fixed_cast_condition_capabilities(effects, target_schema, mechanic_ids):
    if effects[-1].get("schema_version") in CAST_REPLACEMENT_VERSIONS:
        return _cast_replacement_capabilities(effects, target_schema, mechanic_ids)
    from .paid_alternative_cast_facts import paid_alternative_result_capabilities
    return paid_alternative_result_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
    )


def _lazy_attr(module_name: str, attr: str):
    return getattr(import_module(module_name, __package__), attr)


def _end_step_reward_counter_capabilities(effects, target_schema, mechanic_ids, cost_schema):
    from ..native_rules import native
    from .token_creation_capability_shapes import fixed_token_creation_node_capabilities

    if target_schema is not None or cost_schema is not None or thaw_value(tuple(effects)) != thaw_value(
        native.end_step_counter_reward_effects()
    ):
        return ()
    dependencies = resolution_condition_node_capabilities(
        effects=effects[:-1], target_schema=None, mechanic_ids=set(mechanic_ids) - {"cr-701-transform"},
    )
    token_dependencies = fixed_token_creation_node_capabilities(
        effects=effects[1]["otherwise_effects"], target_schema=None,
        mechanic_ids=set(effects[1]["otherwise_mechanic_ids"]),
    )
    return tuple(sorted({*dependencies, *token_dependencies, "permanent.transform.face_change"})) if (
        dependencies and token_dependencies
    ) else ()


def _guarded_target_route(module_name: str, attr: str, effects, target_schema, cost_schema, *, single_only: bool):
    if cost_schema is not None or (single_only and len(effects) != 1):
        return ()
    try:
        return _lazy_attr(module_name, attr)(effects[0] if single_only else effects, target_schema)
    except (KeyError, TypeError, ValueError):
        return ()


_OPTIONAL_RESULT_PROBES = (
    (".announced_x_draw_replacement", "announced_x_draw_replacement_node_capabilities"),
    (".announced_x_control_copy", "node_capabilities"),
    (".announced_x_token_threshold", "announced_x_token_threshold_node_capabilities"),
)

_SEQUENCE_CONDITION_ROUTES = (
    (".ferocious_keyword_append", "uses_subtype_pump_cantrip", "subtype_pump_cantrip_capabilities", "positional"),
    (".ferocious_keyword_append", "uses_ferocious_keyword_append", "ferocious_keyword_append_capabilities", "kwargs"),
)

_EFFECT_PREDICATE_ROUTES = (
    ("..paid_activation_card_types", "uses_paid_type_condition", "paid_type_capabilities", "full_kwargs"),
    (".named_cast_win", "uses_named_cast_win", "named_cast_win_node_capabilities", "full_kwargs"),
    (".combat_point_counters", "uses_attack_counter_hand_win", "attack_win_node_capabilities", "full_kwargs"),
    (".combat_point_counters", "uses_point_game_loss", "point_combat_node_capabilities", "no_cost_kwargs"),
    (".counter_recipient_control", "uses_counter_recipient_control", "counter_recipient_control_node_capabilities", "full_kwargs"),
    (".controlled_artifact_token_result", "uses_controlled_artifact_result_branch", "controlled_artifact_result_node_capabilities", "no_mech_kwargs"),
    ("..monarch_counter_doubling_condition", "is_monarch_counter_doubling", ".monarch_counter_distribution:monarch_counter_distribution_capabilities", "guarded_seq"),
    (".monarch_knight_entry_damage", "uses_monarch_knight_damage", "monarch_knight_damage_capabilities", "guarded_seq"),
    (".monarch_selected_player_mill", "uses_monarch_selected_player_mill", "monarch_selected_player_mill_capabilities", "guarded_single"),
    (".monarch_movement_replacements", "monarch_movement_mode", "monarch_movement_capabilities", "guarded_single_non_none"),
    (".entrant_power_branch", "uses_entrant_power_branch", "entrant_power_branch_capabilities", "guarded_single"),
)

_ORDINAL_EFFECT_ROUTES = (
    (is_other_spell_draw, other_spell_draw_node_capabilities),
    (is_third_ability_result, third_ability_result_node_capabilities),
    (is_first_ability_counter, first_ability_counter_node_capabilities),
    (is_second_ability_counter_replacement, second_landfall_counter_node_capabilities),
    (is_second_ability_scry_replacement, second_ability_scry_replacement_node_capabilities),
    (is_second_ability_draw, second_ability_draw_node_capabilities),
)


def _dispatch_effect_predicate_route(pred_mod, pred_name, target_spec, mode, effects, target_schema, mechanic_ids, cost_schema):
    predicate = _lazy_attr(pred_mod, pred_name)
    matched = (
        any(predicate(effect) is not None for effect in effects)
        if mode == "guarded_single_non_none"
        else any(predicate(effect) for effect in effects)
    )
    if not matched:
        return None
    handler_mod, handler_name = target_spec.split(":", 1) if ":" in target_spec else (pred_mod, target_spec)
    if mode == "full_kwargs":
        return _lazy_attr(handler_mod, handler_name)(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids, cost_schema=cost_schema,
        )
    if mode == "no_cost_kwargs":
        if cost_schema is not None:
            return ()
        return _lazy_attr(handler_mod, handler_name)(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        )
    if mode == "no_mech_kwargs":
        return _lazy_attr(handler_mod, handler_name)(
            effects=effects, target_schema=target_schema, cost_schema=cost_schema,
        )
    return _guarded_target_route(
        handler_mod, handler_name, effects, target_schema, cost_schema, single_only=(mode != "guarded_seq"),
    )


def resolution_condition_node_capabilities(
    *, effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
    cost_schema: Mapping[str, Any] | None = None,
) -> tuple[str, ...]:
    from .landmark_counter_transform import node_dependencies as landmark_counter_dependencies
    from .target_destruction_mana_value_tokens import is_removal_threshold, removal_threshold_dependencies

    if effects and is_removal_threshold(effects[-1]):
        return removal_threshold_dependencies(effects, target_schema, mechanic_ids) if cost_schema is None else ()
    if (landmark := landmark_counter_dependencies(effects, target_schema, cost_schema)) is not None:
        return landmark
    if effects and "end_step_reward_counter_threshold" in effects[-1]:
        return _end_step_reward_counter_capabilities(effects, target_schema, mechanic_ids, cost_schema)
    if _lazy_attr(".ordered_upkeep_power_results", "is_ordered_upkeep_power_sequence")(effects):
        return _lazy_attr(".ordered_upkeep_power_results", "ordered_upkeep_power_capabilities")(
            effects, target_schema, mechanic_ids, cost_schema,
        )
    from .conditional_artifact_results import subtype_counter_entry_capabilities, uses_subtype_counter_branch
    from .effect_shape_walkers import nested_effects

    if any(uses_subtype_counter_branch(effect) for effect in nested_effects(effects)):
        return subtype_counter_entry_capabilities(effects, target_schema, mechanic_ids, cost_schema)
    for mod_name, fn_name in _OPTIONAL_RESULT_PROBES:
        result = _lazy_attr(mod_name, fn_name)(effects, target_schema, cost_schema)
        if result is not None:
            return result
    for mod_name, pred_name, handler_name, mode in _SEQUENCE_CONDITION_ROUTES:
        if _lazy_attr(mod_name, pred_name)(effects):
            handler = _lazy_attr(mod_name, handler_name)
            return (
                handler(effects, target_schema, mechanic_ids, cost_schema)
                if mode == "positional"
                else handler(effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids, cost_schema=cost_schema)
            )
    for route in _EFFECT_PREDICATE_ROUTES:
        dispatched = _dispatch_effect_predicate_route(*route, effects, target_schema, mechanic_ids, cost_schema)
        if dispatched is not None:
            return dispatched
    for predicate, handler in _ORDINAL_EFFECT_ROUTES:
        if any(predicate(effect) for effect in effects):
            return handler(effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids)
    return _reveal_and_paid_condition_dependencies(effects, cost_schema, mechanic_ids, target_schema)


_REVEAL_SCHEMA_ROUTES = (
    (17, ".target_replacements", "current_target_replacement_capabilities", False),
    (12, ".declared_cost_condition_shapes", "declared_cost_condition_capabilities", True),
    (11, ".kicked_target_replacement_shapes", "kicked_target_replacement_capabilities", True),
    (10, ".kicked_target_shapes", "kicked_target_capabilities", True),
)


def _reveal_and_paid_condition_dependencies(effects, cost_schema, mechanic_ids, target_schema):
    if any(is_first_ability_reveal(effect) for effect in effects):
        if cost_schema is not None:
            return ()
        return first_ability_reveal_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        )
    if any(is_second_ability_reveal(effect) for effect in effects):
        return second_ability_reveal_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids)
    from .paid_alternative_cast_facts import is_paid_opponent_draw_instruction

    if any(is_paid_opponent_draw_instruction(effect) for effect in effects):
        return _fixed_cast_condition_capabilities(effects, target_schema, mechanic_ids) if cost_schema is None else ()
    if effects and effects[-1].get("op") == RESOLUTION_CONDITION_OPERATION and effects[-1].get("schema_version") in {18, *CAST_REPLACEMENT_VERSIONS}:
        return _fixed_cast_condition_capabilities(effects, target_schema, mechanic_ids)
    if effects:
        version = effects[-1].get("schema_version")
        for expected_version, mod_name, fn_name, pass_cost in _REVEAL_SCHEMA_ROUTES:
            if version == expected_version:
                kwargs = {"effects": effects, "target_schema": target_schema, "mechanic_ids": mechanic_ids}
                if pass_cost:
                    kwargs["cost_schema"] = cost_schema
                return _lazy_attr(mod_name, fn_name)(**kwargs)
    return _ordinary_resolution_condition_node_capabilities(effects, target_schema, mechanic_ids, cost_schema)


def _controlled_artifact_tap_exile_capabilities(effects, target_schema, mechanics, cost_schema):
    from ..cast_origin_replacement import CREATURE_TARGET
    from ..characteristic_fragments import characteristic_quantity_capabilities
    from .capabilities import capability_dependencies_for_node

    if (len(effects) != 2 or cost_schema is not None or thaw_value(target_schema) != CREATURE_TARGET
            or type(target_schema.get("count")) is not int
            or effects[0] != {"op": "tap", "card": "$target.0"}):
        return ()
    prefix, wrapper = effects
    try:
        condition, guarded = validate_resolution_condition_instruction(wrapper)
    except (ValueError, TypeError, KeyError):
        return ()
    if wrapper["player"] != "$controller" or not set((*wrapper["mechanic_ids"], *wrapper["prefix_mechanic_ids"])) <= mechanics:
        return ()
    dependencies = {RESOLUTION_CONDITION_CAPABILITY, *characteristic_quantity_capabilities(condition.to_dict())}
    for children, ids in (((prefix,), wrapper["prefix_mechanic_ids"]), (guarded, wrapper["mechanic_ids"])):
        closed = capability_dependencies_for_node(effects=children, target_schema=target_schema, mechanic_ids=ids)
        if not closed:
            return ()
        dependencies.update(closed)
    return tuple(sorted(dependencies))


def _independent_paid_mana_results(effects, target_schema, mechanics, cost_schema):
    from ..spell_mana_conditions import PAID_MANA_CONDITION_MECHANIC

    if target_schema is not None or cost_schema is not None or not 2 <= len(effects) <= 5:
        return ()
    used_colors, required = set(), set()
    for wrapper in effects:
        try:
            condition, _ = validate_resolution_condition_instruction(wrapper)
            owned_mechanics = {RESOLUTION_CONDITION_MECHANIC, PAID_MANA_CONDITION_MECHANIC, *wrapper["mechanic_ids"]}
            color = condition.mana_type
            if wrapper["prefix_mechanic_ids"] or color in used_colors or not owned_mechanics <= mechanics:
                return ()
        except (AttributeError, TypeError, ValueError, KeyError):
            return ()
        dependencies = _ordinary_resolution_condition_node_capabilities((wrapper,), None, owned_mechanics, None)
        if not dependencies:
            return ()
        required.update(dependencies)
        used_colors.add(color)
    return tuple(sorted(required))


def _ordinary_version_dispatch(wrapper, effects, target_schema, mechanics, cost_schema):
    from ..temporary_all_blocker_model import BLOCKER_PROTECTION_CONDITION_VERSION

    version = wrapper.get("schema_version")
    if version == 73:
        return (
            _lazy_attr(".foretold_spell_conditions", "foretold_condition_node_capabilities")(
                effects, target_schema, mechanics,
            )
            if cost_schema is None else ()
        )
    if version == CONTROLLED_ARTIFACT_TAP_EXILE_VERSION:
        return _controlled_artifact_tap_exile_capabilities(effects, target_schema, mechanics, cost_schema)
    if version == BLOCKER_PROTECTION_CONDITION_VERSION:
        return (
            _lazy_attr(".temporary_all_blockers", "blocker_protection_node_capabilities")(
                effects, target_schema, mechanics,
            )
            if cost_schema is None else ()
        )
    return None


def _ordinary_scope_is_closed(
    wrapper, condition, prefix, conditional, otherwise, target_schema, cost_schema, mechanics,
    *, same_target: bool, paid_sacrifice: bool,
) -> bool:
    if wrapper.get("schema_version") == RESOLUTION_ALTERNATIVE_SCHEMA_VERSION and len(prefix) > 1:
        return False
    from ..resolution_conditions import life_threshold_source_transform_result_is_closed

    if life_threshold_source_transform_result_is_closed(condition, conditional, wrapper["mechanic_ids"]):
        return (
            cost_schema is not None and target_schema is None and not otherwise
            and tuple(prefix) == ({"op": "life", "player": "$controller", "delta": 1},)
        )
    controller_result = any(
        isinstance(child.get("target"), Mapping) and child["target"].get("kind") == "target_controller_information"
        for child in conditional
    )
    if controller_result and (
        wrapper.get("schema_version") != 6 or len(prefix) != 1
        or prefix[0].get("op") != "damage" or target_schema is None
        or target_schema.get("types_any") != ["creature"]
        or type(target_schema.get("count")) is not int or target_schema.get("count") != 1
    ):
        return False
    if paid_sacrifice and (
        PAID_SACRIFICE_CONDITION_MECHANIC not in mechanics
        or not _paid_sacrifice_instruction_scope_is_closed(
            cost_schema, condition, wrapper["cast_fact"], prefix, conditional, otherwise, target_schema,
        )
        or len(prefix) != (0 if otherwise else 1)
    ):
        return False
    if same_target:
        single_count = type(target_schema.get("count")) is int and target_schema["count"] == 1 if target_schema is not None else False
        group_role = wrapper.get("schema_version") == 8 and isinstance(target_schema, Mapping) and "groups" in target_schema
        if (prefix or target_schema is None or not (single_count or group_role)
                or not _same_target_condition_branches_closed(wrapper, conditional, otherwise, target_schema)):
            return False
    elif wrapper.get("schema_version") == GREATEST_POWER_TARGET_DISCARD_VERSION:
        from ..compiler.affected_player_discard_templates import (
            AffectedPlayerDiscardSubject, FixedAffectedPlayerDiscardTemplate,
        )

        discard = FixedAffectedPlayerDiscardTemplate(AffectedPlayerDiscardSubject.TARGET_OPPONENT, 1)
        if (prefix or target_schema is None or type(target_schema.get("count")) is not int
                or thaw_value(target_schema) != discard.target_schema
                or tuple(wrapper["mechanic_ids"]) != discard.mechanics):
            return False
    elif _contains_target_reference(conditional) or _contains_target_reference(otherwise):
        return False
    return len(prefix) + max(len(conditional), len(otherwise)) <= 8 and not any(
        effect.get("op") == RESOLUTION_CONDITION_OPERATION for effect in prefix
    )


def _ordinary_condition_dependencies(
    wrapper, condition, prefix, conditional, mechanics,
    *, same_target: bool, paid_mana: bool, paid_sacrifice: bool,
) -> set[str] | None:
    from ..characteristic_fragments import characteristic_quantity_capabilities
    from ..land_entry_condition_model import land_entry_condition_capabilities
    from ..object_predicate import object_query_capabilities
    from ..public_history_query_model import public_history_query_dependencies
    from ..public_zone_condition_model import public_zone_condition_capabilities

    condition_data = condition.to_dict()
    dependencies = {
        RESOLUTION_CONDITION_CAPABILITY,
        *public_history_query_dependencies(wrapper["condition"]),
        *public_zone_condition_capabilities(wrapper["condition"]),
        *land_entry_condition_capabilities(condition_data),
        *characteristic_quantity_capabilities(condition_data),
        *object_query_capabilities(condition_data),
    }
    if paid_sacrifice:
        dependencies.add(_paid_sacrifice_capability(condition, wrapper["cast_fact"], prefix, conditional))
    version = wrapper.get("schema_version")
    if same_target:
        from ..resolution_conditions import PUBLIC_SAME_TARGET_SELF_REPLACEMENT_CAPABILITY, SAME_TARGET_SELF_REPLACEMENT_CAPABILITY

        dependencies.add(PUBLIC_SAME_TARGET_SELF_REPLACEMENT_CAPABILITY if version == 8 else SAME_TARGET_SELF_REPLACEMENT_CAPABILITY)
    if version in {3, 4, 5, 7, 8, 9, CONDITIONAL_COPY_REFERENCE_SCHEMA_VERSION}:
        from ..resolution_conditions import PUBLIC_SELF_REPLACEMENT_CAPABILITY

        dependencies.add(PUBLIC_SELF_REPLACEMENT_CAPABILITY)
    if version == 9:
        if wrapper["source_binding"] != "$source":
            return None
        from ..resolution_conditions import PUBLIC_SOURCE_SELF_REPLACEMENT_CAPABILITY

        dependencies.add(PUBLIC_SOURCE_SELF_REPLACEMENT_CAPABILITY)
    if paid_mana:
        from ..spell_mana_conditions import PAID_MANA_CONDITION_CAPABILITY, PAID_MANA_CONDITION_MECHANIC
        from ..spell_mana_counts import MANA_SPENT_COUNTS_CAPABILITY

        if PAID_MANA_CONDITION_MECHANIC not in mechanics or wrapper["cast_fact"] != condition.reference():
            return None
        dependencies.update((PAID_MANA_CONDITION_CAPABILITY, MANA_SPENT_COUNTS_CAPABILITY))
    if condition.kind == FixedPublicStateConditionKind.CONTROLLER_CREATURE_NUMERIC_EXISTS:
        dependencies.add("condition.creature.fixed_numeric_exists")
    if version in {2, 4, 5}:
        from ..resolution_conditions import CAST_FACT_CONDITION_CAPABILITY, CAST_FACT_CONDITION_MECHANIC

        if CAST_FACT_CONDITION_MECHANIC not in mechanics or wrapper["cast_fact"] != "$context.kicked":
            return None
        dependencies.add(CAST_FACT_CONDITION_CAPABILITY)
    return dependencies


def _ordinary_branch_dependencies(
    wrapper, condition, prefix, conditional, otherwise, branches, targeted, target_schema, cost_schema, ambient_mechanics,
) -> set[str] | None:
    from ..counter_placement_targets import CONTROLLED_CREATURE_COUNTER_CHOICE_FIELD
    from .capabilities import capability_dependencies_for_node

    collected: set[str] = set()
    for branch, branch_mechanics in branches:
        if (wrapper.get("schema_version") == 9 and branch is conditional and len(branch) == 2
                and branch[0].get("op") == "destroy_all" and branch[1].get("op") == "create_token"):
            normal_ids = tuple(wrapper["otherwise_mechanic_ids"])
            token_ids = tuple(branch_mechanics[len(normal_ids):])
            if (prefix or tuple(otherwise) != (branch[0],) or target_schema is not None
                    or token_ids not in (("cr-111-tokens",), ("cr-111-tokens", "flying"))
                    or tuple(branch_mechanics[:len(normal_ids)]) != normal_ids):
                return None
            # The identical destruction is independently validated in the otherwise branch.
            branch = branch[1:]
            branch_mechanics = token_ids
        if any(CONTROLLED_CREATURE_COUNTER_CHOICE_FIELD in child for child in branch):
            if branch is not otherwise or "cr-122-counters" not in branch_mechanics:
                return None
            child = _greatest_power_otherwise_counter(branch, condition, conditional, target_schema, prefix)
        else:
            child = capability_dependencies_for_node(
                effects=branch,
                target_schema=target_schema if branch in targeted else None,
                mechanic_ids=(*branch_mechanics, *ambient_mechanics),
                cost_schema=cost_schema,
            )
        if not child:
            return None
        collected.update(child)
    return collected


def _ordinary_resolution_condition_node_capabilities(effects, target_schema, mechanic_ids, cost_schema):
    from .targeted_turn_target_prohibition import targeted_turn_prohibition_node_capabilities, uses_targeted_turn_prohibition

    if uses_targeted_turn_prohibition(effects):
        return targeted_turn_prohibition_node_capabilities(effects, target_schema, mechanic_ids)
    mechanics = set(mechanic_ids)
    if RESOLUTION_CONDITION_MECHANIC not in mechanics or not effects:
        return ()
    if len(effects) > 1 and all(
        effect.get("op") == RESOLUTION_CONDITION_OPERATION and effect.get("schema_version") == 6 for effect in effects
    ):
        return _independent_paid_mana_results(effects, target_schema, mechanics, cost_schema)
    wrapper = effects[-1]
    dispatched = _ordinary_version_dispatch(wrapper, effects, target_schema, mechanics, cost_schema)
    if dispatched is not None:
        return dispatched
    try:
        condition, conditional = validate_resolution_condition_instruction(wrapper)
        if wrapper.get("schema_version") == CONDITIONAL_COPY_REFERENCE_SCHEMA_VERSION:
            from ..token_copy_recipes import copy_recipes
            if not copy_recipes((*conditional, *wrapper.get("otherwise_effects", ()))):
                return ()
    except (ValueError, TypeError, KeyError):
        return ()
    if wrapper["player"] != "$controller":
        return ()
    prefix = effects[:-1]
    otherwise = wrapper.get("otherwise_effects", ())
    version = wrapper.get("schema_version")
    same_target = version in {5, 7, 8}
    paid_mana = version in {6, 7}
    paid_sacrifice = version == PAID_SACRIFICE_CONDITION_VERSION
    if not _ordinary_scope_is_closed(
        wrapper, condition, prefix, conditional, otherwise, target_schema, cost_schema, mechanics,
        same_target=same_target, paid_sacrifice=paid_sacrifice,
    ):
        return ()
    branches = tuple(
        (branch, ids)
        for branch, ids in (
            (prefix, wrapper["prefix_mechanic_ids"]),
            (conditional, wrapper["mechanic_ids"]),
            (otherwise, wrapper.get("otherwise_mechanic_ids", ())),
        )
        if branch
    )
    if (bool(prefix) != bool(wrapper["prefix_mechanic_ids"])
            or not set((*wrapper["prefix_mechanic_ids"], *wrapper["mechanic_ids"], *wrapper.get("otherwise_mechanic_ids", ()))) <= mechanics):
        return ()
    targeted = (conditional, otherwise) if same_target else _ordinary_targeted_branches(wrapper, prefix, branches)
    if len(targeted) > (2 if same_target else 1) or (target_schema is not None) != bool(targeted):
        return ()
    dependencies = _ordinary_condition_dependencies(
        wrapper, condition, prefix, conditional, mechanics,
        same_target=same_target, paid_mana=paid_mana, paid_sacrifice=paid_sacrifice,
    )
    if dependencies is None:
        return ()
    ambient_mechanics = mechanics - {
        RESOLUTION_CONDITION_MECHANIC,
        "fixed-cast-fact-condition",
        "fixed-paid-mana-resolution-condition",
        PAID_SACRIFICE_CONDITION_MECHANIC,
        *wrapper["prefix_mechanic_ids"],
        *wrapper["mechanic_ids"],
        *wrapper.get("otherwise_mechanic_ids", ()),
    }
    branch_deps = _ordinary_branch_dependencies(
        wrapper, condition, prefix, conditional, otherwise, branches, targeted, target_schema, cost_schema, ambient_mechanics,
    )
    if branch_deps is None:
        return ()
    dependencies.update(branch_deps)
    return tuple(sorted(dependencies))


def _removal_threshold_program_dependencies(program):
    from .effect_shape_walkers import nested_effects
    from .target_destruction_mana_value_tokens import is_removal_threshold, removal_threshold_dependencies

    if not any(is_removal_threshold(node) for node in nested_effects((program.effects, program.handlers))):
        return ()
    required = removal_threshold_dependencies(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or program.cost_schema is not None or program.handlers or program.event_condition is not None
            or program.trigger_limit is not None):
        raise ValueError("A removal threshold requires its exact spell and original target")
    return required


def _end_step_reward_program_dependencies(program):
    if not (program.effects and "end_step_reward_counter_threshold" in program.effects[-1]):
        return ()
    from ..replacement.immutable import FrozenMap
    from .event_optional_draw_shapes import controller_end_step_condition

    dependencies = resolution_condition_node_capabilities(
        effects=program.effects, target_schema=program.target_schema,
        mechanic_ids=program.coverage, cost_schema=program.cost_schema,
    )
    if (not dependencies or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or program.handlers or program.trigger_limit is not None
            or FrozenMap(program.event_condition or {}) != FrozenMap(controller_end_step_condition())):
        raise ValueError("Counter reward requires its original controller's end step")
    return dependencies


_ORDINAL_PROGRAM_DEPENDENCY_RESOLVERS = (
    first_ability_reveal_runtime_dependencies,
    first_ability_counter_runtime_dependencies,
    second_ability_reveal_runtime_dependencies,
    other_spell_draw_runtime_dependencies,
    second_landfall_counter_runtime_dependencies,
    second_ability_scry_replacement_runtime_dependencies,
    second_ability_draw_runtime_dependencies,
    third_ability_result_runtime_dependencies,
)


def _ordinal_program_dependencies(program):
    for resolver in _ORDINAL_PROGRAM_DEPENDENCY_RESOLVERS:
        if result := resolver(program):
            return result
    return ()


_PROGRAM_DEPENDENCY_ROUTES = (
    (".activated_draw_loss_empty_library_win", "program_dependencies"),
    (".announced_x_token_threshold", "announced_x_token_threshold_program_dependencies"),
    (".announced_x_control_copy", "runtime_dependencies"),
    (".declared_cost_condition_shapes", "bargain_announced_damage_runtime_dependencies"),
    (".landmark_counter_transform", "program_dependencies"),
    (None, _end_step_reward_program_dependencies),
    (".ordered_upkeep_power_results", "ordered_upkeep_power_program_dependencies"),
    (".activation.bounded_type_sacrifice", "paid_type_runtime_dependencies"),
    (".ferocious_keyword_append", "subtype_pump_cantrip_program_dependencies"),
    (".ferocious_keyword_append", "ferocious_keyword_append_program_dependencies"),
    (".named_cast_win", "named_cast_win_runtime_dependencies"),
    (".monarch_counter_distribution", "monarch_counter_distribution_program_dependencies"),
    (".monarch_knight_entry_damage", "monarch_knight_damage_runtime_dependencies"),
    (".monarch_selected_player_mill", "monarch_selected_player_mill_runtime_dependencies"),
    (".monarch_movement_replacements", "monarch_movement_runtime_dependencies"),
    (".entrant_power_branch", "entrant_power_branch_runtime_dependencies"),
    (".combat_point_counters", "attack_win_runtime_dependencies"),
    (".combat_point_counters", "point_combat_runtime_dependencies"),
    (".activation.paid_characteristic_results", "activation_paid_characteristic_runtime_dependencies"),
    (None, _ordinal_program_dependencies),
)


def _versioned_resolution_program_dependencies(program):
    if any(effect.get("op") == RESOLUTION_CONDITION_OPERATION
           and effect.get("schema_version") in CAST_REPLACEMENT_VERSIONS for effect in program.effects):
        from ..card_programs.admission import program_has_declared_complete_source_admission
        if (program.event != "resolve" or program.active_zone != "stack"
                or not program.ability_id.startswith("spell:")
                or not program_has_declared_complete_source_admission(program)):
            raise ValueError("Cast origin replacement requires its complete original resolving spell")
        dependencies = _cast_replacement_capabilities(program.effects, program.target_schema, program.coverage)
        if not dependencies:
            raise ValueError("Cast origin replacement requires two independently closed results")
        return dependencies
    if paid_alternative := _lazy_attr(".paid_alternative_cast_facts", "paid_alternative_program_dependencies")(program):
        return paid_alternative
    if foretold_deps := _lazy_attr(".foretold_spell_conditions", "foretold_condition_runtime_dependencies")(program):
        return foretold_deps
    if any(effect.get("op") == RESOLUTION_CONDITION_OPERATION and effect.get("schema_version") == 17
           for effect in program.effects):
        from ..target_replacement_model import CURRENT_TARGET_REPLACEMENT_MECHANIC
        from .target_replacements import current_target_replacement_capabilities

        mechanics = {CURRENT_TARGET_REPLACEMENT_MECHANIC, RESOLUTION_CONDITION_MECHANIC}
        for effect in program.effects:
            mechanics.update(effect.get("mechanic_ids", ()))
            mechanics.update(effect.get("otherwise_mechanic_ids", ()))
        dependencies = current_target_replacement_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=mechanics,
        )
        if not dependencies:
            raise ValueError("Current target replacement needs both complete owned branches and its original target")
        return dependencies
    if any(e.get("op") == RESOLUTION_CONDITION_OPERATION and e.get("schema_version") == 3 for e in program.effects):
        effects = program.effects
        intrinsic_dependencies = ()
        mechanics = {RESOLUTION_CONDITION_MECHANIC, *program.coverage}
        if effects and effects[0].get("op") == "ascend":
            from .city_blessing_shapes import ascend_spell_node_capabilities

            intrinsic_dependencies = ascend_spell_node_capabilities(
                effects=(effects[0],), target_schema=None, mechanic_ids=program.coverage,
            )
            if not intrinsic_dependencies or program.event != "resolve" or program.active_zone != "stack":
                raise ValueError("Intrinsic Ascend prefix requires its complete spell declaration")
            effects = effects[1:]
            mechanics.discard("ascend")
        for effect in effects:
            if effect.get("op") == RESOLUTION_CONDITION_OPERATION:
                for field in ("mechanic_ids", "otherwise_mechanic_ids", "prefix_mechanic_ids"):
                    mechanics.update(effect.get(field, ()))
        dependencies = resolution_condition_node_capabilities(
            effects=effects, target_schema=program.target_schema, mechanic_ids=mechanics, cost_schema=program.cost_schema,
        )
        if not dependencies:
            raise ValueError("Public self-replacement requires complete branches and controller binding")
        return tuple(sorted({*intrinsic_dependencies, *dependencies}))
    from ..temporary_all_blocker_model import BLOCKER_PROTECTION_CONDITION_VERSION

    bound_versions = {
        5, 8, 9, 10, 11, 17, RESOLUTION_ALTERNATIVE_SCHEMA_VERSION, PAID_SACRIFICE_CONDITION_VERSION,
        GREATEST_POWER_TARGET_DISCARD_VERSION, BLOCKER_PROTECTION_CONDITION_VERSION,
        CONTROLLED_ARTIFACT_TAP_EXILE_VERSION,
    }
    if not any(effect.get("op") == RESOLUTION_CONDITION_OPERATION and effect.get("schema_version") in bound_versions
               for effect in program.effects):
        return ()
    if (any(effect.get("schema_version") == BLOCKER_PROTECTION_CONDITION_VERSION for effect in program.effects)
            and (program.event, program.active_zone) != ("resolve", "stack")):
        raise ValueError("Blocking protection requires the complete resolving spell")
    dependencies = resolution_condition_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage, cost_schema=program.cost_schema,
    )
    if not dependencies:
        raise ValueError("Bound resolution condition lacks complete branch and target closure")
    return dependencies


def _bound_history_condition_dependencies(program):
    """A history count supplies a fact, not the conditional instruction or its result."""
    if not any(
        effect.get("op") == RESOLUTION_CONDITION_OPERATION
        and "schema_version" not in effect
        and isinstance(effect.get("condition"), Mapping)
        and "history_query" in effect["condition"]
        for effect in program.effects
    ):
        return ()
    required = resolution_condition_node_capabilities(
        effects=program.effects, target_schema=program.target_schema,
        mechanic_ids=program.coverage, cost_schema=program.cost_schema,
    )
    if RESOLUTION_CONDITION_CAPABILITY not in required:
        raise ValueError("A history-conditioned result must retain the complete resolution instruction")
    return required


def activated_life_threshold_transform_program_dependencies(program):
    """Reopen the exact ordered permanent activation behind a face-local slot."""
    if program.provenance.get("template_id") != "activated-life-threshold-source-transform-v1":
        return ()
    from ..resolution_conditions import life_threshold_source_transform_result_is_closed

    invalid = "A life-threshold source transform requires its original paid activation and full result"
    if (program.event, program.active_zone) != ("activate", "battlefield") or len(program.effects) != 2:
        raise ValueError(invalid)
    wrapper = program.effects[-1]
    condition, children = validate_resolution_condition_instruction(wrapper)
    if not life_threshold_source_transform_result_is_closed(condition, children, wrapper["mechanic_ids"]):
        raise ValueError(invalid)
    dependencies = resolution_condition_node_capabilities(
        effects=program.effects, target_schema=program.target_schema,
        mechanic_ids=program.coverage, cost_schema=program.cost_schema,
    )
    if not dependencies:
        raise ValueError(invalid)
    return dependencies


def bound_resolution_condition_runtime_dependencies(program):
    if required := activated_life_threshold_transform_program_dependencies(program):
        return required
    if required := _bound_history_condition_dependencies(program):
        return required
    if required := _removal_threshold_program_dependencies(program):
        return required
    for mod_name, resolver in _PROGRAM_DEPENDENCY_ROUTES:
        fn = resolver if mod_name is None else _lazy_attr(mod_name, resolver)
        if result := fn(program):
            return result
    return _versioned_resolution_program_dependencies(program)
