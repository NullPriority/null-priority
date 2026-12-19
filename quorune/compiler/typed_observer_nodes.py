"""Compile exact observer-owned trigger shapes before generic rules text."""

from .first_cast_reveal import first_cast_reveal_node
from .florian_top_selection import florian_node
from .level_up_granted_attack import level_up_granted_attack_node
from .token_attack_play import token_attack_play_node
from .attacker_cadet import attacker_damage_node
from .controlled_connive_trigger import controlled_connive_node
from .death_or_exile import death_or_exile_node
from .hero_exile_batch import hero_exile_batch_node
from .graveyard_entry_counters import graveyard_entry_counter_node
from .monarch_combat_creatures import monarch_combat_creatures_node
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
from .end_step_sacrifice_reveal_lesser import end_step_sacrifice_reveal_lesser_node
from .industrial_advancement import industrial_advancement_node
from .boonweaver_giant import boonweaver_giant_node
from .sycorax_commander import sycorax_commander_node
from .cait_sith_fortune_teller import cait_sith_fortune_teller_node
from .mysterious_stranger import mysterious_stranger_node
from .etb_mana_spent_return import etb_mana_spent_return_node


def _optional_equipment_set_node(*, node_id, line, material_line, span, capability_registry,
                                 capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.attachment_actions import equipment_set_effect
    from ..rules.attachment_action_capability_shapes import equipment_set_dependencies
    from .fixed_attachment_templates import optional_equipment_set_schema
    from .dependency_gate import explicit_capabilities_gate
    from .fixed_public_multi_event_bindings import _source_pair_spec
    from .ir_model import OracleNode, append_residual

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
    gate = explicit_capabilities_gate(
        (*binding.capabilities, *required, "trigger.event.normalized_zone_change",
         "trigger.effect.fixed_event", "trigger.placement.apnap"),
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Optional Equipment set requires its original event and complete target group",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event=binding.event, event_condition=binding.condition, effects=effects, target_schema=target,
        template_id="optional-equipment-set-v1", lowerable=True, exact=not blocked,
        residual_ids=blocked, mechanics=mechanics, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )



def _slime_counter_entry_attack_node(*, node_id, line, material_line, span, capability_registry,
                                     capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..native_rules import native
    from ..rules.node_capability_shapes import fixed_counter_placement_target_set_node_capabilities
    from .dependency_gate import explicit_capabilities_gate
    from .fixed_public_multi_event_bindings import _source_pair_spec
    from .ir_model import OracleNode, append_residual

    if not native.is_slime_counter_entry_attack_text(material_line):
        return None
    binding = _source_pair_spec(pair="enters or attacks", body="Put a slime counter on up to one other target creature.")
    target = {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
              "source_exclusion": True, "up_to": 1}
    effects = ({"op": "place_counters_on_targets", "cards": "$targets", "maximum_targets": 1,
                "counter": "slime", "amount": 1, "source": "$source"},)
    mechanics = ("cr-603-handling-triggered-abilities", "cr-122-counters", "cr-115-targets")
    gate = explicit_capabilities_gate(
        (*binding.capabilities, *fixed_counter_placement_target_set_node_capabilities(
            effects=effects, target_schema=target, mechanic_ids=mechanics,
        ), "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap"),
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Slime counter placement requires its source entry or attack and optional other-creature target",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event=binding.event, event_condition=binding.condition, effects=effects, target_schema=target,
        template_id="source-entry-or-attack-slime-counter-v1", lowerable=True, exact=not blocked,
        residual_ids=blocked, mechanics=mechanics, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def _noncast_illusion_copy_node(*, node_id, line, material_line, span, capability_registry,
                                 capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..native_rules import native
    from ..rules.noncast_entry_illusion_copy import DEPENDENCIES, TEMPLATE, condition, instruction
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual

    if not native.TokenCopyCompiler.is_noncast_illusion_entry_copy_text(material_line):
        return None
    gate = explicit_capabilities_gate(DEPENDENCIES, capability_registry=capability_registry,
                                      capability_profile=capability_profile)
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Illusion copying requires the original uncast creature and copiable values",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="creature.enter", event_condition=condition(), effects=(instruction(),), template_id=TEMPLATE,
        lowerable=True, exact=not blocked, residual_ids=blocked,
        mechanics=("cr-603-handling-triggered-abilities", "cr-707-copying-objects", "cr-111-tokens", "fixed-token-copy"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"),
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def _deathtouch_combat_poison_node(*, node_id, line, material_line, span, capability_registry,
                                   capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..native_rules import native
    from ..rules.event_player_result_shapes import (
        DEATHTOUCH_COMBAT_POISON_DEPENDENCIES, DEATHTOUCH_COMBAT_POISON_TEMPLATE,
        deathtouch_combat_poison_condition, deathtouch_combat_poison_effect,
    )
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual

    text = " ".join(material_line.split())
    if not native.DamageEventBindings.is_controlled_deathtouch_combat_poison_text(text):
        return None
    gate = explicit_capabilities_gate(DEATHTOUCH_COMBAT_POISON_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile)
    blocked = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="The poison result requires the original deathtouch combat dealer and damaged player",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="damage.dealt", event_condition=deathtouch_combat_poison_condition(),
        effects=(deathtouch_combat_poison_effect(),), template_id=DEATHTOUCH_COMBAT_POISON_TEMPLATE,
        lowerable=True, exact=not blocked, residual_ids=blocked, mechanics=("cr-603-handling-triggered-abilities",),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (), capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def _chosen_opponent_hand_surplus_node(*, node_id, line, material_line, span, capability_registry,
                                         capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..native_rules import native
    from ..rules.chosen_opponent_hand_surplus import DEPENDENCIES, TEMPLATE, instruction
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual

    if not native.is_entry_chosen_opponent_hand_surplus_text(material_line):
        return None
    gate = explicit_capabilities_gate(DEPENDENCIES, capability_registry=capability_registry,
                                      capability_profile=capability_profile)
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="The source entry needs its untargeted opponent choice and public hand comparison",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="permanent.enter.self", effects=(instruction(),), template_id=TEMPLATE,
        lowerable=True, exact=not blocked, residual_ids=blocked, mechanics=("cr-603-handling-triggered-abilities",),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (), capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def typed_observer_node(*, card_name, **source):
    return (_chosen_opponent_hand_surplus_node(**source)
            or _deathtouch_combat_poison_node(**source)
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
            or end_step_sacrifice_reveal_lesser_node(**source)
            or industrial_advancement_node(**source)
            or boonweaver_giant_node(**source)
            or sycorax_commander_node(**source)
            or cait_sith_fortune_teller_node(**source)
            or mysterious_stranger_node(**source)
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
            or monarch_combat_creatures_node(**source)
            or graveyard_entry_counter_node(card_name=card_name, **source)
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
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual

    if not native.is_equipped_death_shared_type_reveal_text(material_line):
        return None
    gate = explicit_capabilities_gate(DEPENDENCIES, capability_registry=capability_registry,
                                      capability_profile=capability_profile)
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Equipped death reveal requires the attached creature's committed creature types",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="creature.dies", event_condition=condition(), effects=(instruction(),), template_id=TEMPLATE,
        lowerable=True, exact=not blocked, residual_ids=blocked,
        mechanics=("cr-603-handling-triggered-abilities", REVEAL_UNTIL_MECHANIC),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (), capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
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
        postcombat_damage_life_draw_node, karazikar_attack_node,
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
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual

    if not native.is_second_cast_prowess_attachment_text(material_line):
        return None
    effect = optional_created_token_attachment_effect()
    if effect is None:
        return None
    gate = explicit_capabilities_gate(validate_created_token_attachment(effect),
        capability_registry=capability_registry, capability_profile=capability_profile)
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Prowess token attachment requires the original second cast and actual created creature",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="spell.cast", event_condition=second_controller_cast_condition(), effects=(effect,),
        template_id=OPTIONAL_CREATED_TOKEN_ATTACHMENT_TEMPLATE, lowerable=True, exact=not blocked,
        residual_ids=blocked, mechanics=("cr-603-handling-triggered-abilities", "cr-701-3-attach",
                                        *effect["token_mechanics"]),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (), capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def _historic_cast_source_untap_node(*, card_name, node_id, line, material_line, span, capability_registry,
                                      capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..native_rules import native
    from ..rules.source_references import SourceReferenceSpec
    from ..rules.tap_state_capability_shapes import targeted_tap_state_node_capabilities
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual
    from .spell_cast_predicates import fixed_spell_cast_binding_spec

    name = native.EntryCharacteristicPlans.historic_source_untap_subject(material_line)
    if name is None or not SourceReferenceSpec(card_name).matches(name):
        return None
    cast = fixed_spell_cast_binding_spec(material_line)
    if cast is None:
        return None
    effects = ({"op": "untap", "card": "$source.zone_object"},)
    mechanics = ("cr-603-handling-triggered-abilities", "tap-and-untap")
    gate = explicit_capabilities_gate(
        (*targeted_tap_state_node_capabilities(effects=effects, target_schema=None, mechanic_ids=mechanics),
         "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event", "trigger.placement.apnap"),
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Historic source untap requires the original controller's cast and untap rule",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="spell.cast", event_condition=cast.subject.event_condition, effects=effects,
        template_id="historic-cast-source-untap-v1", lowerable=True, exact=not blocked, residual_ids=blocked,
        mechanics=mechanics, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
