"""Specialized native event productions checked ahead of generic typed counters."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from ..rules.capabilities import CapabilityRegistry
from .dependency_gate import dependency_gate
from .ir_model import OracleNode, OracleResidual, SourceSpan
from . import regex_working_set as re
from ..native_rules import native


_CREATURE_GROWTH_CAST = re.compile(
    r"Whenever you cast a creature spell with power 5 or greater, "
    r"put a \+1/\+1 counter on (?P<source>.+?) and untap it\.?",
    re.IGNORECASE,
)


_LAZY_IMPORTS_EARLY_TYPED_EVENT_NODE = None

def _creature_growth_cast_node(*, node_id, line, material_line, span, card_name,
                               capability_registry, capability_profile, residuals):
    match = _CREATURE_GROWTH_CAST.fullmatch(material_line)
    if match is None:
        return None

    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.source_references import SourceReferenceSpec
    from ..rules.spell_cast_events import (
        CREATURE_GROWTH_CAST_CAPABILITIES, creature_growth_cast_condition, creature_growth_cast_effects,
    )

    if not (match["source"].casefold() == "this creature" or SourceReferenceSpec(card_name).matches(match["source"])):
        return None
    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=CREATURE_GROWTH_CAST_CAPABILITIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='spell.cast',
        reason='Creature spell growth requires the cast characteristic and ordered source effects',
        template_id='controller-creature-spell-power-source-growth-v1', effects=creature_growth_cast_effects(),
        event_condition=creature_growth_cast_condition(), mechanics=('cr-603-handling-triggered-abilities',),
    )


def _monarch_attack_watch_node(*, node_id, line, material_line, span,
                               capability_registry, capability_profile, residuals):
    if " ".join(material_line.casefold().split()).removesuffix(".") != (
        "at the beginning of combat on your turn, put a +1/+1 counter on target creature. "
        "whenever that creature attacks the monarch this turn, it gains double strike and trample until end of turn"
    ):
        return None
    from ..rules.condition_schema_common import controller_step_condition
    from ..rules.delayed_counter_shapes import (
        MONARCH_ATTACK_TEMPLATE, MONARCH_DEPENDENCIES, MONARCH_MECHANICS,
        monarch_attack_effects, monarch_attack_target,
    )
    from .gated_node import build_gated_triggered_node

    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=MONARCH_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event="step.begin", event_condition=controller_step_condition("beginning_combat"),
        reason="Combat counter requires a targeted incarnation and a turn-long monarch attack watch",
        template_id=MONARCH_ATTACK_TEMPLATE, effects=monarch_attack_effects(),
        target_schema=monarch_attack_target(), mechanics=MONARCH_MECHANICS,
    )


def _paid_counter_combat_node(*, node_id, line, material_line, span,
                              capability_registry, capability_profile, residuals):
    if " ".join(material_line.casefold().split()) != (
        "at the beginning of combat on your turn, you may pay {x}{x}. "
        "when you do, distribute x +1/+1 counters among any number of target elves."
    ):
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.departing_x_reflexive import COUNTER_DEPENDENCIES, COUNTER_MECHANIC, COUNTER_VERSION, instruction
    from ..rules.temporary_attack_requirements import created_token_combat_attack_condition

    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=COUNTER_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='step.begin',
        reason='Paid counter distribution requires announced shares and a bound reflexive source',
        template_id='combat-paid-counter-allocation-v1', effects=(instruction(COUNTER_VERSION),),
        event_condition=created_token_combat_attack_condition(), mechanics=(COUNTER_MECHANIC,),
    )


def _created_token_combat_attack_node(*, node_id, line, material_line, span,
                                      capability_registry, capability_profile, residuals):
    match = re.fullmatch(
        r"At the beginning of combat on your turn, (?P<creation>Create .+?)\. "
        r"That token gains haste until end of turn and attacks this combat if able[.]",
        material_line, re.I,
    )
    attacks_without_haste = native.native_create_goblin_attack_this_combat(material_line)
    if match is None and not attacks_without_haste:
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.temporary_attack_requirements import created_token_combat_attack_condition
    from ..rules.token_creation_capability_shapes import created_token_haste_closure
    from ..temporary_attack_requirement_model import (
        CREATED_TOKEN_COMBAT_ATTACK_FIELD, CREATED_TOKEN_COMBAT_ATTACK_ONLY_VERSION, CREATED_TOKEN_COMBAT_ATTACK_TEMPLATE,
    )
    from .token_templates import fixed_token_creation_effect_template

    if attacks_without_haste:
        creation = "Create a 1/1 red Goblin creature token."
        version = CREATED_TOKEN_COMBAT_ATTACK_ONLY_VERSION
    else:
        creation = match["creation"] + ". That token gains haste until end of turn."
        version = 1
    template = fixed_token_creation_effect_template(creation)
    if template is None:
        return None
    effect = {**template.effect, CREATED_TOKEN_COMBAT_ATTACK_FIELD: version}
    try:
        capabilities, _ = created_token_haste_closure(effect)
    except (ValueError, TypeError):
        return None
    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span,
        dependencies=(*capabilities, 'trigger.effect.fixed_event', 'trigger.placement.apnap'),
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='step.begin',
        reason='Created-token attack requires its fixed creation and current-combat declaration authority',
        template_id='created-token-attack-this-combat-v2' if attacks_without_haste else CREATED_TOKEN_COMBAT_ATTACK_TEMPLATE,
        effects=(effect,), event_condition=created_token_combat_attack_condition(),
        mechanics=template.mechanics,
    )


def _entry_number_cast_node(*, node_id, line, material_line, span,
                            capability_registry, capability_profile, residuals):
    if " ".join(material_line.casefold().split()).removesuffix(".") != (
        "whenever an opponent casts a spell with mana value, power, or toughness equal to "
        "the chosen number, that player loses 2 life and you draw a card"
    ):
        return None

    from ..rules.spell_cast_events import (
        ENTRY_NUMBER_CAST_CAPABILITIES, ENTRY_NUMBER_CAST_TEMPLATE, entry_number_cast_condition,
        entry_number_cast_effects,
    )

    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=ENTRY_NUMBER_CAST_CAPABILITIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='spell.cast',
        reason='The chosen-number cast trigger requires its exact comparison and ordered results',
        template_id=ENTRY_NUMBER_CAST_TEMPLATE, effects=entry_number_cast_effects(),
        event_condition=entry_number_cast_condition(), mechanics=('cr-603-handling-triggered-abilities',),
        runtime_coverage=(),
    )


def _noncombat_opponent_draw_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.event_player_result_shapes import (
        NONCOMBAT_OPPONENT_DRAW_DEPENDENCIES, noncombat_opponent_draw_condition, noncombat_opponent_draw_effect,
    )
    from ..scalar_effect_amount_model import SCALAR_AMOUNT_MECHANIC

    if not native.matches_noncombat_opponent_damage_draw(" ".join(material_line.casefold().split())):
        return None
    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=NONCOMBAT_OPPONENT_DRAW_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='damage.dealt',
        reason='Noncombat opponent draw requires the committed damage and private draw authorities',
        template_id='controlled-noncombat-opponent-damage-private-draw-v1',
        effects=(noncombat_opponent_draw_effect(),), event_condition=noncombat_opponent_draw_condition(),
        mechanics=('cr-603-handling-triggered-abilities', 'cr-121-drawing-a-card', SCALAR_AMOUNT_MECHANIC),
    )


def _affected_player_damage_multiplier_node(*, node_id, line, material_line, span, card_name,
                                           capability_registry, capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..bounded_hand_cast_model import SOURCE_COMBAT_DAMAGE_PLAYER_CONDITION
    from ..replacement.immutable import thaw_value
    from ..rules.source_references import SourceReferenceSpec
    from ..target_combat_damage_multiplier_model import AFFECTED_PLAYER_MULTIPLIER_DEPENDENCIES, received_player_multiplier_instruction

    subject = native.source_damage_multiplier_subject(" ".join(material_line.split()))
    if subject is None or not (subject.casefold() == "this creature" or SourceReferenceSpec(card_name).matches(subject)):
        return None
    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=AFFECTED_PLAYER_MULTIPLIER_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='damage.dealt.self',
        reason='The affected-player multiplier requires its original combat occurrence and next-turn effect',
        template_id='source-combat-damaged-player-receives-double-until-next-turn-v1',
        effects=(received_player_multiplier_instruction(),),
        event_condition=thaw_value(SOURCE_COMBAT_DAMAGE_PLAYER_CONDITION),
        mechanics=('cr-603-handling-triggered-abilities', 'cr-120-damage'),
    )


def _first_occurrence_result_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    from .departing_attacking_token import departing_attacking_token_node
    from .first_tap_untap import first_tap_untap_node
    from .first_combat_outcomes import first_combat_outcome_node
    from .legendary_hand_reveal import legendary_hand_reveal_node
    from .opposing_token_copy import opposing_token_copy_node

    for compile_node in (departing_attacking_token_node, first_tap_untap_node,
                         first_combat_outcome_node, legendary_hand_reveal_node, opposing_token_copy_node):
        if scoped := compile_node(
            node_id=node_id, line=line, material_line=material_line, span=span,
            capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        ):
            return scoped
    return None


def _combat_artifact_result_node(*, card_name, material_line, **context):
    if context.get("capability_profile") != "commander_review":
        return None
    text = " ".join(material_line.split())
    if not text.startswith("Whenever ") or "artifact" not in text:
        return None
    from ..rules import defending_artifact_damage as owner
    from ..rules.source_references import SourceReferenceSpec
    from .gated_node import build_gated_triggered_node

    attack = " attacks, he gets +1/+0 until end of turn for each artifact defending player controls."
    damage = (" deals combat damage to a player, that player sacrifices an artifact of their choice "
              "and you create a Treasure token.")
    suffix = next((ending for ending in (attack, damage) if text.endswith(ending)), None)
    if suffix is None or not SourceReferenceSpec(card_name).matches(text[len("Whenever "):-len(suffix)]):
        return None
    if suffix == attack:
        return build_gated_triggered_node(
            **context, event="creature.attacks", event_condition=dict(owner.SOURCE_ATTACK),
            effects=(owner.attack_power_effect(),), dependencies=owner.POWER_DEPENDENCIES,
            template_id=owner.POWER_TEMPLATE, reason="Power requires the original attacker and defending player",
            mechanics=("cr-603-handling-triggered-abilities", "trigger-event-normalized-self-attack",
                       "cr-611-continuous-effects"),
        )
    from ..rules.event_player_result_shapes import damaged_player_artifact_treasure_condition

    effects, dependencies, mechanics = owner.sacrifice_and_treasure()
    return build_gated_triggered_node(
        **context, event="damage.dealt.self", event_condition=damaged_player_artifact_treasure_condition(),
        effects=effects, dependencies=dependencies, template_id=owner.SACRIFICE_TEMPLATE,
        reason="Combat damage requires a damaged-player choice and an independent controller Treasure",
        mechanics=("cr-603-handling-triggered-abilities", "trigger-event-normalized-damage", *mechanics),
    )


def _artifact_counter_choice_node(*, node_id, line, material_line, span,
                                  capability_registry, capability_profile, residuals):
    if not native.OutcomeTemplates.combat_other_artifact_counter_choice_text(" ".join(material_line.split())):
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.combat_artifact_counter_choice import (
        DEPENDENCIES, TEMPLATE, artifact_counter_choice_effect, artifact_counter_choice_schema,
    )
    from ..rules.temporary_attack_requirements import created_token_combat_attack_condition

    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='step.begin',
        reason='Artifact counters require the original combat subscription and optional target',
        template_id=TEMPLATE, effects=(artifact_counter_choice_effect(),),
        event_condition=created_token_combat_attack_condition(), target_schema=artifact_counter_choice_schema(),
        mechanics=('cr-603-handling-triggered-abilities', 'cr-115-targets', 'cr-122-counters'),
    )


def _subtype_entry_result(*, node_id, line, material_line, span, card_name,
                          capability_registry, capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules import p2_sa_12 as owner
    from ..rules.colored_hand_reveals import colored_reveal_result_dependencies
    from ..rules.source_references import SourceReferenceSpec

    source = rf"(?:This creature|{SourceReferenceSpec(card_name).regex_pattern})"
    if re.fullmatch(
        rf"When {source} enters, you may behold a Dragon\. If you do, create a Treasure token\."
        r"(?: \(To behold a Dragon, choose a Dragon you control or reveal a Dragon card from your hand\.\))?",
        material_line, re.I,
    ):
        spec = owner.OptionalBeholdTreasure()
        template, event, condition = owner.BEHOLD_TEMPLATE, "permanent.enter.self", None
        effects, capabilities = (spec.effect(),), colored_reveal_result_dependencies(spec)
    elif re.fullmatch(
        rf"Whenever a Dragon you control enters, put a \+1/\+1 counter on {source}\. "
        rf"Until end of turn, {source} becomes a Dragon in addition to his other types and gains flying\.",
        material_line, re.I,
    ):
        template, event, condition = owner.FORM_TEMPLATE, "permanent.enter", owner.form_condition()
        effects, capabilities = owner.form_effects(), owner.FORM_CAPS
    else:
        return None
    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=capabilities,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event=event, reason='Subtype entry requires its complete choice and result owners',
        template_id=template, effects=effects, event_condition=condition,
        mechanics=('cr-603-handling-triggered-abilities',),
    )


def _early_subtype_and_attack_node(*, node_id, line, material_line, span, card_name,
                           capability_registry, capability_profile, residuals):
    if "tapped and attacking token that" in material_line.casefold():
        from .attacking_token_results import temporary_attacking_copy_node

        if node := temporary_attacking_copy_node(
                node_id=node_id, line=line, material_line=material_line, span=span, card_name=card_name,
                capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals):
            return node
    if "a Dragon" in material_line:
        if node := _subtype_entry_result(node_id=node_id, line=line, material_line=material_line,
                span=span, card_name=card_name, capability_registry=capability_registry,
                capability_profile=capability_profile, residuals=residuals):
            return node
    if "winota" in material_line.casefold() or "non-human creature you control attacks" in material_line.casefold():
        from ..rules.winota_attack_trigger import winota_trigger_node
        if node := winota_trigger_node(node_id=node_id, line=line, material_line=material_line, span=span,
                capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals):
            return node
    if "reselect" in material_line.casefold():
        from .attack_reselection import reselection_batch_node, reselection_node
        node = (
            reselection_node(node_id=node_id, line=line, material_line=material_line, span=span,
                capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)
            or reselection_batch_node(node_id=node_id, line=line, material_line=material_line, span=span,
                capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)
        )
        if node is not None:
            return node
    return None


def early_typed_event_node(*, node_id, line, material_line, span, card_name,
                           capability_registry, capability_profile, residuals):
    early = _early_subtype_and_attack_node(
        node_id=node_id, line=line, material_line=material_line, span=span, card_name=card_name,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )
    if early is not None:
        return early
    if "if this card is suspended," in material_line.casefold():
        from .suspended_time_triggers import suspended_time_trigger_node

        if node := suspended_time_trigger_node(
                node_id=node_id, line=line, material_line=material_line, span=span, residuals=residuals,
                capability_registry=capability_registry, capability_profile=capability_profile):
            return node
    if "goaded creatures" in material_line.casefold():
        from .goad_templates import goaded_damage_treasure_node

        node = goaded_damage_treasure_node(
            node_id=node_id, line=line, material_line=material_line, span=span,
            capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        )
        if node is not None:
            return node
    if "this creature or another" in material_line.casefold():
        from .tribal_combat_hit_triggers import trigger_node

        if node := trigger_node(
            node_id=node_id, line=line, material_line=material_line, span=span,
            capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        ):
            return node
    ordered = _ordered_typed_event_builders()
    source = dict(node_id=node_id, line=line, material_line=material_line, span=span,
                  capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)
    if "reveal a nonland card" in material_line.casefold():
        from .reveal_until_library_selection_templates import reveal_suspension_entry_node

        if node := reveal_suspension_entry_node(**source):
            return node
    for build, needs_name in ordered:
        arguments = {**source, "card_name": card_name} if needs_name else source
        if node := build(**arguments):
            return node
    return None


def _early_typed_event_imports():
    """Load cyclic compiler dependencies once, before resolving the ordered builders."""
    global _LAZY_IMPORTS_EARLY_TYPED_EVENT_NODE
    if _LAZY_IMPORTS_EARLY_TYPED_EVENT_NODE is None:
        from . import (
            cast_power_discover as _cast_power_discover,
            class_context_nodes as _class_context_nodes,
            conditional_search_templates as _conditional_search_templates,
            counter_threshold_reset as _counter_threshold_reset,
            departure_land_search as _departure_land_search,
            fixed_public_multi_event_bindings as _fixed_public_multi_event_bindings,
            hand_entry_templates as _hand_entry_templates,
            qualified_attack_batches as _qualified_attack_batches,
            retained_die_roll as _retained_die_roll,
        )
        from ..rules import combat_return_search as _combat_return_search
        from .linked_damage_nodes import linked_damage_node
        from .active_turn_ordinal_nodes import active_turn_second_action_node
        from .affected_player_discard_templates import casting_player_discard_node
        from .cast_spell_color_counter_nodes import cast_spell_color_counter_node
        from .damage_templates import off_turn_cast_damage_node, off_turn_cast_draw_node
        from .death_toughness_return import death_toughness_return_node
        from .entry_death_shrink import entry_death_shrink_node
        from .first_multicolored_cast_draw import first_multicolored_cast_draw_node
        from .multicolored_cast_scry_templates import multicolored_cast_scry_all_colors_token_node
        from .fixed_self_entry_counter_templates import other_subtype_entry_counter_node
        from .landfall_quest_counter import landfall_quest_counter_node
        from ..rules.grouped_tapped_merfolk import grouped_tap_node
        from .night_shift_dice import night_shift_token_node
        from .noncombat_damage_impulse import noncombat_damage_impulse_node
        from ..rules.combat_hit_results import combat_hit_node
        from .off_turn_opponent_cast_token import off_turn_opponent_token_node
        from .one_or_more_combat_proliferate import one_or_more_combat_proliferate_node
        from .opponent_land_prefix import opponent_land_prefix_node
        from .opposing_hand_creature_exile import opposing_hand_creature_exile_node
        from .ordered_upkeep_power_results import ordered_upkeep_power_node
        from .paired_kicker_triggers import paired_kicker_trigger_node
        from .per_player_query_damage import entry_nonbasic_damage_node
        from .committed_nonland_mill import creature_mill_token_node
        from .enlist_nodes import enlist_scry_node
        from .sacrifice_lesser_return import sacrifice_lesser_return_node
        from .sacrifice_source_power import sacrifice_source_power_node
        from .source_death_counter_shuffle import source_death_counter_shuffle_node
        from .source_blocked_combat import blocked_extra_combat_node
        from .source_sacrifice_reflexive_search import source_sacrifice_reflexive_search_node
        from .target_announcement_bindings import target_announcing_player_damage_node
        from .spreading_plague import spreading_plague_node
        from .great_unclean_one import great_unclean_one_node
        from .indulgent_tormentor import indulgent_tormentor_node
        from .player_draw_mana_tax import player_draw_mana_tax_node
        from .token_copy_templates import source_death_copy_node
        _LAZY_IMPORTS_EARLY_TYPED_EVENT_NODE = (
            linked_damage_node, active_turn_second_action_node, casting_player_discard_node,
            _cast_power_discover, cast_spell_color_counter_node, _class_context_nodes,
            _conditional_search_templates, _combat_return_search, _departure_land_search,
            _counter_threshold_reset, off_turn_cast_damage_node, off_turn_cast_draw_node,
            death_toughness_return_node, entry_death_shrink_node, _fixed_public_multi_event_bindings,
            first_multicolored_cast_draw_node, multicolored_cast_scry_all_colors_token_node, other_subtype_entry_counter_node, _hand_entry_templates,
            landfall_quest_counter_node, grouped_tap_node, night_shift_token_node,
            noncombat_damage_impulse_node, combat_hit_node, off_turn_opponent_token_node,
            one_or_more_combat_proliferate_node, opponent_land_prefix_node, opposing_hand_creature_exile_node,
            ordered_upkeep_power_node, paired_kicker_trigger_node, entry_nonbasic_damage_node,
            creature_mill_token_node, enlist_scry_node, _qualified_attack_batches, _retained_die_roll,
            sacrifice_lesser_return_node, sacrifice_source_power_node, source_death_counter_shuffle_node,
            blocked_extra_combat_node, source_sacrifice_reflexive_search_node,
            target_announcing_player_damage_node, spreading_plague_node, great_unclean_one_node,
            indulgent_tormentor_node, player_draw_mana_tax_node, source_death_copy_node,
        )
    return _LAZY_IMPORTS_EARLY_TYPED_EVENT_NODE


def _ordered_typed_event_builders():
    """Bind the lazy event builders in precedence order."""
    (
        linked_damage_node, active_turn_second_action_node, casting_player_discard_node, _cast_power_discover,
        cast_spell_color_counter_node, _class_context_nodes, _conditional_search_templates,
        _combat_return_search, _departure_land_search, _counter_threshold_reset, off_turn_cast_damage_node,
        off_turn_cast_draw_node, death_toughness_return_node, entry_death_shrink_node,
        _fixed_public_multi_event_bindings, first_multicolored_cast_draw_node, multicolored_cast_scry_all_colors_token_node, other_subtype_entry_counter_node,
        _hand_entry_templates, landfall_quest_counter_node, grouped_tap_node, night_shift_token_node,
        noncombat_damage_impulse_node, combat_hit_node, off_turn_opponent_token_node,
        one_or_more_combat_proliferate_node, opponent_land_prefix_node, opposing_hand_creature_exile_node,
        ordered_upkeep_power_node, paired_kicker_trigger_node, entry_nonbasic_damage_node,
        creature_mill_token_node, enlist_scry_node, _qualified_attack_batches, _retained_die_roll,
        sacrifice_lesser_return_node, sacrifice_source_power_node, source_death_counter_shuffle_node,
        blocked_extra_combat_node, source_sacrifice_reflexive_search_node, target_announcing_player_damage_node,
        spreading_plague_node, great_unclean_one_node, indulgent_tormentor_node, player_draw_mana_tax_node,
        source_death_copy_node,
    ) = _early_typed_event_imports()
    cast_creature_discover_node = _cast_power_discover.cast_creature_discover_node
    treasure_paid_cast_node = _class_context_nodes.treasure_paid_cast_node
    repeat_plains_search_entry_node = _conditional_search_templates.repeat_plains_search_entry_node
    source_return_search_node = _combat_return_search.source_return_search_node
    departure_search_node = _departure_land_search.departure_search_node
    counter_threshold_reset_node = _counter_threshold_reset.counter_threshold_reset_node
    controlled_commander_proliferate_node = _fixed_public_multi_event_bindings.controlled_commander_proliferate_node
    from .monarch_templates import monarch_entry_or_attached_attack_node
    owned_commander_monarch_node = _fixed_public_multi_event_bindings.owned_commander_monarch_node
    owned_commander_page_node = _fixed_public_multi_event_bindings.owned_commander_page_node
    source_departure_land_bounded_hand_node = _hand_entry_templates.source_departure_land_bounded_hand_node
    source_commander_attack_node = _qualified_attack_batches.source_commander_attack_node
    retained_dice_counter_node = _retained_die_roll.retained_dice_counter_node

    from .target_announcement_bindings import announcing_controller_destroy_node, greatest_reveal_target_change_node
    from .creature_power_damage_templates import entry_fight_draw_node
    from .scheduled_player_triggers import end_step_greater_land_tokens_node
    from .source_sacrifice_templates import death_source_sacrifice_token_node

    from .crew_nodes import contributor_bonus_node
    from .command_source_triggers import command_source_upkeep_node
    from .convoke_cast_triggers import trigger_node as convoke_cast_trigger_node
    from .event_counter_results import source_counter_trigger_node

    from .fixed_public_action_event_bindings import exile_play_protection_node
    from .opponent_library_exile_templates import self_damage_private_top_node
    from .impulse_access_templates import goblin_death_cast_node
    # The first exact producer owns the original clause.
    return (
        (source_counter_trigger_node, True),
        (command_source_upkeep_node, True),
        (death_source_sacrifice_token_node, False),
        (end_step_greater_land_tokens_node, False),
        (goblin_death_cast_node, False),
        (death_toughness_return_node, True),
        (ordered_upkeep_power_node, False),
        (linked_damage_node, True),
        (_noncombat_opponent_draw_node, False),
        (one_or_more_combat_proliferate_node, False),
        (noncombat_damage_impulse_node, False),
        (combat_hit_node, False),
        (self_damage_private_top_node, True),
        (exile_play_protection_node, True),
        (contributor_bonus_node, False),
        (grouped_tap_node, False),
        (greatest_reveal_target_change_node, True),
        (announcing_controller_destroy_node, True),
        (target_announcing_player_damage_node, False),
        (_affected_player_damage_multiplier_node, True),
        (blocked_extra_combat_node, True),
        (opposing_hand_creature_exile_node, True),
        (_combat_artifact_result_node, True),
        (_artifact_counter_choice_node, False),
        (_monarch_attack_watch_node, False),
        (_paid_counter_combat_node, False),
        (_created_token_combat_attack_node, False),
        (active_turn_second_action_node, False),
        (casting_player_discard_node, False),
        (off_turn_cast_damage_node, False),
        (off_turn_cast_draw_node, False),
        (counter_threshold_reset_node, True),
        (landfall_quest_counter_node, False),
        (_hand_entry_templates.landfall_hand_entry_node, False),
        (_creature_growth_cast_node, True),
        (entry_death_shrink_node, True),
        (entry_fight_draw_node, True),
        (entry_nonbasic_damage_node, False),
        (other_subtype_entry_counter_node, False),
        (_entry_number_cast_node, False),
        (sacrifice_source_power_node, True),
        (sacrifice_lesser_return_node, False),
        (off_turn_opponent_token_node, False),
        (opponent_land_prefix_node, True),
        (_first_occurrence_result_node, False),
        (cast_spell_color_counter_node, True),
        (first_multicolored_cast_draw_node, False),
        (multicolored_cast_scry_all_colors_token_node, False),
        (convoke_cast_trigger_node, False),
        (treasure_paid_cast_node, False),
        (paired_kicker_trigger_node, False),
        (cast_creature_discover_node, False),
        (retained_dice_counter_node, True),
        (creature_mill_token_node, False),
        (enlist_scry_node, False),
        (_qualified_attack_batches.higher_life_player_attack_node, True),
        (source_commander_attack_node, True),
        (source_death_counter_shuffle_node, True),
        (source_death_copy_node, True),
        (source_sacrifice_reflexive_search_node, False),
        (source_departure_land_bounded_hand_node, True),
        (night_shift_token_node, False),
        (repeat_plains_search_entry_node, True),
        (source_return_search_node, False),
        (departure_search_node, True),
        (owned_commander_page_node, True),
        (monarch_entry_or_attached_attack_node, True),
        (owned_commander_monarch_node, True),
        (controlled_commander_proliferate_node, True),
        (_fixed_public_multi_event_bindings.controlled_commander_counter_land_node, True),
        (spreading_plague_node, False),
        (great_unclean_one_node, False),
        (indulgent_tormentor_node, False),
        (player_draw_mana_tax_node, False),
        (_modified_aura_cast_node, False),
        (_exact_one_damage_followup_node, True),
        (_most_life_attack_unblockable_node, False),
        (_first_time_target_node, False),
        (_curse_of_shaken_faith_node, False),
        (_mindblade_render_node, False),
        (_base_power_zero_combat_token_node, False),
        (_cast_entry_graveyard_subtype_nonlegendary_copy_node, True),
        (_entrant_conditional_exile_node, True),
        (_first_x_spell_copy_node, False),
    )


_MODIFIED_AURA_CAST_DRAW = re.compile(
    r"Whenever you cast an Aura spell that targets a modified permanent you control, draw a card\.?"
    r"(?: \(Equipment, Auras you control, and counters are modifications\.\))?",
    re.IGNORECASE,
)


def _modified_aura_cast_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if _MODIFIED_AURA_CAST_DRAW.fullmatch(material_line) is None:
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.modified_aura_cast import DEPENDENCIES, modified_aura_cast_condition, modified_aura_cast_effect

    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='spell.cast',
        reason='Aura cast draw requires the committed modified target and ordinary private draw',
        template_id='modified-controlled-aura-cast-draw-v1', effects=(modified_aura_cast_effect(),),
        event_condition=modified_aura_cast_condition(), mechanics=('cr-603-handling-triggered-abilities',),
    )


_EXACT_ONE_DAMAGE_FOLLOWUP = re.compile(
    r"Whenever another source you control deals exactly 1 damage to a permanent or player, "
    r"(?P<dealer>.+?) deals 2 damage to that permanent or player\.?",
    re.IGNORECASE,
)
_EXACT_ONE_DAMAGE_DEPENDENCIES = (
    "trigger.event.normalized_damage",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "damage.source.stack_current_or_lki",
    "damage.amount.positive",
    "damage.result.player_life",
    "damage.result.creature_mark",
    "damage.result.planeswalker_loyalty",
    "damage.result.battle_defense",
)


def _exact_one_damage_followup_node(*, node_id, line, material_line, span, card_name,
                                    capability_registry, capability_profile, residuals):
    match = _EXACT_ONE_DAMAGE_FOLLOWUP.fullmatch(" ".join(material_line.split()))
    if match is None:
        return None
    from ..rules.source_references import SourceReferenceSpec
    dealer = match.group("dealer").strip()
    if dealer.casefold() not in {"this creature", "it"} and not SourceReferenceSpec(card_name).matches(dealer):
        return None
    from .gated_node import build_gated_triggered_node

    condition = {
        "all": [
            {"field": "source_controller", "op": "eq", "value": "$source.controller"},
            {"field": "source", "op": "ne", "value": "$source.ref"},
            {"field": "amount", "op": "eq", "value": 1},
            {"field": "target_kind", "op": "in", "value": ["permanent", "player"]},
        ]
    }
    effect = {
        "op": "damage",
        "source": "$source",
        "target": "$context.target",
        "target_kind": "$context.target_kind",
        "target_logical_object_id": "$context.target_logical_object_id",
        "exact_damage_recipient_v1": 1,
        "amount": 2,
    }
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=_EXACT_ONE_DAMAGE_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="damage.dealt", event_condition=condition,
        reason="Exact-one damage followup requires normalized damage and fixed damage results",
        template_id="controlled-other-exact-one-damage-followup-v1", effects=(effect,),
        mechanics=("cr-603-handling-triggered-abilities", "cr-120-damage"),
    )


_MOST_LIFE_ATTACK_UNBLOCKABLE = re.compile(
    r"Whenever this creature attacks the player with the most life or tied for most life, "
    r"it can['’]t be blocked this turn\.?",
    re.IGNORECASE,
)


def _most_life_attack_unblockable_node(*, node_id, line, material_line, span,
                                      capability_registry, capability_profile, residuals):
    if _MOST_LIFE_ATTACK_UNBLOCKABLE.fullmatch(" ".join(material_line.split())) is None:
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.attacked_player_life import ATTACKED_PLAYER_LIFE_CAPABILITY, MOST_LIFE_ATTACK_FIELD
    from ..rules.node_capability_shapes import temporary_declaration_restriction_node_capabilities
    from ..rules.temporary_declaration_restrictions import temporary_declaration_restriction

    restriction = temporary_declaration_restriction("unblockable")
    effect = {
        "op": "grant_declaration_restriction_until_end_of_turn",
        "card": "$source.zone_object",
        "restriction": "unblockable",
    }
    restriction_caps = temporary_declaration_restriction_node_capabilities(
        effects=(effect,), target_schema=None, mechanic_ids=("cr-611-continuous-effects", *restriction.mechanics),
    )
    needs = (
        "trigger.event.normalized_public_action",
        "trigger.effect.fixed_event",
        "trigger.placement.apnap",
        ATTACKED_PLAYER_LIFE_CAPABILITY,
        *restriction_caps,
    )
    condition = {
        "all": [
            {"field": "card", "op": "eq", "value": "$source.ref"},
            {"field": MOST_LIFE_ATTACK_FIELD, "op": "truthy", "value": True},
        ]
    }
    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=needs, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals, event='creature.attacks',
        reason='Most-life attack unblockable requires attack-life comparison and temporary declaration restrictions',
        template_id='most-life-attack-source-unblockable-eot-v1', effects=(effect,), event_condition=condition,
        mechanics=('cr-603-handling-triggered-abilities', 'cr-611-continuous-effects', *restriction.mechanics),
    )


_FIRST_TIME_TARGET_TRIGGER = re.compile(
    r"Whenever this creature becomes the target of a spell or ability "
    r"for the first time each turn, (?P<body>.+)",
    re.IGNORECASE,
)


def _first_time_target_node(*, node_id, line, material_line, span,
                            capability_registry, capability_profile, residuals):
    match = _FIRST_TIME_TARGET_TRIGGER.fullmatch(" ".join(material_line.split()))
    if match is None:
        return None
    body = match.group("body").strip().casefold()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.target_announcements import TARGET_ANNOUNCEMENT_CAPABILITY, TARGET_ANNOUNCEMENT_EVENT
    from ..rules.trigger_limits import TRIGGER_ONCE_PER_TURN_CAPABILITY, TriggerLimitSpec
    from .gated_node import build_gated_triggered_node

    if body == "counter that spell or ability.":
        template_id = "first-time-targeted-counter-stack-v1"
        effect = {"op": "counter_stack_target", "stack": "$context.stack"}
        result_caps = ("stack.counter.effect",)
        result_mechanics = ("cr-701-counter",)
    elif body == "put a +1/+1 counter on it.":
        template_id = "first-time-targeted-source-plus-one-counter-v1"
        effect = {"op": "place_counters", "card": "$source.zone_object", "source": "$source",
                  "amount": 1, "counter": "+1/+1"}
        result_caps = ("counter.producer.fixed_effect",)
        result_mechanics = ("cr-122-counters",)
    else:
        return None
    needs = (
        TARGET_ANNOUNCEMENT_CAPABILITY,
        TRIGGER_ONCE_PER_TURN_CAPABILITY,
        "trigger.effect.fixed_event",
        "trigger.placement.apnap",
        *result_caps,
    )
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span,
        dependencies=needs, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
        event=TARGET_ANNOUNCEMENT_EVENT,
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        reason="First-time target trigger requires target announcement, once-per-turn limit, and fixed result",
        template_id=template_id, effects=(effect,),
        trigger_limit=TriggerLimitSpec().to_dict(),
        mechanics=("cr-603-handling-triggered-abilities", *result_mechanics),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
    )


_CURSE_OF_SHAKEN_FAITH = re.compile(
    r"Whenever enchanted player casts a spell other than the first spell they cast each turn "
    r"or copies a spell, this Aura deals 2 damage to them\.?",
    re.IGNORECASE,
)


def _curse_of_shaken_faith_node(*, node_id, line, material_line, span,
                                capability_registry, capability_profile, residuals):
    if _CURSE_OF_SHAKEN_FAITH.fullmatch(" ".join(material_line.split())) is None:
        return None
    from .gated_node import build_gated_triggered_node

    needs = (
        "trigger.event.normalized_spell_cast",
        "trigger.event.normalized_public_action",
        "trigger.effect.fixed_event",
        "trigger.placement.apnap",
        "attachment.reference.current_or_lki",
        "damage.source.stack_current_or_lki",
        "damage.amount.positive",
        "damage.result.player_life",
    )
    condition = {
        "all": [
            {"field": "source_attached_player", "op": "eq", "value": "$context.controller"},
            {
                "any": [
                    {"field": "caster_spell_number", "op": "gte", "value": 2},
                    {"field": "copied_from_stack", "op": "truthy", "value": True},
                ]
            },
        ]
    }
    effect = {
        "op": "damage",
        "source": "$source",
        "target": "$context.controller",
        "target_kind": "player",
        "exact_damage_recipient_v1": 1,
        "amount": 2,
    }
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=needs,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="spell.cast_or_copy", event_condition=condition,
        reason="Enchanted-player repeated cast/copy damage requires spell action and attachment facts",
        template_id="enchanted-player-repeat-cast-or-copy-damage-v1", effects=(effect,),
        mechanics=("cr-603-handling-triggered-abilities", "cr-120-damage"),
    )


_OPPONENT_COMBAT_SUBTYPE_DRAW_LOSS = re.compile(
    r"Whenever your opponents are dealt combat damage, if any of that damage was dealt by "
    r"(?P<article>a|an) (?P<subtype>[A-Za-z][A-Za-z'-]*), you draw a card and you lose 1 life\.?",
    re.IGNORECASE,
)


def _mindblade_render_node(*, node_id, line, material_line, span,
                           capability_registry, capability_profile, residuals):
    match = _OPPONENT_COMBAT_SUBTYPE_DRAW_LOSS.fullmatch(" ".join(material_line.split()))
    if match is None:
        return None
    from ..creature_subtypes import canonical_creature_subtype

    subtype = canonical_creature_subtype(match.group("subtype"))
    if subtype is None:
        return None
    expected_article = "an" if subtype[0] in "aeiou" else "a"
    if match.group("article").casefold() != expected_article:
        return None
    from ..rules.controlled_subtype_damage_batch import OPPONENT_COMBAT_SUBTYPE_EVENT
    from .gated_node import build_gated_triggered_node

    needs = (
        "trigger.event.normalized_damage",
        "trigger.effect.fixed_event",
        "trigger.placement.apnap",
        "zone.draw.library_to_hand",
        "life.change.effect",
    )
    condition = {
        "all": [
            {"field": "source_controller", "op": "eq", "value": "$source.controller"},
            {"field": "source_subtypes", "op": "contains_any", "value": [subtype]},
            {"field": "combat", "op": "truthy", "value": True},
        ]
    }
    effects = (
        {"op": "draw", "player": "$controller", "count": 1, "private": True},
        {"op": "lose_life", "player": "$controller", "amount": 1},
    )
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=needs,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=OPPONENT_COMBAT_SUBTYPE_EVENT, event_condition=condition,
        reason="Opponent combat subtype batch trigger requires damage, draw, and life-loss capabilities",
        template_id="opponent-combat-damage-subtype-draw-loss-v1", effects=effects,
        mechanics=("cr-603-handling-triggered-abilities", "cr-121-drawing-a-card", "cr-119-life"),
    )


_BASE_POWER_ZERO_COMBAT_TOKEN = re.compile(
    r"Whenever one or more creatures you control with base power 0 deal combat damage to a player, "
    r"(?P<creation>create .+? tokens?(?: with [^.]+?)?)\.\s+"
    r"Put a number of \+1/\+1 counters on it equal to the damage dealt\.?",
    re.IGNORECASE,
)


def _base_power_zero_combat_token_node(*, node_id, line, material_line, span,
                                       capability_registry, capability_profile, residuals):
    match = _BASE_POWER_ZERO_COMBAT_TOKEN.fullmatch(" ".join(material_line.split()))
    if match is None:
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..created_token_counter_model import (
        CREATE_THEN_COUNTER, CREATED_TOKEN_COUNTER_MECHANIC, DEPENDENCIES as TOKEN_COUNTER_DEPENDENCIES,
    )
    from ..rules.controlled_subtype_damage_batch import (
        BASE_POWER_ZERO_COMBAT_EVENT, controlled_combat_player_condition,
    )
    from ..scalar_effect_amount_model import (
        SCALAR_AMOUNT_CAPABILITY, ScalarAmountOrigin, ScalarEffectAmountSpec,
    )
    from .token_templates import fixed_token_creation_effect_template

    token = fixed_token_creation_effect_template(match.group("creation").rstrip(" ,") + ".")
    if token is None or token.target_schema is not None or token.effect.get("quantity") != 1:
        return None
    needs = (
        "trigger.event.normalized_damage",
        "trigger.effect.fixed_event",
        "trigger.placement.apnap",
        *TOKEN_COUNTER_DEPENDENCIES,
        SCALAR_AMOUNT_CAPABILITY,
    )
    effect = {
        "op": CREATE_THEN_COUNTER,
        "schema_version": 1,
        "controller": "$controller",
        "source": "$source",
        "token": dict(token.effect),
        "token_mechanics": list(token.mechanics),
        "amount": ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT).to_dict(),
    }
    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=needs, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals, event=BASE_POWER_ZERO_COMBAT_EVENT,
        reason='Base-power-zero combat damage token creation requires token-counter and scalar amount capabilities',
        template_id='base-power-zero-combat-token-counters-v1', effects=(effect,),
        event_condition=controlled_combat_player_condition(),
        mechanics=('cr-603-handling-triggered-abilities', CREATED_TOKEN_COUNTER_MECHANIC, *token.mechanics),
    )


_CAST_ENTRY_GY_SUBTYPE_NONLEGENDARY_COPY = re.compile(
    r"When (?P<enter_ref>.+?) enters?, if you cast (?P<pronoun>it|them) and there are "
    r"(?P<minimum>one|two|three|four|five|six|seven|eight|nine|ten|[1-9][0-9]*) or more "
    r"(?P<first>[A-Za-z][A-Za-z'-]*) and/or (?P<second>[A-Za-z][A-Za-z'-]*) cards in your graveyard, "
    r"create a token that['’]s a copy of (?P<copy_ref>.+?), except it['’]s not legendary\.?",
    re.IGNORECASE,
)


def _cast_entry_graveyard_subtype_nonlegendary_copy_node(
    *, node_id, line, material_line, span, card_name,
    capability_registry, capability_profile, residuals,
):
    match = _CAST_ENTRY_GY_SUBTYPE_NONLEGENDARY_COPY.fullmatch(" ".join(material_line.split()))
    if match is None:
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..creature_subtypes import canonical_creature_subtype
    from ..rules.source_references import SourceReferenceSpec
    from ..rules.token_creation_capability_shapes import (
        FIXED_TOKEN_COPY_CAPABILITY_ID, FIXED_TOKEN_PRODUCTION_MECHANIC_ID,
    )
    from ..source_entry_cast_information import (
        SOURCE_ENTRY_CAST_CAPABILITY, SOURCE_ENTRY_CAST_MECHANIC,
        source_entry_cast_condition, source_entry_cast_runtime_coverage,
    )
    from ..token_copy_recipes import TokenCopyExceptionSpec, TokenCopyRecipeSpec
    from .fixed_numbers import fixed_number

    ref = SourceReferenceSpec(card_name)
    enter_ref = match.group("enter_ref")
    copy_ref = match.group("copy_ref")
    if not (enter_ref.casefold() == "this creature" or ref.matches(enter_ref)):
        return None
    if not (copy_ref.casefold() in {"it", "them", "this creature"} or ref.matches(copy_ref)):
        return None
    _EXTRA_SUBTYPES = {"lesson"}
    subtypes = []
    for raw in (match.group("first"), match.group("second")):
        canon = canonical_creature_subtype(raw)
        if canon is None and raw.casefold() in _EXTRA_SUBTYPES:
            canon = raw.casefold()
        if canon is None:
            return None
        subtypes.append(canon)
    minimum = fixed_number(match.group("minimum"))
    if minimum is None or minimum < 1:
        return None
    condition = source_entry_cast_condition(
        graveyard_subtype_minimum={"subtypes": sorted(set(subtypes)), "minimum": minimum},
    )
    recipe = TokenCopyRecipeSpec("source", TokenCopyExceptionSpec(remove_legendary=True))
    effect = {"op": "create_token", "controller": "$controller", "quantity": 1, "copy_spec": recipe.to_dict()}
    needs = (
        "trigger.event.normalized_zone_change",
        "trigger.effect.fixed_event",
        "trigger.placement.apnap",
        SOURCE_ENTRY_CAST_CAPABILITY,
        FIXED_TOKEN_COPY_CAPABILITY_ID,
    )
    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=needs, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals, event='permanent.enter.self',
        reason='Cast-entry graveyard-subtype nonlegendary self-copy requires entry-cast and token-copy capabilities',
        template_id='cast-entry-graveyard-subtype-nonlegendary-copy-v1', effects=(effect,),
        event_condition=condition,
        mechanics=('cr-603-handling-triggered-abilities', SOURCE_ENTRY_CAST_MECHANIC, 'cr-111-tokens', FIXED_TOKEN_PRODUCTION_MECHANIC_ID, 'fixed-token-copy', 'cr-707-copying-objects'),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, *source_entry_cast_runtime_coverage(condition)),
    )


_ENTRANT_CONDITIONAL_EXILE = re.compile(
    r"Whenever a creature enters, if there are (?P<minimum>two|three|four|five|[1-9][0-9]*) or more "
    r"other creatures on the battlefield, exile that creature\. "
    r"Return that card to the battlefield under its owner['’]s control when (?P<source>.+?) leaves the battlefield\.?",
    re.IGNORECASE,
)


def _entrant_conditional_exile_node(
    *, node_id, line, material_line, span, card_name,
    capability_registry, capability_profile, residuals,
):
    match = _ENTRANT_CONDITIONAL_EXILE.fullmatch(" ".join(material_line.split()))
    if match is None:
        return None
    import hashlib
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..linked_exile_return_model import (
        CONDITIONAL_EXILE_CAPABILITY, LINKED_EXILE_RETURN_CAPABILITY, LINKED_EXILE_RETURN_MECHANIC,
        LinkedExileReturnSpec,
    )
    from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
    from .fixed_numbers import fixed_number

    src_text = match.group("source")
    if source_self_permanent_type(src_text) is None and not SourceReferenceSpec(card_name).matches(src_text):
        return None
    minimum = fixed_number(match.group("minimum"))
    if minimum is None or minimum < 1:
        return None
    spec = LinkedExileReturnSpec(schema_version=2, timing="source_departure").to_dict()
    binding = "blink:" + hashlib.sha256(f"entrant-conditional-exile:{card_name}:{minimum}".encode("utf-8")).hexdigest()[:24]
    effects = (
        {"op": "linked_exile_return", "phase": "exile", "cards": "$event.permanent_object",
         "binding_id": binding, "spec": spec},
        {"op": "linked_exile_return", "phase": "return", "binding_id": binding, "spec": spec},
    )
    condition = {
        "field": "other_creatures_on_battlefield_at_least",
        "op": "eq",
        "value": True,
        "minimum": minimum,
    }
    needs = (
        "trigger.event.normalized_zone_change",
        "trigger.effect.fixed_event",
        "trigger.placement.apnap",
        LINKED_EXILE_RETURN_CAPABILITY,
        CONDITIONAL_EXILE_CAPABILITY,
        "resolution.event_object.fixed_result",
    )
    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=needs, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals, event='creature.enter',
        reason='Conditional entrant exile requires linked source-departure return and entrant object binding',
        template_id='entrant-conditional-source-departure-exile-v1', effects=effects, event_condition=condition,
        mechanics=('cr-603-handling-triggered-abilities', LINKED_EXILE_RETURN_MECHANIC),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, 'intervening_condition'),
    )


_FIRST_X_SPELL_COPY = re.compile(
    r"Whenever you cast your first spell with \{X\} in its mana cost each turn, "
    r"you may copy it\. You may choose new targets for the copy\."
    r"(?: \(A copy of a permanent spell becomes a token\.\))?",
    re.IGNORECASE,
)


def _first_x_spell_copy_node(
    *, node_id, line, material_line, span,
    capability_registry, capability_profile, residuals,
):
    if _FIRST_X_SPELL_COPY.fullmatch(" ".join(material_line.split())) is None:
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..event_spell_copy_model import (
        EVENT_SPELL_COPY_CAPABILITY, EVENT_SPELL_COPY_MECHANIC, event_spell_copy_effect,
    )
    from ..rules.fixed_effect_clause_shapes import FIXED_OPTIONAL_EFFECT_CAPABILITY, FIXED_OPTIONAL_EFFECT_MECHANIC
    from ..rules.spell_cast_events import FIRST_X_COST_SPELL_FIELD

    condition = {"field": FIRST_X_COST_SPELL_FIELD, "op": "eq", "value": True}
    effect = {"op": "offer_optional_effect", "player": "$controller", "effects": [event_spell_copy_effect()]}
    needs = (
        "trigger.event.normalized_spell_cast",
        "trigger.effect.fixed_event",
        "trigger.placement.apnap",
        FIXED_OPTIONAL_EFFECT_CAPABILITY,
        EVENT_SPELL_COPY_CAPABILITY,
        "target.revalidate_resolution",
    )
    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=needs, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals, event='spell.cast',
        reason='First X-cost spell copy requires optional event-spell copy capabilities',
        template_id='first-x-cost-spell-optional-copy-v1', effects=(effect,), event_condition=condition,
        mechanics=('cr-603-handling-triggered-abilities', 'trigger-event-normalized-spell-cast', FIXED_OPTIONAL_EFFECT_MECHANIC, EVENT_SPELL_COPY_MECHANIC, 'cr-707-copying-objects', 'cr-115-targets'),
    )


def entry_and_upkeep_trigger_node(*, material_line, **kwargs):
    folded = material_line.casefold()
    if "planeswalker you control enters" in folded and "loyalty counter" in folded:
        if node := _pw_entry_loyalty_node(material_line=material_line, **kwargs):
            return node
    if "reveal the top" in folded and "into your hand" in folded and "into your graveyard" in folded:
        if node := _reveal_top_split_node(material_line=material_line, **kwargs):
            return node
    if "look at the top" in folded and "back on top of your library" in folded and "into your graveyard" in folded:
        if node := _etb_look_top_keep_one_mill_rest_node(material_line=material_line, **kwargs):
            return node
    if "mill " in folded and "from among the cards milled this way into your hand" in folded:
        if node := _etb_mill_return_type_or_counter_node(material_line=material_line, **kwargs):
            return node
    if "each opponent sacrifices" in folded and "unless" in folded and "pay {" in folded:
        if node := _etb_opp_sac_pay_node(material_line=material_line, **kwargs):
            return node
    if ("reveals their hand" in folded and "exile that card" in folded) or ("leaves the battlefield" in folded and "return the exiled card to its owner's hand" in folded):
        if node := _etb_hand_exile_ltb_node(material_line=material_line, **kwargs):
            return node
    if "for each kind of counter on target permanent" in folded and "or remove one from it" in folded:
        if node := _etb_each_kind_counter_adjust_node(material_line=material_line, **kwargs):
            return node
    if "sacrifice it unless you discard" in folded and "at random" in folded:
        if node := _etb_sacrifice_unless_random_discard_node(material_line=material_line, **kwargs):
            return node
    if "becomes blocked" in folded and "beyond the first" in folded:
        if node := _blocked_shrink_beyond_first_node(material_line=material_line, **kwargs):
            return node
    if "any player may sacrifice a land" in folded and "on top of its owner's library" in folded:
        if node := _etb_any_player_sac_land_node(material_line=material_line, **kwargs):
            return node
    if "each player may discard a card" in folded and "basic land card, reveal it, put it into their hand, then shuffle" in folded:
        from .etb_each_may_discard_search_basic_templates import etb_each_may_discard_search_basic_node
        if node := etb_each_may_discard_search_basic_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    if "destroy the creature with the least power" in folded:
        if node := _upkeep_destroy_least_power_node(material_line=material_line, **kwargs):
            return node
    if "at the beginning of your upkeep, you may put a feather counter on target creature" in folded and "base power and toughness 3/1 and has flying" in folded:
        if node := _upkeep_counter_set_pt_keyword_node(material_line=material_line, **kwargs):
            return node
    if "at the beginning of your upkeep, each player mills three cards" in folded and "exile a creature card from among the cards milled this way" in folded and "becomes a copy of that card, except it has this ability" in folded:
        if node := _upkeep_each_mill_exile_copy_node(material_line=material_line, **kwargs):
            return node
    if "at the beginning of your end step, each opponent dealt combat damage this game by a creature named" in folded:
        from .end_step_combat_name_life_loss_templates import end_step_combat_name_life_loss_node
        if node := end_step_combat_name_life_loss_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    if "at the beginning of each end step, if" in folded and "dealt damage to an opponent this turn" in folded:
        from .end_step_damaged_opponent_counter_templates import end_step_damaged_opponent_counter_node
        if node := end_step_damaged_opponent_counter_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    if "tap those creatures" in folded and "damage to each creature" in folded:
        from .etb_damage_and_tap_matching_templates import etb_damage_and_tap_matching_node
        if node := etb_damage_and_tap_matching_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    return _combat_and_zone_trigger_node(folded, material_line=material_line, **kwargs)


def _combat_and_zone_trigger_node(folded, *, material_line, **kwargs):
    if "dies, you may distribute a number of" in folded and "counters equal to the number of" in folded:
        from .dies_distribute_source_counters_templates import dies_distribute_source_counters_node
        if node := dies_distribute_source_counters_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "card_name", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    if "when this creature dies, create " in folded and (
        "you may put an aura card from your hand and/or graveyard onto the battlefield attached to it" in folded
        or "at the beginning of your upkeep, sacrifice this token and return target card named " in folded
    ):
        from .dies_create_token_triggers_templates import dies_create_token_triggers_node
        if node := dies_create_token_triggers_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "card_name", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    if "in your graveyard" in folded and "roll a " in folded and "die" in folded:
        from .graveyard_upkeep_die_roll_templates import graveyard_upkeep_die_roll_node
        if node := graveyard_upkeep_die_roll_node(material_line=material_line, **kwargs):
            return node
    if "attacking or blocking alone" in folded:
        if node := _alone_combat_death_exile_node(material_line=material_line, **kwargs):
            return node
    if "dies or deals combat damage to a player" in folded:
        from ..rules.nontoken_subtype_death_or_damage import CORE_MECHANICS as NSDD_CORE_MECHS
        from .nontoken_subtype_death_or_damage_templates import nontoken_subtype_death_or_damage_node
        if node := nontoken_subtype_death_or_damage_node(
            material_line=material_line, trusted_mechanics=frozenset(NSDD_CORE_MECHS), source_is_permanent=True, **kwargs
        ):
            return node
    if "at the beginning of your next upkeep" in folded and "when this creature dies" in folded:
        if node := _self_death_next_upkeep_node(material_line=material_line, **kwargs):
            return node
    if (
        ("each opponent creates" in folded and "can't block" in folded)
        or "creatures in your party" in folded
    ):
        if node := _etb_each_opponent_effect_node(material_line=material_line, **kwargs):
            return node
    if "this creature enters or attacks" in folded:
        if node := _etb_or_attack_triggers_node(material_line=material_line, **kwargs):
            return node
    if "exiled with this creature to its owner's hand" in folded:
        from .attack_return_linked_exile_templates import attack_return_linked_exile_node
        if node := attack_return_linked_exile_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    if "madness cost was paid" in folded:
        from .etb_if_madness_paid_return_gy_templates import etb_if_madness_paid_return_gy_node
        if node := etb_if_madness_paid_return_gy_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "card_name", "source_is_permanent", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    if "each creature that convoked it" in folded:
        from .etb_counter_on_convoke_payers_templates import etb_counter_on_convoke_payers_node
        if node := etb_counter_on_convoke_payers_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    if "each of any number of target" in folded and "counter on each of any number of target" in folded:
        from .etb_grouped_target_counters_templates import etb_grouped_target_counters_node
        if node := etb_grouped_target_counters_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    if "divided as you choose among up to x target creatures, where x is its power" in folded:
        from .etb_divided_damage_per_controller_power_templates import etb_divided_damage_node
        if node := etb_divided_damage_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    if (
        "at the beginning of combat on your turn" in folded
        and "choose an opponent at random" in folded
        and "attacks that player this combat if able" in folded
    ):
        if node := _begin_combat_random_opponent_must_attack_node(material_line=material_line, **kwargs):
            return node
    return None


def _begin_combat_random_opponent_must_attack_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused,
):
    normalized = " ".join(material_line.casefold().split()).removesuffix(".")
    if normalized != (
        "at the beginning of combat on your turn, choose an opponent at random. "
        "this creature attacks that player this combat if able"
    ):
        return None
    from ..rules.condition_schema_common import controller_step_condition
    from ..semantic_runtime.static_control_04_runtime import RUHAN_CAPABILITY, RUHAN_OP

    mechanics = ("cr-400-7", "cr-507-1", "cr-508-1d", "cr-603-2")
    compiled = (
        "begin-combat-random-opponent-must-attack-v1",
        ({"op": RUHAN_OP, "p2_b4_60_version": 1, "player": "$controller"},),
        None,
        mechanics,
    )
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone="battlefield", event="step.begin",
        event_condition=controller_step_condition("beginning_combat"),
        compiled=compiled, dependencies=(RUHAN_CAPABILITY,),
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="Begin-combat random opponent attack requirement requires its trusted runtime",
    )


def _etb_each_opponent_effect_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.etb_each_opponent_effect import (
        OPPONENT_TOKEN_DEPENDENCIES,
        PARTY_DRAIN_DEPENDENCIES,
        TEMPLATE_OPPONENT_TOKEN,
        compile_etb_each_opponent_template,
    )
    compiled = compile_etb_each_opponent_template(material_line, source_is_permanent=True)
    if compiled is None:
        return None
    deps = OPPONENT_TOKEN_DEPENDENCIES if compiled[0] == TEMPLATE_OPPONENT_TOKEN else PARTY_DRAIN_DEPENDENCIES
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone="battlefield", event="permanent.enter.self",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        compiled=compiled, dependencies=deps,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="ETB each-opponent effect requires its trusted runtime",
    )


def _etb_or_attack_triggers_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.etb_or_attack_triggers import (
        ACTIVE_ZONE,
        DISTINCT_POWERS_DOUBLE_STRIKE_DEPENDENCIES,
        DRAW_EXILE_FORETELL_DEPENDENCIES,
        EVENT,
        EVENT_SUBSCRIPTIONS,
        compile_etb_or_attack_distinct_powers_double_strike,
        compile_etb_or_attack_draw_exile_foretell,
    )
    compiled = compile_etb_or_attack_distinct_powers_double_strike(material_line, source_is_permanent=True)
    deps = DISTINCT_POWERS_DOUBLE_STRIKE_DEPENDENCIES
    if compiled is None:
        compiled = compile_etb_or_attack_draw_exile_foretell(material_line, source_is_permanent=True)
        deps = DRAW_EXILE_FORETELL_DEPENDENCIES
    if compiled is None:
        return None
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone=ACTIVE_ZONE, event=EVENT,
        event_condition={"event_subscriptions": [dict(sub) for sub in EVENT_SUBSCRIPTIONS]},
        compiled=compiled, dependencies=deps,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="ETB-or-attack trigger requires its trusted runtime",
    )


def _upkeep_counter_set_pt_keyword_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.upkeep_counter_and_mill_copy import (
        ACTIVE_ZONE,
        AVEN_DEPENDENCIES,
        AVEN_MECHANIC,
        AVEN_TEMPLATE,
        CONTROLLER_UPKEEP,
        EVENT,
        upkeep_counter_set_pt_keyword_effect,
        upkeep_counter_set_pt_keyword_target_schema,
    )
    del material_line
    compiled = (
        AVEN_TEMPLATE,
        (upkeep_counter_set_pt_keyword_effect(),),
        upkeep_counter_set_pt_keyword_target_schema(),
        (AVEN_MECHANIC,),
    )
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone=ACTIVE_ZONE, event=EVENT,
        event_condition=CONTROLLER_UPKEEP, compiled=compiled, dependencies=AVEN_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="Upkeep counter set P/T and keyword requires its trusted runtime",
    )


def _upkeep_each_mill_exile_copy_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.upkeep_counter_and_mill_copy import (
        ACTIVE_ZONE,
        CONTROLLER_UPKEEP,
        EVENT,
        SHADOW_KIN_DEPENDENCIES,
        SHADOW_KIN_MECHANIC,
        SHADOW_KIN_TEMPLATE,
        upkeep_each_mill_exile_copy_effect,
    )
    del material_line
    compiled = (
        SHADOW_KIN_TEMPLATE,
        (upkeep_each_mill_exile_copy_effect(),),
        None,
        (SHADOW_KIN_MECHANIC,),
    )
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone=ACTIVE_ZONE, event=EVENT,
        event_condition=CONTROLLER_UPKEEP, compiled=compiled, dependencies=SHADOW_KIN_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="Upkeep each-player mill exile copy requires its trusted runtime",
    )


def _build_simple_trigger_node(
    *, node_id: str, line: str, span: SourceSpan, active_zone: str, event: str,
    event_condition: Mapping[str, Any] | None, compiled: Any, dependencies: Sequence[str],
    runtime_coverage: Sequence[str] = (), capability_registry: CapabilityRegistry | None,
    capability_profile: str, residuals: list[OracleResidual], reason: str,
) -> OracleNode:
    template_id, effects, target_schema, mechanics = compiled
    gate = dependency_gate(
        mechanics=mechanics, effects=effects, target_schema=target_schema,
        trusted_mechanics=frozenset(mechanics), capability_registry=capability_registry,
        capability_profile=capability_profile, explicit_capabilities=tuple(dependencies),
    )
    residual_ids = gate.blocked_residuals(residuals, text=line, span=span, reason=reason)
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span,
        active_zone=active_zone, event=event, event_condition=event_condition,
        lowerable=True, exact=not residual_ids, template_id=template_id,
        effects=effects, target_schema=target_schema, mechanics=mechanics,
        runtime_coverage=tuple(runtime_coverage), residual_ids=residual_ids,
        **gate.node_capabilities(),
    )


def _pw_entry_loyalty_node(*, node_id, line, material_line, span, card_name, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.planeswalker_entry_loyalty_counter import (
        ACTIVE_ZONE, DEPENDENCIES, EVENT, REQUIRED_COVERAGE, planeswalker_entry_loyalty_condition,
    )
    from .planeswalker_entry_loyalty_counter_templates import planeswalker_entry_loyalty_template
    compiled = planeswalker_entry_loyalty_template(material_line, source_name=card_name, source_is_permanent=True)
    if compiled is None:
        return None
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone=ACTIVE_ZONE, event=EVENT,
        event_condition=planeswalker_entry_loyalty_condition(), compiled=compiled, dependencies=DEPENDENCIES,
        runtime_coverage=tuple(sorted(REQUIRED_COVERAGE)),
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="Planeswalker entry loyalty counter movement requires its trusted runtime",
    )


def _reveal_top_split_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.reveal_top_split_hand_graveyard import DEPENDENCIES
    from .reveal_top_split_hand_graveyard_templates import reveal_top_split_hand_graveyard_template
    compiled = reveal_top_split_hand_graveyard_template(material_line, source_is_permanent=True)
    if compiled is None:
        return None
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone="battlefield", event="permanent.enter.self",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="Reveal-top split to hand/graveyard requires its trusted runtime",
    )


def _etb_look_top_keep_one_mill_rest_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.etb_look_top_keep_one_mill_rest import DEPENDENCIES
    from .etb_look_top_keep_one_mill_rest_templates import etb_look_top_keep_one_mill_rest_template
    compiled = etb_look_top_keep_one_mill_rest_template(material_line, source_is_permanent=True)
    if compiled is None:
        return None
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone="battlefield", event="permanent.enter.self",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="ETB private look-top keep-one mill-rest requires its trusted runtime",
    )


def _etb_mill_return_type_or_counter_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.etb_mill_return_type_or_counter import DEPENDENCIES
    from .etb_mill_return_type_or_counter_templates import etb_mill_return_type_or_counter_template
    compiled = etb_mill_return_type_or_counter_template(material_line, source_is_permanent=True)
    if compiled is None:
        return None
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone="battlefield", event="permanent.enter.self",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="ETB mill-return-type-or-counter requires its trusted runtime",
    )


def _etb_opp_sac_pay_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.etb_opponent_sacrifice_unless_pay import DEPENDENCIES
    from .etb_opponent_sacrifice_unless_pay_templates import etb_opponent_sacrifice_unless_pay_template
    compiled = etb_opponent_sacrifice_unless_pay_template(material_line, source_is_permanent=True)
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone="battlefield", event="permanent.enter.self",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="ETB opponent sacrifice-unless-pay requires its trusted runtime",
    ) if compiled is not None else None


def _etb_hand_exile_ltb_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.etb_hand_exile_until_ltb import DEPENDENCIES
    from .etb_hand_exile_until_ltb_templates import etb_hand_exile_linked_template, etb_hand_exile_until_ltb_template, ltb_hand_return_linked_template
    for event, fn in (
        ("permanent.enter.self", etb_hand_exile_until_ltb_template),
        ("permanent.enter.self", etb_hand_exile_linked_template),
        ("permanent.leave.self", ltb_hand_return_linked_template),
    ):
        if (compiled := fn(material_line, source_is_permanent=True)) is not None:
            return _build_simple_trigger_node(
                node_id=node_id, line=line, span=span, active_zone="battlefield", event=event,
                event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
                compiled=compiled, dependencies=DEPENDENCIES,
                capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
                reason="ETB hand exile until LTB requires its trusted runtime",
            )
    return None


def _etb_each_kind_counter_adjust_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.etb_each_kind_counter_adjust import ACTIVE_ZONE, DEPENDENCIES, EVENT
    from .etb_each_kind_counter_adjust_templates import etb_each_kind_counter_adjust_template
    compiled = etb_each_kind_counter_adjust_template(material_line)
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone=ACTIVE_ZONE, event=EVENT,
        event_condition=None, compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="ETB each-kind counter adjustment requires its trusted runtime",
    ) if compiled is not None else None


def _etb_sacrifice_unless_random_discard_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.etb_sacrifice_unless_random_discard import DEPENDENCIES
    from .etb_sacrifice_unless_random_discard_templates import etb_sacrifice_unless_random_discard_template
    compiled = etb_sacrifice_unless_random_discard_template(material_line, source_is_permanent=True)
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone="battlefield", event="permanent.enter.self",
        event_condition=None, compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="ETB sacrifice-unless-random-discard requires its trusted runtime",
    ) if compiled is not None else None


def _blocked_shrink_beyond_first_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.blocked_shrink_beyond_first import DEPENDENCIES, blocked_shrink_beyond_first_condition
    from .blocked_shrink_beyond_first_templates import blocked_shrink_beyond_first_template
    compiled = blocked_shrink_beyond_first_template(material_line)
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone="battlefield", event="creature.becomes_blocked",
        event_condition=blocked_shrink_beyond_first_condition(), compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="Blocked-beyond-first shrink requires its trusted runtime",
    ) if compiled is not None else None


def _etb_any_player_sac_land_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.etb_any_player_sac_land_top_library import DEPENDENCIES
    from .etb_any_player_sac_land_top_library_templates import etb_any_player_sac_land_top_library_template
    compiled = etb_any_player_sac_land_top_library_template(material_line, source_is_permanent=True)
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone="battlefield", event="permanent.enter.self",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"}, compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="ETB any-player sacrifice land requires its trusted runtime",
    ) if compiled is not None else None


def _upkeep_destroy_least_power_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.upkeep_destroy_least_power_self_sac import CONTROLLER_UPKEEP, DEPENDENCIES
    from .upkeep_destroy_least_power_self_sac_templates import upkeep_destroy_least_power_template
    compiled = upkeep_destroy_least_power_template(material_line, source_is_permanent=True)
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone="battlefield", event="step.begin",
        event_condition=CONTROLLER_UPKEEP, compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="Upkeep destroy least power requires its trusted runtime",
    ) if compiled is not None else None


def _alone_combat_death_exile_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.alone_combat_death_exile import (
        ACTIVE_ZONE, DEPENDENCIES, EVENT, alone_combat_death_event_condition,
    )
    from .alone_combat_death_exile_templates import alone_combat_death_exile_template
    compiled = alone_combat_death_exile_template(material_line, source_is_permanent=True)
    if compiled is None:
        return None
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone=ACTIVE_ZONE, event=EVENT,
        event_condition=alone_combat_death_event_condition(), compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="Alone-combat death exile and investigate requires its trusted runtime",
    )


def _self_death_next_upkeep_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.soulbond_death_return import ACTIVE_ZONE, DEPENDENCIES, EVENT
    from .soulbond_death_return_templates import self_death_next_upkeep_return_template
    compiled = self_death_next_upkeep_return_template(material_line, source_is_permanent=True)
    if compiled is None:
        return None
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone=ACTIVE_ZONE, event=EVENT,
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="Self-death optional next-upkeep return requires its trusted runtime",
    )
