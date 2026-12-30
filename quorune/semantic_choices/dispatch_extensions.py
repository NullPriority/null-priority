"""Choice handler extensions for additive semantic choice modules."""
from __future__ import annotations


def extension_choice_handlers():
    from .attack_defender_graveyard_reanimate import ATTACK_DEFENDER_GY_REANIMATE_CHOICE_HANDLERS
    from .battlemages_bracers import BATTLEMAGES_BRACERS_CHOICE_HANDLERS
    from .conditional_activations import CONDITIONAL_ACTIVATION_CHOICE_HANDLERS
    from .defending_hand_sneak_attack import DEFENDING_HAND_SNEAK_ATTACK_CHOICE_HANDLERS
    from .equipment_attach_chosen_color_protection import EQUIPMENT_ATTACH_COLOR_CHOICE_HANDLERS
    from .fireflux_squad import FIREFLUX_SQUAD_CHOICE_HANDLERS
    from .for_the_ancestors import FOR_THE_ANCESTORS_CHOICE_HANDLERS
    from .invigorate_alt_cost import INVIGORATE_CHOICE_HANDLERS
    from .life_of_the_party_choices import LIFE_OF_THE_PARTY_CHOICE_HANDLERS
    from .loyalty_zombie_graveyard import LOYALTY_SUBTYPE_GRAVEYARD_CHOICE_HANDLERS
    from .optional_hand_redraw import OPTIONAL_HAND_REDRAW_HANDLERS
    from .optional_owner_draw_and_subtype_entry import OPTIONAL_OWNER_DRAW_AND_SUBTYPE_ENTRY_HANDLERS
    from .nahiri_the_lithomancer import NAHIRI_CHOICE_HANDLERS
    from .protection_choice_and_phyrexian_cast_burn import (
        PROTECTION_CHOICE_AND_PHYREXIAN_CAST_BURN_CHOICE_HANDLERS,
    )
    from .roar_of_resistance import ROAR_OF_RESISTANCE_CHOICE_HANDLERS
    from .strata_scythe_choices import STRATA_SCYTHE_CHOICE_HANDLERS
    from .tahngarth_first_mate import TAHNGARTH_FIRST_MATE_CHOICE_HANDLERS
    from .trench_gorger import TRENCH_GORGER_CHOICE_HANDLERS
    from ..rules.choose_per_power_destroy_rest import CHOICE_HANDLERS as CPPDR_CHOICE_HANDLERS
    from ..rules.reanimate_each_player_decayed_zombie import CHOICE_HANDLERS as REPDZ_CHOICE_HANDLERS
    from ..rules.suspend_cost_hand_cast import CHOICE_HANDLERS as SCHC_CHOICE_HANDLERS
    from ..rules.scheduled_upkeep_counter_toggle_reflexive import (
        CHOICE_HANDLERS as UCTR_CHOICE_HANDLERS,
    )
    from ..rules.scheduled_end_step_life_loss_draw import (
        CHOICE_HANDLERS as ESLLD_CHOICE_HANDLERS,
    )
    from ..rules.external_suspend_grant import (
        CHOICE_HANDLERS as ESG_CHOICE_HANDLERS,
    )
    from ..rules.flying_attack_dragon_transform import (
        CHOICE_HANDLERS as FADT_CHOICE_HANDLERS,
    )
    from ..rules.monarch_combat_hand_tax import (
        CHOICE_HANDLERS as MCHT_CHOICE_HANDLERS,
    )
    from ..rules.will_of_the_council_etb import (
        CHOICE_HANDLERS as WOTC_ETB_CHOICE_HANDLERS,
    )
    from ..rules.cast_coin_bounce_or_copy import (
        CHOICE_HANDLERS as CCBC_CHOICE_HANDLERS,
    )
    from ..rules.cast_from_hand_attacked_rebound import (
        CHOICE_HANDLERS as CFHAR_CHOICE_HANDLERS,
    )
    from ..rules.mutate_exile_until_permanent import (
        CHOICE_HANDLERS as MEUP_CHOICE_HANDLERS,
    )
    from .extended_resolution_choices import EXTENDED_RESOLUTION_CHOICE_HANDLERS
    from ..semantic_runtime.goldwardens_gambit_runtime import DistinctEquipmentChoiceHandler

    return (
        *PROTECTION_CHOICE_AND_PHYREXIAN_CAST_BURN_CHOICE_HANDLERS,
        DistinctEquipmentChoiceHandler(),
        *TAHNGARTH_FIRST_MATE_CHOICE_HANDLERS,
        *ATTACK_DEFENDER_GY_REANIMATE_CHOICE_HANDLERS,
        *BATTLEMAGES_BRACERS_CHOICE_HANDLERS,
        *CONDITIONAL_ACTIVATION_CHOICE_HANDLERS,
        *DEFENDING_HAND_SNEAK_ATTACK_CHOICE_HANDLERS,
        *EQUIPMENT_ATTACH_COLOR_CHOICE_HANDLERS,
        *FIREFLUX_SQUAD_CHOICE_HANDLERS,
        *FOR_THE_ANCESTORS_CHOICE_HANDLERS,
        *INVIGORATE_CHOICE_HANDLERS,
        *LIFE_OF_THE_PARTY_CHOICE_HANDLERS,
        *LOYALTY_SUBTYPE_GRAVEYARD_CHOICE_HANDLERS,
        *OPTIONAL_HAND_REDRAW_HANDLERS,
        *OPTIONAL_OWNER_DRAW_AND_SUBTYPE_ENTRY_HANDLERS,
        *NAHIRI_CHOICE_HANDLERS,
        *ROAR_OF_RESISTANCE_CHOICE_HANDLERS,
        *STRATA_SCYTHE_CHOICE_HANDLERS,
        *TRENCH_GORGER_CHOICE_HANDLERS,
        *CPPDR_CHOICE_HANDLERS,
        *REPDZ_CHOICE_HANDLERS,
        *SCHC_CHOICE_HANDLERS,
        *UCTR_CHOICE_HANDLERS,
        *ESLLD_CHOICE_HANDLERS,
        *ESG_CHOICE_HANDLERS,
        *FADT_CHOICE_HANDLERS,
        *MCHT_CHOICE_HANDLERS,
        *WOTC_ETB_CHOICE_HANDLERS,
        *CCBC_CHOICE_HANDLERS,
        *CFHAR_CHOICE_HANDLERS,
        *MEUP_CHOICE_HANDLERS,
        *EXTENDED_RESOLUTION_CHOICE_HANDLERS,
    )
