"""Covered-mechanic projection from fine-grained capability dependencies."""

from __future__ import annotations

from typing import Iterable

from .affected_player_choice_coverage import (
    affected_player_choice_covered_mechanics as _affected_player_choice_covered_mechanics,
)
from .attachment_action_capability_shapes import attachment_action_covered_mechanics
from .capability_mechanic_gates import (
    _ECHO_MECHANIC,
    _EXILE_MECHANIC,
    _fixed_modal_covered_mechanics,
    _return_to_hand_covered_mechanics,
    _shape_gated_covered_mechanics,
    additional_cost_covered_mechanics,
)
from .counter_placement_capability_shapes import counter_placement_covered_mechanics
from .creature_power_damage_capability_shapes import (
    fixed_creature_power_damage_covered_mechanics,
)
from .destruction_regeneration_capability_shapes import (
    regeneration_covered_mechanics as _regeneration_covered_mechanics,
)
from .mechanic_capability_dependencies import MECHANIC_CAPABILITY_DEPENDENCIES
from .node_capability_shapes import stack_counter_covered_mechanics
from .public_zone_move_capability_shapes import (
    TRIGGERED_SOURCE_EXILE_MECHANIC,
    fixed_owner_zone_move_covered_mechanics,
)
from .reanimation_capability_shapes import fixed_target_reanimation_covered_mechanics
from .token_creation_capability_shapes import fixed_token_creation_covered_mechanics
from .transform_capability_shapes import TRIGGERED_SOURCE_TRANSFORM_MECHANIC


def _lazy_family_covered_mechanics(supplied: set[str]) -> set[str]:
    from .tempt_draw_token import CAPABILITY as tempt_capability, MECHANIC as tempt_mechanic
    from .artifact_search_exchange import (
        ARTIFACT_SEARCH_EXCHANGE_CAPABILITY,
        ARTIFACT_SEARCH_EXCHANGE_MECHANIC,
    )
    from ..resolution_conditions import RESOLUTION_CONDITION_CAPABILITY, RESOLUTION_CONDITION_MECHANIC
    from .foretold_spell_conditions import FORETOLD_CAST_CAPABILITY, FORETOLD_CAST_MECHANIC
    from ..semantic_choices.energy_source_maintenance import (
        ENERGY_SOURCE_MAINTENANCE_CAPABILITY,
        ENERGY_SOURCE_MAINTENANCE_MECHANIC,
    )
    from .airbend_target_announcement import (
        TARGET_ANNOUNCEMENT_AIRBEND_CAPABILITY,
        TARGET_ANNOUNCEMENT_AIRBEND_MECHANIC,
    )
    from .announced_x_decayed_counters import (
        ANNOUNCED_X_DECAYED_CAPABILITY,
        ANNOUNCED_X_DECAYED_MECHANIC,
    )
    from .legend_of_yangchen import (
        AIRBEND_OTHER_NONLAND_CAPABILITY,
        AIRBEND_OTHER_NONLAND_MECHANIC,
        YANGCHEN_CH1_CAPABILITY,
        YANGCHEN_CH1_MECHANIC,
        YANGCHEN_CH2_CAPABILITY,
        YANGCHEN_CH2_MECHANIC,
    )
    from .summon_brynhildr import (
        BRYNHILDR_CH1_CAPABILITY,
        BRYNHILDR_CH1_MECHANIC,
        BRYNHILDR_CH23_CAPABILITY,
        BRYNHILDR_CH23_MECHANIC,
    )
    from .liliana_heretical_healer import (
        LILIANA_EMBLEM_CAPABILITY,
        LILIANA_EMBLEM_MECHANIC,
        LILIANA_FRONT_CAPABILITY,
        LILIANA_FRONT_MECHANIC,
        LILIANA_MINUS_X_CAPABILITY,
        LILIANA_MINUS_X_MECHANIC,
    )

    pairs = (
        (tempt_capability, tempt_mechanic),
        (ARTIFACT_SEARCH_EXCHANGE_CAPABILITY, ARTIFACT_SEARCH_EXCHANGE_MECHANIC),
        (RESOLUTION_CONDITION_CAPABILITY, RESOLUTION_CONDITION_MECHANIC),
        (FORETOLD_CAST_CAPABILITY, FORETOLD_CAST_MECHANIC),
        (ENERGY_SOURCE_MAINTENANCE_CAPABILITY, ENERGY_SOURCE_MAINTENANCE_MECHANIC),
        (TARGET_ANNOUNCEMENT_AIRBEND_CAPABILITY, TARGET_ANNOUNCEMENT_AIRBEND_MECHANIC),
        (ANNOUNCED_X_DECAYED_CAPABILITY, ANNOUNCED_X_DECAYED_MECHANIC),
        (YANGCHEN_CH1_CAPABILITY, YANGCHEN_CH1_MECHANIC),
        (YANGCHEN_CH2_CAPABILITY, YANGCHEN_CH2_MECHANIC),
        (AIRBEND_OTHER_NONLAND_CAPABILITY, AIRBEND_OTHER_NONLAND_MECHANIC),
        (BRYNHILDR_CH1_CAPABILITY, BRYNHILDR_CH1_MECHANIC),
        (BRYNHILDR_CH23_CAPABILITY, BRYNHILDR_CH23_MECHANIC),
        (LILIANA_FRONT_CAPABILITY, LILIANA_FRONT_MECHANIC),
        (LILIANA_MINUS_X_CAPABILITY, LILIANA_MINUS_X_MECHANIC),
        (LILIANA_EMBLEM_CAPABILITY, LILIANA_EMBLEM_MECHANIC),
    )
    covered = {mech for cap, mech in pairs if cap in supplied}
    from .modal_command_leaves import SHARED_X_COMMAND_DEPENDENCIES, SHARED_X_COMMAND_MODAL_MECHANIC
    from .active_opponent_graveyard_entry import DEPENDENCIES as ACTIVE_OPP_GY_DEPS, MECHANIC as ACTIVE_OPP_GY_MECH
    if set(SHARED_X_COMMAND_DEPENDENCIES) <= supplied:
        covered.add(SHARED_X_COMMAND_MODAL_MECHANIC)
    if set(ACTIVE_OPP_GY_DEPS) <= supplied:
        covered.add(ACTIVE_OPP_GY_MECH)
    from . import (
        bounty_counter_death_reward as _m_bounty,
        colored_hand_reveal_shrink as _m_crev,
        copy_single_target_all_others as _m_cpys,
        cycling_gy_batch_return as _m_cycb,
        dual_opponent_offering as _m_dual,
        dynamic_punisher_sacrifice as _m_puns,
        each_player_reveal_mv_loss as _m_epmv,
        extra_turn_player_protection as _m_etpp,
        gy_free_spell_cast_exile as _m_gyfr,
        land_search_recipient as _m_lrec,
        life_gained_pay_token as _m_lgpt,
        opponent_gy_library_reanimate as _m_oglr,
        optional_pay_x_search as _m_opxs,
        prowl_paid_etb as _m_prwl,
        sac_power_loss_or_penalty as _m_sacp,
        subtype_sacrifice_reflexive as _m_ssrf,
        turn_died_gy_batch_return as _m_tdbr,
        variable_mv_gy_exile_token as _m_vmge,
        enchanted_death_lesser_mv_hand as _m_edlm,
        opponent_attack_treasure_trigger as _m_oatt,
        unplayed_opponent_land_entry as _m_uole,
        planeswalker_entry_loyalty_counter as _m_pelc,
        reveal_top_split_hand_graveyard as _m_rtsh,
        graveyard_upkeep_die_roll as _m_gudr,
        corrupted_opponent_check as _m_coro,
        alone_combat_death_exile as _m_acde,
        nontoken_subtype_death_or_damage as _m_nsdd,
        soulbond_death_return as _m_sbdr,
        opponent_exile_greatest_mv as _m_oegm,
        etb_look_top_keep_one_mill_rest as _m_elkm,
        etb_opponent_sacrifice_unless_pay as _m_eosp,
        etb_hand_exile_until_ltb as _m_ehel,
    )
    for mod in (
        _m_bounty, _m_crev, _m_cpys, _m_cycb, _m_dual, _m_puns, _m_epmv, _m_etpp,
        _m_gyfr, _m_lrec, _m_lgpt, _m_oglr, _m_opxs, _m_prwl, _m_sacp, _m_ssrf,
        _m_tdbr, _m_vmge, _m_edlm, _m_oatt, _m_uole,
        _m_pelc, _m_rtsh, _m_gudr, _m_coro, _m_acde, _m_nsdd, _m_sbdr,
        _m_oegm, _m_elkm, _m_eosp, _m_ehel,
    ):
        cap = getattr(mod, "CAPABILITY", getattr(mod, "CAPABILITY_ID", None))
        mech = getattr(mod, "MECHANIC", None)
        if cap and mech and cap in supplied:
            covered.add(mech)
    from .etb_each_kind_counter_adjust import DEPENDENCIES as ETB_EACH_KIND_DEPS, MECHANIC as ETB_EACH_KIND_MECH
    from .etb_sacrifice_unless_random_discard import DEPENDENCIES as ETB_SAC_RAND_DEPS, MECHANIC as ETB_SAC_RAND_MECH
    from .etb_mill_return_type_or_counter import DEPENDENCIES as ETB_MILL_RET_DEPS, MECHANIC as ETB_MILL_RET_MECH
    if set(ETB_EACH_KIND_DEPS) <= supplied:
        covered.add(ETB_EACH_KIND_MECH)
    if set(ETB_SAC_RAND_DEPS) <= supplied:
        covered.add(ETB_SAC_RAND_MECH)
    if set(ETB_MILL_RET_DEPS) <= supplied:
        covered.add(ETB_MILL_RET_MECH)
    from .verse_counter_upkeep_enchantment import (
        MODE_DEPENDENCIES as VERSE_MODE_DEPS,
        MODE_MECHANICS as VERSE_MODE_MECHS,
        UPKEEP_DEPENDENCIES as VERSE_UPKEEP_DEPS,
        UPKEEP_MECHANIC as VERSE_UPKEEP_MECH,
    )
    if set(VERSE_UPKEEP_DEPS) <= supplied:
        covered.add(VERSE_UPKEEP_MECH)
    for _mode, _deps in VERSE_MODE_DEPS.items():
        if set(_deps) <= supplied:
            covered.add(VERSE_MODE_MECHS[_mode])
    covered.update(_wave_family_covered_mechanics(supplied))
    return covered


def _wave_family_covered_mechanics(supplied: set[str]) -> set[str]:
    covered: set[str] = set()
    from .reveal_hand_draw_per_match import DEPENDENCIES as RH_DRAW_DEPS, MECHANIC as RH_DRAW_MECH
    from .prevent_all_damage_loses_ability import DEPENDENCIES as PAD_DEPS, MECHANIC as PAD_MECH
    from .mana_activation_limit_eot_sacrifice import DEPENDENCIES as MAL_DEPS, MECHANIC as MAL_MECH
    from .each_player_draw_up_to_or_gain_life import DEPENDENCIES as EPD_DEPS, MECHANIC as EPD_MECH
    from .tap_any_number_creatures_gain_life import DEPENDENCIES as TAN_DEPS, MECHANIC as TAN_MECH
    from .blocked_shrink_beyond_first import DEPENDENCIES as BSB_DEPS, MECHANIC as BSB_MECH
    from .etb_any_player_sac_land_top_library import DEPENDENCIES as ESL_DEPS, MECHANIC as ESL_MECH
    from .etb_each_may_discard_search_basic import DEPENDENCIES as EEDSB_DEPS, MECHANIC as EEDSB_MECH
    from .upkeep_destroy_least_power_self_sac import DEPENDENCIES as ULP_DEPS, MECHANIC as ULP_MECH
    from .upkeep_counter_and_mill_copy import (
        AVEN_DEPENDENCIES as UCPK_DEPS,
        AVEN_MECHANIC as UCPK_MECH,
        SHADOW_KIN_DEPENDENCIES as SKMC_DEPS,
        SHADOW_KIN_MECHANIC as SKMC_MECH,
    )
    from .exile_self_and_nonflying_attacker import DEPENDENCIES as ESN_DEPS, MECHANIC as ESN_MECH
    from .end_step_damaged_opponent_counter import DEPENDENCIES as EDC_DEPS, MECHANIC as EDC_MECH
    from .end_step_combat_name_life_loss import DEPENDENCIES as ECN_DEPS, MECHANIC as ECN_MECH
    from .etb_damage_and_tap_matching import DEPENDENCIES as EDTM_DEPS, MECHANIC as EDTM_MECH
    from .dies_distribute_source_counters import DEPENDENCIES as DDSC_DEPS, MECHANIC as DDSC_MECH
    from .etb_counter_on_convoke_payers import DEPENDENCIES as ECP_DEPS, MECHANIC as ECP_MECH
    from .etb_grouped_target_counters import DEPENDENCIES as EGTC_DEPS, MECHANIC as EGTC_MECH
    from .etb_divided_damage_per_controller_power import DEPENDENCIES as ETB_DD_DEPS, MECHANIC as ETB_DD_MECH
    from .adjust_time_counter_choice import DEPENDENCIES as ATCC_DEPS, MECHANIC as ATCC_MECH
    from .adjust_time_counters import DEPENDENCIES as ATC_DEPS, MECHANIC as ATC_MECH
    from .return_nonland_or_suspended import DEPENDENCIES as RNOS_DEPS, MECHANIC as RNOS_MECH
    from .combat_damage_remove_time_counters import DEPENDENCIES as CDRTC_DEPS, MECHANIC as CDRTC_MECH
    from .vehicle_crew_attack_tokens import (
        VEHICLE_ATTACK_CREW_TREASURE_DEPS as VACT_DEPS,
        VEHICLE_ATTACK_CREW_TREASURE_MECHANIC as VACT_MECH,
    )
    from .partner_reference_triggers import (
        PARTNER_CAST_DRAW_MECHANIC as PCD_MECH,
        SAGA_REVEAL_PARTNER_MECHANIC as SRP_MECH,
        _BASE_CAST_DRAW_CAPS as PCD_BASE_DEPS,
        _BASE_SAGA_REVEAL_CAPS as SRP_BASE_DEPS,
    )
    from .opponent_turn_spell_suspend import (
        DEPENDENCIES as OTSS_DEPS,
        MECHANIC as OTSS_MECH,
    )
    from .suspend_cost_hand_cast import (
        DEPENDENCIES as SCHC_DEPS,
        MECHANIC as SCHC_MECH,
    )
    from .external_suspend_grant import (
        ALL_DEPENDENCIES as ESG_DEPS,
        MECHANIC as ESG_MECH,
    )
    from .flying_attack_dragon_transform import (
        REUSED_DEPENDENCIES as FADT_DEPS,
        MECHANIC as FADT_MECH,
    )
    from .countered_creature_dies_delayed_return import (
        REUSED_DEPENDENCIES as CDR_DEPS,
        MECHANIC as CDR_MECH,
    )
    from .monarch_combat_hand_tax import (
        DEPENDENCIES as MCHT_DEPS,
        MECHANIC as MCHT_MECH,
    )
    from .will_of_the_council_etb import (
        GRACE_OR_CONDEMN_DEPS as WOTC_GC_DEPS,
        GY_VOTE_RETURN_DEPS as WOTC_GY_DEPS,
        MECHANIC as WOTC_ETB_MECH,
    )
    from .cast_coin_bounce_or_copy import (
        DEPENDENCIES as CCBC_DEPS,
        MECHANIC as CCBC_MECH,
    )
    from .cast_from_hand_attacked_rebound import (
        DEPENDENCIES as CFHAR_DEPS,
        MECHANIC as CFHAR_MECH,
    )
    from .mutate_exile_until_permanent import (
        MECHANIC as MEUP_MECH,
        NONLAND_PUT_OR_HAND_DEPS as MEUP_NONLAND_DEPS,
        X_PERMANENTS_BATTLEFIELD_DEPS as MEUP_X_DEPS,
    )
    from .dynamic_scavenge import (
        DEPENDENCIES as DYN_SCAV_DEPS,
        MECHANIC as DYN_SCAV_MECH,
    )
    from .commander_return_choice import (
        COMMANDER_RETURN_CAPABILITY as CMD_RET_CAP,
        COMMANDER_RETURN_MECHANIC as CMD_RET_MECH,
    )
    from .choose_per_power_destroy_rest import (
        DEPENDENCIES as CPPDR_DEPS,
        MECHANIC as CPPDR_MECH,
    )
    from .reanimate_each_player_decayed_zombie import (
        DEPENDENCIES as REPDZ_DEPS,
        MECHANIC as REPDZ_MECH,
    )
    from .etb_if_madness_paid_return_gy import DEPENDENCIES as ETB_MADNESS_GY_DEPS, MECHANIC as ETB_MADNESS_GY_MECH
    from .variable_kicker_effects import (
        ETB_COUNTER_DEPENDENCIES as VK_ETB_CTR_DEPS,
        ETB_TOKEN_DEPENDENCIES as VK_ETB_TOK_DEPS,
        ENTRY_COUNTER_DEPENDENCIES as VK_ENTRY_CTR_DEPS,
        MECHANIC_ETB_COUNTERS as VK_ETB_CTR_MECH,
        MECHANIC_ETB_TOKENS as VK_ETB_TOK_MECH,
        MECHANIC_ENTRY_COUNTERS as VK_ENTRY_CTR_MECH,
    )
    from .dies_create_token_triggers import (
        MULTI_TOKEN_AURA_DEPENDENCIES as DCT_MULTI_DEPS,
        MULTI_TOKEN_AURA_MECHANIC as DCT_MULTI_MECH,
        TOKEN_UPKEEP_RETURN_NAMED_DEPENDENCIES as DCT_UPKEEP_DEPS,
        TOKEN_UPKEEP_RETURN_NAMED_MECHANIC as DCT_UPKEEP_MECH,
    )
    from .opponent_choose_lone_blocker import DEPENDENCIES as OCLB_DEPS, MECHANIC as OCLB_MECH
    from .search_opp_lib_onto_bf import DEPENDENCIES as SOLB_DEPS, MECHANIC as SOLB_MECH
    from .search_lib_any_number_exile import DEPENDENCIES as SLNE_DEPS, MECHANIC as SLNE_MECH
    from .etb_each_opponent_effect import (
        OPPONENT_TOKEN_DEPENDENCIES as ETB_OPP_TOKEN_DEPS,
        OPPONENT_TOKEN_MECHANIC as ETB_OPP_TOKEN_MECH,
        PARTY_DRAIN_DEPENDENCIES as ETB_PARTY_DRAIN_DEPS,
        PARTY_DRAIN_MECHANIC as ETB_PARTY_DRAIN_MECH,
    )
    from .next_loyalty_ability_copy import (
        DEPENDENCIES as NEXT_LOYALTY_COPY_DEPS,
        MECHANIC as NEXT_LOYALTY_COPY_MECH,
    )
    for deps, mech in (
        (RH_DRAW_DEPS, RH_DRAW_MECH),
        (VACT_DEPS, VACT_MECH),
        (PCD_BASE_DEPS, PCD_MECH),
        (SRP_BASE_DEPS, SRP_MECH),
        (OTSS_DEPS, OTSS_MECH),
        (SCHC_DEPS, SCHC_MECH),
        (ESG_DEPS, ESG_MECH),
        (FADT_DEPS, FADT_MECH),
        (CDR_DEPS, CDR_MECH),
        (MCHT_DEPS, MCHT_MECH),
        (WOTC_GC_DEPS, WOTC_ETB_MECH),
        (WOTC_GY_DEPS, WOTC_ETB_MECH),
        (CCBC_DEPS, CCBC_MECH),
        (CFHAR_DEPS, CFHAR_MECH),
        (MEUP_NONLAND_DEPS, MEUP_MECH),
        (MEUP_X_DEPS, MEUP_MECH),
        (DYN_SCAV_DEPS, DYN_SCAV_MECH),
        ((CMD_RET_CAP,), CMD_RET_MECH),
        (CPPDR_DEPS, CPPDR_MECH),
        (REPDZ_DEPS, REPDZ_MECH),
        (PAD_DEPS, PAD_MECH),
        (MAL_DEPS, MAL_MECH),
        (EPD_DEPS, EPD_MECH),
        (TAN_DEPS, TAN_MECH),
        (BSB_DEPS, BSB_MECH),
        (ESL_DEPS, ESL_MECH),
        (EEDSB_DEPS, EEDSB_MECH),
        (ULP_DEPS, ULP_MECH),
        (UCPK_DEPS, UCPK_MECH),
        (SKMC_DEPS, SKMC_MECH),
        (ESN_DEPS, ESN_MECH),
        (EDC_DEPS, EDC_MECH),
        (ECN_DEPS, ECN_MECH),
        (EDTM_DEPS, EDTM_MECH),
        (DDSC_DEPS, DDSC_MECH),
        (ECP_DEPS, ECP_MECH),
        (EGTC_DEPS, EGTC_MECH),
        (ETB_DD_DEPS, ETB_DD_MECH),
        (ATCC_DEPS, ATCC_MECH),
        (ATCC_DEPS, "cr-702-62-suspend"),
        (ATC_DEPS, ATC_MECH),
        (ATC_DEPS, "cr-702-62-suspend"),
        (RNOS_DEPS, RNOS_MECH),
        (RNOS_DEPS, "cr-702-62-suspend"),
        (CDRTC_DEPS, CDRTC_MECH),
        (CDRTC_DEPS, "cr-702-62-suspend"),
        (ETB_MADNESS_GY_DEPS, ETB_MADNESS_GY_MECH),
        (VK_ETB_CTR_DEPS, VK_ETB_CTR_MECH),
        (VK_ETB_TOK_DEPS, VK_ETB_TOK_MECH),
        (VK_ENTRY_CTR_DEPS, VK_ENTRY_CTR_MECH),
        (DCT_MULTI_DEPS, DCT_MULTI_MECH),
        (DCT_UPKEEP_DEPS, DCT_UPKEEP_MECH),
        (OCLB_DEPS, OCLB_MECH),
        (SOLB_DEPS, SOLB_MECH),
        (SLNE_DEPS, SLNE_MECH),
        (ETB_OPP_TOKEN_DEPS, ETB_OPP_TOKEN_MECH),
        (ETB_PARTY_DRAIN_DEPS, ETB_PARTY_DRAIN_MECH),
        (NEXT_LOYALTY_COPY_DEPS, NEXT_LOYALTY_COPY_MECH),
        (
            (
                "casting.payment.delve",
                "effect.choice.optional_fixed",
                "trigger.effect.fixed_event",
                "trigger.placement.apnap",
                "zone.change.destination_replacement",
                "zone.exile.linked_ability_pair",
            ),
            "attack-return-linked-exile-type-hand",
        ),
    ):
        if set(deps) <= supplied:
            covered.add(mech)
    return covered


def _zone_and_target_covered_mechanics(supplied: set[str]) -> set[str]:
    covered: set[str] = set()
    if "continuous.characteristics.changeling" in supplied:
        covered.add("changeling")
    if "permanent.transform.face_change" in supplied:
        covered.update(
            {"fixed-activated-source-transform", TRIGGERED_SOURCE_TRANSFORM_MECHANIC, "cr-701-transform"}
        )
    if supplied.intersection({"target.public.player_or_damageable_permanent", "target.revalidate_resolution"}):
        covered.add("cr-115-targets")
    if "permanent.sacrifice.fixed_source" in supplied:
        covered.update({"fixed-source-sacrifice", "sacrifice"})
    if "resolution.effect.fixed_homogeneous_target_set" in supplied:
        covered.add("fixed-homogeneous-target-set")
    if supplied.intersection(
        {"permanent.tap.effect", "permanent.untap.effect", "untap.step.prohibit_next_controller"}
    ):
        covered.add("tap-and-untap")
    if supplied.intersection({"permanent.destroy.effect", "permanent.destroy.fixed_set"}):
        covered.add("destroy")
    covered.update(_regeneration_covered_mechanics(supplied))
    if "permanent.destroy.fixed_set" in supplied:
        covered.add("destroy-fixed-set")
    if "permanent.exile.effect" in supplied:
        covered.update({_EXILE_MECHANIC, TRIGGERED_SOURCE_EXILE_MECHANIC})
    if "card.exile.public_graveyard" in supplied:
        covered.update({_EXILE_MECHANIC, "fixed-public-zone-move", TRIGGERED_SOURCE_EXILE_MECHANIC})
    if "zone.move.fixed_public_set" in supplied:
        covered.update(
            {
                _EXILE_MECHANIC,
                "return-to-owner-hand",
                "fixed-public-zone-move",
                "fixed-public-zone-move-set",
            }
        )
    covered.update(fixed_owner_zone_move_covered_mechanics(supplied))
    covered.update(fixed_target_reanimation_covered_mechanics(supplied))
    covered.update(_return_to_hand_covered_mechanics(supplied))
    covered.update(stack_counter_covered_mechanics(supplied))
    from .next_spell_payment import temporary_player_rule_covered_mechanics

    covered.update(_shape_gated_covered_mechanics(supplied) | temporary_player_rule_covered_mechanics(supplied))
    if supplied.intersection(
        {
            "zone.draw.result_generated_ordering",
            "zone.draw.specifically_drawn_card_actions",
        }
    ):
        covered.add("cr-121-drawing-a-card")
    covered.update(fixed_token_creation_covered_mechanics(supplied))
    covered.update(_fixed_modal_covered_mechanics(supplied))
    covered.update(_affected_player_choice_covered_mechanics(supplied))
    covered.update(attachment_action_covered_mechanics(supplied))
    covered.update(fixed_creature_power_damage_covered_mechanics(supplied))
    return covered


def _combat_prevention_and_counter_covered_mechanics(supplied: set[str]) -> set[str]:
    covered: set[str] = set()
    if "protection.typed.debt" in supplied:
        covered.add("protection")
    if "damage.prevention.persistent_amount" in supplied:
        covered.add("cr-615-prevention-effects")
        # Capability v4 owns the ordered fixed life sibling emitted by the
        # reviewed prevention sequence, including its typed life-change
        # precommit boundary. This is deliberately narrower than claiming the
        # complete CR 119 family or life-gain-prevention grammar.
        covered.add("cr-119-life")
    if "damage.prevention.target_player_sources" in supplied:
        covered.add("target-player-source-controller-prevention")
    if "trigger.placement.apnap" in supplied:
        covered.add("cr-603-handling-triggered-abilities")
    from .resolution_characteristic_shapes import continuous_resolution_covered_mechanics

    covered.update(continuous_resolution_covered_mechanics(supplied))
    from .event_player_modifiers import event_player_modifier_covered_mechanics

    covered.update(event_player_modifier_covered_mechanics(supplied))
    if "combat.declaration.typed_components" in supplied:
        covered.update(
            {
                "cr-508-declare-attackers-step",
                "cr-509-declare-blockers-step",
            }
        )
    if "damage.prevention.triggered_results" in supplied:
        covered.add("cr-615-prevention-effects")
    if "counter.placement.quantity_replacement" in supplied:
        covered.add("cr-122-counters")
    if supplied.intersection({"counter.removal.fixed_effect", "counter.removal.fixed_source_effect"}):
        covered.add("cr-122-counters")
    if supplied.intersection({"counter.removal.all_effect", "counter.removal.all_named_source_effect"}):
        covered.add("cr-122-counters")
    covered.update(counter_placement_covered_mechanics(supplied))
    if "counter.producer.support" in supplied:
        covered.update({"cr-115-targets", "cr-122-counters", "support"})
    if "counter.producer.bolster" in supplied:
        covered.update({"cr-122-counters", "bolster"})
    if "keyword_action.amass.fixed" in supplied:
        covered.update({"amass", "cr-111-tokens", "cr-122-counters"})
    if "hand.connive.fixed_count" in supplied:
        covered.add("fixed-connive")
    if "combat.goad.fixed_instruction" in supplied:
        covered.update({"fixed-goad", "goad"})
    if "trigger.keyword.exploit.creature_sacrifice" in supplied:
        covered.update({"exploit", "fixed-exploit-result"})
    if "counter.producer.fixed_player_effect" in supplied:
        covered.add("cr-122-counters")
    covered.update(additional_cost_covered_mechanics(supplied))
    from .cumulative_upkeep_capability_shapes import cumulative_upkeep_covered_mechanics

    covered.update(cumulative_upkeep_covered_mechanics(supplied))
    if supplied.intersection({"trigger.keyword.echo.fixed_mana", "trigger.keyword.echo.discard_one"}):
        covered.add(_ECHO_MECHANIC)
    if "keyword_action.explore.single" in supplied:
        covered.add("explore")
    if "counter.producer.proliferate" in supplied:
        covered.add("proliferate")
    if "keyword_action.adapt.fixed" in supplied:
        covered.update({"adapt", "cr-122-counters"})
    if "keyword_action.monstrosity.fixed" in supplied:
        covered.update({"monstrosity", "cr-122-counters"})
    if "damage.amount.positive" in supplied and supplied.intersection(
        {"damage.result.player_life", "damage.result.multitype_permanent", "damage.result.creature_mark"}
    ):
        covered.add("cr-120-damage")
    return covered


def _chapter_result_covered_mechanics(supplied: set[str]) -> set[str]:
    if "counter.producer.saga_lore" not in supplied or "trigger.placement.apnap" not in supplied:
        return set()
    from ..semantic_runtime.bounce_exile_04_runtime import (
        NARFI_CH1_CAPABILITY, NARFI_CH1_DEPS, NARFI_CH23_CAPABILITY, NARFI_CH23_DEPS,
    )
    from ..semantic_runtime.tokens_counters_04_runtime import (
        VAULT_11_CH1_CAPABILITY, VAULT_11_CH1_DEPS, VAULT_11_VOTE_CAPABILITY, VAULT_11_VOTE_DEPS,
    )

    covered = set()
    if {NARFI_CH1_CAPABILITY, *NARFI_CH1_DEPS} <= supplied:
        covered.update(("p2-b2-09", "cr-701-13-mill", "cr-714-sagas"))
    if {NARFI_CH23_CAPABILITY, *NARFI_CH23_DEPS} <= supplied:
        covered.update(("p2-b2-09", "cr-607-2a-linked-abilities", "cr-714-sagas"))
    if {VAULT_11_CH1_CAPABILITY, *VAULT_11_CH1_DEPS} <= supplied:
        covered.update(("fixed-token-per-opponent", "cr-111-tokens"))
    if {VAULT_11_VOTE_CAPABILITY, *VAULT_11_VOTE_DEPS} <= supplied:
        covered.add("p2-b2-03")
    return covered


def capability_covered_mechanics(
    dependencies: Iterable[str],
) -> tuple[str, ...]:
    supplied = set(str(value) for value in dependencies)
    covered = {
        mechanic
        for mechanic, required in MECHANIC_CAPABILITY_DEPENDENCIES.items()
        if set(required).issubset(supplied)
    }
    covered.update(_lazy_family_covered_mechanics(supplied))
    covered.update(_chapter_result_covered_mechanics(supplied))
    covered.update(_zone_and_target_covered_mechanics(supplied))
    covered.update(_combat_prevention_and_counter_covered_mechanics(supplied))
    return tuple(sorted(covered))
