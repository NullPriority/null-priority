"""Dispatch extensions for additive semantic runtime modules.

Keeps oversized central dispatch functions (``stack_effect_binding``,
``creation_execution``, and ``semantic_choices.defaults``) at or below their
architecture-guard line budgets.
"""
from __future__ import annotations

from typing import Any, Mapping

from .attack_defender_graveyard_reanimate import (
    ATTACK_DEFENDER_GY_REANIMATE_INTENT_TYPES,
    ATTACK_DEFENDER_GY_REANIMATE_OPS,
    bind_attack_defender_graveyard_reanimate_effect,
    execute_attack_defender_graveyard_reanimate_intent,
)
from .battlemages_bracers import (
    BATTLEMAGES_BRACERS_INTENT_TYPES,
    BATTLEMAGES_BRACERS_OPS,
    execute_battlemages_bracers_intent,
)
from .conditional_activations import (
    CONDITIONAL_ACTIVATION_OPS, CONDITIONAL_ACTIVATION_INTENT_TYPES,
    bind_conditional_activation_effect, execute_conditional_activation_intent,
)
from .defending_hand_sneak_attack import (
    DEFENDING_HAND_SNEAK_ATTACK_INTENT_TYPES,
    ZARA_ATTACK_OP,
    bind_zara_attack_trigger,
    execute_defending_hand_sneak_attack_intent,
)
from .equipment_attach_chosen_color_protection import (
    EQUIPMENT_ATTACH_COLOR_INTENT_TYPES,
    EQUIPMENT_ATTACH_COLOR_OPS,
    bind_equipment_attach_color_effect,
    execute_equipment_attach_color_intent,
)
from .fireflux_squad import (
    FIREFLUX_SQUAD_INTENT_TYPES,
    FIREFLUX_SQUAD_OPS,
    bind_fireflux_squad_effect,
    execute_fireflux_squad_intent,
)
from .for_the_ancestors import (
    FOR_THE_ANCESTORS_INTENT_TYPES,
    FOR_THE_ANCESTORS_OPS,
    bind_for_the_ancestors_effect,
    execute_for_the_ancestors_intent_dispatch,
)
from .indulge_excess import (
    INDULGE_EXCESS_INTENT_TYPES,
    INDULGE_EXCESS_OPS,
    bind_indulge_excess_effect,
    execute_indulge_excess_intent,
)
from .invigorate_alt_cost import (
    INVIGORATE_INTENT_TYPES,
    INVIGORATE_OPS,
    bind_invigorate_effect,
    execute_invigorate_intent,
)
from .life_of_the_party_runtime import (
    LIFE_OF_THE_PARTY_INTENT_TYPES,
    LIFE_OF_THE_PARTY_OPS,
    bind_life_of_the_party_effect,
    execute_life_of_the_party_intent,
)
from .loyalty_zombie_graveyard import (
    LOYALTY_SUBTYPE_GRAVEYARD_INTENT_TYPES,
    execute_loyalty_subtype_graveyard_intent,
)
from .nahiri_the_lithomancer import (
    NAHIRI_INTENT_TYPES,
    execute_nahiri_intent,
)
from .protection_choice_and_phyrexian_cast_burn import (
    PROTECTION_CHOICE_AND_PHYREXIAN_CAST_BURN_INTENT_TYPES,
    PROTECTION_CHOICE_AND_PHYREXIAN_CAST_BURN_OPS,
    bind_protection_choice_and_phyrexian_cast_burn_effect,
    execute_protection_choice_and_phyrexian_cast_burn_intent,
)
from .roar_of_resistance import (
    ROAR_OF_RESISTANCE_INTENT_TYPES,
    ROAR_OF_RESISTANCE_OPS,
    bind_roar_of_resistance_effect,
    execute_roar_of_resistance_intent,
)
from .strata_scythe_runtime import (
    STRATA_SCYTHE_INTENT_TYPES,
    STRATA_SCYTHE_OPS,
    bind_strata_scythe_effect,
    execute_strata_scythe_intent,
)
from .tahngarth_first_mate import (
    TAHNGARTH_FIRST_MATE_INTENT_TYPES,
    TAHNGARTH_FIRST_MATE_OPS,
    bind_tahngarth_first_mate_effect,
    execute_tahngarth_first_mate_intent,
)
from .trench_gorger import (
    TRENCH_GORGER_OPS,
    TrenchGorgerExileLandsIntent,
    bind_trench_gorger_effect,
    execute_trench_gorger_intent,
)
from ..rules.choose_per_power_destroy_rest import (
    INTENT_TYPES as CPPDR_INTENT_TYPES,
    OPS as CPPDR_OPS,
    bind_choose_per_power_destroy_effect,
    execute_choose_per_power_destroy_intent,
)
from ..rules.reanimate_each_player_decayed_zombie import (
    INTENT_TYPES as REPDZ_INTENT_TYPES,
    OPS as REPDZ_OPS,
    bind_reanimate_each_player_decayed_zombie_effect,
    execute_reanimate_each_player_decayed_zombie_intent,
)
from ..rules.suspend_cost_hand_cast import (
    INTENT_TYPES as SCHC_INTENT_TYPES,
    OPS as SCHC_OPS,
    bind_suspend_cost_hand_cast_effect,
    execute_suspend_cost_hand_cast_intent,
)
from ..rules.scheduled_upkeep_counter_toggle_reflexive import (
    OPS as UCTR_OPS,
    bind_upkeep_counter_toggle_effect,
)
from ..rules.scheduled_end_step_life_loss_draw import (
    OPS as ESLLD_OPS,
    bind_end_step_life_loss_draw_effect,
)
from ..rules.external_suspend_grant import (
    OPS as ESG_OPS,
    bind_external_suspend_grant_effect,
)
from ..rules.flying_attack_dragon_transform import (
    OPS as FADT_OPS,
    bind_flying_attack_dragon_effect,
)
from ..rules.countered_creature_dies_delayed_return import (
    OPS as CDR_OPS,
    bind_countered_death_return_effect,
)
from ..rules.monarch_combat_hand_tax import (
    OPS as MCHT_OPS,
    bind_monarch_combat_hand_tax_effect,
)
from ..rules.will_of_the_council_etb import (
    INTENT_TYPES as WOTC_ETB_INTENT_TYPES,
    OPS as WOTC_ETB_OPS,
    bind_will_of_the_council_etb_effect,
    execute_will_of_the_council_etb_intent,
)
from ..rules.cast_coin_bounce_or_copy import (
    OPS as CCBC_OPS,
    bind_cast_coin_bounce_or_copy_effect,
)
from ..rules.cast_from_hand_attacked_rebound import (
    OPS as CFHAR_OPS,
    bind_grant_spell_rebound_effect,
)
from ..rules.mutate_exile_until_permanent import (
    INTENT_TYPES as MEUP_INTENT_TYPES,
    OPS as MEUP_OPS,
    bind_mutate_exile_until_permanent_effect,
    execute_mutate_exile_until_permanent_intent,
)
from ..rules.dynamic_scavenge import (
    OPS as DYN_SCAV_OPS,
    bind_dynamic_scavenge_effect,
)

TRENCH_GORGER_INTENT_TYPES = (TrenchGorgerExileLandsIntent,)

EXTENSION_INTENT_TYPES = (
    *PROTECTION_CHOICE_AND_PHYREXIAN_CAST_BURN_INTENT_TYPES,
    *TAHNGARTH_FIRST_MATE_INTENT_TYPES,
    *ATTACK_DEFENDER_GY_REANIMATE_INTENT_TYPES,
    *BATTLEMAGES_BRACERS_INTENT_TYPES,
    *CONDITIONAL_ACTIVATION_INTENT_TYPES,
    *DEFENDING_HAND_SNEAK_ATTACK_INTENT_TYPES,
    *EQUIPMENT_ATTACH_COLOR_INTENT_TYPES,
    *FIREFLUX_SQUAD_INTENT_TYPES,
    *FOR_THE_ANCESTORS_INTENT_TYPES,
    *INDULGE_EXCESS_INTENT_TYPES,
    *INVIGORATE_INTENT_TYPES,
    *LIFE_OF_THE_PARTY_INTENT_TYPES,
    *LOYALTY_SUBTYPE_GRAVEYARD_INTENT_TYPES,
    *NAHIRI_INTENT_TYPES,
    *ROAR_OF_RESISTANCE_INTENT_TYPES,
    *STRATA_SCYTHE_INTENT_TYPES,
    *TRENCH_GORGER_INTENT_TYPES,
    *CPPDR_INTENT_TYPES,
    *REPDZ_INTENT_TYPES,
    *SCHC_INTENT_TYPES,
    *WOTC_ETB_INTENT_TYPES,
    *MEUP_INTENT_TYPES,
)

_BINDERS: tuple[tuple[frozenset[str] | set[str] | tuple[str, ...], Any], ...] = (
    (PROTECTION_CHOICE_AND_PHYREXIAN_CAST_BURN_OPS, bind_protection_choice_and_phyrexian_cast_burn_effect),
    (TAHNGARTH_FIRST_MATE_OPS, bind_tahngarth_first_mate_effect),
    (ATTACK_DEFENDER_GY_REANIMATE_OPS, bind_attack_defender_graveyard_reanimate_effect),
    (CONDITIONAL_ACTIVATION_OPS, bind_conditional_activation_effect),
    ((ZARA_ATTACK_OP,), bind_zara_attack_trigger),
    (EQUIPMENT_ATTACH_COLOR_OPS, bind_equipment_attach_color_effect),
    (FIREFLUX_SQUAD_OPS, bind_fireflux_squad_effect),
    (FOR_THE_ANCESTORS_OPS, bind_for_the_ancestors_effect),
    (INDULGE_EXCESS_OPS, bind_indulge_excess_effect),
    (INVIGORATE_OPS, bind_invigorate_effect),
    (LIFE_OF_THE_PARTY_OPS, bind_life_of_the_party_effect),
    (ROAR_OF_RESISTANCE_OPS, bind_roar_of_resistance_effect),
    (STRATA_SCYTHE_OPS, bind_strata_scythe_effect),
    (TRENCH_GORGER_OPS, bind_trench_gorger_effect),
    (CPPDR_OPS, bind_choose_per_power_destroy_effect),
    (REPDZ_OPS, bind_reanimate_each_player_decayed_zombie_effect),
    (SCHC_OPS, bind_suspend_cost_hand_cast_effect),
    (UCTR_OPS, bind_upkeep_counter_toggle_effect),
    (ESLLD_OPS, bind_end_step_life_loss_draw_effect),
    (ESG_OPS, bind_external_suspend_grant_effect),
    (FADT_OPS, bind_flying_attack_dragon_effect),
    (CDR_OPS, bind_countered_death_return_effect),
    (MCHT_OPS, bind_monarch_combat_hand_tax_effect),
    (WOTC_ETB_OPS, bind_will_of_the_council_etb_effect),
    (CCBC_OPS, bind_cast_coin_bounce_or_copy_effect),
    (CFHAR_OPS, bind_grant_spell_rebound_effect),
    (MEUP_OPS, bind_mutate_exile_until_permanent_effect),
    (DYN_SCAV_OPS, bind_dynamic_scavenge_effect),
)

_EXECUTORS: tuple[tuple[tuple[type, ...], Any], ...] = (
    (PROTECTION_CHOICE_AND_PHYREXIAN_CAST_BURN_INTENT_TYPES, execute_protection_choice_and_phyrexian_cast_burn_intent),
    (TAHNGARTH_FIRST_MATE_INTENT_TYPES, execute_tahngarth_first_mate_intent),
    (ATTACK_DEFENDER_GY_REANIMATE_INTENT_TYPES, execute_attack_defender_graveyard_reanimate_intent),
    (BATTLEMAGES_BRACERS_INTENT_TYPES, execute_battlemages_bracers_intent),
    (CONDITIONAL_ACTIVATION_INTENT_TYPES, execute_conditional_activation_intent),
    (DEFENDING_HAND_SNEAK_ATTACK_INTENT_TYPES, execute_defending_hand_sneak_attack_intent),
    (EQUIPMENT_ATTACH_COLOR_INTENT_TYPES, execute_equipment_attach_color_intent),
    (FIREFLUX_SQUAD_INTENT_TYPES, execute_fireflux_squad_intent),
    (FOR_THE_ANCESTORS_INTENT_TYPES, execute_for_the_ancestors_intent_dispatch),
    (INDULGE_EXCESS_INTENT_TYPES, execute_indulge_excess_intent),
    (INVIGORATE_INTENT_TYPES, execute_invigorate_intent),
    (LIFE_OF_THE_PARTY_INTENT_TYPES, execute_life_of_the_party_intent),
    (LOYALTY_SUBTYPE_GRAVEYARD_INTENT_TYPES, execute_loyalty_subtype_graveyard_intent),
    (NAHIRI_INTENT_TYPES, execute_nahiri_intent),
    (ROAR_OF_RESISTANCE_INTENT_TYPES, execute_roar_of_resistance_intent),
    (STRATA_SCYTHE_INTENT_TYPES, execute_strata_scythe_intent),
    (TRENCH_GORGER_INTENT_TYPES, execute_trench_gorger_intent),
    (CPPDR_INTENT_TYPES, execute_choose_per_power_destroy_intent),
    (REPDZ_INTENT_TYPES, execute_reanimate_each_player_decayed_zombie_intent),
    (SCHC_INTENT_TYPES, execute_suspend_cost_hand_cast_intent),
    (WOTC_ETB_INTENT_TYPES, execute_will_of_the_council_etb_intent),
    (MEUP_INTENT_TYPES, execute_mutate_exile_until_permanent_intent),
)


def bind_extension_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    for ops, binder in _BINDERS:
        if op in ops:
            return binder(host, item, raw_effect)
    if op in BATTLEMAGES_BRACERS_OPS:
        return dict(raw_effect)
    return None


def execute_extension_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    for types, executor in _EXECUTORS:
        if isinstance(intent, types):
            return executor(sink, intent)
    raise TypeError(f"Unsupported extension intent: {type(intent).__name__}")
