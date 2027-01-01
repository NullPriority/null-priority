//! Pinned stock-checkpoint marker vocabulary and observed codec outcomes.
//! These values describe wire inputs; they do not select or activate runtime rules.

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
