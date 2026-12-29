from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import marshal
from operator import attrgetter, is_, itemgetter
import sys
import threading
from ..rules.effect_shape_walkers import decoded_effect_shapes
from .descriptor_requirements import descriptor_requirement_snapshot
from ..rules.activation.restriction_requirements import activation_restriction_runtime_dependencies
from typing import Any, Mapping

"""Descriptor-owned runtime requirements beyond registered operation minima."""

from .cost_runtime_requirements import _cost_metric_runtime_requirements

from ..object_predicate import object_query_capabilities
from ..next_turn_effect import next_turn_effect_dependencies
from ..adventure import ADVENTURE_CAPABILITY,ADVENTURE_COVERAGE
from ..cast_face_offers import OMEN_COVERAGE
from ..omen import OMEN_CAPABILITY
from ..rules.casting_additional_cost_groups import dynamic_additional_cast_cost_dependencies
from ..rules.fixed_homogeneous_target_set_capability_shapes import announced_target_runtime_dependencies
from ..rules.resolution_condition_shapes import bound_resolution_condition_runtime_dependencies
from ..rules.target_hand_count_shapes import target_hand_count_runtime_dependencies
from ..rules.temporary_keyword_removal import temporary_keyword_removal_runtime_dependencies
from ..rules.increment_condition import increment_runtime_dependencies, paid_cast_power_runtime_dependencies
from ..targeted_spell_costs import self_target_reduction_runtime_dependencies
from ..rules.target_characteristic_sets import characteristic_set_runtime_dependencies
from ..multikicker_result_amounts import multikicker_amount_runtime_dependencies
from ..mana_spent_amounts import mana_color_amount_runtime_dependencies
from ..rules.selected_counter_costs import selected_counter_runtime_dependencies
from ..rules.activation.source_counter_choices import any_source_counter_runtime_dependencies
from ..activation_mana_cost import activation_mana_option_runtime_dependencies
from ..rules.source_keyword_choice_shapes import source_keyword_choice_runtime_dependencies
from ..rules.source_protection_choice_shapes import source_protection_choice_runtime_dependencies
from ..rules.source_fixed_protection_shapes import source_fixed_protection_runtime_dependencies
from ..rules.reconfigure import reconfigure_runtime_dependencies
from ..rules.paid_color_entry import paid_color_entry_runtime_dependencies
from ..rules.paid_mana_resolution import paid_mana_resolution_dependencies
from ..rules.provoke_shapes import provoke_program_runtime_dependencies
from ..qualified_hexproof import qualified_hexproof_runtime_dependencies
from ..protection_attachment_exceptions import attached_protection_runtime_dependencies
from ..query_effect_amount_model import cast_x_runtime_dependencies
from ..rules.fixed_resolution_characteristic_shapes import fixed_resolution_characteristics_runtime_dependencies
from ..rules.linked_exile_return_shapes import linked_ability_exile_runtime_dependencies
from ..rules.resolution_characteristic_shapes import fixed_target_color_runtime_dependencies, temporary_creature_type_runtime_dependencies
from ..rules.closed_effect_program_shapes import closed_effect_program_runtime_dependencies
from ..rules.random_graveyard_returns import random_graveyard_return_runtime_dependencies
from ..rules.temporary_cast_restrictions import temporary_cast_runtime_dependencies
from ..rules.keyword_runtime_requirements import keyword_runtime_dependencies
from ..rules.fixed_blocker_restriction_shapes import fixed_blocker_runtime_dependencies
from ..rules.source_block_pairs import source_block_pair_runtime_dependencies
from ..rules.nonmana_buyback_costs import nonmana_buyback_runtime_dependencies
from ..rules.token_prowess_requirements import token_prowess_runtime_dependencies
from ..emblem_program_model import compiled_emblem_runtime_dependencies
from ..rules.city_blessing_shapes import city_activation_runtime_dependencies
from ..rules.graveyard_cast_costs import paid_graveyard_runtime_dependencies


from .descriptor_requirements import typed_result_amount_runtime_dependencies as typed_result_amount_runtime_dependencies
from .typed_amount_requirements import _typed_amount_value_runtime_requirements
from .event_subscription_requirements import _normalized_event_condition_requirements
from .zone_result_runtime_requirements import (
    _zone_move_runtime_requirements, collect_additional_zone_runtime_requirements, stack_spell_target_counter_runtime_dependencies,
    is_closed_target_death_return_program, target_death_return_runtime_dependencies,
)



from .runtime_requirements_lazy import _LAZY_MODULE_SPECS, load_lazy_module_aliases
from .runtime_requirements_event_resolvers import (
    collect_affected_player_choice_requirements,
    collect_event_query_requirements,
    collect_source_event_requirements,
    collect_target_shape_requirements,
    reflexive_and_cast_event_queries,
    scheduled_and_day_night_dependencies,
)
from .runtime_requirements_domain_resolvers import (
    collect_action_permission_requirements,
    collect_battlefield_requirements,
    collect_characteristic_quantity_requirements,
    collect_declaration_rule_requirements,
    collect_dynamic_reference_requirements,
    collect_fixed_damage_value_requirements,
    collect_player_quantity_requirements,
    collect_temporary_player_rule_requirements,
    collect_turn_damage_value_requirements,
    collect_value_requirements,
)


_MODS_LOADED = False
globals().update((alias, None) for alias, _ in _LAZY_MODULE_SPECS)


def _load_lazy_modules() -> None:
    global _MODS_LOADED
    if _MODS_LOADED:
        return
    load_lazy_module_aliases(globals())
    _MODS_LOADED = True

def nonmana_equip_runtime_dependencies(program):
    if not _MODS_LOADED:
        _load_lazy_modules()
    _mods = globals()
    if program.event != 'activate' or _mods["_m2_semantic_runtime_activated_abilities"].is_structural_activated_ability_catalog_program(program):return ()
    required = set()
    for ability in _mods["_m2_semantic_runtime_activated_abilities"].activated_abilities_from_descriptors(program.handlers):
        if ability.builtin_semantic_key != 'builtin:equip':continue
        required.update(('attachment.action.fixed_source', 'target.revalidate_resolution'))
        if (
            ability.life_payment or ability.energy_payment or ability.choices
            or ability.source_counter_removal_cost is not None
        ):
            required.add(_mods["_m2_rules_attachment_actions"].FIXED_NONMANA_EQUIP_CAPABILITY)
        else:
            restricted = (ability.activation_limit is not None or ability.target_schema is not None
                and set(ability.target_schema) - {'zones', 'categories', 'controller', 'creature', 'count'})
            required.add(_mods["_m2_rules_attachment_actions"].FIXED_RESTRICTED_EQUIP_CAPABILITY if restricted else 'attachment.equip.fixed_mana')
    return tuple(sorted(required))


def _affected_player_choice_runtime_requirements(program):
    if not _MODS_LOADED:
        _load_lazy_modules()
    return collect_affected_player_choice_requirements(program, globals())


def _target_shape_runtime_requirements(program, required, blockers):
    if not _MODS_LOADED:
        _load_lazy_modules()
    return collect_target_shape_requirements(program, required, blockers, globals())


def _scheduled_and_day_night_runtime_dependencies(program):
    if not _MODS_LOADED:
        _load_lazy_modules()
    return scheduled_and_day_night_dependencies(program, globals())


def _source_event_runtime_requirements(program, required, blockers):
    if not _MODS_LOADED:
        _load_lazy_modules()
    return collect_source_event_requirements(program, required, blockers, globals())


def _reflexive_and_cast_event_queries(program):
    if not _MODS_LOADED:
        _load_lazy_modules()
    return reflexive_and_cast_event_queries(program, globals())


def _event_query_runtime_requirements(program):
    """Infer descriptor-owned subscriptions and normalized event queries."""
    if not _MODS_LOADED:
        _load_lazy_modules()
    return collect_event_query_requirements(program, globals())


def _intrinsic_spell_face_dependencies(coverage):
    return {capability for marker, capability in (
        (ADVENTURE_COVERAGE, ADVENTURE_CAPABILITY), (OMEN_COVERAGE, OMEN_CAPABILITY),
    ) if marker in coverage}


def _characteristic_quantity_runtime_requirements(program, values):
    if not _MODS_LOADED:
        _load_lazy_modules()
    return collect_characteristic_quantity_requirements(program, values, globals())


def _fixed_damage_value_runtime_requirements(program, required, blockers):
    """Check the runtime owners for fixed and announced damage results."""
    if not _MODS_LOADED:
        _load_lazy_modules()
    return collect_fixed_damage_value_requirements(program, required, blockers, globals())


def _turn_damage_value_requirements(program, required, blockers):
    if not _MODS_LOADED:
        _load_lazy_modules()
    return collect_turn_damage_value_requirements(program, required, blockers, globals())


def _value_runtime_requirements(program):
    """Infer the existing minima for typed values and their public predicates."""
    if not _MODS_LOADED:
        _load_lazy_modules()
    return collect_value_requirements(program, globals())


def _attached_subtype_otherwise_runtime_dependencies(program):
    if not _MODS_LOADED:
        _load_lazy_modules()
    _mods = globals()

    if program.provenance.get("template_id") != _mods["_m2_bound_declaration_model"].ATTACHED_SUBTYPE_OTHERWISE_TEMPLATE:
        return ()

    if ((program.event, program.active_zone) != ("characteristics.evaluate", "battlefield")
            or len(program.handlers) != 2 or program.target_schema is not None or program.cost_schema is not None):
        raise ValueError("Complementary attached branches need both original static components")
    stats, restraint = program.handlers
    node = _mods["_m2_semantic_runtime_conditional_continuous"].FixedPublicStateCharacteristicsHandler().validate(stats)
    if (node.target_kind != "attached" or node.subject_types_all != ("creature",)
            or node.abilities or node.fragments or not (node.power or node.toughness)):
        raise ValueError("A positive attached subtype supplies a fixed stat modifier")
    expected = _mods["_m2_bound_declaration_model"].attached_subtype_otherwise_restrictions(node.source_condition)
    fragment = restraint.get("fragment", {})
    if (restraint.get("handler_id") != _mods["_m2_bound_declaration_model"].BOUND_DECLARATION_HANDLER
            or fragment.get("kind") != "bound_static_declaration_rules"
            or _mods["_m2_bound_declaration_model"].BoundStaticDeclarationRulesSpec.from_dict(fragment.get("value")) != expected):
        raise ValueError("The negative branch must prohibit attack and block on the complementary attached creature")
    return tuple(sorted({"continuous.attached.fixed_characteristics", *expected.required_capabilities()}))


def _fixed_keywords_and_color_protection_runtime_dependencies(program):
    if not _MODS_LOADED:
        _load_lazy_modules()
    _mods = globals()

    if program.provenance.get("template_id") != _mods["_m2_compiler_attached_ability_templates"].FIXED_KEYWORDS_AND_COLOR_PROTECTION_TEMPLATE:
        return ()
    if ((program.event, program.active_zone) != ("characteristics.evaluate", "battlefield")
            or len(program.handlers) != 2 or program.target_schema is not None or program.cost_schema is not None):
        raise ValueError("Fixed keywords and color protection require both original static grants")
    ordinary, protected = program.handlers
    if (ordinary.get("handler_id") != "continuous.ability.fixed-query-keyword-grant.v1"
            or protected.get("handler_id") != "continuous.ability.fixed-query-protection-grant.v2"
            or ordinary.get("condition") != protected.get("condition")):
        raise ValueError("Fixed keywords and color protection must govern the same current recipients")
    return ("continuous.ability.fixed_query_keyword_grant", "protection.typed.debt")


def _turn_source_enchantment_creature_keywords_runtime_dependencies(program):
    if not _MODS_LOADED:
        _load_lazy_modules()
    _mods = globals()

    if program.provenance.get("template_id") != _mods["_m2_compiler_conditional_granted_ability_templates"].TURN_SOURCE_ENCHANTMENT_CREATURE_KEYWORDS_TEMPLATE:
        return ()

    if ((program.event, program.active_zone) != ("characteristics.evaluate", "battlefield")
            or len(program.handlers) != 2 or program.target_schema is not None
            or program.cost_schema is not None or program.effects
            or any("recipient" in item for item in program.handlers)):
        raise ValueError("Conditional source and enchantment-creature grants require both original static branches")
    handler = _mods["_m2_semantic_runtime_conditional_continuous"].ConditionalTypedKeywordHandler()
    source, others = (handler.validate(item) for item in program.handlers)
    controller_turn = _mods["_m2_continuous_conditions"].FixedPublicStateConditionSpec(_mods["_m2_continuous_conditions"].FixedPublicStateConditionKind.CONTROLLER_TURN)
    if (source.source_condition != controller_turn or others.source_condition != controller_turn
            or source.target_kind != "source" or others.target_kind != "fixed_query"
            or others.target_controller != "source_controller" or not others.exclude_source
            or others.predicate != _mods["_m2_object_predicate"].ObjectQuerySpec(zones=("battlefield",), types_all=("creature", "enchantment"))):
        raise ValueError("The current controller turn grant requires disjoint source and enchantment-creature recipients")
    if (source.power or source.toughness or others.power or others.toughness
            or source.abilities != others.abilities or source.fragments != others.fragments):
        raise ValueError("Conditional source and enchantment creatures require the same complete typed keyword list")
    return handler.capability_dependencies


def _controller_player_and_permanent_hexproof_runtime_dependencies(program):
    if not _MODS_LOADED:
        _load_lazy_modules()
    _mods = globals()

    template = program.provenance.get("template_id")
    if template not in {_mods["_m2_compiler_player_target_protection_nodes"].PLAYER_HUMAN_HEXPROOF_TEMPLATE, _mods["_m2_compiler_player_target_protection_nodes"].PLAYER_PLANESWALKER_CREATURE_HEXPROOF_TEMPLATE}:
        return ()

    battlefield = ("battlefield",)
    if template == _mods["_m2_compiler_player_target_protection_nodes"].PLAYER_HUMAN_HEXPROOF_TEMPLATE:
        expected = ((_mods["_m2_object_predicate"].ObjectQuerySpec(zones=battlefield, subtypes_all=("human",)), False),)
    else:
        expected = (
            (_mods["_m2_object_predicate"].ObjectQuerySpec(zones=battlefield, types_all=("planeswalker",)), False),
            (_mods["_m2_object_predicate"].ObjectQuerySpec(zones=battlefield, types_all=("creature",)), True),
        )
    if ((program.event, program.active_zone) != ("characteristics.evaluate", "battlefield")
            or len(program.handlers) != len(expected) + 1 or program.target_schema is not None
            or program.cost_schema is not None or program.effects):
        raise ValueError("Compound Hexproof requires a player grant and every original permanent grant")
    player, *permanents = program.handlers
    player_handler = _mods["_m2_semantic_runtime_player_target_protection"].PlayerTargetProtectionHandler()
    if player_handler.validate(player) != "hexproof":
        raise ValueError("Compound Hexproof requires player Hexproof")
    permanent_handler = _mods["_m2_semantic_runtime_continuous_components"].FixedQueryKeywordGrantHandler()
    for item, (predicate, exclude_source) in zip(permanents, expected):
        node = permanent_handler.validate(item)
        if (node.target_controller != "source_controller" or node.predicate != predicate
                or node.exclude_source != exclude_source or node.abilities != ("Hexproof",) or node.fragments):
            raise ValueError("Compound Hexproof requires the original controlled permanent queries and source exclusion")
    return (*player_handler.capability_dependencies, *permanent_handler.capability_dependencies,
            "target.protection.hexproof_permanent")


def _controller_turn_player_and_source_hexproof_runtime_dependencies(program):
    if not _MODS_LOADED:
        _load_lazy_modules()
    _mods = globals()

    if program.provenance.get("template_id") != _mods["_m2_compiler_player_target_protection_nodes"].TURN_PLAYER_AND_SOURCE_HEXPROOF_TEMPLATE:
        return ()

    if ((program.event, program.active_zone) != ("characteristics.evaluate", "battlefield")
            or len(program.handlers) != 2 or program.target_schema is not None
            or program.cost_schema is not None or program.effects or "recipient" in program.handlers[1]):
        raise ValueError("Turn-scoped Hexproof requires both player and source grants")
    player, source = program.handlers
    player_handler = _mods["_m2_semantic_runtime_player_target_protection"].ControllerTurnPlayerHexproofHandler()
    player_handler.validate(player)
    node = _mods["_m2_semantic_runtime_conditional_continuous"].FixedPublicStateCharacteristicsHandler().validate(source)
    if (node.source_condition != _mods["_m2_semantic_runtime_player_target_protection"].CONTROLLER_TURN_PLAYER_HEXPROOF_CONDITION
            or node.target_kind != "source" or node.abilities != ("Hexproof",)
            or node.power or node.toughness or node.fragments):
        raise ValueError("Turn-scoped Hexproof requires the same current controller turn on the source")
    return (*player_handler.capability_dependencies, "target.protection.hexproof_permanent")


def _declaration_rule_runtime_requirements(program, required, blockers):
    """Aggregate independent declaration owners without changing their diagnostics."""
    if not _MODS_LOADED:
        _load_lazy_modules()
    return collect_declaration_rule_requirements(program, required, blockers, globals())


def _dynamic_reference_runtime_requirements(program):
    """Gather announced targets, live dealer references and public query minima."""
    if not _MODS_LOADED:
        _load_lazy_modules()
    return collect_dynamic_reference_requirements(program, globals())


def _player_quantity_runtime_requirements(program, required, blockers):
    if not _MODS_LOADED:
        _load_lazy_modules()
    return collect_player_quantity_requirements(program, required, blockers, globals())


def _temporary_player_rule_requirements(program, required, blockers):
    if not _MODS_LOADED:
        _load_lazy_modules()
    return collect_temporary_player_rule_requirements(program, required, blockers, globals())


def _action_permission_runtime_requirements(program, required, blockers):
    if not _MODS_LOADED:
        _load_lazy_modules()
    return collect_action_permission_requirements(program, required, blockers, globals())


def _battlefield_runtime_requirements(program, required, blockers):
    if not _MODS_LOADED:
        _load_lazy_modules()
    return collect_battlefield_requirements(program, required, blockers, globals())


_deck_requirement_cache: ContextVar[
    dict[bytes, tuple[frozenset[str], frozenset[str]]] | None
] = ContextVar("deck_requirement_cache", default=None)
_snapshot_l2_valid: ContextVar[bool | None] = ContextVar("snapshot_l2_valid", default=None)
_SEMANTIC_PROGRAM_TYPE = None
_SEMANTIC_PROGRAM_KEY_VALUES = None
_DESCRIPTOR_REQUIREMENTS_MOD = None

_PERSISTENT_REQUIREMENT_CACHE_MAX = 4096
_PERSISTENT_REQUIREMENT_CACHE: OrderedDict[bytes, tuple[frozenset[str], frozenset[str]]] = OrderedDict()
_PERSISTENT_REQUIREMENT_LOCK = threading.Lock()
_PERSISTENT_REQUIREMENT_HITS = 0
_PERSISTENT_REQUIREMENT_MISSES = 0
_PERSISTENT_REQUIREMENT_BYPASSES = 0

_L2_GUARD_STATE: tuple[
    Any,
    tuple[Any, ...],
    Any,
    tuple[Any, ...],
    tuple[tuple[dict[str, Any], Any, tuple[Any, ...]], ...],
    tuple[tuple[dict[str, Any], str, Any], ...],
] | None = None

_L2_IGNORED_GLOBAL_NAMES = frozenset({
    "_deck_requirement_cache",
    "_snapshot_l2_valid",
    "_SEMANTIC_PROGRAM_TYPE",
    "_SEMANTIC_PROGRAM_KEY_VALUES",
    "_DESCRIPTOR_REQUIREMENTS_MOD",
    "_PERSISTENT_REQUIREMENT_CACHE_MAX",
    "_PERSISTENT_REQUIREMENT_CACHE",
    "_PERSISTENT_REQUIREMENT_LOCK",
    "_PERSISTENT_REQUIREMENT_HITS",
    "_PERSISTENT_REQUIREMENT_MISSES",
    "_PERSISTENT_REQUIREMENT_BYPASSES",
    "_L2_GUARD_STATE",
    "_L2_IGNORED_GLOBAL_NAMES",
    "_L2_IGNORED_ATTR_PREFIXES",
    "_L2_EXTRA_MODULE_NAMES",
    "_STOCK_COLLECT_DYNAMIC",
    "_STOCK_COLLECT_DYNAMIC_CODE",
    "_STOCK_PROGRAM_DYNAMIC",
    "_STOCK_PROGRAM_DYNAMIC_CODE",
})
_L2_IGNORED_ATTR_PREFIXES = (
    "_PERSISTENT_",
    "_TRUST_CLOSURE_",
    "_L2_",
    "_CACHE",
    "_deck_",
    "_snapshot_",
    "_DECODED_SHAPES",
    "_DESCRIPTOR_CACHE",
)
_L2_EXTRA_MODULE_NAMES = frozenset({
    # The event resolver imports this occurrence predicate's owner lazily.
    "quorune.rules.tribal_combat_hit_triggers",
    # Zone requirements import these owners inside their resolvers. Seed
    # discovery alone cannot see a replaced payment or target validator.
    "quorune.rules.graveyard_card_targets",
    "quorune.rules.source_excluding_graveyard_returns",
    "quorune.object_predicate",
    "quorune.next_turn_effect",
    "quorune.adventure",
    "quorune.cast_face_offers",
    "quorune.omen",
    "quorune.targeted_spell_costs",
    "quorune.multikicker_result_amounts",
    "quorune.mana_spent_amounts",
    "quorune.activation_mana_cost",
    "quorune.protection_attachment_exceptions",
    "quorune.qualified_hexproof",
    "quorune.query_effect_amount_model",
    "quorune.emblem_program_model",
    "quorune.compiler.attached_ability_templates",
    "quorune.compiler.conditional_granted_ability_templates",
    "quorune.compiler.player_target_protection_nodes",
})


def _get_program_accessors():
    global _SEMANTIC_PROGRAM_TYPE, _SEMANTIC_PROGRAM_KEY_VALUES
    program_type = _SEMANTIC_PROGRAM_TYPE
    if program_type is None:
        from ..semantics import SemanticProgram

        program_type = SemanticProgram
        _SEMANTIC_PROGRAM_KEY_VALUES = attrgetter(*SemanticProgram.__slots__)
        _SEMANTIC_PROGRAM_TYPE = program_type
    return program_type, _SEMANTIC_PROGRAM_KEY_VALUES


def exact_choice_handler_type(effect, *, instructions=()):
    """Identify the choice contract from the instruction, independent of declared authority."""
    operation = effect.get("op")
    if operation in ("offer_optional_counter_placement", "connive", "offer_optional_effect"):
        from ..semantic_choices.registry import trigger_choice_factory

        if owner := trigger_choice_factory(effect, instructions=instructions):
            return owner
    if operation in ("offer_optional_effect", "offer_creature_sacrifice_return_monarch"):
        from ..semantic_choices.registry import linked_choice_handler_type

        return linked_choice_handler_type(effect)
    if operation == "offer_one_concealed_linked_spell":
        from ..semantic_choices.hideaway_play import ConcealedSpellChoiceHandler

        return ConcealedSpellChoiceHandler
    if operation == "choose_fixed_attacking_token_destinations":
        from ..rules.attacking_entry_copy import TEMPORARY_COPY_VERSION

        version = effect.get("token_entry_version")
        if type(version) is int and version == TEMPORARY_COPY_VERSION:
            from ..semantic_choices.fixed_attacking_tokens import FixedAttackingTokenDestinationHandler

            return FixedAttackingTokenDestinationHandler
    if operation == "grant_saga_creature_cohort":
        version = effect.get("schema_version")
        if type(version) is int and version == 2:
            from ..rules.saga_chapter_grants import SagaCreatureCohortHandler

            return SagaCreatureCohortHandler
    if operation == "p2_b4_60_ruhan_of_the_fomori" and effect.get("p2_b4_60_version") == 1:
        from ..semantic_choices.static_control_ray_ruhan_choices import RuhanOfTheFomoriChoiceHandler

        return RuhanOfTheFomoriChoiceHandler
    return None


def needs_live_choice_binding(effect, *, instructions=()) -> bool:
    """Recheck choice owners whose registrations are outside the program digest."""
    if not isinstance(effect, Mapping):
        return False
    operation = effect.get("op")
    if exact_choice_handler_type(effect, instructions=instructions) is not None:
        return True
    if operation in ("choose_creature_mana_parity_exile", "cast_paid_attack_graveyard_spell"):
        return True
    if operation == "offer_optional_mana_payment":
        from ..rules.reflexive_payment_shapes import uses_attack_count_evasion_choice

        return uses_attack_count_evasion_choice(effect)
    if operation != "exile_all":
        return False
    from ..rules.exile_count_reveal import IMMEDIATE_FIELD

    return IMMEDIATE_FIELD in effect


def _program_digest(program) -> bytes | None:
    program_type, key_values = _get_program_accessors()
    if type(program) is not program_type:
        return None
    # Program slots do not include the current semantic choice handlers.
    if any(needs_live_choice_binding(effect, instructions=program.effects) for effect in program.effects):
        return None
    # SemanticProgram is mutable. Key every slot's complete current content
    # so even a changed nested result cannot use the earlier requirements.
    try:
        raw = marshal.dumps(key_values(program), 2)
    except (TypeError, ValueError):
        return None
    return hashlib.sha256(raw).digest()


def _descriptor_mods_loaded() -> bool:
    global _DESCRIPTOR_REQUIREMENTS_MOD
    mod = _DESCRIPTOR_REQUIREMENTS_MOD
    if mod is None:
        from . import descriptor_requirements as mod
        _DESCRIPTOR_REQUIREMENTS_MOD = mod
    return bool(getattr(mod, "_MODS_LOADED", False))


def _collect_seed_module_names(seed_modules) -> set[str]:
    names: set[str] = set()
    for mod in seed_modules:
        mod_dict = getattr(mod, "__dict__", None)
        if type(mod_dict) is not dict:
            continue
        for attr, val in tuple(mod_dict.items()):
            if attr.startswith("__") or attr.startswith(_L2_IGNORED_ATTR_PREFIXES):
                continue
            mod_name = getattr(val, "__name__", None)
            if type(val).__name__ == "module" and isinstance(mod_name, str) and mod_name.startswith("quorune."):
                names.add(mod_name)
                continue
            owner_name = getattr(val, "__module__", None)
            if isinstance(owner_name, str) and owner_name.startswith("quorune."):
                names.add(owner_name)
    return names


def _build_l2_guard_state():
    rr_globals = tuple(
        (k, v)
        for k, v in globals().items()
        if not k.startswith("__") and k not in _L2_IGNORED_GLOBAL_NAMES
    )
    this_name = __name__
    seed_modules = [sys.modules[this_name]]
    siblings = (
        "quorune.card_programs.descriptor_requirements",
        "quorune.card_programs.cost_runtime_requirements",
        "quorune.card_programs.typed_amount_requirements",
        "quorune.card_programs.event_subscription_requirements",
        "quorune.card_programs.zone_result_runtime_requirements",
        "quorune.card_programs.independent_seat_runtime_requirements",
        "quorune.card_programs.runtime_requirements_lazy",
        "quorune.card_programs.runtime_requirements_event_resolvers",
        "quorune.card_programs.runtime_requirements_domain_resolvers",
    )
    seed_modules.extend(sys.modules[name] for name in siblings if name in sys.modules)
    target_names = _collect_seed_module_names(seed_modules)
    target_names.update(name for name in siblings if name in sys.modules)
    target_names.update(_L2_EXTRA_MODULE_NAMES)
    target_names.discard(this_name)

    tracked_mods = []
    mod_attrs = []
    modules = sys.modules
    for name in sorted(target_names):
        mod = modules.get(name)
        if mod is None:
            continue
        tracked_mods.append((name, mod))
        mod_dict = getattr(mod, "__dict__", None)
        if type(mod_dict) is not dict:
            continue
        is_descriptor = name == "quorune.card_programs.descriptor_requirements"
        for attr, val in tuple(mod_dict.items()):
            if attr.startswith("__") or attr.startswith(_L2_IGNORED_ATTR_PREFIXES):
                continue
            if is_descriptor or callable(val) or type(val) in (bool, str, tuple, frozenset):
                mod_attrs.append((mod_dict, attr, val))
    g_keys = tuple(k for k, _ in rr_globals)
    g_vals = tuple(v for _, v in rr_globals)
    g_getter = itemgetter(*g_keys) if len(g_keys) >= 2 else None

    m_keys = tuple(k for k, _ in tracked_mods)
    m_vals = tuple(v for _, v in tracked_mods)
    m_getter = itemgetter(*m_keys) if len(m_keys) >= 2 else None

    by_dict: dict[int, tuple[dict[str, Any], list[str], list[Any]]] = {}
    for mod_dict, attr, val in mod_attrs:
        entry = by_dict.get(id(mod_dict))
        if entry is None:
            by_dict[id(mod_dict)] = (mod_dict, [attr], [val])
        else:
            entry[1].append(attr)
            entry[2].append(val)
    grouped_multi = []
    grouped_single = []
    for mod_dict, attrs, vals in by_dict.values():
        if len(attrs) == 1:
            grouped_single.append((mod_dict, attrs[0], vals[0]))
        else:
            grouped_multi.append((mod_dict, itemgetter(*attrs), tuple(vals)))
    return g_getter, g_vals, m_getter, m_vals, tuple(grouped_multi), tuple(grouped_single)


def _check_rr_globals_valid() -> bool:
    state = _L2_GUARD_STATE
    if state is None:
        return False
    if (
        _collect_dynamic_runtime_requirements is not _STOCK_COLLECT_DYNAMIC
        or getattr(_collect_dynamic_runtime_requirements, "__code__", None) is not _STOCK_COLLECT_DYNAMIC_CODE
    ):
        return False
    g_getter = state[0]
    if g_getter is None:
        return False
    try:
        return all(map(is_, g_getter(globals()), state[1]))
    except KeyError:
        return False


def _check_persistent_cache_valid_full() -> bool:
    state = _L2_GUARD_STATE
    if state is None:
        return False
    if not _check_rr_globals_valid():
        return False
    m_getter = state[2]
    try:
        if m_getter is not None and not all(map(is_, m_getter(sys.modules), state[3])):
            return False
        for mod_dict, getter, expected_vals in state[4]:
            if not all(map(is_, getter(mod_dict), expected_vals)):
                return False
        for mod_dict, attr, expected_val in state[5]:
            if mod_dict[attr] is not expected_val:
                return False
    except KeyError:
        return False
    return True


def _init_l2_guard_if_ready() -> bool:
    global _L2_GUARD_STATE
    if _L2_GUARD_STATE is not None:
        return _check_persistent_cache_valid_full()
    if not _MODS_LOADED or not _descriptor_mods_loaded():
        return False
    if (
        _collect_dynamic_runtime_requirements is not _STOCK_COLLECT_DYNAMIC
        or getattr(_collect_dynamic_runtime_requirements, "__code__", None) is not _STOCK_COLLECT_DYNAMIC_CODE
    ):
        return False
    _L2_GUARD_STATE = _build_l2_guard_state()
    return True


def persistent_requirements_cache_valid() -> bool:
    """Return True iff persistent requirement memoization matches live modules."""
    if _L2_GUARD_STATE is None:
        return False
    if _deck_requirement_cache.get() is not None:
        return _snapshot_l2_valid.get() is True and _check_rr_globals_valid()
    return _check_persistent_cache_valid_full()


def requirement_cache_stats() -> dict[str, int]:
    """Return a snapshot of persistent requirement cache counters."""
    with _PERSISTENT_REQUIREMENT_LOCK:
        size = len(_PERSISTENT_REQUIREMENT_CACHE)
    return {
        "hits": _PERSISTENT_REQUIREMENT_HITS,
        "misses": _PERSISTENT_REQUIREMENT_MISSES,
        "bypasses": _PERSISTENT_REQUIREMENT_BYPASSES,
        "size": size,
        "max_size": _PERSISTENT_REQUIREMENT_CACHE_MAX,
    }


def _l2_get(key: bytes) -> tuple[frozenset[str], frozenset[str]] | None:
    with _PERSISTENT_REQUIREMENT_LOCK:
        entry = _PERSISTENT_REQUIREMENT_CACHE.get(key)
        if entry is not None:
            _PERSISTENT_REQUIREMENT_CACHE.move_to_end(key)
        return entry


def _l2_put(key: bytes, value: tuple[frozenset[str], frozenset[str]]) -> None:
    with _PERSISTENT_REQUIREMENT_LOCK:
        _PERSISTENT_REQUIREMENT_CACHE[key] = value
        _PERSISTENT_REQUIREMENT_CACHE.move_to_end(key)
        while len(_PERSISTENT_REQUIREMENT_CACHE) > _PERSISTENT_REQUIREMENT_CACHE_MAX:
            _PERSISTENT_REQUIREMENT_CACHE.popitem(last=False)


@contextmanager
def deck_requirement_snapshot():
    """Reuse exact program requirements within one capability-pinned deck review."""
    l2_ok = _check_persistent_cache_valid_full() if _L2_GUARD_STATE is not None else None
    token = _deck_requirement_cache.set({})
    l2_token = _snapshot_l2_valid.set(l2_ok)
    try:
        yield
    finally:
        _snapshot_l2_valid.reset(l2_token)
        _deck_requirement_cache.reset(token)


def program_dynamic_runtime_requirements(program):
    global _PERSISTENT_REQUIREMENT_HITS, _PERSISTENT_REQUIREMENT_MISSES, _PERSISTENT_REQUIREMENT_BYPASSES
    cache = _deck_requirement_cache.get()
    is_stock_collect = (
        _collect_dynamic_runtime_requirements is _STOCK_COLLECT_DYNAMIC
        and getattr(_collect_dynamic_runtime_requirements, "__code__", None) is _STOCK_COLLECT_DYNAMIC_CODE
    )
    if cache is None and not is_stock_collect:
        _PERSISTENT_REQUIREMENT_BYPASSES += 1
        return _collect_dynamic_runtime_requirements(program)

    key = _program_digest(program)
    if key is None:
        return _collect_dynamic_runtime_requirements(program)

    if cache is not None:
        cached = cache.get(key)
        if cached is not None:
            required, blockers = cached
            return set(required), set(blockers)

    l2_ok = False
    if is_stock_collect:
        if cache is not None:
            snap_ok = _snapshot_l2_valid.get()
            if snap_ok is True:
                l2_ok = _check_rr_globals_valid()
            elif snap_ok is None and _L2_GUARD_STATE is not None:
                l2_ok = _check_persistent_cache_valid_full()
                _snapshot_l2_valid.set(l2_ok)
        else:
            l2_ok = _check_persistent_cache_valid_full() if _L2_GUARD_STATE is not None else False
        if l2_ok:
            l2_cached = _l2_get(key)
            if l2_cached is not None:
                _PERSISTENT_REQUIREMENT_HITS += 1
                if cache is not None and len(cache) < 4096:
                    cache[key] = l2_cached
                return set(l2_cached[0]), set(l2_cached[1])
        else:
            _PERSISTENT_REQUIREMENT_BYPASSES += 1
    else:
        _PERSISTENT_REQUIREMENT_BYPASSES += 1

    required, blockers = _collect_dynamic_runtime_requirements(program)
    frozen = (frozenset(required), frozenset(blockers))
    if cache is not None and len(cache) < 4096:
        cache[key] = frozen
    if is_stock_collect:
        if l2_ok:
            if _check_rr_globals_valid():
                _PERSISTENT_REQUIREMENT_MISSES += 1
                _l2_put(key, frozen)
        elif _L2_GUARD_STATE is None and _MODS_LOADED and _descriptor_mods_loaded():
            if _init_l2_guard_if_ready():
                if cache is not None:
                    _snapshot_l2_valid.set(True)
                _PERSISTENT_REQUIREMENT_MISSES += 1
                _l2_put(key, frozen)
    return set(frozen[0]), set(frozen[1])


def _paid_effect_runtime_requirements(program, required, blockers):
    if not _MODS_LOADED:
        _load_lazy_modules()
    _mods = globals()

    try:
        required.update(_mods["_m2_rules_linked_loyalty_emblem"].linked_loyalty_emblem_program_dependencies(program))
    except (ValueError, TypeError, KeyError) as exc:
        blockers.add(f"runtime_linked_loyalty_emblem:invalid:{exc}")

    try:required.update(_mods["_m2_rules_commander_entry_counter_riders"].program_dependencies(program))
    except (KeyError,TypeError,ValueError) as exc:blockers.add(f"runtime_commander_entry_counter_riders:invalid:{exc}")
    try:
        required.update(paid_mana_resolution_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_paid_mana_resolution:invalid:{exc}')
    try:
        required.update(paid_color_entry_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_paid_color_entry:invalid:{exc}')
    try:
        required.update(reconfigure_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_reconfigure:invalid:{exc}')


@decoded_effect_shapes()
@descriptor_requirement_snapshot()
def _collect_dynamic_runtime_requirements(program):
    if not _MODS_LOADED:
        _load_lazy_modules()
    _mods = globals()
    try:
        fused=_mods["_m2_rules_fuse_shapes"].fuse_runtime_requirements(program)
        if fused is not None and 'fused_spell_resolution' in program.coverage:return fused
    except (TypeError,ValueError) as exc:return {'casting.method.fuse'},{f'runtime_fuse:invalid:{exc}'}
    required,blockers=_event_query_runtime_requirements(program)
    collect_additional_zone_runtime_requirements(program, required, blockers)

    try:
        required.update(_mods["_m2_rules_variable_private_draw"].hand_program_dependencies(program))
    except (KeyError, TypeError, ValueError) as exc:
        blockers.add(f"runtime_hand_draw:invalid:{exc}")


    from ..rules.trigger_counter_sources import check_hand_and_counter_requirements
    check_hand_and_counter_requirements(program, required, blockers, (
        _mods["_m2_rules_cast_hand_refill"].program_dependencies, _mods["_m2_rules_matching_discard_counter"].program_dependencies,
        _mods["_m2_rules_controller_end_step_hand_refill"].program_dependencies,
        _mods["_m2_rules_controller_step_hand_refill"].UPKEEP_HAND_REFILL.program_dependencies, _mods["_m2_rules_resolved_land_name"].program_dependencies,
    ))
    _battlefield_runtime_requirements(program, required, blockers)
    try:required.update(_mods["_m2_rules_colored_hand_reveals"].colored_hand_reveal_program_dependencies(program))
    except (ValueError,TypeError,KeyError) as exc:blockers.add(f'runtime_colored_hand_reveal:invalid:{exc}')
    _player_quantity_runtime_requirements(program,required,blockers)
    try:required.update(_mods["_m2_rules_target_land_type"].target_land_type_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_target_land_type:invalid:{exc}')
    try:required.update(_mods["_m2_rules_graveyard_recycling"].graveyard_recycling_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_graveyard_recycling:invalid:{exc}')
    try:
        required.update(_mods["_m2_preparation"].preparation_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_source_preparation:invalid:{exc}")
    required.update(_intrinsic_spell_face_dependencies(program.coverage))
    value_requirements, value_blockers = _value_runtime_requirements(program)
    required.update(value_requirements)
    blockers.update(value_blockers)
    try:required.update(city_activation_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_city_activation:invalid:{exc}')
    try:required.update(paid_graveyard_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_paid_graveyard:invalid:{exc}')
    if fused is not None:
        required.update(fused[0]);blockers.update(fused[1])
    try:required.update(nonmana_equip_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_nonmana_equip:invalid:{exc}')
    try:required.update(token_prowess_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_token_prowess:invalid:{exc}')
    try:required.update(compiled_emblem_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_emblem_program:invalid:{exc}')
    try:required.update(nonmana_buyback_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_nonmana_buyback:invalid:{exc}')
    _declaration_rule_runtime_requirements(program, required, blockers)
    _mods["_m1_independent_seat_runtime_requirements"].independent_seat_runtime_requirements(program, required, blockers)

    _mods["_m2_rules_occurrence_object_results"].collect_occurrence_runtime_requirements(program, required, blockers)
    try:required.update(keyword_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_attached_keyword:invalid:{exc}')
    _temporary_player_rule_requirements(program, required, blockers)
    _action_permission_runtime_requirements(program, required, blockers)
    try:required.update(random_graveyard_return_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_random_graveyard_return:invalid:{exc}')
    _zone_move_runtime_requirements(program, required, blockers)
    try:required.update(closed_effect_program_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_closed_effect_program:invalid:{exc}')
    try:required.update(activation_restriction_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_boast:invalid:{exc}')
    try:
        required.update(attached_protection_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_attached_protection:invalid:{exc}')
    try:
        required.update(provoke_program_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_provoke:invalid:{exc}')
    return _cost_and_resolution_runtime_requirements(program, required, blockers)


def _cost_and_resolution_runtime_requirements(program, required, blockers):
    if not _MODS_LOADED:
        _load_lazy_modules()
    _mods = globals()

    from ..semantic_runtime.unearth import energy_unearth_program_dependencies

    try:
        required.update(energy_unearth_program_dependencies(program))
    except (KeyError, TypeError, ValueError) as exc:
        blockers.add(f"runtime_energy_unearth:invalid:{exc}")

    # An Emerge handler has a common envelope but its sacrifice quality
    # determines the minimum dependencies, even for stored programs.
    try:
        emerge = _mods["_m2_semantic_runtime_emerge"].emerge_program_spec(program)
        if emerge is not None:
            required.update(emerge.capabilities)
    except (KeyError, TypeError, ValueError) as exc:
        blockers.add(f"runtime_emerge:invalid:{exc}")

    try:
        required.update(_mods["_m2_rules_announced_artifact_copy"].paid_graveyard_copy_program_dependencies(program))
    except (ValueError, TypeError, KeyError) as exc:
        blockers.add(str(exc))
    _paid_effect_runtime_requirements(program, required, blockers)
    cost_required, cost_blockers = _cost_metric_runtime_requirements(program)
    required.update(cost_required)
    blockers.update(cost_blockers)
    try:
        required.update(source_fixed_protection_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_source_fixed_protection:invalid:{exc}')
    try:
        required.update(source_protection_choice_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_source_protection_choice:invalid:{exc}')

    try:
        required.update(_mods["_m2_rules_temporary_target_interaction_shapes"].land_count_sign_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_land_count_sign:invalid:{exc}")

    try:
        required.update(_mods["_m2_rules_temporary_target_interaction_shapes"].chosen_color_target_grants_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_chosen_color_target_grants:invalid:{exc}")
    try:
        required.update(_mods["_m2_rules_temporary_target_interaction_shapes"].chosen_card_type_protection_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_chosen_card_type_protection:invalid:{exc}")
    try:
        required.update(source_keyword_choice_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_source_keyword_choice:invalid:{exc}')
    try:
        required.update(activation_mana_option_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_activation_mana_options:invalid:{exc}')
    try:
        required.update(any_source_counter_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_any_source_counter_cost:invalid:{exc}')
    try:
        required.update(selected_counter_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_selected_counter_cost:invalid:{exc}')
    try:
        required.update(characteristic_set_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_target_characteristics:invalid:{exc}')
    try:
        required.update(mana_color_amount_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_spent_mana_color_amount:invalid:{exc}')
    try:
        required.update(multikicker_amount_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_multikicker_amount:invalid:{exc}')
    try:
        required.update(self_target_reduction_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_self_target_reduction:invalid:{exc}')
    reference_required, reference_blockers = _dynamic_reference_runtime_requirements(program)
    required.update(reference_required)
    blockers.update(reference_blockers)
    try:
        required.update(dynamic_additional_cast_cost_dependencies(program.cost_schema))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_cast_cost:invalid:{exc}')

    try:
        required.update(_mods["_m2_rules_opponent_caster_discard_payment"].caster_discard_payment_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_caster_discard_payment:invalid:{exc}")
    try:
        required.update(bound_resolution_condition_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_same_target_replacement:invalid:{exc}')
    try:
        required.update(temporary_keyword_removal_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_temporary_keyword_removal:invalid:{exc}')
    try:
        required.update(increment_runtime_dependencies(program))
        required.update(paid_cast_power_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_increment:invalid:{exc}')
    return required,blockers


_STOCK_COLLECT_DYNAMIC = _collect_dynamic_runtime_requirements
_STOCK_COLLECT_DYNAMIC_CODE = _collect_dynamic_runtime_requirements.__code__
_STOCK_PROGRAM_DYNAMIC = program_dynamic_runtime_requirements
_STOCK_PROGRAM_DYNAMIC_CODE = program_dynamic_runtime_requirements.__code__
