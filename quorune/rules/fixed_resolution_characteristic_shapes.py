from __future__ import annotations

"""Capability closure for fixed resolution-locked characteristic sets."""

from typing import Any, Iterable, Mapping, Sequence

from ..attachment_references import (
    ATTACHMENT_INFORMATION_CAPABILITY, AttachmentReferenceError, AttachmentReferenceKind, AttachmentReferenceSpec,
)
from .combat_keyword_share import (
    VERSION as COMBAT_KEYWORD_SHARE_VERSION,
    combat_keyword_share_program_dependencies, combat_keyword_share_result_dependencies,
)
from ..compiler.fixed_resolution_characteristic_queries import (
    ATTACKING_FLYERS, CONTROLLED_MODIFIED_ATTACKERS, OTHER_MODIFIED_ATTACKERS, SOURCE_ATTACK_SET,
    CONTROLLED_FLYING_CREATURES_QUERY, fixed_resolution_characteristic_query_is_closed,
)
from ..keyword_abilities import (
    FIXED_CHARACTERISTIC_KEYWORDS,
    FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES,
)
from ..object_predicate import ObjectQueryError, ObjectQuerySpec, object_query_capabilities
from ..replacement.immutable import thaw_value
from ..next_turn_effect import NEXT_TURN_EFFECT_CAPABILITY, split_next_turn_effect
from .same_name_creature_modifiers import (
    SAME_NAME_STAT_VERSION_FIELD, same_name_creature_stat_node_capabilities, same_name_creature_stat_runtime_dependencies,
)
from ..resolution_characteristic_model import (CHARACTERISTIC_OPERATION, TARGET_CARD_TYPE_ADDITION_VERSIONS,
    TARGET_CARD_TYPE_ADDITION_CAPABILITY, TARGET_CARD_TYPE_ADDITION_MECHANIC)


CONTROLLED_FLYING_STATS_CAPABILITY = "continuous.resolution.controlled_flying_fixed_stats"
FIXED_RESOLUTION_CHARACTERISTICS_CAPABILITY = (
    "continuous.resolution.fixed_characteristics_until_end_of_turn"
)


EQUIPPED_STAT_REFERENCE = AttachmentReferenceSpec(AttachmentReferenceKind.EQUIPPED, "permanent", schema_version=2)


def is_attached_characteristic_effect(effect) -> bool:
    reference = effect.get("card")
    if not isinstance(reference, Mapping) or reference.get("kind") != "source_attachment":
        return False
    op = effect.get("op")
    # Versioned characteristic results have their own independent shape owners.
    return op == "modify_stats_until_end_of_turn" or (
        op == "apply_source_characteristics_until_end_of_turn" and "schema_version" not in effect
    )


def is_equipped_stat_mode_effect(effect) -> bool:
    return (effect.get("op") == "modify_stats_until_end_of_turn"
            and is_attached_characteristic_effect(effect)
            and effect["card"].get("relation") == AttachmentReferenceKind.EQUIPPED.value)


def _closed_attached_stat_reference(value) -> bool:
    try:
        reference = AttachmentReferenceSpec.from_dict(value)
    except AttachmentReferenceError:
        return False
    return (reference.schema_version == 2 and reference.required_card_type == "permanent"
            and reference.relation in {AttachmentReferenceKind.ENCHANTED, AttachmentReferenceKind.EQUIPPED})


def fixed_attached_stat_node_capabilities(*, effects, target_schema, mechanic_ids) -> tuple[str, ...]:
    if target_schema is not None or len(effects) != 1 or "cr-611-continuous-effects" not in mechanic_ids:
        return ()
    effect = effects[0]
    if (not isinstance(effect, Mapping) or set(effect) != {"op", "card", "power", "toughness"}
            or effect.get("op") != "modify_stats_until_end_of_turn"
            or type(effect.get("power")) is not int or type(effect.get("toughness")) is not int
            or not (effect["power"] or effect["toughness"])):
        return ()
    if not _closed_attached_stat_reference(effect["card"]):
        return ()
    return (FIXED_RESOLUTION_CHARACTERISTICS_CAPABILITY, ATTACHMENT_INFORMATION_CAPABILITY)


def fixed_attached_characteristic_node_capabilities(*, effects, target_schema, mechanic_ids) -> tuple[str, ...]:
    if target_schema is not None or len(effects) != 1 or "cr-611-continuous-effects" not in mechanic_ids:
        return ()
    effect = effects[0]
    if not is_attached_characteristic_effect(effect):
        return ()
    if effect["op"] == "modify_stats_until_end_of_turn":
        return fixed_attached_stat_node_capabilities(effects=effects, target_schema=None, mechanic_ids=mechanic_ids)
    keywords = effect.get("keywords")
    if (not isinstance(keywords, (list, tuple)) or not 1 <= len(keywords) <= 2
            or any(type(keyword) is not str or keyword not in FIXED_CHARACTERISTIC_KEYWORDS for keyword in keywords)
            or len(set(keywords)) != len(keywords)):
        return ()
    try:
        reference = AttachmentReferenceSpec.from_dict(effect["card"])
    except AttachmentReferenceError:
        return ()
    if reference == AttachmentReferenceSpec(AttachmentReferenceKind.ENCHANTED, "permanent", schema_version=2):
        source_kind = "enchantment"
    elif (tuple(keywords) == ("Hexproof",)
          and reference == AttachmentReferenceSpec(AttachmentReferenceKind.EQUIPPED, "permanent", schema_version=2)):
        source_kind = "artifact"
    else:
        return ()
    from ..compiler.fixed_target_effect_sequences import FixedSourceCharacteristicsTemplate

    template = FixedSourceCharacteristicsTemplate(source_kind=source_kind, keywords=tuple(keywords))
    if thaw_value(effect) != {**template.effects[0], "card": thaw_value(effect["card"])}:
        return ()
    if type(effect["power"]) is not int or type(effect["toughness"]) is not int:
        return ()
    return tuple(sorted({FIXED_RESOLUTION_CHARACTERISTICS_CAPABILITY, ATTACHMENT_INFORMATION_CAPABILITY,
                         *(cap for keyword in keywords for cap in FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES[keyword])}))


EACH_COLOR_PROTECTION_FIELD = "protection_from_each_color"


def fixed_set_each_color_protection_is_closed(effect, query, *, controller):
    """Accept only a complete until-end-of-turn grant to the original controlled creature set."""
    return (
        set(effect) - {"_runtime_source"} == {
            "op", "predicate", "power", "toughness", "keywords", EACH_COLOR_PROTECTION_FIELD,
        }
        and effect[EACH_COLOR_PROTECTION_FIELD] is True
        and effect["op"] == "modify_all_matching_permanents_until_end_of_turn"
        and all(type(effect[key]) is int and effect[key] == 0 for key in ("power", "toughness"))
        and effect["predicate"] == query.to_dict()
        and query == ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), controller=controller)
    )


def fixed_resolution_characteristic_set_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Own one fixed or chosen resolution-locked public characteristic result."""
    from .attacking_target_ability_loss import FIELD as ATTACK_SUPPRESSION, node_dependencies as attack_suppression_deps
    from .other_attacker_power import DIRECT, node_dependencies as bonus_dependencies

    if any(DIRECT in effect for effect in effects):
        return bonus_dependencies(effects, target_schema, mechanic_ids)

    if any(ATTACK_SUPPRESSION in effect for effect in effects):
        return attack_suppression_deps(effects, target_schema, mechanic_ids)
    from .controller_hand_base_stats import FIELD as HAND_BASE_FIELD, node_dependencies as hand_base_dependencies

    if any(HAND_BASE_FIELD in effect for effect in effects):
        return hand_base_dependencies(effects, target_schema)
    if len(effects) == 1 and COMBAT_KEYWORD_SHARE_VERSION in effects[0]:
        return combat_keyword_share_result_dependencies(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        )

    from .attack_food_bonus import ATTACK_FOOD_STATS_VERSION_FIELD, attack_food_stats_node_capabilities
    from .source_subtype_progression import PROGRESSION_FIELD, progression_dependencies
    from .target_player_stat_untap import TARGET_PLAYER_STAT_UNTAP_VERSION, target_player_stat_untap_node_capabilities

    from .counter_snapshot_protection import FIELD, KEYWORDS, counter_snapshot_protection_query

    if len(effects) == 1 and FIELD in effects[0]:
        version = effects[0].get(FIELD)
        if target_schema is not None:
            return ()
        if version == 2:
            if "cr-611-continuous-effects" not in set(mechanic_ids):
                return ()
            try:
                query = counter_snapshot_protection_query(effects[0])
            except (TypeError, ValueError):
                return ()
            return (
                FIXED_RESOLUTION_CHARACTERISTICS_CAPABILITY,
                *object_query_capabilities(query),
                *(cap for keyword in KEYWORDS for cap in FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES[keyword]),
            )
        if not {"cr-611-continuous-effects", "cr-615-prevention-effects"} <= set(mechanic_ids):
            return ()
        try:
            query = counter_snapshot_protection_query(effects[0])
        except (TypeError, ValueError):
            return ()
        return (
            FIXED_RESOLUTION_CHARACTERISTICS_CAPABILITY, "damage.prevention.persistent_amount",
            *object_query_capabilities(query),
            *(cap for keyword in KEYWORDS for cap in FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES[keyword]),
        )
    if len(effects) == 1 and ATTACK_FOOD_STATS_VERSION_FIELD in effects[0]:
        return attack_food_stats_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        )
    if len(effects) == 1 and PROGRESSION_FIELD in effects[0]:
        try:
            return progression_dependencies(effects[0]) if target_schema is None else ()
        except (TypeError, ValueError, KeyError):
            return ()

    if len(effects) == 1 and TARGET_PLAYER_STAT_UNTAP_VERSION in effects[0]:
        return target_player_stat_untap_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        )
    if len(effects) == 1 and SAME_NAME_STAT_VERSION_FIELD in effects[0]:
        return same_name_creature_stat_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        )
    if len(effects)==1 and isinstance(effects[0],Mapping) and 'event_player_set_version' in effects[0]:
        from .event_player_modifiers import event_player_modifier_node_capabilities
        return event_player_modifier_node_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanic_ids)

    if len(effects) == 1 and isinstance(effects[0], Mapping) and effects[0].get("op") == "choose_creature_type":
        from ..resolution_characteristic_model import (
            CHOSEN_CREATURE_TYPE_MODIFIER_FIELD, CHOSEN_CREATURE_TYPE_RESULT_FIELD,
            ChosenCreatureTypeResult, chosen_creature_type_result_dependencies,
        )

        if {CHOSEN_CREATURE_TYPE_RESULT_FIELD, CHOSEN_CREATURE_TYPE_MODIFIER_FIELD} & effects[0].keys():
            try:
                if CHOSEN_CREATURE_TYPE_RESULT_FIELD in effects[0]:
                    result = ChosenCreatureTypeResult.from_effect(effects[0])
                    return result.capability_dependencies if thaw_value(target_schema) == result.target_schema else ()
                return chosen_creature_type_result_dependencies(effects[0]) if target_schema is None else ()
            except (TypeError, ValueError):
                return ()
        from .resolution_characteristic_shapes import temporary_creature_type_node_capabilities

        return temporary_creature_type_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        )

    if PAID_ATTACKING_FLYERS in mechanic_ids:
        return _paid_attacking_flyers_effect_dependencies(effects, target_schema, mechanic_ids)
    if SOURCE_ATTACK_SET in mechanic_ids:
        return source_attack_set_dependencies(effects, target_schema, mechanic_ids)
    return _ordinary_characteristic_set_dependencies(effects, mechanic_ids, target_schema)


def source_attack_set_dependencies(effects, target_schema, mechanics):
    """Pair an attacking snapshot with just its printed delta or keyword."""
    if target_schema is not None or len(effects) != 1 or "cr-611-continuous-effects" not in mechanics:
        return ()
    effect = thaw_value(effects[0])
    if (not isinstance(effect.get("predicate"), Mapping)
            or type(effect.get("power")) is not int or type(effect.get("toughness")) is not int):
        return ()
    try:
        query = ObjectQuerySpec.from_dict(effect.get("predicate"))
    except (ObjectQueryError, TypeError, ValueError):
        return ()
    if query == CONTROLLED_MODIFIED_ATTACKERS:
        keyword, bonus = "Double Strike", 0
    elif query == OTHER_MODIFIED_ATTACKERS:
        keyword, bonus = "Flying", 0
    elif query == ATTACKING_FLYERS:
        keyword, bonus = None, 1
    else:
        return ()
    expected = {"op": "modify_all_matching_permanents_until_end_of_turn", "predicate": query.to_dict(),
                "power": bonus, "toughness": bonus}
    required = {FIXED_RESOLUTION_CHARACTERISTICS_CAPABILITY, "state_query.permanent.public_state_predicate",
                "trigger.event.normalized_self_attack", "trigger.placement.apnap", *object_query_capabilities(query)}
    if keyword:
        if keyword.casefold() not in mechanics:
            return ()
        expected["keywords"] = [keyword]
        required.update(FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES[keyword])
    return tuple(sorted(required)) if effect == expected else ()


def _source_excluded_subtype_group(query):
    return query.exclude_ref == "$source.zone_object" and query.controller is None and bool(query.subtypes_all)


def _ordinary_characteristic_set_dependencies(effects, mechanic_ids, target_schema):
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if (
        "cr-611-continuous-effects" not in mechanics
        or len(effects) != 1
    ):
        return ()
    try:
        effect, next_turn = split_next_turn_effect(effects[0])
    except ValueError:
        return ()
    has_keywords = "keywords" in effect
    expected_fields = {"op", "predicate", "power", "toughness"}
    if has_keywords:
        expected_fields.add("keywords")
    each_color_protection = EACH_COLOR_PROTECTION_FIELD in effect
    if each_color_protection:
        expected_fields.add(EACH_COLOR_PROTECTION_FIELD)
    if (
        set(effect) != expected_fields
        or effect.get("op")
        != "modify_all_matching_permanents_until_end_of_turn"
        or type(effect.get("power")) is not int
        or type(effect.get("toughness")) is not int
        or not isinstance(effect.get("predicate"), Mapping)
    ):
        return ()
    try:
        query = ObjectQuerySpec.from_dict(effect["predicate"])
    except (ObjectQueryError, TypeError):
        return ()
    if dict(effect["predicate"]) != query.to_dict():
        return ()
    if each_color_protection and (
        next_turn or target_schema is not None or "protection" not in mechanics
        or not fixed_set_each_color_protection_is_closed(effect, query, controller="$controller")
    ):
        return ()
    if query == CONTROLLED_FLYING_CREATURES_QUERY:
        if target_schema is not None or has_keywords or next_turn or not (effect["power"] or effect["toughness"]):
            return ()
        return (CONTROLLED_FLYING_STATS_CAPABILITY, FIXED_RESOLUTION_CHARACTERISTICS_CAPABILITY)
    if _source_excluded_subtype_group(query):
        from ..creature_subtypes import canonical_creature_subtype

        if (target_schema is not None or has_keywords or next_turn or each_color_protection
                or not (effect["power"] or effect["toughness"]) or len(query.subtypes_all) != 1
                or canonical_creature_subtype(query.subtypes_all[0]) != query.subtypes_all[0]
                or query != ObjectQuerySpec(zones=("battlefield",), types_all=("creature",),
                                            subtypes_all=query.subtypes_all, exclude_ref="$source.zone_object")):
            return ()
        return tuple(sorted({FIXED_RESOLUTION_CHARACTERISTICS_CAPABILITY, *object_query_capabilities(query)}))
    if not fixed_resolution_characteristic_query_is_closed(query, target_schema=target_schema):
        return ()
    if has_keywords:
        raw_keywords = effect["keywords"]
        if (
            not isinstance(raw_keywords, list)
            or not raw_keywords
            or any(type(keyword) is not str for keyword in raw_keywords)
            or len(set(raw_keywords)) != len(raw_keywords)
            or any(
                keyword not in FIXED_CHARACTERISTIC_KEYWORDS
                for keyword in raw_keywords
            )
        ):
            return ()
        required_keyword_mechanics = {
            keyword.casefold() for keyword in raw_keywords
        }
        if (
            not required_keyword_mechanics.issubset(mechanics)
            or mechanics.intersection(
                {
                    "continuous.ability.fixed_query_keyword_grant",
                    "continuous.power_toughness.fixed_anthem",
                }
            )
        ):
            return ()
    dependencies = {FIXED_RESOLUTION_CHARACTERISTICS_CAPABILITY, *object_query_capabilities(query)}
    if each_color_protection:
        dependencies.add("protection.typed.debt")
    if next_turn:
        dependencies.add(NEXT_TURN_EFFECT_CAPABILITY)
    if query.state_predicate is not None:
        dependencies.add("state_query.permanent.public_state_predicate")
    if target_schema is not None:
        if "cr-115-targets" not in mechanics:
            return ()
        dependencies.add("target.revalidate_resolution")
    return tuple(sorted(dependencies))


def _runtime_stat_amount(value):
    from ..query_effect_amount_model import (
        CAST_X_AMOUNT_KIND, DECLARED_AMOUNT_CAPABILITY, PUBLIC_QUERY_AMOUNT_KIND,
        PUBLIC_QUERY_AMOUNT_CAPABILITY, CastXAmountSpec, PublicQueryAmountSpec,
    )
    from ..scalar_effect_amount_model import SCALAR_AMOUNT_KIND, SCALAR_AMOUNT_CAPABILITY, ScalarEffectAmountSpec

    if type(value) is int:
        return value, set()
    if not isinstance(value, Mapping):
        raise ValueError('Resolution-set stat amount requires an integer or typed quantity')
    kind = value.get('kind')
    if kind=='source_entry_x_amount':
        from ..entry_x_amount_model import EntryXAmountSpec,ENTRY_X_AMOUNT_CAPABILITY
        spec=EntryXAmountSpec.from_dict(value)
        required={ENTRY_X_AMOUNT_CAPABILITY,DECLARED_AMOUNT_CAPABILITY}
    elif kind == CAST_X_AMOUNT_KIND:
        spec = CastXAmountSpec.from_dict(value)
        required = {DECLARED_AMOUNT_CAPABILITY}
    elif kind == PUBLIC_QUERY_AMOUNT_KIND:
        spec = PublicQueryAmountSpec.from_dict(value)
        required = {PUBLIC_QUERY_AMOUNT_CAPABILITY}
    elif kind == SCALAR_AMOUNT_KIND:
        spec = ScalarEffectAmountSpec.from_dict(value)
        required = {SCALAR_AMOUNT_CAPABILITY}
    else:
        raise ValueError('Resolution-set stat amount has an unknown quantity kind')
    if getattr(spec, 'binding_id', None) is not None:
        required.add(DECLARED_AMOUNT_CAPABILITY)
    return 2 * spec.coefficient, required


def _chosen_type_temporary_modifier_runtime_dependencies(program):
    from ..resolution_characteristic_model import (
        CHOSEN_CREATURE_TYPE_MODIFIER_FIELD, CHOSEN_CREATURE_TYPE_RESULT_FIELD,
        ChosenCreatureTypeModifier, ChosenCreatureTypeResult,
    )
    from ..query_effect_amount_model import CastXAmountSpec
    from .effect_shape_walkers import nested_effects

    effects = (*program.effects, *program.handlers)
    from collections.abc import Mapping

    selected = ChosenCreatureTypeResult.CONTROLLED_CREATURE_POWER_INDESTRUCTIBLE
    marked = any(
        isinstance(effect.get(CHOSEN_CREATURE_TYPE_RESULT_FIELD), Mapping)
        and effect[CHOSEN_CREATURE_TYPE_RESULT_FIELD].get("result") == selected.value
        for effect in nested_effects(effects)
    )
    if marked:
        if (tuple(program.effects) != (selected.choice_effect(),) or program.handlers
                or (program.event, program.active_zone) != ("resolve", "stack")
                or program.event_condition is not None or program.target_schema is not None
                or program.cost_schema is not None):
            raise ValueError("Chosen-type power and indestructible require the complete untargeted spell")
        return selected.capability_dependencies
    if not any(CHOSEN_CREATURE_TYPE_MODIFIER_FIELD in child for child in nested_effects(effects)):
        return ()
    if (len(program.effects) != 1 or CHOSEN_CREATURE_TYPE_MODIFIER_FIELD not in program.effects[0]
            or program.target_schema is not None or program.cost_schema is not None or program.handlers):
        raise ValueError("A chosen-type modifier requires its single nontargeted resolution")
    result = ChosenCreatureTypeModifier.from_effect(program.effects[0])
    event = (program.event, program.active_zone)
    if event == ("resolve", "stack") and program.event_condition is None:
        return result.capability_dependencies
    if (event == ("permanent.turned_face_up", "battlefield") and not isinstance(result.amount, CastXAmountSpec)
            and program.event_condition == {"field": "card", "op": "eq", "value": "$source.ref"}):
        return result.capability_dependencies
    raise ValueError("A chosen-type modifier requires its spell or fixed source face-up authority")


def _targeted_chosen_type_result_runtime_dependencies(program):
    from ..resolution_characteristic_model import CHOSEN_CREATURE_TYPE_RESULT_FIELD, ChosenCreatureTypeResult
    from .effect_shape_walkers import nested_effects

    scope = ChosenCreatureTypeResult.TARGET_PLAYER_CREATURE_DRAW_AND_LOSS
    effects = (*program.effects, *program.handlers)
    if not any(isinstance(child.get(CHOSEN_CREATURE_TYPE_RESULT_FIELD), Mapping)
               and child[CHOSEN_CREATURE_TYPE_RESULT_FIELD].get("result") == scope.value
               for child in nested_effects(effects)):
        return ()
    if ((program.event, program.active_zone) != ("resolve", "stack") or program.event_condition is not None
            or len(program.effects) != 1 or thaw_value(program.target_schema) != scope.target_schema
            or program.handlers or program.cost_schema is not None
            or ChosenCreatureTypeResult.from_effect(program.effects[0]) is not scope):
        raise ValueError("The chosen-type draw and life loss require their one original target player")
    return scope.capability_dependencies


PAID_ATTACKING_FLYERS = "activated-attacking-flyers-pump"


def paid_attacking_flyers_dependencies(effects, target_schema, mechanics, cost_schema, active_zone):
    """One battlefield activation, one hybrid price, one resolution-time cohort."""
    from ..activation_mana_cost import fixed_complex_activation_mana_options
    from ..replacement.immutable import immutable_fingerprint

    if active_zone != "battlefield" or not isinstance(cost_schema, Mapping) or cost_schema.get("text") != "{2}{W/U}":
        return ()
    options = fixed_complex_activation_mana_options({"GENERIC": 2}, ("W/U",))
    # A modified catalog and descriptor must not introduce an extra cost.
    expected_cost = {
        "text": "{2}{W/U}",
        "mana": {**dict.fromkeys("WUBRGC", 0), "GENERIC": 2},
        "complex_symbols": [],
        "tap_source": False,
        "untap_source": False,
        "discard_source": False,
        "sacrifice_source": False,
        "exile_source": False,
        "life_payment": 0,
        "energy_payment": 0,
        "loyalty_delta": None,
        "source_counter_removal_cost": None,
        "choices": [],
        "uncompiled_costs": [],
        "mana_cost_options": [option.to_dict() for option in options],
    }
    if len(options) != 2 or immutable_fingerprint(cost_schema) != immutable_fingerprint(expected_cost):
        return ()
    return _paid_attacking_flyers_effect_dependencies(effects, target_schema, mechanics)


def _paid_attacking_flyers_effect_dependencies(effects, target_schema, mechanics):
    """Share the exact result shape with the ordinary effect-program promotion gate."""
    from ..replacement.immutable import immutable_fingerprint

    if (target_schema is not None or len(effects) != 1 or SOURCE_ATTACK_SET in mechanics
            or not {PAID_ATTACKING_FLYERS, "cr-611-continuous-effects"} <= set(mechanics)):
        return ()
    expected = {
        "op": "modify_all_matching_permanents_until_end_of_turn",
        "predicate": ATTACKING_FLYERS.to_dict(),
        "power": 1,
        "toughness": 1,
    }
    if immutable_fingerprint(effects[0]) != immutable_fingerprint(expected):
        return ()
    return (
        FIXED_RESOLUTION_CHARACTERISTICS_CAPABILITY,
        "state_query.permanent.public_state_predicate",
        "activation.mana_cost.fixed_complex",
    )


def _paid_attacking_flyers_runtime_dependencies(program):
    from ..compiler.activated_costs import activated_ability_cost
    from ..replacement.immutable import immutable_fingerprint
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    deps = paid_attacking_flyers_dependencies(
        program.effects, program.target_schema, program.coverage, program.cost_schema, program.active_zone,
    )
    if (not deps or program.event != "activate" or program.event_condition is not None
            or program.trigger_limit is not None or len(program.handlers) != 1):
        raise ValueError("The attacking flyers pump requires one untargeted battlefield activation")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    line = "{2}{W/U}: Attacking creatures with flying get +1/+1 until end of turn."
    if (ability.builtin_semantic_key != program.key or ability.oracle_line != line
            or ability.mana_ability or ability.tap_source
            or ability.untap_source or ability.sacrifice_source or ability.discard_source or ability.exile_source
            or ability.life_payment or ability.energy_payment or ability.loyalty_delta is not None
            or ability.choices or ability.activation_conditions or ability.activation_limit is not None
            or ability.sorcery_speed or ability.uncompiled_costs or ability.source_counter_removal_cost is not None
            or immutable_fingerprint(activated_ability_cost(ability)) != immutable_fingerprint(program.cost_schema)):
        raise ValueError("The original hybrid price and activation catalog must agree")
    return deps


def fixed_resolution_characteristics_runtime_dependencies(program):
    """Bind canonical public-set and attachment descriptors independently of declared owners."""
    from .attack_event_results import source_attack_counter_runtime_dependencies

    if attack_reward := source_attack_counter_runtime_dependencies(program):
        return attack_reward
    if PAID_ATTACKING_FLYERS in program.coverage:
        return _paid_attacking_flyers_runtime_dependencies(program)
    if SOURCE_ATTACK_SET in program.coverage:
        required = source_attack_set_dependencies(program.effects, program.target_schema, program.coverage)
        if (not required or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
                or (program.event, program.active_zone) != ("creature.attacks", "battlefield")
                or thaw_value(program.event_condition) != {"field": "card", "op": "eq", "value": "$source.ref"}):
            raise ValueError("The attacking set requires one untargeted self-attack trigger")
        return required

    from .attacking_target_ability_loss import program_dependencies as attack_suppression_dependencies

    if required := attack_suppression_dependencies(program):
        return required
    from .attacker_cadet import ACTIVATION_MECHANIC as CADET_HASTE, runtime_dependencies as cadet_dependencies
    from .entry_death_shrink import entry_death_shrink_program_dependencies
    from .experience_team_attack import experience_team_attack_program_dependencies
    from .controller_hand_base_stats import program_dependencies as hand_base_dependencies

    if hand_base := hand_base_dependencies(program):
        return hand_base

    if CADET_HASTE in program.coverage:
        return cadet_dependencies(program)
    if experience_team := experience_team_attack_program_dependencies(program):
        return experience_team

    if own_entry_shrink := entry_death_shrink_program_dependencies(program):
        return own_entry_shrink
    from .loyalty_land_animation import loyalty_land_animation_runtime_dependencies
    from .loyalty_creature_overwrite import loyalty_creature_overwrite_runtime_dependencies

    if required := loyalty_creature_overwrite_runtime_dependencies(program):
        return required
    if required := loyalty_land_animation_runtime_dependencies(program):
        return required
    if share := combat_keyword_share_program_dependencies(program):
        return share
    from .p2_sa_12 import entry_form_dependencies
    if required := entry_form_dependencies(program):
        return required
    from .source_subtype_progression import progression_program_dependencies
    if progression := progression_program_dependencies(program):
        return progression
    from .creature_subtype_set_results import creature_subtype_set_runtime_dependencies
    from .source_block_defender import source_block_defender_runtime_dependencies

    if source_block := source_block_defender_runtime_dependencies(program):
        return source_block
    if subtype_set := creature_subtype_set_runtime_dependencies(program):
        return subtype_set
    if chosen_type := _chosen_type_temporary_modifier_runtime_dependencies(program):
        return chosen_type
    if targeted_type := _targeted_chosen_type_result_runtime_dependencies(program):
        return targeted_type
    from .attack_food_bonus import attack_food_stats_program_dependencies
    from .other_attacker_power import dependencies as bonus_dependencies

    if bonus := bonus_dependencies(program):
        return bonus
    from .target_player_stat_untap import target_player_stat_untap_runtime_dependencies

    if attack_food := attack_food_stats_program_dependencies(program):
        return attack_food
    if target_player := target_player_stat_untap_runtime_dependencies(program):
        return target_player
    if same_name := same_name_creature_stat_runtime_dependencies(program):
        return same_name
    from .event_player_modifiers import event_player_modifier_program_dependencies
    event_player=event_player_modifier_program_dependencies(program)
    if event_player:return event_player
    from ..event_card_return import death_land_exile_runtime_dependencies
    if required := death_land_exile_runtime_dependencies(program):
        return required
    from .effect_shape_walkers import nested_effects
    from ..resolution_characteristic_model import (
        FIXED_SUBTYPE_BASE_CAPABILITY, TARGET_PLAYER_CREATURE_OVERWRITE_VERSION, is_fixed_subtype_base_instruction,
        NEXT_TURN_TARGET_LAND_ANIMATION_MECHANICS,
    )
    from .resolution_characteristic_shapes import (
        counted_land_animation_runtime_dependencies,
        is_target_creature_ability_loss,
        targeted_tap_then_ability_loss_capabilities,
        is_next_turn_target_land_animation,
        next_turn_land_animation_activation_capabilities,
    )

    if any(is_next_turn_target_land_animation(effect) for effect in nested_effects((program.effects, program.handlers))):
        from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

        owners = next_turn_land_animation_activation_capabilities(
            effects=program.effects, target_schema=program.target_schema,
            mechanic_ids=NEXT_TURN_TARGET_LAND_ANIMATION_MECHANICS,
            active_zone=program.active_zone, cost_schema=program.cost_schema,
        )
        if not owners or program.event != "activate" or len(program.handlers) != 1 or program.event_condition is not None:
            raise ValueError("Untap and next-turn land animation require the original +1 loyalty ability")
        ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
        if ability.mana_ability or ability.builtin_semantic_key != program.key or ability.loyalty_delta != 1:
            raise ValueError("Land animation must share its own activation catalog")
        return owners

    if counted_animation := counted_land_animation_runtime_dependencies(program):
        return counted_animation

    if any(is_target_creature_ability_loss(effect) for effect in nested_effects((program.effects, program.handlers))):
        owners = targeted_tap_then_ability_loss_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        )
        if (not owners or (program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
                or program.handlers or program.cost_schema is not None or program.event_condition is not None):
            raise ValueError("Tap and ability loss require their exact original self-entry trigger")
        return owners

    if any(effect.get("op") == CHARACTERISTIC_OPERATION
           and effect.get("schema_version") == TARGET_PLAYER_CREATURE_OVERWRITE_VERSION
           for effect in nested_effects((program.effects, program.handlers))):
        from .resolution_characteristic_shapes import fixed_resolution_characteristic_capabilities

        owners = fixed_resolution_characteristic_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        )
        if (not owners or (program.event, program.active_zone) != ("resolve", "stack")
                or not program.ability_id.startswith("spell:") or program.handlers or program.cost_schema is not None):
            raise ValueError("Player creature overwrite requires its original complete spell resolution")
        return owners

    if any(is_fixed_subtype_base_instruction(effect) for effect in nested_effects((program.effects, program.handlers))):
        from .resolution_characteristic_shapes import fixed_resolution_characteristic_capabilities

        owners = fixed_resolution_characteristic_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        )
        if FIXED_SUBTYPE_BASE_CAPABILITY not in owners:
            raise ValueError("Base stats and an added subtype require one complete untargeted creature cohort")
        return owners

    from ..target_land_type_model import (
        FIXED_TARGET_LAND_TYPE_VERSION, FIXED_TARGET_LAND_TYPE_MECHANIC,
        SOURCE_PRESENT_LAND_TYPE_CAPABILITY, SOURCE_EXIT_LAND_TYPE_CAPABILITY,
    )

    if any(effect.get("op") == CHARACTERISTIC_OPERATION
           and effect.get("schema_version") == FIXED_TARGET_LAND_TYPE_VERSION
           for effect in nested_effects((program.effects, program.handlers))):
        from .resolution_characteristic_shapes import fixed_resolution_characteristic_capabilities

        required = fixed_resolution_characteristic_capabilities(
            effects=program.effects, target_schema=program.target_schema,
            mechanic_ids=(FIXED_TARGET_LAND_TYPE_MECHANIC, "cr-611-continuous-effects", "cr-115-targets"),
        )
        if not required:
            raise ValueError("Basic land type setting requires a closed single target and duration")
        if (
            program.active_zone != "battlefield"
            and {SOURCE_PRESENT_LAND_TYPE_CAPABILITY, SOURCE_EXIT_LAND_TYPE_CAPABILITY}.intersection(required)
        ):
            raise ValueError("Source-duration land setting requires a battlefield source")
        return required
    return _fixed_characteristic_effect_dependencies(program)


def _fixed_characteristic_effect_dependencies(program):
    from ..compiler.program_composition import composed_spell_family_runtime_dependencies
    families=[]
    if any(is_attached_characteristic_effect(effect)
            or effect.get('op')=='modify_all_matching_permanents_until_end_of_turn' and 'predicate' in effect
            for effect in program.effects):
        families.append((FIXED_RESOLUTION_CHARACTERISTICS_CAPABILITY,'cr-611-continuous-effects'))
    if any(effect.get('op')==CHARACTERISTIC_OPERATION
            and effect.get('schema_version') in TARGET_CARD_TYPE_ADDITION_VERSIONS for effect in program.effects):
        families.append((TARGET_CARD_TYPE_ADDITION_CAPABILITY,TARGET_CARD_TYPE_ADDITION_MECHANIC))
    composed_required=set()
    for capability,mechanic in families:
        composed=composed_spell_family_runtime_dependencies(program,capability=capability,mechanic=mechanic)
        if composed is None:break
        composed_required.update(composed)
    else:
        if families:return tuple(sorted(composed_required))
    required = set()
    for effect in program.effects:
        if effect.get("op") == CHARACTERISTIC_OPERATION and effect.get("schema_version") in TARGET_CARD_TYPE_ADDITION_VERSIONS:
            from .resolution_characteristic_shapes import fixed_resolution_characteristic_capabilities

            owners = fixed_resolution_characteristic_capabilities(
                effects=(effect,), target_schema=program.target_schema, mechanic_ids=program.coverage,
            )
            if not owners:
                raise ValueError("Target card type addition requires closed target and duration authority")
            required.update(owners)
            continue
        if is_attached_characteristic_effect(effect):
            projected = effect
            if is_equipped_stat_mode_effect(effect) and isinstance(effect.get("power"), Mapping):
                from ..activation_x import ANNOUNCED_ACTIVATION_X_CAPABILITY
                from ..query_effect_amount_model import CastXAmountSpec
                from ..compiler.declared_effect_amounts import DECLARED_EFFECT_AMOUNT_MECHANIC

                if ((program.event, program.active_zone) != ("activate", "battlefield")
                        or len(program.effects) != 1 or program.target_schema is not None
                        or len(program.handlers) != 1 or program.handlers[0].get("handler_id") != "activation.catalog.pinned.v1"
                        or program.event_condition is not None or not program.cost_schema
                        or type(program.cost_schema.get("announced_x_symbols")) is not int
                        or program.cost_schema["announced_x_symbols"] != 1
                        or DECLARED_EFFECT_AMOUNT_MECHANIC not in program.coverage
                        or CastXAmountSpec.from_dict(effect["power"]) != CastXAmountSpec()
                        or type(effect.get("toughness")) is not int or effect["toughness"] != 0):
                    raise ValueError("Equipped power requires the original activation and its announced X")
                power, amount_owners = _runtime_stat_amount(effect["power"])
                projected = {**effect, "power": power}
                required.update(amount_owners)
                required.add(ANNOUNCED_ACTIVATION_X_CAPABILITY)
            owners = fixed_attached_characteristic_node_capabilities(
                effects=(projected,), target_schema=program.target_schema, mechanic_ids=("cr-611-continuous-effects",),
            )
            if not owners:
                raise ValueError("Attached characteristics require a closed untargeted attachment reference")
            required.update(owners)
            continue
        if effect.get('op') != 'modify_all_matching_permanents_until_end_of_turn' or 'predicate' not in effect:
            continue
        projected = dict(effect)
        for stat in ('power', 'toughness'):
            projected[stat], amount_owners = _runtime_stat_amount(effect.get(stat))
            required.update(amount_owners)
        query=ObjectQuerySpec.from_dict(projected['predicate'])
        if _source_excluded_subtype_group(query) and (
            (program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or len(program.effects) != 1 or program.target_schema is not None or program.handlers
            or any(type(effect.get(stat)) is not int for stat in ("power", "toughness"))
        ):
            raise ValueError("Other subtype groups require a single fixed, untargeted source entry effect")
        if query == CONTROLLED_FLYING_CREATURES_QUERY and any(
            type(effect.get(stat)) is not int for stat in ("power", "toughness")
        ):
            raise ValueError("Flying stat modifiers require their fixed printed deltas")
        selection_schema=program.target_schema if query.controller=='$target.0' else None
        owners = fixed_resolution_characteristic_set_node_capabilities(
            effects=(projected,), target_schema=selection_schema, mechanic_ids=program.coverage,
        )
        if not owners:
            raise ValueError('Resolution-set descriptor lacks complete selection and result closure')
        required.update(owners)
        required.update(cap for keyword in projected.get('keywords', ())
                        for cap in FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES[keyword])
    return tuple(sorted(required))


__all__ = [
    "FIXED_RESOLUTION_CHARACTERISTICS_CAPABILITY",
    "fixed_attached_stat_node_capabilities",
    "fixed_resolution_characteristic_set_node_capabilities",
    "fixed_resolution_characteristics_runtime_dependencies",
    "source_attack_set_dependencies",
]
