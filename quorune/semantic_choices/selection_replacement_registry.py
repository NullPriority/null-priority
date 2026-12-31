"""Family-grouped selection and replacement semantic choice handler builders."""

from __future__ import annotations


def p2_batch2_choice_handlers():
    """Register P2 batch-2 and adjacent Universes Beyond selection handlers."""
    from .tokens_counters_14_choices import P2_B2_28_CHOICE_HANDLERS, P2_B2_49_CHOICE_HANDLERS, P2_B2_53_CHOICE_HANDLERS
    from .bounce_exile_06_choices import P2_B2_33_CHOICE_HANDLERS
    from .mana_casting_06_choices import BillPottsCopyChoiceHandler, ClaraPreGameColorChoiceHandler, P2_B2_34_CHOICE_HANDLERS, P2_B2_43_CHOICE_HANDLERS
    from .combat_triggers_09_choices import TaggerdyBattalionEntryChoiceHandler
    from .static_control_03_choices import P2_B2_02_CHOICE_HANDLERS
    from .draw_library_08_choices import ClavilenoAttackChoiceHandler, P2_B2_21_CHOICE_HANDLERS, P2_B2_37_CHOICE_HANDLERS
    from .draw_library_04_choices import MissionBriefingChoiceHandler, MobVerdictSecretCouncilChoiceHandler
    from .bounce_exile_03_choices import P2_B2_09_CHOICE_HANDLERS
    from .tokens_counters_05_choices import CurseOfFenricCh1ChoiceHandler, CurseOfFenricCh2ChoiceHandler, CurseOfFenricCh3ChoiceHandler, DayOfTheDoctorCh4ChoiceHandler, P2_B2_10_CHOICE_HANDLERS
    from .tokens_counters_10_choices import CharnelSerenadeReanimateChoiceHandler
    from .modal_spells_04_choices import DoomsdayConfluenceChoiceHandler
    from .tokens_counters_08_choices import P2_B2_18_CHOICE_HANDLERS
    from .static_control_08_choices import P2_B2_22_CHOICE_HANDLERS
    from .damage_removal_05_choices import EnsnaredMaraCastChoiceHandler, EnsnaredMaraVillainousChoiceHandler, GreatIntelligenceDiscardChoiceHandler, GreatIntelligenceHandCastChoiceHandler, GreatIntelligenceVillainousChoiceHandler, HuntedByTheFamilyChoiceHandler
    from .combat_triggers_10_choices import P2_B2_25_CHOICE_HANDLERS, P2_B2_35_CHOICE_HANDLERS
    from .combat_triggers_06_choices import P2_B2_27_CHOICE_HANDLERS
    from .tokens_counters_06_choices import P2_B2_30_CHOICE_HANDLERS
    from .static_control_06_choices import P2_B2_26_CHOICE_HANDLERS
    from .combat_triggers_08_choices import P2_B2_31_CHOICE_HANDLERS
    from .tokens_counters_11_choices import P2_B2_32_CHOICE_HANDLERS
    from .static_control_09_choices import GallifreyUpkeepPutChoiceHandler, P2_B2_51_CHOICE_HANDLERS
    from .combat_triggers_11_choices import P2_B2_41_CHOICE_HANDLERS
    from .mana_casting_03_choices import P2_B2_45_CHOICE_HANDLERS
    from .combat_triggers_04_choices import P2_B2_39_CHOICE_HANDLERS
    return (
        *P2_B2_02_CHOICE_HANDLERS,
        TaggerdyBattalionEntryChoiceHandler(),
        MissionBriefingChoiceHandler(),
        MobVerdictSecretCouncilChoiceHandler(),
        ClavilenoAttackChoiceHandler(),
        *P2_B2_09_CHOICE_HANDLERS,
        CurseOfFenricCh1ChoiceHandler(),
        CurseOfFenricCh2ChoiceHandler(),
        CurseOfFenricCh3ChoiceHandler(),
        DayOfTheDoctorCh4ChoiceHandler(),
        BillPottsCopyChoiceHandler(),
        ClaraPreGameColorChoiceHandler(),
        CharnelSerenadeReanimateChoiceHandler(),
        *P2_B2_10_CHOICE_HANDLERS,
        DoomsdayConfluenceChoiceHandler(),
        *P2_B2_18_CHOICE_HANDLERS,
        *P2_B2_34_CHOICE_HANDLERS,
        EnsnaredMaraVillainousChoiceHandler(),
        EnsnaredMaraCastChoiceHandler(),
        GreatIntelligenceVillainousChoiceHandler(),
        GreatIntelligenceDiscardChoiceHandler(),
        GreatIntelligenceHandCastChoiceHandler(),
        HuntedByTheFamilyChoiceHandler(),
        *P2_B2_25_CHOICE_HANDLERS,
        *P2_B2_27_CHOICE_HANDLERS,
        *P2_B2_21_CHOICE_HANDLERS,
        *P2_B2_28_CHOICE_HANDLERS,
        *P2_B2_30_CHOICE_HANDLERS,
        *P2_B2_26_CHOICE_HANDLERS,
        *P2_B2_31_CHOICE_HANDLERS,
        *P2_B2_32_CHOICE_HANDLERS,
        *P2_B2_35_CHOICE_HANDLERS,
        *P2_B2_37_CHOICE_HANDLERS,
        *P2_B2_43_CHOICE_HANDLERS,
        *P2_B2_22_CHOICE_HANDLERS,
        *P2_B2_49_CHOICE_HANDLERS,
        GallifreyUpkeepPutChoiceHandler(),
        *P2_B2_41_CHOICE_HANDLERS,
        *P2_B2_45_CHOICE_HANDLERS,
        *P2_B2_39_CHOICE_HANDLERS,
        *P2_B2_53_CHOICE_HANDLERS,
        *P2_B2_51_CHOICE_HANDLERS,
        *P2_B2_33_CHOICE_HANDLERS,
    )


def p2_batch3_choice_handlers():
    """Register P2 batch-3 selection and replacement handlers."""
    from .tokens_counters_04_choices import P2_B3_07_CHOICE_HANDLERS, P2_B3_43_CHOICE_HANDLERS
    from .tokens_counters_09_choices import P2_B3_45_CHOICE_HANDLERS
    from .bounce_exile_06_choices import P2_B3_41_CHOICE_HANDLERS
    from .mana_casting_06_choices import P2_B3_10_CHOICE_HANDLERS
    from .tokens_counters_03_choices import P2_B3_21_CHOICE_HANDLERS
    from .combat_triggers_03_choices import P2_B3_01_CHOICE_HANDLERS
    from .modal_spells_03_choices import P2_B3_49_CHOICE_HANDLERS
    from .static_control_03_choices import P2_B3_56_CHOICE_HANDLERS
    from .bounce_exile_03_choices import P2_B3_30_CHOICE_HANDLERS
    from .tokens_counters_08_choices import P2_B3_42_CHOICE_HANDLERS
    from .static_control_08_choices import P2_B3_40_CHOICE_HANDLERS
    from .combat_triggers_10_choices import P2_B4_01_CHOICE_HANDLERS
    from .static_control_06_choices import P2_B3_34_CHOICE_HANDLERS, P2_B3_57_CHOICE_HANDLERS
    from .combat_triggers_08_choices import P2_B3_46_CHOICE_HANDLERS
    from .static_control_09_choices import P2_B3_60_CHOICE_HANDLERS
    from .combat_triggers_11_choices import P2_B3_11_CHOICE_HANDLERS, P2_B3_38_CHOICE_HANDLERS
    from .combat_triggers_04_choices import P2_B3_50_CHOICE_HANDLERS
    from .static_control_11_choices import P2_B3_03_CHOICE_HANDLERS
    from .static_control_04_choices import P2_B3_15_CHOICE_HANDLERS, P2_B3_53_CHOICE_HANDLERS
    from .draw_library_01_choices import P2_B3_16_CHOICE_HANDLERS, P2_B3_13_CHOICE_HANDLERS
    from .draw_library_03_choices import P2_B3_05_CHOICE_HANDLERS, P2_B3_52_CHOICE_HANDLERS
    from .draw_library_galadriel_gandalf_choices import P2_B3_14_CHOICE_HANDLERS
    from .mana_casting_05_choices import P2_B3_02_CHOICE_HANDLERS, P2_B3_33_CHOICE_HANDLERS
    from .mana_casting_04_choices import P2_B3_08_CHOICE_HANDLERS, P2_B3_39_CHOICE_HANDLERS
    from .damage_removal_02_choices import P2_B3_09_CHOICE_HANDLERS
    from .bounce_exile_02_choices import P2_B3_04_CHOICE_HANDLERS
    from .tokens_counters_07_choices import P2_B3_06_CHOICE_HANDLERS
    from .draw_library_travel_azor_choices import P2_B3_19_CHOICE_HANDLERS
    from .mana_casting_07_choices import P2_B3_23_CHOICE_HANDLERS, P2_B3_17_CHOICE_HANDLERS
    from .damage_removal_07_choices import P2_B3_27_CHOICE_HANDLERS
    from .reanimate_graveyard_03_choices import P2_B3_18_CHOICE_HANDLERS
    from .combat_triggers_05_choices import P2_B3_24_CHOICE_HANDLERS
    from .damage_removal_phyresis_cruel_choices import P2_B3_26_CHOICE_HANDLERS
    from .modal_spells_01_choices import P2_B3_20_CHOICE_HANDLERS
    from .tokens_counters_15_choices import P2_B3_22_CHOICE_HANDLERS, P2_B3_44_CHOICE_HANDLERS
    from .static_control_07_choices import P2_B3_32_CHOICE_HANDLERS, P2_B3_31_CHOICE_HANDLERS
    from .reanimate_graveyard_02_choices import P2_B3_35_CHOICE_HANDLERS
    from .damage_removal_15_choices import P2_B3_54_CHOICE_HANDLERS
    from .bounce_exile_04_choices import P2_B3_37_CHOICE_HANDLERS
    from .tokens_counters_12_choices import P2_B3_36_CHOICE_HANDLERS
    from .draw_library_05_choices import P2_B3_59_CHOICE_HANDLERS
    from .combat_triggers_02_choices import P2_B3_47_CHOICE_HANDLERS
    from .damage_removal_03_choices import P2_B3_48_CHOICE_HANDLERS
    from .damage_removal_04_choices import P2_B3_55_CHOICE_HANDLERS
    from .static_control_05_choices import P2_B3_58_CHOICE_HANDLERS
    from .bounce_exile_05_choices import P2_B3_51_CHOICE_HANDLERS
    return (
        *P2_B3_07_CHOICE_HANDLERS,
        *P2_B3_03_CHOICE_HANDLERS,
        *P2_B3_15_CHOICE_HANDLERS,
        *P2_B3_16_CHOICE_HANDLERS,
        *P2_B3_05_CHOICE_HANDLERS,
        *P2_B3_10_CHOICE_HANDLERS,
        *P2_B3_14_CHOICE_HANDLERS,
        *P2_B3_02_CHOICE_HANDLERS,
        *P2_B3_11_CHOICE_HANDLERS,
        *P2_B3_08_CHOICE_HANDLERS,
        *P2_B3_09_CHOICE_HANDLERS,
        *P2_B3_04_CHOICE_HANDLERS,
        *P2_B3_06_CHOICE_HANDLERS,
        *P2_B3_01_CHOICE_HANDLERS,
        *P2_B3_13_CHOICE_HANDLERS,
        *P2_B3_19_CHOICE_HANDLERS,
        *P2_B3_23_CHOICE_HANDLERS,
        *P2_B3_27_CHOICE_HANDLERS,
        *P2_B3_30_CHOICE_HANDLERS,
        *P2_B3_17_CHOICE_HANDLERS,
        *P2_B3_18_CHOICE_HANDLERS,
        *P2_B3_24_CHOICE_HANDLERS,
        *P2_B3_21_CHOICE_HANDLERS,
        *P2_B3_26_CHOICE_HANDLERS,
        *P2_B3_20_CHOICE_HANDLERS,
        *P2_B3_22_CHOICE_HANDLERS,
        *P2_B3_39_CHOICE_HANDLERS,
        *P2_B3_41_CHOICE_HANDLERS,
        *P2_B3_38_CHOICE_HANDLERS,
        *P2_B3_32_CHOICE_HANDLERS,
        *P2_B3_31_CHOICE_HANDLERS,
        *P2_B3_44_CHOICE_HANDLERS,
        *P2_B3_33_CHOICE_HANDLERS,
        *P2_B3_35_CHOICE_HANDLERS,
        *P2_B3_45_CHOICE_HANDLERS,
        *P2_B3_54_CHOICE_HANDLERS,
        *P2_B3_40_CHOICE_HANDLERS,
        *P2_B3_42_CHOICE_HANDLERS,
        *P2_B3_43_CHOICE_HANDLERS,
        *P2_B3_34_CHOICE_HANDLERS,
        *P2_B3_37_CHOICE_HANDLERS,
        *P2_B3_36_CHOICE_HANDLERS,
        *P2_B3_59_CHOICE_HANDLERS,
        *P2_B4_01_CHOICE_HANDLERS,
        *P2_B3_53_CHOICE_HANDLERS,
        *P2_B3_56_CHOICE_HANDLERS,
        *P2_B3_47_CHOICE_HANDLERS,
        *P2_B3_52_CHOICE_HANDLERS,
        *P2_B3_48_CHOICE_HANDLERS,
        *P2_B3_46_CHOICE_HANDLERS,
        *P2_B3_49_CHOICE_HANDLERS,
        *P2_B3_55_CHOICE_HANDLERS,
        *P2_B3_58_CHOICE_HANDLERS,
        *P2_B3_50_CHOICE_HANDLERS,
        *P2_B3_57_CHOICE_HANDLERS,
        *P2_B3_60_CHOICE_HANDLERS,
        *P2_B3_51_CHOICE_HANDLERS,
    )


def p2_batch4_primary_choice_handlers():
    """Register primary P2 batch-4 selection and replacement handlers."""
    from .tokens_counters_14_choices import P2_B4_04_CHOICE_HANDLERS
    from .tokens_counters_09_choices import P2_B4_19_CHOICE_HANDLERS
    from .bounce_exile_06_choices import P2_B4_32_CHOICE_HANDLERS
    from .combat_triggers_09_choices import P2_B4_25_CHOICE_HANDLERS
    from .draw_library_02_choices import P2_B4_13_CHOICE_HANDLERS
    from .tokens_counters_10_choices import P2_B4_27_CHOICE_HANDLERS
    from .static_control_08_choices import P2_B4_35_CHOICE_HANDLERS
    from .combat_triggers_06_choices import P2_B4_12_CHOICE_HANDLERS
    from .tokens_counters_06_choices import P2_B4_30_CHOICE_HANDLERS
    from .static_control_09_choices import P2_B4_16_CHOICE_HANDLERS, P2_B4_59_CHOICE_HANDLERS
    from .static_control_11_choices import P2_B4_10_CHOICE_HANDLERS
    from .static_control_04_choices import P2_B4_42_CHOICE_HANDLERS
    from .draw_library_03_choices import P2_B4_45_CHOICE_HANDLERS
    from .tokens_counters_07_choices import P2_B4_17_CHOICE_HANDLERS
    from .damage_removal_07_choices import P2_B4_26_CHOICE_HANDLERS
    from .reanimate_graveyard_03_choices import P2_B4_05_CHOICE_HANDLERS, P2_B4_09_CHOICE_HANDLERS
    from .static_control_07_choices import P2_B4_02_CHOICE_HANDLERS
    from .bounce_exile_04_choices import P2_B4_20_CHOICE_HANDLERS
    from .combat_triggers_02_choices import P2_B4_37_CHOICE_HANDLERS
    from .damage_removal_03_choices import P2_B4_55_CHOICE_HANDLERS
    from .damage_removal_11_choices import P2_B4_07_CHOICE_HANDLERS
    from .draw_library_06_choices import P2_B4_11_CHOICE_HANDLERS, P2_B4_15_CHOICE_HANDLERS, P2_B4_23_CHOICE_HANDLERS
    from .damage_removal_12_choices import P2_B4_14_CHOICE_HANDLERS
    from .tokens_counters_01_choices import P2_B4_06_CHOICE_HANDLERS, P2_B4_52_CHOICE_HANDLERS
    from .damage_removal_13_choices import P2_B4_08_CHOICE_HANDLERS
    from .draw_library_07_choices import P2_B4_03_CHOICE_HANDLERS
    from .damage_removal_14_choices import P2_B4_18_CHOICE_HANDLERS
    from .static_control_10_choices import P2_B4_33_CHOICE_HANDLERS
    from .combat_triggers_12_choices import P2_B4_28_CHOICE_HANDLERS
    from .modal_spells_02_choices import P2_B4_34_CHOICE_HANDLERS
    from .damage_removal_16_choices import P2_B4_46_CHOICE_HANDLERS
    from .reanimate_graveyard_01_choices import P2_B4_54_CHOICE_HANDLERS
    from .static_control_ray_ruhan_choices import P2_B4_60_CHOICE_HANDLERS
    return (
        *P2_B4_02_CHOICE_HANDLERS,
        *P2_B4_07_CHOICE_HANDLERS,
        *P2_B4_11_CHOICE_HANDLERS,
        *P2_B4_04_CHOICE_HANDLERS,
        *P2_B4_05_CHOICE_HANDLERS,
        *P2_B4_10_CHOICE_HANDLERS,
        *P2_B4_14_CHOICE_HANDLERS,
        *P2_B4_06_CHOICE_HANDLERS,
        *P2_B4_08_CHOICE_HANDLERS,
        *P2_B4_15_CHOICE_HANDLERS,
        *P2_B4_16_CHOICE_HANDLERS,
        *P2_B4_03_CHOICE_HANDLERS,
        *P2_B4_09_CHOICE_HANDLERS,
        *P2_B4_13_CHOICE_HANDLERS,
        *P2_B4_17_CHOICE_HANDLERS,
        *P2_B4_18_CHOICE_HANDLERS,
        *P2_B4_23_CHOICE_HANDLERS,
        *P2_B4_19_CHOICE_HANDLERS,
        *P2_B4_12_CHOICE_HANDLERS,
        *P2_B4_20_CHOICE_HANDLERS,
        *P2_B4_25_CHOICE_HANDLERS,
        *P2_B4_30_CHOICE_HANDLERS,
        *P2_B4_26_CHOICE_HANDLERS,
        *P2_B4_33_CHOICE_HANDLERS,
        *P2_B4_27_CHOICE_HANDLERS,
        *P2_B4_28_CHOICE_HANDLERS,
        *P2_B4_32_CHOICE_HANDLERS,
        *P2_B4_34_CHOICE_HANDLERS,
        *P2_B4_35_CHOICE_HANDLERS,
        *P2_B4_37_CHOICE_HANDLERS,
        *P2_B4_46_CHOICE_HANDLERS,
        *P2_B4_59_CHOICE_HANDLERS,
        *P2_B4_45_CHOICE_HANDLERS,
        *P2_B4_42_CHOICE_HANDLERS,
        *P2_B4_54_CHOICE_HANDLERS,
        *P2_B4_52_CHOICE_HANDLERS,
        *P2_B4_60_CHOICE_HANDLERS,
        *P2_B4_55_CHOICE_HANDLERS,
    )


def p2_batch5_and_batch4_followup_choice_handlers():
    """Register P2 batch-5 and interleaved batch-4 follow-up choice handlers."""
    from .combat_triggers_07_choices import P2_B5_24_CHOICE_HANDLERS, P2_B4_22_CHOICE_HANDLERS
    from .tokens_counters_03_choices import P2_B5_20_CHOICE_HANDLERS
    from .combat_triggers_03_choices import P2_B5_33_CHOICE_HANDLERS
    from .combat_triggers_09_choices import P2_B5_10_CHOICE_HANDLERS
    from .static_control_01_choices import P2_B5_18_CHOICE_HANDLERS, P2_B4_41_CHOICE_HANDLERS
    from .static_control_03_choices import P2_B5_23_CHOICE_HANDLERS
    from .bounce_exile_03_choices import P2_B5_02_CHOICE_HANDLERS
    from .tokens_counters_05_choices import P2_B4_57_CHOICE_HANDLERS
    from .modal_spells_04_choices import P2_B4_40_CHOICE_HANDLERS
    from .bounce_exile_01_choices import P2_B5_15_CHOICE_HANDLERS
    from .tokens_counters_08_choices import P2_B4_56_CHOICE_HANDLERS
    from .damage_removal_05_choices import P2_B5_01_CHOICE_HANDLERS
    from .tokens_counters_06_choices import P2_B4_29_CHOICE_HANDLERS
    from .static_control_06_choices import P2_B5_39_CHOICE_HANDLERS
    from .combat_triggers_08_choices import P2_B6_01_CHOICE_HANDLERS
    from .mana_casting_03_choices import P2_B4_24_CHOICE_HANDLERS
    from .combat_triggers_04_choices import P2_B5_53_CHOICE_HANDLERS
    from .mana_casting_04_choices import P2_B5_11_CHOICE_HANDLERS
    from .tokens_counters_07_choices import P2_B5_52_CHOICE_HANDLERS
    from .combat_triggers_05_choices import P2_B5_19_CHOICE_HANDLERS, P2_B4_38_CHOICE_HANDLERS
    from .static_control_07_choices import P2_B5_16_CHOICE_HANDLERS
    from .reanimate_graveyard_02_choices import P2_B4_21_CHOICE_HANDLERS
    from .damage_removal_15_choices import P2_B4_50_CHOICE_HANDLERS
    from .bounce_exile_04_choices import P2_B5_12_CHOICE_HANDLERS
    from .tokens_counters_12_choices import P2_B4_48_CHOICE_HANDLERS
    from .draw_library_05_choices import P2_B5_51_CHOICE_HANDLERS
    from .damage_removal_04_choices import P2_B5_03_CHOICE_HANDLERS
    from .static_control_05_choices import P2_B5_13_CHOICE_HANDLERS
    from .damage_removal_11_choices import P2_B5_21_CHOICE_HANDLERS
    from .damage_removal_12_choices import P2_B4_43_CHOICE_HANDLERS
    from .damage_removal_13_choices import P2_B5_26_CHOICE_HANDLERS
    from .damage_removal_14_choices import P2_B4_49_CHOICE_HANDLERS
    from .mana_casting_02_choices import P2_B5_36_CHOICE_HANDLERS
    from .mana_casting_01_choices import P2_B5_54_CHOICE_HANDLERS
    from .tokens_counters_02_choices import P2_B5_38_CHOICE_HANDLERS
    from .static_control_doctor_la_choices import P2_B5_08_CHOICE_HANDLERS
    from .tokens_counters_shields_support_choices import P2_B5_09_CHOICE_HANDLERS
    from .static_control_dominion_first_choices import P2_B5_07_CHOICE_HANDLERS
    from .combat_triggers_scout_trickster_choices import P2_B5_17_CHOICE_HANDLERS
    from .static_control_marvel_panther_choices import P2_B5_22_CHOICE_HANDLERS
    from .damage_removal_09_choices import P2_B4_31_CHOICE_HANDLERS
    from .modal_spells_05_choices import P2_B4_36_CHOICE_HANDLERS
    from .damage_removal_17_choices import P2_B4_44_CHOICE_HANDLERS
    from .static_control_karmic_seal_choices import P2_B4_47_CHOICE_HANDLERS
    from .damage_removal_18_choices import P2_B4_39_CHOICE_HANDLERS
    from .static_control_02_choices import P2_B4_53_CHOICE_HANDLERS
    from .damage_removal_06_choices import P2_B4_51_CHOICE_HANDLERS
    from .damage_removal_lash_martyr_choices import P2_B4_58_CHOICE_HANDLERS
    return (
        *P2_B5_15_CHOICE_HANDLERS,
        *P2_B5_26_CHOICE_HANDLERS,
        *P2_B5_36_CHOICE_HANDLERS,
        *P2_B5_52_CHOICE_HANDLERS,
        *P2_B5_51_CHOICE_HANDLERS,
        *P2_B5_53_CHOICE_HANDLERS,
        *P2_B5_54_CHOICE_HANDLERS,
        *P2_B6_01_CHOICE_HANDLERS,
        *P2_B5_33_CHOICE_HANDLERS,
        *P2_B5_39_CHOICE_HANDLERS,
        *P2_B5_38_CHOICE_HANDLERS,
        *P2_B5_18_CHOICE_HANDLERS,
        *P2_B5_03_CHOICE_HANDLERS,
        *P2_B5_02_CHOICE_HANDLERS,
        *P2_B5_19_CHOICE_HANDLERS,
        *P2_B5_01_CHOICE_HANDLERS,
        *P2_B5_08_CHOICE_HANDLERS,
        *P2_B5_09_CHOICE_HANDLERS,
        *P2_B5_12_CHOICE_HANDLERS,
        *P2_B5_07_CHOICE_HANDLERS,
        *P2_B5_11_CHOICE_HANDLERS,
        *P2_B5_17_CHOICE_HANDLERS,
        *P2_B5_10_CHOICE_HANDLERS,
        *P2_B5_16_CHOICE_HANDLERS,
        *P2_B5_13_CHOICE_HANDLERS,
        *P2_B5_23_CHOICE_HANDLERS,
        *P2_B5_22_CHOICE_HANDLERS,
        *P2_B5_20_CHOICE_HANDLERS,
        *P2_B5_24_CHOICE_HANDLERS,
        *P2_B5_21_CHOICE_HANDLERS,
        *P2_B4_24_CHOICE_HANDLERS,
        *P2_B4_21_CHOICE_HANDLERS,
        *P2_B4_29_CHOICE_HANDLERS,
        *P2_B4_31_CHOICE_HANDLERS,
        *P2_B4_22_CHOICE_HANDLERS,
        *P2_B4_49_CHOICE_HANDLERS,
        *P2_B4_43_CHOICE_HANDLERS,
        *P2_B4_44_CHOICE_HANDLERS,
        *P2_B4_48_CHOICE_HANDLERS,
        *P2_B4_41_CHOICE_HANDLERS,
        *P2_B4_38_CHOICE_HANDLERS,
        *P2_B4_36_CHOICE_HANDLERS,
        *P2_B4_50_CHOICE_HANDLERS,
        *P2_B4_47_CHOICE_HANDLERS,
        *P2_B4_39_CHOICE_HANDLERS,
        *P2_B4_53_CHOICE_HANDLERS,
        *P2_B4_40_CHOICE_HANDLERS,
        *P2_B4_51_CHOICE_HANDLERS,
        *P2_B4_56_CHOICE_HANDLERS,
        *P2_B4_58_CHOICE_HANDLERS,
        *P2_B4_57_CHOICE_HANDLERS,
    )


def p2_batch5_followup_choice_handlers():
    """Register remaining P2 batch-5 selection and replacement handlers."""
    from .tokens_counters_14_choices import P2_B5_43_CHOICE_HANDLERS
    from .mana_casting_06_choices import P2_B5_57_CHOICE_HANDLERS
    from .modal_spells_03_choices import P2_B5_41_CHOICE_HANDLERS
    from .tokens_counters_13_choices import P2_B5_32_CHOICE_HANDLERS
    from .draw_library_04_choices import P2_B5_46_CHOICE_HANDLERS
    from .combat_triggers_01_choices import P2_B5_06_CHOICE_HANDLERS
    from .combat_triggers_06_choices import P2_B5_48_CHOICE_HANDLERS
    from .combat_triggers_11_choices import P2_B5_50_CHOICE_HANDLERS
    from .mana_casting_05_choices import P2_B5_47_CHOICE_HANDLERS
    from .damage_removal_02_choices import P2_B5_25_CHOICE_HANDLERS
    from .bounce_exile_02_choices import P2_B5_04_CHOICE_HANDLERS
    from .mana_casting_07_choices import P2_B5_34_CHOICE_HANDLERS
    from .modal_spells_01_choices import P2_B5_40_CHOICE_HANDLERS
    from .reanimate_graveyard_02_choices import P2_B5_28_CHOICE_HANDLERS
    from .draw_library_06_choices import P2_B5_27_CHOICE_HANDLERS
    from .static_control_heroic_beast_choices import P2_B5_14_CHOICE_HANDLERS
    from .bounce_exile_murdock_pick_choices import P2_B5_30_CHOICE_HANDLERS
    from .damage_removal_08_choices import P2_B5_44_CHOICE_HANDLERS
    from .damage_removal_10_choices import P2_B5_45_CHOICE_HANDLERS
    from .static_control_hyperion_mister_choices import P2_B5_29_CHOICE_HANDLERS
    from .combat_triggers_wisecrack_x_choices import P2_B5_35_CHOICE_HANDLERS
    from .damage_removal_powerful_rhino_choices import P2_B5_31_CHOICE_HANDLERS
    from .damage_removal_01_choices import P2_B5_42_CHOICE_HANDLERS
    from .tokens_counters_lost_match_choices import P2_B5_49_CHOICE_HANDLERS
    from .static_control_day_metamorphose_choices import P2_B5_37_CHOICE_HANDLERS
    from .static_control_judgment_sahagin_choices import P2_B5_58_CHOICE_HANDLERS
    from .static_control_lo_pipsqueak_choices import P2_B5_55_CHOICE_HANDLERS
    from .mana_casting_ruinous_tui_choices import P2_B5_56_CHOICE_HANDLERS
    from .damage_removal_band_time_choices import P2_B5_60_CHOICE_HANDLERS
    from .static_control_joraga_fiery_choices import P2_B5_59_CHOICE_HANDLERS
    from .static_control_good_cantankerous_choices import P2_B5_05_CHOICE_HANDLERS
    return (
        *P2_B5_06_CHOICE_HANDLERS,
        *P2_B5_05_CHOICE_HANDLERS,
        *P2_B5_04_CHOICE_HANDLERS,
        *P2_B5_14_CHOICE_HANDLERS,
        *P2_B5_30_CHOICE_HANDLERS,
        *P2_B5_34_CHOICE_HANDLERS,
        *P2_B5_44_CHOICE_HANDLERS,
        *P2_B5_45_CHOICE_HANDLERS,
        *P2_B5_47_CHOICE_HANDLERS,
        *P2_B5_43_CHOICE_HANDLERS,
        *P2_B5_48_CHOICE_HANDLERS,
        *P2_B5_27_CHOICE_HANDLERS,
        *P2_B5_29_CHOICE_HANDLERS,
        *P2_B5_25_CHOICE_HANDLERS,
        *P2_B5_32_CHOICE_HANDLERS,
        *P2_B5_35_CHOICE_HANDLERS,
        *P2_B5_31_CHOICE_HANDLERS,
        *P2_B5_57_CHOICE_HANDLERS,
        *P2_B5_41_CHOICE_HANDLERS,
        *P2_B5_40_CHOICE_HANDLERS,
        *P2_B5_42_CHOICE_HANDLERS,
        *P2_B5_50_CHOICE_HANDLERS,
        *P2_B5_49_CHOICE_HANDLERS,
        *P2_B5_28_CHOICE_HANDLERS,
        *P2_B5_37_CHOICE_HANDLERS,
        *P2_B5_46_CHOICE_HANDLERS,
        *P2_B5_58_CHOICE_HANDLERS,
        *P2_B5_55_CHOICE_HANDLERS,
        *P2_B5_56_CHOICE_HANDLERS,
        *P2_B5_60_CHOICE_HANDLERS,
        *P2_B5_59_CHOICE_HANDLERS,
    )


def p2_batch6_choice_handlers():
    """Register P2 batch-6 selection and replacement handlers."""
    from .tokens_counters_14_choices import P2_B6_51_CHOICE_HANDLERS
    from .tokens_counters_09_choices import P2_B6_35_CHOICE_HANDLERS
    from .tokens_counters_13_choices import P2_B6_09_CHOICE_HANDLERS, P2_B6_13_CHOICE_HANDLERS, P2_B6_38_CHOICE_HANDLERS
    from .draw_library_02_choices import P2_B6_15_CHOICE_HANDLERS
    from .tokens_counters_10_choices import P2_B6_37_CHOICE_HANDLERS
    from .combat_triggers_10_choices import P2_B6_56_CHOICE_HANDLERS
    from .combat_triggers_06_choices import P2_B6_31_CHOICE_HANDLERS
    from .tokens_counters_11_choices import P2_B6_08_CHOICE_HANDLERS, P2_B6_29_CHOICE_HANDLERS
    from .static_control_09_choices import P2_B6_54_CHOICE_HANDLERS
    from .combat_triggers_11_choices import P2_B6_25_CHOICE_HANDLERS, P2_B6_30_CHOICE_HANDLERS, P2_B6_48_CHOICE_HANDLERS
    from .mana_casting_03_choices import P2_B6_12_CHOICE_HANDLERS
    from .damage_removal_07_choices import P2_B6_59_CHOICE_HANDLERS
    from .damage_removal_15_choices import P2_B6_44_CHOICE_HANDLERS, P2_B6_57_CHOICE_HANDLERS
    from .tokens_counters_12_choices import P2_B6_32_CHOICE_HANDLERS
    from .draw_library_05_choices import P2_B6_55_CHOICE_HANDLERS
    from .bounce_exile_05_choices import P2_B6_53_CHOICE_HANDLERS
    from .draw_library_07_choices import P2_B6_05_CHOICE_HANDLERS, P2_B6_58_CHOICE_HANDLERS
    from .combat_triggers_12_choices import P2_B6_42_CHOICE_HANDLERS
    from .modal_spells_02_choices import P2_B6_36_CHOICE_HANDLERS
    from .reanimate_graveyard_01_choices import P2_B6_60_CHOICE_HANDLERS
    from .bounce_exile_recruitment_bleed_choices import P2_B6_02_CHOICE_HANDLERS
    from .combat_triggers_goma_grave_choices import P2_B6_06_CHOICE_HANDLERS
    from .mana_casting_01_choices import P2_B6_14_CHOICE_HANDLERS
    from .tokens_counters_02_choices import P2_B6_49_CHOICE_HANDLERS
    from .damage_removal_08_choices import P2_B6_39_CHOICE_HANDLERS
    from .damage_removal_10_choices import P2_B6_22_CHOICE_HANDLERS
    from .damage_removal_fire_necrotic_choices import P2_B6_03_CHOICE_HANDLERS
    from .static_control_pyrophobia_trueheart_choices import P2_B6_07_CHOICE_HANDLERS
    from .damage_removal_09_choices import P2_B6_11_CHOICE_HANDLERS, P2_B6_26_CHOICE_HANDLERS
    from .mana_casting_kaervek_laughing_choices import P2_B6_19_CHOICE_HANDLERS
    from .damage_removal_purphoros_steer_choices import P2_B6_21_CHOICE_HANDLERS
    from .static_control_battlefield_misthios_choices import P2_B6_23_CHOICE_HANDLERS
    from .tokens_counters_rooftop_afterlife_choices import P2_B6_24_CHOICE_HANDLERS
    from .static_control_elrond_fear_choices import P2_B6_27_CHOICE_HANDLERS
    from .damage_removal_witnesses_projektor_choices import P2_B6_20_CHOICE_HANDLERS
    from .modal_spells_05_choices import P2_B6_28_CHOICE_HANDLERS
    from .damage_removal_17_choices import P2_B6_34_CHOICE_HANDLERS
    from .damage_removal_18_choices import P2_B6_04_CHOICE_HANDLERS
    from .damage_removal_insatiable_killing_choices import P2_B6_10_CHOICE_HANDLERS
    from .general_effects_curator_deepfathom_choices import P2_B6_16_CHOICE_HANDLERS
    from .damage_removal_druidic_faerie_choices import P2_B6_17_CHOICE_HANDLERS
    from .damage_removal_faerie_ill_choices import P2_B6_18_CHOICE_HANDLERS
    from .static_control_ugl_cannot_choices import P2_B6_33_CHOICE_HANDLERS
    from .static_control_tandem_porcelain_choices import P2_B6_40_CHOICE_HANDLERS
    from .draw_library_anoint_compleat_choices import P2_B6_41_CHOICE_HANDLERS
    from .combat_triggers_enlarge_crypt_choices import P2_B6_43_CHOICE_HANDLERS
    from .combat_triggers_feast_rampaging_choices import P2_B6_45_CHOICE_HANDLERS
    from .reanimate_graveyard_04_choices import P2_B6_46_CHOICE_HANDLERS
    from .combat_triggers_sokenzan_blessed_choices import P2_B6_47_CHOICE_HANDLERS
    from .reanimate_graveyard_wizard_dread_choices import P2_B6_50_CHOICE_HANDLERS
    from .static_control_moonlight_pirated_choices import P2_B6_52_CHOICE_HANDLERS
    return (
        *P2_B6_02_CHOICE_HANDLERS,
        *P2_B6_03_CHOICE_HANDLERS,
        *P2_B6_04_CHOICE_HANDLERS,
        *P2_B6_05_CHOICE_HANDLERS,
        *P2_B6_06_CHOICE_HANDLERS,
        *P2_B6_08_CHOICE_HANDLERS,
        *P2_B6_09_CHOICE_HANDLERS,
        *P2_B6_10_CHOICE_HANDLERS,
        *P2_B6_07_CHOICE_HANDLERS,
        *P2_B6_11_CHOICE_HANDLERS,
        *P2_B6_12_CHOICE_HANDLERS,
        *P2_B6_13_CHOICE_HANDLERS,
        *P2_B6_14_CHOICE_HANDLERS,
        *P2_B6_15_CHOICE_HANDLERS,
        *P2_B6_16_CHOICE_HANDLERS,
        *P2_B6_17_CHOICE_HANDLERS,
        *P2_B6_18_CHOICE_HANDLERS,
        *P2_B6_19_CHOICE_HANDLERS,
        *P2_B6_21_CHOICE_HANDLERS,
        *P2_B6_22_CHOICE_HANDLERS,
        *P2_B6_23_CHOICE_HANDLERS,
        *P2_B6_24_CHOICE_HANDLERS,
        *P2_B6_25_CHOICE_HANDLERS,
        *P2_B6_26_CHOICE_HANDLERS,
        *P2_B6_27_CHOICE_HANDLERS,
        *P2_B6_30_CHOICE_HANDLERS,
        *P2_B6_20_CHOICE_HANDLERS,
        *P2_B6_28_CHOICE_HANDLERS,
        *P2_B6_29_CHOICE_HANDLERS,
        *P2_B6_31_CHOICE_HANDLERS,
        *P2_B6_32_CHOICE_HANDLERS,
        *P2_B6_33_CHOICE_HANDLERS,
        *P2_B6_34_CHOICE_HANDLERS,
        *P2_B6_35_CHOICE_HANDLERS,
        *P2_B6_36_CHOICE_HANDLERS,
        *P2_B6_37_CHOICE_HANDLERS,
        *P2_B6_39_CHOICE_HANDLERS,
        *P2_B6_40_CHOICE_HANDLERS,
        *P2_B6_41_CHOICE_HANDLERS,
        *P2_B6_38_CHOICE_HANDLERS,
        *P2_B6_42_CHOICE_HANDLERS,
        *P2_B6_43_CHOICE_HANDLERS,
        *P2_B6_44_CHOICE_HANDLERS,
        *P2_B6_45_CHOICE_HANDLERS,
        *P2_B6_46_CHOICE_HANDLERS,
        *P2_B6_47_CHOICE_HANDLERS,
        *P2_B6_48_CHOICE_HANDLERS,
        *P2_B6_49_CHOICE_HANDLERS,
        *P2_B6_50_CHOICE_HANDLERS,
        *P2_B6_51_CHOICE_HANDLERS,
        *P2_B6_52_CHOICE_HANDLERS,
        *P2_B6_53_CHOICE_HANDLERS,
        *P2_B6_54_CHOICE_HANDLERS,
        *P2_B6_55_CHOICE_HANDLERS,
        *P2_B6_57_CHOICE_HANDLERS,
        *P2_B6_58_CHOICE_HANDLERS,
        *P2_B6_60_CHOICE_HANDLERS,
        *P2_B6_56_CHOICE_HANDLERS,
        *P2_B6_59_CHOICE_HANDLERS,
    )


def p2_batch7_choice_handlers():
    """Register P2 batch-7 selection and replacement handlers."""
    from .combat_triggers_09_choices import P2_B7_35_CHOICE_HANDLERS
    from .draw_library_08_choices import P2_B7_10_CHOICE_HANDLERS, P2_B7_12_CHOICE_HANDLERS
    from .draw_library_04_choices import P2_B7_05_CHOICE_HANDLERS
    from .tokens_counters_10_choices import P2_B7_33_CHOICE_HANDLERS
    from .modal_spells_04_choices import P2_B7_13_CHOICE_HANDLERS
    from .static_control_08_choices import P2_B7_17_CHOICE_HANDLERS
    from .combat_triggers_10_choices import P2_B7_24_CHOICE_HANDLERS, P2_B7_39_CHOICE_HANDLERS
    from .combat_triggers_08_choices import P2_B7_22_CHOICE_HANDLERS, P2_B7_28_CHOICE_HANDLERS
    from .tokens_counters_11_choices import P2_B7_04_CHOICE_HANDLERS
    from .mana_casting_05_choices import P2_B7_19_CHOICE_HANDLERS
    from .mana_casting_04_choices import P2_B7_26_CHOICE_HANDLERS
    from .reanimate_graveyard_03_choices import P2_B7_30_CHOICE_HANDLERS, P2_B7_32_CHOICE_HANDLERS
    from .tokens_counters_12_choices import P2_B7_27_CHOICE_HANDLERS
    from .draw_library_05_choices import P2_B7_37_CHOICE_HANDLERS
    from .static_control_05_choices import P2_B7_07_CHOICE_HANDLERS
    from .bounce_exile_05_choices import P2_B7_20_CHOICE_HANDLERS
    from .damage_removal_11_choices import P2_B7_38_CHOICE_HANDLERS
    from .damage_removal_12_choices import P2_B7_08_CHOICE_HANDLERS
    from .damage_removal_13_choices import P2_B7_40_CHOICE_HANDLERS
    from .draw_library_07_choices import P2_B7_06_CHOICE_HANDLERS, P2_B7_34_CHOICE_HANDLERS
    from .damage_removal_14_choices import P2_B7_02_CHOICE_HANDLERS, P2_B7_21_CHOICE_HANDLERS
    from .static_control_10_choices import P2_B7_14_CHOICE_HANDLERS
    from .damage_removal_16_choices import P2_B7_03_CHOICE_HANDLERS, P2_B7_11_CHOICE_HANDLERS, P2_B7_41_CHOICE_HANDLERS
    from .mana_casting_02_choices import P2_B7_09_CHOICE_HANDLERS
    from .damage_removal_08_choices import P2_B7_25_CHOICE_HANDLERS
    from .damage_removal_10_choices import P2_B7_18_CHOICE_HANDLERS
    from .damage_removal_01_choices import P2_B7_36_CHOICE_HANDLERS
    from .modal_spells_05_choices import P2_B7_42_CHOICE_HANDLERS
    from .static_control_02_choices import P2_B7_29_CHOICE_HANDLERS, P2_B7_31_CHOICE_HANDLERS
    from .damage_removal_06_choices import P2_B7_23_CHOICE_HANDLERS
    from .reanimate_graveyard_04_choices import P2_B7_16_CHOICE_HANDLERS
    from .combat_triggers_tainted_take_choices import P2_B7_01_CHOICE_HANDLERS
    from .tokens_counters_starnheim_stonebinder_choices import P2_B7_15_CHOICE_HANDLERS
    return (
        *P2_B7_01_CHOICE_HANDLERS,
        *P2_B7_02_CHOICE_HANDLERS,
        *P2_B7_03_CHOICE_HANDLERS,
        *P2_B7_04_CHOICE_HANDLERS,
        *P2_B7_05_CHOICE_HANDLERS,
        *P2_B7_06_CHOICE_HANDLERS,
        *P2_B7_07_CHOICE_HANDLERS,
        *P2_B7_08_CHOICE_HANDLERS,
        *P2_B7_09_CHOICE_HANDLERS,
        *P2_B7_10_CHOICE_HANDLERS,
        *P2_B7_11_CHOICE_HANDLERS,
        *P2_B7_12_CHOICE_HANDLERS,
        *P2_B7_13_CHOICE_HANDLERS,
        *P2_B7_14_CHOICE_HANDLERS,
        *P2_B7_17_CHOICE_HANDLERS,
        *P2_B7_18_CHOICE_HANDLERS,
        *P2_B7_24_CHOICE_HANDLERS,
        *P2_B7_15_CHOICE_HANDLERS,
        *P2_B7_16_CHOICE_HANDLERS,
        *P2_B7_19_CHOICE_HANDLERS,
        *P2_B7_20_CHOICE_HANDLERS,
        *P2_B7_21_CHOICE_HANDLERS,
        *P2_B7_22_CHOICE_HANDLERS,
        *P2_B7_23_CHOICE_HANDLERS,
        *P2_B7_25_CHOICE_HANDLERS,
        *P2_B7_26_CHOICE_HANDLERS,
        *P2_B7_29_CHOICE_HANDLERS,
        *P2_B7_30_CHOICE_HANDLERS,
        *P2_B7_27_CHOICE_HANDLERS,
        *P2_B7_28_CHOICE_HANDLERS,
        *P2_B7_31_CHOICE_HANDLERS,
        *P2_B7_32_CHOICE_HANDLERS,
        *P2_B7_33_CHOICE_HANDLERS,
        *P2_B7_34_CHOICE_HANDLERS,
        *P2_B7_35_CHOICE_HANDLERS,
        *P2_B7_36_CHOICE_HANDLERS,
        *P2_B7_38_CHOICE_HANDLERS,
        *P2_B7_39_CHOICE_HANDLERS,
        *P2_B7_40_CHOICE_HANDLERS,
        *P2_B7_41_CHOICE_HANDLERS,
        *P2_B7_42_CHOICE_HANDLERS,
        *P2_B7_37_CHOICE_HANDLERS,
    )


def mechanic_pair_and_extension_choice_handlers():
    """Register mechanic-pair choice tuples and dispatch extension handlers."""
    from .scaled_counters_and_multi_bounce import SCALED_COUNTERS_AND_MULTI_BOUNCE_CHOICE_HANDLERS
    from .clue_end_step_and_exile_burn import CLUE_END_STEP_AND_EXILE_BURN_CHOICE_HANDLERS
    from .mass_sacrifice_and_spell_regrowth import MASS_SACRIFICE_AND_SPELL_REGROWTH_CHOICE_HANDLERS
    from .block_burn_and_escalate_modes import BLOCK_BURN_AND_ESCALATE_CHOICE_HANDLERS
    from .bounce_discard_mill_drain import BOUNCE_DISCARD_MILL_DRAIN_CHOICE_HANDLERS
    from .escalate_stat_modifiers import ESCALATE_STAT_MODIFIER_CHOICE_HANDLERS
    from .ally_forced_attack_and_player_board_ping import ALLY_FORCED_ATTACK_AND_PLAYER_BOARD_PING_CHOICE_HANDLERS
    from .damage_shield_renown_and_hand_discard import DAMAGE_SHIELD_RENOWN_AND_HAND_DISCARD_CHOICE_HANDLERS
    from .greatest_toughness_draw_and_regrow_shrink import GREATEST_TOUGHNESS_DRAW_AND_REGROW_SHRINK_CHOICE_HANDLERS
    from .upkeep_discard_and_cant_block_ping import UPKEEP_DISCARD_AND_CANT_BLOCK_PING_CHOICE_HANDLERS
    from .dragon_reveal_edict_and_attack_drain import DRAGON_REVEAL_EDICT_AND_ATTACK_DRAIN_CHOICE_HANDLERS
    from .graveyard_exile_token_and_colorless_shield import GRAVEYARD_EXILE_TOKEN_AND_COLORLESS_SHIELD_CHOICE_HANDLERS
    from .dragon_reveal_counter_and_scorn import DRAGON_REVEAL_COUNTER_AND_SCORN_CHOICE_HANDLERS
    from .creature_damage_parry_and_combat_manifest import CREATURE_DAMAGE_PARRY_AND_COMBAT_MANIFEST_HANDLERS
    from .end_step_bolster_and_toughness_fight import END_STEP_BOLSTER_AND_TOUGHNESS_FIGHT_CHOICE_HANDLERS
    from .warrior_hand_discard_and_attack_firebreathing import WARRIOR_HAND_DISCARD_AND_ATTACK_FIREBREATHING_CHOICE_HANDLERS
    from .noncreature_tap_freeze_and_blocker_trample import NONCREATURE_TAP_FREEZE_AND_BLOCKER_TRAMPLE_HANDLERS
    from .mill_regrow_pair_and_library_manifest import MILL_REGROW_AND_MANIFEST_CHOICE_HANDLERS
    from .no_regen_burn_and_unblocked_draw import NO_REGEN_BURN_AND_UNBLOCKED_DRAW_CHOICE_HANDLERS
    from .forced_block_lure_and_counter_scaled_burn import FORCED_BLOCK_LURE_AND_COUNTER_SCALED_BURN_CHOICE_HANDLERS
    from .modal_charm_and_graveyard_exile_growth import MODAL_CHARM_AND_GRAVEYARD_EXILE_GROWTH_CHOICE_HANDLERS
    from .entwine_land_animation_and_goblin_death_flip import ENTWINE_LAND_ANIMATION_AND_GOBLIN_DEATH_FLIP_CHOICE_HANDLERS
    from .nonartifact_destroy_mill_and_combat_bounce import NONARTIFACT_DESTROY_MILL_AND_COMBAT_BOUNCE_CHOICE_HANDLERS
    from .upkeep_life_loss_token_and_color_anthem import UPKEEP_LIFE_LOSS_TOKEN_AND_COLOR_ANTHEM_CHOICE_HANDLERS
    from .no_regen_scry_burn_and_aura_bounce import NO_REGEN_SCRY_BURN_AND_AURA_BOUNCE_CHOICE_HANDLERS
    from .spell_regrow_exile_and_enchantment_burn import SPELL_REGROW_EXILE_AND_ENCHANTMENT_BURN_CHOICE_HANDLERS
    from .empty_hand_draw_replace_and_delayed_reanimate import BloodScrivenerChoiceHandler, RescueFromTheUnderworldChoiceHandler
    from .attack_bounce_cost_and_heroic_land_animation import ATTACK_BOUNCE_COST_AND_HEROIC_LAND_ANIMATION_CHOICE_HANDLERS
    from .combat_damage_draw_and_upkeep_top_land import COMBAT_DAMAGE_DRAW_AND_UPKEEP_TOP_LAND_CHOICE_HANDLERS
    from .power_toughness_lifegain_and_monocolor_block_lock import POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_CHOICE_HANDLERS
    from .graveyard_regrow_power_burn_and_combat_mass_bounce import GRAVEYARD_REGROW_POWER_BURN_AND_COMBAT_MASS_BOUNCE_CHOICE_HANDLERS
    from .player_burn_discard_and_reanimate_mana_anthem import PLAYER_BURN_DISCARD_AND_REANIMATE_MANA_ANTHEM_CHOICE_HANDLERS
    from .upkeep_life_threshold_loss_and_etb_creature_fight import UPKEEP_LIFE_THRESHOLD_LOSS_AND_ETB_CREATURE_FIGHT_CHOICE_HANDLERS
    from .plus_counter_transfer_and_mill_creature_draw import PLUS_COUNTER_TRANSFER_AND_MILL_CREATURE_DRAW_CHOICE_HANDLERS
    from .opponent_cant_block_and_artifact_land_sacrifice_burn import OPPONENT_CANT_BLOCK_AND_ARTIFACT_LAND_SACRIFICE_BURN_CHOICE_HANDLERS
    from .shuffle_top_free_cast_and_land_destroy_mill import SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_CHOICE_HANDLERS
    from .creature_counter_power_burn_and_color_pair_lifegain import CREATURE_COUNTER_POWER_BURN_AND_COLOR_PAIR_LIFEGAIN_CHOICE_HANDLERS
    from .upkeep_top_spell_cast_and_guildmage_spell_copy import UPKEEP_TOP_SPELL_CAST_AND_GUILDMAGE_SPELL_COPY_CHOICE_HANDLERS
    from .charge_counter_spell_burn_and_zenith_exile_shuffle import CHARGE_COUNTER_SPELL_BURN_AND_ZENITH_EXILE_SHUFFLE_CHOICE_HANDLERS
    from .team_pump_must_block_and_destroy_shrink_others import TEAM_PUMP_MUST_BLOCK_AND_DESTROY_SHRINK_OTHERS_CHOICE_HANDLERS
    from .damage_redirect_shield_and_combat_damage_exile_mill import DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_CHOICE_HANDLERS
    from .graveyard_named_copy_exile_and_soulbond_attack_block_gate import GRAVEYARD_NAMED_COPY_EXILE_AND_SOULBOND_ATTACK_BLOCK_GATE_CHOICE_HANDLERS
    from .regrow_creature_edict_and_paired_pump_eot import REGROW_CREATURE_EDICT_AND_PAIRED_PUMP_EOT_CHOICE_HANDLERS
    from .landfall_player_creature_burn_and_fling_smaller_ally import LANDFALL_PLAYER_CREATURE_BURN_AND_FLING_SMALLER_ALLY_CHOICE_HANDLERS
    from .unblocked_top_library_peek_and_counter_strip_pump import UNBLOCKED_TOP_LIBRARY_PEEK_AND_COUNTER_STRIP_PUMP_CHOICE_HANDLERS
    from .exile_gy_power_burn_and_death_slime_token import EXILE_GY_POWER_BURN_AND_DEATH_SLIME_TOKEN_CHOICE_HANDLERS
    from .named_card_hand_discard_and_self_discard_strip import NAMED_CARD_HAND_DISCARD_AND_SELF_DISCARD_STRIP_CHOICE_HANDLERS
    from .nonhuman_protection_and_split_bounce_regrow_discard import NONHUMAN_PROTECTION_AND_SPLIT_BOUNCE_REGROW_DISCARD_CHOICE_HANDLERS
    from .swamp_combat_discard_and_attacker_blocker_burn_freeze import SWAMP_COMBAT_DISCARD_AND_ATTACKER_BLOCKER_BURN_FREEZE_CHOICE_HANDLERS
    from .coin_flip_burn_and_empires_tap_steal import COIN_FLIP_BURN_AND_EMPIRES_TAP_STEAL_CHOICE_HANDLERS
    from .empires_scaled_burn_and_soldier_token_swarm import EMPIRES_SCALED_BURN_AND_SOLDIER_TOKEN_SWARM_CHOICE_HANDLERS
    from .dispatch_extensions import extension_choice_handlers
    return (
        *SCALED_COUNTERS_AND_MULTI_BOUNCE_CHOICE_HANDLERS,
        *CLUE_END_STEP_AND_EXILE_BURN_CHOICE_HANDLERS,
        *MASS_SACRIFICE_AND_SPELL_REGROWTH_CHOICE_HANDLERS,
        *BLOCK_BURN_AND_ESCALATE_CHOICE_HANDLERS,
        *BOUNCE_DISCARD_MILL_DRAIN_CHOICE_HANDLERS,
        *ESCALATE_STAT_MODIFIER_CHOICE_HANDLERS,
        *ALLY_FORCED_ATTACK_AND_PLAYER_BOARD_PING_CHOICE_HANDLERS,
        *DAMAGE_SHIELD_RENOWN_AND_HAND_DISCARD_CHOICE_HANDLERS,
        *GREATEST_TOUGHNESS_DRAW_AND_REGROW_SHRINK_CHOICE_HANDLERS,
        *UPKEEP_DISCARD_AND_CANT_BLOCK_PING_CHOICE_HANDLERS,
        *DRAGON_REVEAL_EDICT_AND_ATTACK_DRAIN_CHOICE_HANDLERS,
        *GRAVEYARD_EXILE_TOKEN_AND_COLORLESS_SHIELD_CHOICE_HANDLERS,
        *DRAGON_REVEAL_COUNTER_AND_SCORN_CHOICE_HANDLERS,
        *CREATURE_DAMAGE_PARRY_AND_COMBAT_MANIFEST_HANDLERS,
        *END_STEP_BOLSTER_AND_TOUGHNESS_FIGHT_CHOICE_HANDLERS,
        *WARRIOR_HAND_DISCARD_AND_ATTACK_FIREBREATHING_CHOICE_HANDLERS,
        *NONCREATURE_TAP_FREEZE_AND_BLOCKER_TRAMPLE_HANDLERS,
        *MILL_REGROW_AND_MANIFEST_CHOICE_HANDLERS,
        *NO_REGEN_BURN_AND_UNBLOCKED_DRAW_CHOICE_HANDLERS,
        *FORCED_BLOCK_LURE_AND_COUNTER_SCALED_BURN_CHOICE_HANDLERS,
        *MODAL_CHARM_AND_GRAVEYARD_EXILE_GROWTH_CHOICE_HANDLERS,
        *ENTWINE_LAND_ANIMATION_AND_GOBLIN_DEATH_FLIP_CHOICE_HANDLERS,
        *NONARTIFACT_DESTROY_MILL_AND_COMBAT_BOUNCE_CHOICE_HANDLERS,
        *UPKEEP_LIFE_LOSS_TOKEN_AND_COLOR_ANTHEM_CHOICE_HANDLERS,
        *NO_REGEN_SCRY_BURN_AND_AURA_BOUNCE_CHOICE_HANDLERS,
        *SPELL_REGROW_EXILE_AND_ENCHANTMENT_BURN_CHOICE_HANDLERS,
        BloodScrivenerChoiceHandler(),
        RescueFromTheUnderworldChoiceHandler(),
        *ATTACK_BOUNCE_COST_AND_HEROIC_LAND_ANIMATION_CHOICE_HANDLERS,
        *COMBAT_DAMAGE_DRAW_AND_UPKEEP_TOP_LAND_CHOICE_HANDLERS,
        *POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_CHOICE_HANDLERS,
        *GRAVEYARD_REGROW_POWER_BURN_AND_COMBAT_MASS_BOUNCE_CHOICE_HANDLERS,
        *PLAYER_BURN_DISCARD_AND_REANIMATE_MANA_ANTHEM_CHOICE_HANDLERS,
        *UPKEEP_LIFE_THRESHOLD_LOSS_AND_ETB_CREATURE_FIGHT_CHOICE_HANDLERS,
        *PLUS_COUNTER_TRANSFER_AND_MILL_CREATURE_DRAW_CHOICE_HANDLERS,
        *OPPONENT_CANT_BLOCK_AND_ARTIFACT_LAND_SACRIFICE_BURN_CHOICE_HANDLERS,
        *SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_CHOICE_HANDLERS,
        *CREATURE_COUNTER_POWER_BURN_AND_COLOR_PAIR_LIFEGAIN_CHOICE_HANDLERS,
        *UPKEEP_TOP_SPELL_CAST_AND_GUILDMAGE_SPELL_COPY_CHOICE_HANDLERS,
        *CHARGE_COUNTER_SPELL_BURN_AND_ZENITH_EXILE_SHUFFLE_CHOICE_HANDLERS,
        *TEAM_PUMP_MUST_BLOCK_AND_DESTROY_SHRINK_OTHERS_CHOICE_HANDLERS,
        *DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_CHOICE_HANDLERS,
        *GRAVEYARD_NAMED_COPY_EXILE_AND_SOULBOND_ATTACK_BLOCK_GATE_CHOICE_HANDLERS,
        *REGROW_CREATURE_EDICT_AND_PAIRED_PUMP_EOT_CHOICE_HANDLERS,
        *LANDFALL_PLAYER_CREATURE_BURN_AND_FLING_SMALLER_ALLY_CHOICE_HANDLERS,
        *UNBLOCKED_TOP_LIBRARY_PEEK_AND_COUNTER_STRIP_PUMP_CHOICE_HANDLERS,
        *EXILE_GY_POWER_BURN_AND_DEATH_SLIME_TOKEN_CHOICE_HANDLERS,
        *NAMED_CARD_HAND_DISCARD_AND_SELF_DISCARD_STRIP_CHOICE_HANDLERS,
        *NONHUMAN_PROTECTION_AND_SPLIT_BOUNCE_REGROW_DISCARD_CHOICE_HANDLERS,
        *SWAMP_COMBAT_DISCARD_AND_ATTACKER_BLOCKER_BURN_FREEZE_CHOICE_HANDLERS,
        *COIN_FLIP_BURN_AND_EMPIRES_TAP_STEAL_CHOICE_HANDLERS,
        *EMPIRES_SCALED_BURN_AND_SOLDIER_TOKEN_SWARM_CHOICE_HANDLERS,
        *extension_choice_handlers(),
    )
