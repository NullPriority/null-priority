"""Compile exact observer-owned trigger shapes before generic rules text."""

from .impulse_access_templates import optional_latest_cast_node
from .first_cast_reveal import first_cast_reveal_node
from .florian_top_selection import florian_node
from .level_up_granted_attack import level_up_granted_attack_node
from .token_attack_play import token_attack_play_node
from .attacker_cadet import attacker_damage_node
from .connive_templates import combat_keyword_connive_node
from .discard_result_templates import land_discard_life_node
from .controlled_connive_trigger import controlled_connive_node
from .death_or_exile import death_or_exile_node
from .hero_exile_batch import hero_exile_batch_node
from .graveyard_entry_counters import graveyard_entry_counter_node
from .monarch_templates import intervening_monarch_node
from .monarch_combat_creatures import monarch_combat_creatures_node
from .monarch_combat_hand_tax_templates import monarch_combat_hand_tax_node
from .bounty_target_and_death import bounty_node
from .fight_block_group_draw import fight_block_node
from .hybrid_combat_payment import hybrid_combat_node
from .token_entry_resolution_ordinal import token_entry_ordinal_node
from .landfall_resolution_ordinal import landfall_ordinal_node
from .opponent_upkeep_impulse_draw_replacement import opponent_upkeep_impulse_draw_replacement_node
from .noncreature_cast_collection_sacrifice import noncreature_cast_collection_sacrifice_node
from .draw_step_exile_land_or_free_cast import draw_step_exile_land_or_free_cast_node
from .attached_attack_power_unblockable import attached_attack_power_unblockable_node
from .tap_enchanted_unattach_equipment import tap_enchanted_unattach_equipment_node
from .self_death_exile_reflexive import self_death_exile_reflexive_node
from .entry_pay_life_counters import entry_pay_life_counters_node
from .hit_counter_combat_exile import hit_counter_combat_exile_node
from .end_step_total_toughness import end_step_total_toughness_node
from .sacrifice_reveal_creature_demon import sacrifice_reveal_creature_demon_node
from .attack_exile_until_nonland import attack_exile_until_nonland_node
from ..rules import (
    end_step_sacrifice_reveal_lesser as _end_step_sacrifice_reveal_lesser_rules,
    industrial_advancement as _industrial_advancement_rules,
    mysterious_stranger as _mysterious_stranger_rules,
    sycorax_commander as _sycorax_commander_rules,
)
from .boonweaver_giant import boonweaver_giant_node
from .cait_sith_fortune_teller import cait_sith_fortune_teller_node
from .etb_mana_spent_return import etb_mana_spent_return_node
from .gated_node import build_gated_triggered_node


_RULES_TRIGGERED_NODE_SPECS = {
    "end_step_sacrifice_reveal_lesser": (
        _end_step_sacrifice_reveal_lesser_rules,
        "End-step sacrifice reveal lesser requires optional choice, sacrifice, and reveal-until",
        "reveal-until-library-selection",
    ),
    "industrial_advancement": (
        _industrial_advancement_rules,
        "Industrial Advancement requires optional choice, sacrifice, and library selection",
        "cr-701-17-sacrifice",
    ),
    "sycorax_commander": (
        _sycorax_commander_rules,
        "Sycorax Commander requires damage, draw, discard, and choice capabilities",
        "cr-701-55-villainous-choice",
    ),
    "mysterious_stranger": (
        _mysterious_stranger_rules,
        "Mysterious Stranger requires graveyard exile, random selection, and copy-cast capabilities",
        "cr-707-12-casting-card-copies",
    ),
}


def _build_rules_triggered_node(
    spec_key, *, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    rules_module, reason, second_mechanic = _RULES_TRIGGERED_NODE_SPECS[spec_key]
    if not rules_module.matches_clause(material_line):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=rules_module.DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=rules_module.EVENT, event_condition=rules_module.EVENT_CONDITION,
        reason=reason, template_id=rules_module.TEMPLATE, effects=(rules_module.instruction(),),
        mechanics=("cr-603-handling-triggered-abilities", second_mechanic),
    )


def _optional_equipment_set_node(*, node_id, line, material_line, span, capability_registry,
                                 capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.attachment_actions import equipment_set_effect
    from ..rules.attachment_action_capability_shapes import equipment_set_dependencies
    from .fixed_attachment_templates import optional_equipment_set_schema
    from .fixed_public_multi_event_bindings import _source_pair_spec

    lead, _, body = material_line.partition(", ")
    if lead.casefold() != "whenever this creature enters or attacks":
        return None
    target = optional_equipment_set_schema(body)
    if target is None:
        return None
    binding = _source_pair_spec(pair="enters or attacks", body=body)
    effects = ({"op": "offer_optional_effect", "player": "$controller", "effects": [equipment_set_effect()]},)
    mechanics = ("cr-603-handling-triggered-abilities", "cr-701-3-attach", "cr-115-targets", "any-number-target-set")
    required = equipment_set_dependencies(effects=effects, target_schema=target, mechanic_ids=mechanics)
    if not required:
        return None
    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span,
        dependencies=(*binding.capabilities, *required, 'trigger.event.normalized_zone_change', 'trigger.effect.fixed_event', 'trigger.placement.apnap'),
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event=binding.event,
        reason='Optional Equipment set requires its original event and complete target group',
        template_id='optional-equipment-set-v1', effects=effects, event_condition=binding.condition,
        target_schema=target, mechanics=mechanics,
    )



def _slime_counter_entry_attack_node(*, node_id, line, material_line, span, capability_registry,
                                     capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..native_rules import native
    from ..rules.node_capability_shapes import fixed_counter_placement_target_set_node_capabilities
    from .fixed_public_multi_event_bindings import _source_pair_spec

    if not native.is_slime_counter_entry_attack_text(material_line):
        return None
    binding = _source_pair_spec(pair="enters or attacks", body="Put a slime counter on up to one other target creature.")
    target = {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
              "source_exclusion": True, "up_to": 1}
    effects = ({"op": "place_counters_on_targets", "cards": "$targets", "maximum_targets": 1,
                "counter": "slime", "amount": 1, "source": "$source"},)
    mechanics = ("cr-603-handling-triggered-abilities", "cr-122-counters", "cr-115-targets")
    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span,
        dependencies=(*binding.capabilities, *fixed_counter_placement_target_set_node_capabilities(effects=effects, target_schema=target, mechanic_ids=mechanics), 'trigger.event.normalized_zone_change', 'trigger.effect.fixed_event', 'trigger.placement.apnap'),
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event=binding.event,
        reason='Slime counter placement requires its source entry or attack and optional other-creature target',
        template_id='source-entry-or-attack-slime-counter-v1', effects=effects,
        event_condition=binding.condition, target_schema=target, mechanics=mechanics,
    )


def _noncast_illusion_copy_node(*, node_id, line, material_line, span, capability_registry,
                                 capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..native_rules import native
    from ..rules.noncast_entry_illusion_copy import DEPENDENCIES, TEMPLATE, condition, instruction

    if not native.TokenCopyCompiler.is_noncast_illusion_entry_copy_text(material_line):
        return None
    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='creature.enter',
        reason='Illusion copying requires the original uncast creature and copiable values',
        template_id=TEMPLATE, effects=(instruction(),), event_condition=condition(),
        mechanics=('cr-603-handling-triggered-abilities', 'cr-707-copying-objects', 'cr-111-tokens', 'fixed-token-copy'),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, 'intervening_condition'),
    )


def _deathtouch_combat_poison_node(*, node_id, line, material_line, span, capability_registry,
                                   capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..native_rules import native
    from ..rules.event_player_result_shapes import (
        DEATHTOUCH_COMBAT_POISON_DEPENDENCIES, DEATHTOUCH_COMBAT_POISON_TEMPLATE,
        deathtouch_combat_poison_condition, deathtouch_combat_poison_effect,
    )

    text = " ".join(material_line.split())
    if not native.DamageEventBindings.is_controlled_deathtouch_combat_poison_text(text):
        return None
    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEATHTOUCH_COMBAT_POISON_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='damage.dealt',
        reason='The poison result requires the original deathtouch combat dealer and damaged player',
        template_id=DEATHTOUCH_COMBAT_POISON_TEMPLATE, effects=(deathtouch_combat_poison_effect(),),
        event_condition=deathtouch_combat_poison_condition(),
        mechanics=('cr-603-handling-triggered-abilities',),
    )


def _chosen_opponent_hand_surplus_node(*, node_id, line, material_line, span, capability_registry,
                                         capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..native_rules import native
    from ..rules.chosen_opponent_hand_surplus import DEPENDENCIES, TEMPLATE, instruction

    if not native.is_entry_chosen_opponent_hand_surplus_text(material_line):
        return None
    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='permanent.enter.self',
        reason='The source entry needs its untargeted opponent choice and public hand comparison',
        template_id=TEMPLATE, effects=(instruction(),), mechanics=('cr-603-handling-triggered-abilities',),
    )


def typed_observer_node(*, card_name, **source):
    return (_chosen_opponent_hand_surplus_node(**source)
            or _deathtouch_combat_poison_node(**source)
            or optional_latest_cast_node(**source)
            or first_cast_reveal_node(**source)
            or token_entry_ordinal_node(**source)
            or landfall_ordinal_node(card_name=card_name, **source)
            or opponent_upkeep_impulse_draw_replacement_node(**source)
            or noncreature_cast_collection_sacrifice_node(**source)
            or draw_step_exile_land_or_free_cast_node(**source)
            or attached_attack_power_unblockable_node(**source)
            or tap_enchanted_unattach_equipment_node(**source)
            or self_death_exile_reflexive_node(card_name=card_name, **source)
            or entry_pay_life_counters_node(**source)
            or hit_counter_combat_exile_node(card_name=card_name, **source)
            or end_step_total_toughness_node(**source)
            or sacrifice_reveal_creature_demon_node(card_name=card_name, **source)
            or attack_exile_until_nonland_node(card_name=card_name, **source)
            or _build_rules_triggered_node("end_step_sacrifice_reveal_lesser", **source)
            or _build_rules_triggered_node("industrial_advancement", **source)
            or boonweaver_giant_node(**source)
            or _build_rules_triggered_node("sycorax_commander", **source)
            or cait_sith_fortune_teller_node(**source)
            or _build_rules_triggered_node("mysterious_stranger", **source)
            or etb_mana_spent_return_node(card_name=card_name, **source)
            or _optional_second_cast_token_attachment_node(**source)
            or bounty_node(**source)
            or fight_block_node(**source)
            or hybrid_combat_node(**source)
            or _optional_equipment_set_node(**source)
            or _slime_counter_entry_attack_node(**source)
            or level_up_granted_attack_node(card_name=card_name, **source)
            or token_attack_play_node(**source)
            or _noncast_illusion_copy_node(**source)
            or florian_node(**source)
            or intervening_monarch_node(**source)
            or monarch_combat_creatures_node(**source)
            or monarch_combat_hand_tax_node(**source)
            or graveyard_entry_counter_node(card_name=card_name, **source)
            or land_discard_life_node(**source)
            or combat_keyword_connive_node(card_name=card_name, **source)
            or controlled_connive_node(**source)
            or death_or_exile_node(card_name=card_name, **source)
            or hero_exile_batch_node(**source)
            or _historic_cast_source_untap_node(card_name=card_name, **source)
            or attacker_damage_node(**source))


def _equipped_death_reveal_node(*, node_id, line, material_line, span, capability_registry,
                                capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..native_rules import native
    from ..reveal_until_library_selection_model import REVEAL_UNTIL_MECHANIC
    from ..rules.equipped_death_reveal import DEPENDENCIES, TEMPLATE, condition, instruction

    if not native.is_equipped_death_shared_type_reveal_text(material_line):
        return None
    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='creature.dies',
        reason="Equipped death reveal requires the attached creature's committed creature types",
        template_id=TEMPLATE, effects=(instruction(),), event_condition=condition(),
        mechanics=('cr-603-handling-triggered-abilities', REVEAL_UNTIL_MECHANIC),
    )


def _attack_aura_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    text = " ".join(material_line.casefold().split())
    if text == ("whenever you attack enchanted player, that player loses 2 life. "
                "you draw a card and gain 2 life."):
        from ..rules.defended_attack_draw import ENCHANTED_ATTACK_TEMPLATE as template

        mechanics = ("cr-603-handling-triggered-abilities", "cr-119-life")
    elif text == "whenever a player attacks you, you may attach this aura to that player.":
        from ..rules.defended_attack_draw import ATTACKER_AURA_TEMPLATE as template

        mechanics = ("cr-603-handling-triggered-abilities", "cr-701-3-attach", "fixed-optional-effect-choice")
    else:
        return None
    from ..attack_batch_model import DIRECT_PLAYER_ATTACK_EVENT
    from ..rules.defended_attack_draw import attack_aura_result
    from .gated_node import build_gated_triggered_node

    condition, effects, dependencies = attack_aura_result(template)
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=dependencies,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event=DIRECT_PLAYER_ATTACK_EVENT, template_id=template, event_condition=condition,
        effects=effects, mechanics=mechanics,
        reason="A direct attack Aura requires its declared players, attachment and ordered result",
    )


def specific_observer_node(*, card_name, **source):
    from .sorcerer_class_cast_damage import node as sorcerer_class_cast_damage_node
    from .discarded_creature_zombie_copy import node as discarded_creature_zombie_copy_node
    from .postcombat_damage_life_draw import node as postcombat_damage_life_draw_node
    from .karazikar_attacks import node as karazikar_attack_node
    from .suspect_templates import infinity_end_step_blink_node, infinity_upkeep_reanimation_node
    from .delayed_object_templates import controlled_death_delayed_return_node
    from .linked_landfall_play_nodes import linked_landfall_play_node
    from .graveyard_creature_permission_nodes import nonhand_cast_entry_haste_node
    from .combat_enchantment_copy import combat_enchantment_copy_node
    from .sphinx_attack_mill_cast import sphinx_attack_mill_node
    from .color_cast_land_counter import color_cast_land_counter_node

    for compiler in (
        _equipped_death_reveal_node, sorcerer_class_cast_damage_node, discarded_creature_zombie_copy_node,
        postcombat_damage_life_draw_node, karazikar_attack_node, _attack_aura_node,
        nonhand_cast_entry_haste_node, infinity_upkeep_reanimation_node,
    ):
        if (node := compiler(**source)) is not None:
            return node
    return (infinity_end_step_blink_node(card_name=card_name, **source)
            or controlled_death_delayed_return_node(card_name=card_name, **source)
            or linked_landfall_play_node(**source)
            or combat_enchantment_copy_node(card_name=card_name, **source)
            or sphinx_attack_mill_node(**source)
            or typed_observer_node(card_name=card_name, **source)
            or color_cast_land_counter_node(**source))


def _optional_second_cast_token_attachment_node(*, node_id, line, material_line, span, capability_registry,
                                                 capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..native_rules import native
    from ..rules.attachment_actions import (
        OPTIONAL_CREATED_TOKEN_ATTACHMENT_TEMPLATE, optional_created_token_attachment_effect,
        validate_created_token_attachment,
    )
    from ..rules.cast_spell_suspend import second_controller_cast_condition

    if not native.is_second_cast_prowess_attachment_text(material_line):
        return None
    effect = optional_created_token_attachment_effect()
    if effect is None:
        return None
    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=validate_created_token_attachment(effect),
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='spell.cast',
        reason='Prowess token attachment requires the original second cast and actual created creature',
        template_id=OPTIONAL_CREATED_TOKEN_ATTACHMENT_TEMPLATE, effects=(effect,),
        event_condition=second_controller_cast_condition(),
        mechanics=('cr-603-handling-triggered-abilities', 'cr-701-3-attach', *effect['token_mechanics']),
    )


def _historic_cast_source_untap_node(*, card_name, node_id, line, material_line, span, capability_registry,
                                      capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..native_rules import native
    from ..rules.source_references import SourceReferenceSpec
    from ..rules.tap_state_capability_shapes import targeted_tap_state_node_capabilities
    from .spell_cast_predicates import fixed_spell_cast_binding_spec

    name = native.EntryCharacteristicPlans.historic_source_untap_subject(material_line)
    if name is None or not SourceReferenceSpec(card_name).matches(name):
        return None
    cast = fixed_spell_cast_binding_spec(material_line)
    if cast is None:
        return None
    effects = ({"op": "untap", "card": "$source.zone_object"},)
    mechanics = ("cr-603-handling-triggered-abilities", "tap-and-untap")
    from .gated_node import build_gated_triggered_node
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span,
        dependencies=(*targeted_tap_state_node_capabilities(effects=effects, target_schema=None, mechanic_ids=mechanics), 'trigger.event.normalized_spell_cast', 'trigger.effect.fixed_event', 'trigger.placement.apnap'),
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='spell.cast',
        reason="Historic source untap requires the original controller's cast and untap rule",
        template_id='historic-cast-source-untap-v1', effects=effects,
        event_condition=cast.subject.event_condition, mechanics=mechanics,
    )
