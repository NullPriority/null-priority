//! Immutable native rules selection and the single stock v3 marker vocabulary.

use serde::{Deserialize, Serialize};

use super::{
    actions::ActionRuleModes, artifacts::TokenRuleModes, combat::rule_modes::CombatRuleModes,
    layers::LayersRuleModes, scheduler::SchedulerRuleModes, state::StateRuleModes,
};

/// The native snapshot contract used by this game lineage.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RulesEdition {
    #[default]
    Established,
    StateAuthority,
    VerifiedStockV3,
}

/// The immutable game rules selection. Individual mechanics own their typed modes.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RulesProfile {
    edition: RulesEdition,
    #[serde(default)]
    state_modes: StateRuleModes,
    #[serde(default)]
    combat_modes: CombatRuleModes,
    #[serde(default)]
    scheduler_modes: SchedulerRuleModes,
    #[serde(default)]
    action_modes: ActionRuleModes,
    #[serde(default)]
    layers_modes: LayersRuleModes,
    #[serde(default)]
    token_modes: TokenRuleModes,
}

/// Domain choices checked by the existing authenticated stock checkpoint reader.
/// These values have no raw snapshot decoder or standalone admission path.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct VerifiedStockRuleModes {
    pub state_modes: StateRuleModes,
    pub combat_modes: CombatRuleModes,
    pub scheduler_modes: SchedulerRuleModes,
    pub action_modes: ActionRuleModes,
    pub layers_modes: LayersRuleModes,
    pub token_modes: TokenRuleModes,
}

impl RulesProfile {
    pub(crate) fn for_verified_stock(modes: VerifiedStockRuleModes) -> Self {
        Self {
            edition: RulesEdition::VerifiedStockV3,
            state_modes: modes.state_modes,
            combat_modes: modes.combat_modes,
            scheduler_modes: modes.scheduler_modes,
            action_modes: modes.action_modes,
            layers_modes: modes.layers_modes,
            token_modes: modes.token_modes,
        }
    }

    pub fn for_catalog_schema(schema_version: u16) -> Self {
        if schema_version >= 6 {
            Self {
                edition: RulesEdition::StateAuthority,
                state_modes: StateRuleModes::current(),
                combat_modes: CombatRuleModes::current(),
                scheduler_modes: SchedulerRuleModes::current(),
                action_modes: ActionRuleModes::current(),
                layers_modes: LayersRuleModes::current(),
                token_modes: TokenRuleModes::current(),
            }
        } else {
            Self::default()
        }
    }

    pub fn edition(&self) -> RulesEdition {
        self.edition
    }

    pub fn is_established(&self) -> bool {
        *self == Self::default()
    }

    pub fn state_modes(&self) -> &StateRuleModes {
        &self.state_modes
    }

    pub fn combat_modes(&self) -> &CombatRuleModes {
        &self.combat_modes
    }

    pub fn scheduler_modes(&self) -> &SchedulerRuleModes {
        &self.scheduler_modes
    }

    pub fn action_modes(&self) -> &ActionRuleModes {
        &self.action_modes
    }

    pub fn layers_modes(&self) -> &LayersRuleModes {
        &self.layers_modes
    }

    pub fn token_modes(&self) -> &TokenRuleModes {
        &self.token_modes
    }

    pub fn native_snapshot_version(&self) -> u32 {
        match self.edition {
            RulesEdition::Established => 1,
            RulesEdition::StateAuthority | RulesEdition::VerifiedStockV3 => 2,
        }
    }
}

/// Selects the native engine's treatment of registered semantic resolution.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SemanticPolicy {
    ArbitrateOrPause,
    #[default]
    TrustedOnly,
}

impl SemanticPolicy {
    pub fn is_trusted_only(&self) -> bool {
        *self == Self::TrustedOnly
    }
}

/// Historical wire presence; admission is separate from active rules selection.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum MarkerPresence {
    Absent,
    Null,
    Version(u64),
}

/// What the pinned stock checkpoint actually did with an isolated wire input.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum StockCodecOutcome {
    Accepted,
    DecodeRejected,
    EncodeRejected,
}

/// Observations for the authenticated held-Opt checkpoint. These do not grant
/// permission to activate a rules mode or define unprobed integer behavior.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct StockMarkerWireProbe {
    pub omitted: StockCodecOutcome,
    pub explicit_null: StockCodecOutcome,
    pub accepted_small_integers: &'static [u64],
    pub million: StockCodecOutcome,
}

const fn probe(
    omitted: StockCodecOutcome,
    explicit_null: StockCodecOutcome,
    accepted_small_integers: &'static [u64],
    million: StockCodecOutcome,
) -> StockMarkerWireProbe {
    StockMarkerWireProbe {
        omitted,
        explicit_null,
        accepted_small_integers,
        million,
    }
}

macro_rules! markers {
    ($enum_name:ident, $($variant:ident => $name:literal => $version:expr, $probe:expr;)*) => {
        #[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
        pub enum $enum_name { $( $variant, )* }

        impl $enum_name {
            pub const ALL: &'static [Self] = &[ $(Self::$variant,)* ];

            pub const fn wire_name(self) -> &'static str {
                match self { $(Self::$variant => $name,)* }
            }

            pub const fn supported_value(self) -> Option<u64> {
                match self { $(Self::$variant => $version,)* }
            }

            pub const fn stock_wire_probe(self) -> StockMarkerWireProbe {
                match self { $(Self::$variant => $probe,)* }
            }

            pub fn includes(name: &str) -> bool {
                Self::ALL.iter().any(|marker| marker.wire_name() == name)
            }
        }
    };
}

use StockCodecOutcome::{Accepted, DecodeRejected, EncodeRejected};

// Keep the bounded v3 reader pin and the independently observed stock wire
// behavior together without interpreting either as active runtime authority.
markers!(StateMarker,
    AbilitySourceInformationVersion => "ability_source_information_version" => Some(4),
        probe(Accepted, Accepted, &[1, 2, 3, 4], DecodeRejected);
    AttackingEntryPublicationVersion => "attacking_entry_publication_version" => Some(2),
        probe(Accepted, Accepted, &[1, 2], DecodeRejected);
    BattleCryResolutionVersion => "battle_cry_resolution_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    BattlefieldEntryPlayerVersion => "battlefield_entry_player_version" => Some(2),
        probe(Accepted, DecodeRejected, &[1, 2], DecodeRejected);
    BlockCharacteristicsVersion => "block_characteristics_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    CardPlayEventFactVersion => "card_play_event_fact_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    CastEventTypeSnapshotVersion => "cast_event_type_snapshot_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    CastFaceOffersVersion => "cast_face_offers_version" => Some(2),
        probe(Accepted, Accepted, &[1, 2], DecodeRejected);
    CastSourcePlacementVersion => "cast_source_placement_version" => Some(1),
        probe(DecodeRejected, DecodeRejected, &[1], DecodeRejected);
    CharacteristicQueryBoundaryVersion => "characteristic_query_boundary_version" => Some(4),
        probe(Accepted, Accepted, &[1, 2, 3, 4], DecodeRejected);
    CommanderDamageIdentityVersion => "commander_damage_identity_version" => Some(2),
        probe(Accepted, Accepted, &[0, 1, 2, 3, 4, 5, 6], Accepted);
    CommittedLibrarySearchVersion => "committed_library_search_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    ContinuousDependencyOrderVersion => "continuous_dependency_order_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    ControlHistoryVersion => "control_history_version" => Some(2),
        probe(Accepted, Accepted, &[1, 2], DecodeRejected);
    CounterQuantityProvenanceVersion => "counter_quantity_provenance_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    DamagePreventionResultVersion => "damage_prevention_result_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    DeclareAttackCastVersion => "declare_attack_cast_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    DepartedTurnBoundaryVersion => "departed_turn_boundary_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    DiscardEffectOriginVersion => "discard_effect_origin_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    DiscardEventJournalVersion => "discard_event_journal_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    EffectDestructionReplacementVersion => "effect_destruction_replacement_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    EliminationEventPublicationVersion => "elimination_event_publication_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    EnlistOfferVersion => "enlist_offer_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    EntryTimestampVersion => "entry_timestamp_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    EvokeResolutionVersion => "evoke_resolution_version" => Some(3),
        probe(Accepted, DecodeRejected, &[3], DecodeRejected);
    EvolveEntrantLkiVersion => "evolve_entrant_lki_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    ExploreActionVersion => "explore_action_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    FaceDownCharacteristicsVersion => "face_down_characteristics_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    FaceDownDepartureRevealVersion => "face_down_departure_reveal_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    FaceStatusTimestampVersion => "face_status_timestamp_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    FetchEntryPlacementVersion => "fetch_entry_placement_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    KeywordCounterTimestampVersion => "keyword_counter_timestamp_version" => Some(2),
        probe(Accepted, Accepted, &[1, 2], DecodeRejected);
    LandEntryAffordabilityVersion => "land_entry_affordability_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    LandManaTapEventVersion => "land_mana_tap_event_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    LegendRuleChoiceVersion => "legend_rule_choice_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    LegendarySorceryRuleVersion => "legendary_sorcery_rule_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    LibrarySelectionKnowledgeVersion => "library_selection_knowledge_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    LifePaymentLogVersion => "life_payment_log_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    ManaAutoPaymentPreferenceVersion => "mana_auto_payment_preference_version" => Some(3),
        probe(Accepted, DecodeRejected, &[1, 2, 3], DecodeRejected);
    ManaCostOrderVersion => "mana_cost_order_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    ManaOriginVersion => "mana_origin_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    ManaSourceCounterPaymentVersion => "mana_source_counter_payment_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    ManaUndoVersion => "mana_undo_version" => Some(2),
        probe(Accepted, Accepted, &[0, 1, 2, 3, 4, 5, 6], Accepted);
    ModalDfcTransformVersion => "modal_dfc_transform_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    NinjutsuBandRetentionVersion => "ninjutsu_band_retention_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    NinjutsuRevealVersion => "ninjutsu_reveal_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    PermanentEntryIdentityVersion => "permanent_entry_identity_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    PermanentEventStateVersion => "permanent_event_state_version" => Some(2),
        probe(Accepted, Accepted, &[1, 2], DecodeRejected);
    PhasingLifecycleVersion => "phasing_lifecycle_version" => Some(3),
        probe(Accepted, Accepted, &[1, 2, 3], DecodeRejected);
    PostResolutionPriorityVersion => "post_resolution_priority_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    PredefinedTokenNameVersion => "predefined_token_name_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    PrintedManaCostVersion => "printed_mana_cost_version" => Some(4),
        probe(Accepted, DecodeRejected, &[1, 2, 3, 4], DecodeRejected);
    PriorityConcessionStabilizationVersion => "priority_concession_stabilization_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    QualifiedAttackFactsVersion => "qualified_attack_facts_version" => Some(3),
        probe(Accepted, Accepted, &[1, 2, 3], DecodeRejected);
    RadTriggerVersion => "rad_trigger_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    RegisteredIdentityVersion => "registered_identity_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    SagaIntrinsicAbilityVersion => "saga_intrinsic_ability_version" => Some(2),
        probe(Accepted, Accepted, &[1, 2], DecodeRejected);
    ShieldCounterDamageVersion => "shield_counter_damage_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    SpellManaCountsVersion => "spell_mana_counts_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    SplitPermanentFaceValuesVersion => "split_permanent_face_values_version" => Some(2),
        probe(Accepted, Accepted, &[1, 2], DecodeRejected);
    StackResolutionAuthorityVersion => "stack_resolution_authority_version" => Some(2),
        probe(Accepted, Accepted, &[1, 2], DecodeRejected);
    StateVersion => "state_version" => Some(3),
        probe(Accepted, DecodeRejected, &[0, 1, 2, 3, 4, 5, 6], Accepted);
    TapStateEventVersion => "tap_state_event_version" => Some(1),
        probe(Accepted, Accepted, &[1], EncodeRejected);
    TargetAnnouncementTimingVersion => "target_announcement_timing_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    TokenCopyValueVersion => "token_copy_value_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    TransformEventCharacteristicsVersion => "transform_event_characteristics_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    TransformTimestampVersion => "transform_timestamp_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    TreasureManaOriginVersion => "treasure_mana_origin_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    UnblockedAttackerEventVersion => "unblocked_attacker_event_version" => Some(2),
        probe(Accepted, Accepted, &[1, 2], DecodeRejected);
    UnearthLeaveReplacementVersion => "unearth_leave_replacement_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    WardDiscardOrderVersion => "ward_discard_order_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
    WardManaOfferVersion => "ward_mana_offer_version" => Some(1),
        probe(Accepted, Accepted, &[1], DecodeRejected);
);

markers!(ConfigMarker,
    ConniveOccurrenceTypeVersion => "connive_occurrence_type_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    IdenticalTriggerOrderVersion => "identical_trigger_order_version" => Some(2),
        probe(Accepted, DecodeRejected, &[1, 2], DecodeRejected);
    MulliganBottomOnKeepVersion => "mulligan_bottom_on_keep_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    OpeningDrawStepVersion => "opening_draw_step_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    PrioritySpecialActionsVersion => "priority_special_actions_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
    TokenAttackHistoryVersion => "token_attack_history_version" => Some(1),
        probe(Accepted, DecodeRejected, &[1], DecodeRejected);
);

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeSet;

    #[test]
    fn all_78_markers_have_unique_wire_names_supported_values_and_matching_stock_probes() {
        assert_eq!(StateMarker::ALL.len(), 72);
        assert_eq!(ConfigMarker::ALL.len(), 6);
        assert_eq!(StateMarker::ALL.len() + ConfigMarker::ALL.len(), 78);

        let mut names = BTreeSet::new();
        for marker in StateMarker::ALL {
            let name = marker.wire_name();
            assert!(!name.is_empty() && name.ends_with("_version"));
            assert!(name.bytes().all(|b| b.is_ascii_lowercase() || b == b'_'));
            assert!(names.insert(name), "duplicate marker wire name: {name}");
            let supported = marker
                .supported_value()
                .expect("every state marker has an explicit supported value");
            assert!(supported >= 1);
            let probe = marker.stock_wire_probe();
            assert!(
                probe.accepted_small_integers.contains(&supported),
                "state marker {name} supported value {supported} missing from probe {:?}",
                probe.accepted_small_integers
            );
            assert!(StateMarker::includes(name));
            assert!(!ConfigMarker::includes(name));
        }
        for marker in ConfigMarker::ALL {
            let name = marker.wire_name();
            assert!(!name.is_empty() && name.ends_with("_version"));
            assert!(name.bytes().all(|b| b.is_ascii_lowercase() || b == b'_'));
            assert!(names.insert(name), "duplicate marker wire name: {name}");
            let supported = marker
                .supported_value()
                .expect("every config marker has an explicit supported value");
            assert!(supported >= 1);
            let probe = marker.stock_wire_probe();
            assert!(
                probe.accepted_small_integers.contains(&supported),
                "config marker {name} supported value {supported} missing from probe {:?}",
                probe.accepted_small_integers
            );
            assert!(ConfigMarker::includes(name));
            assert!(!StateMarker::includes(name));
        }
        assert_eq!(names.len(), 78);
        assert!(!StateMarker::includes("nonexistent_version"));
        assert!(!ConfigMarker::includes("nonexistent_version"));
    }

    #[test]
    fn rules_profile_editions_and_snapshot_versions_align() {
        let established = RulesProfile::default();
        assert!(established.is_established());
        assert_eq!(established.edition(), RulesEdition::Established);
        assert_eq!(established.native_snapshot_version(), 1);
        assert_eq!(RulesProfile::for_catalog_schema(5), established);

        let current = RulesProfile::for_catalog_schema(6);
        assert!(!current.is_established());
        assert_eq!(current.edition(), RulesEdition::StateAuthority);
        assert_eq!(current.native_snapshot_version(), 2);
        assert!(SemanticPolicy::default().is_trusted_only());
        assert!(!SemanticPolicy::ArbitrateOrPause.is_trusted_only());
    }
}
