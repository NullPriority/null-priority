//! Known v3 marker dialects. Wire presence never becomes rules authority.

use std::collections::BTreeMap;
use std::io;

use serde_json::{Value, value::RawValue};

use crate::{CheckpointDraft, VerifiedCheckpoint};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum MarkerPresence {
    Absent,
    Null,
    Version(u64),
}

macro_rules! markers {
    ($enum_name:ident, $($variant:ident => $name:literal => $version:expr,)*) => {
        #[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
        pub(crate) enum $enum_name { $( $variant, )* }

        impl $enum_name {
            const ALL: &'static [Self] = &[ $(Self::$variant,)* ];

            const fn wire_name(self) -> &'static str {
                match self { $(Self::$variant => $name,)* }
            }

            const fn supported_value(self) -> Option<u64> {
                match self { $(Self::$variant => $version,)* }
            }

            fn includes(name: &str) -> bool {
                Self::ALL.iter().any(|marker| marker.wire_name() == name)
            }
        }
    };
}

// Pinned current schema values recognized for the bounded v3 codec.
// Absent/null are retained even where an active command cannot use them.
markers!(StateMarker,
    AbilitySourceInformationVersion => "ability_source_information_version" => Some(4),
    AttackingEntryPublicationVersion => "attacking_entry_publication_version" => Some(2),
    BattleCryResolutionVersion => "battle_cry_resolution_version" => Some(1),
    BattlefieldEntryPlayerVersion => "battlefield_entry_player_version" => Some(2),
    BlockCharacteristicsVersion => "block_characteristics_version" => Some(1),
    CardPlayEventFactVersion => "card_play_event_fact_version" => Some(1),
    CastEventTypeSnapshotVersion => "cast_event_type_snapshot_version" => Some(1),
    CastFaceOffersVersion => "cast_face_offers_version" => Some(2),
    CastSourcePlacementVersion => "cast_source_placement_version" => Some(1),
    CharacteristicQueryBoundaryVersion => "characteristic_query_boundary_version" => Some(4),
    CommanderDamageIdentityVersion => "commander_damage_identity_version" => Some(2),
    CommittedLibrarySearchVersion => "committed_library_search_version" => Some(1),
    ContinuousDependencyOrderVersion => "continuous_dependency_order_version" => Some(1),
    ControlHistoryVersion => "control_history_version" => Some(2),
    CounterQuantityProvenanceVersion => "counter_quantity_provenance_version" => Some(1),
    DamagePreventionResultVersion => "damage_prevention_result_version" => Some(1),
    DeclareAttackCastVersion => "declare_attack_cast_version" => Some(1),
    DepartedTurnBoundaryVersion => "departed_turn_boundary_version" => Some(1),
    DiscardEffectOriginVersion => "discard_effect_origin_version" => Some(1),
    DiscardEventJournalVersion => "discard_event_journal_version" => Some(1),
    EffectDestructionReplacementVersion => "effect_destruction_replacement_version" => Some(1),
    EliminationEventPublicationVersion => "elimination_event_publication_version" => Some(1),
    EnlistOfferVersion => "enlist_offer_version" => Some(1),
    EntryTimestampVersion => "entry_timestamp_version" => Some(1),
    EvokeResolutionVersion => "evoke_resolution_version" => Some(3),
    EvolveEntrantLkiVersion => "evolve_entrant_lki_version" => Some(1),
    ExploreActionVersion => "explore_action_version" => Some(1),
    FaceDownCharacteristicsVersion => "face_down_characteristics_version" => Some(1),
    FaceDownDepartureRevealVersion => "face_down_departure_reveal_version" => Some(1),
    FaceStatusTimestampVersion => "face_status_timestamp_version" => Some(1),
    FetchEntryPlacementVersion => "fetch_entry_placement_version" => Some(1),
    KeywordCounterTimestampVersion => "keyword_counter_timestamp_version" => Some(2),
    LandEntryAffordabilityVersion => "land_entry_affordability_version" => Some(1),
    LandManaTapEventVersion => "land_mana_tap_event_version" => Some(1),
    LegendRuleChoiceVersion => "legend_rule_choice_version" => Some(1),
    LegendarySorceryRuleVersion => "legendary_sorcery_rule_version" => Some(1),
    LibrarySelectionKnowledgeVersion => "library_selection_knowledge_version" => Some(1),
    LifePaymentLogVersion => "life_payment_log_version" => Some(1),
    ManaAutoPaymentPreferenceVersion => "mana_auto_payment_preference_version" => Some(3),
    ManaCostOrderVersion => "mana_cost_order_version" => Some(1),
    ManaOriginVersion => "mana_origin_version" => Some(1),
    ManaSourceCounterPaymentVersion => "mana_source_counter_payment_version" => Some(1),
    ManaUndoVersion => "mana_undo_version" => Some(2),
    ModalDfcTransformVersion => "modal_dfc_transform_version" => Some(1),
    NinjutsuBandRetentionVersion => "ninjutsu_band_retention_version" => Some(1),
    NinjutsuRevealVersion => "ninjutsu_reveal_version" => Some(1),
    PermanentEntryIdentityVersion => "permanent_entry_identity_version" => Some(1),
    PermanentEventStateVersion => "permanent_event_state_version" => Some(2),
    PhasingLifecycleVersion => "phasing_lifecycle_version" => Some(3),
    PostResolutionPriorityVersion => "post_resolution_priority_version" => Some(1),
    PredefinedTokenNameVersion => "predefined_token_name_version" => Some(1),
    PrintedManaCostVersion => "printed_mana_cost_version" => Some(4),
    PriorityConcessionStabilizationVersion => "priority_concession_stabilization_version" => Some(1),
    QualifiedAttackFactsVersion => "qualified_attack_facts_version" => Some(3),
    RadTriggerVersion => "rad_trigger_version" => Some(1),
    RegisteredIdentityVersion => "registered_identity_version" => Some(1),
    SagaIntrinsicAbilityVersion => "saga_intrinsic_ability_version" => Some(2),
    ShieldCounterDamageVersion => "shield_counter_damage_version" => Some(1),
    SpellManaCountsVersion => "spell_mana_counts_version" => Some(1),
    SplitPermanentFaceValuesVersion => "split_permanent_face_values_version" => Some(2),
    StackResolutionAuthorityVersion => "stack_resolution_authority_version" => Some(2),
    StateVersion => "state_version" => Some(3),
    TapStateEventVersion => "tap_state_event_version" => Some(1),
    TargetAnnouncementTimingVersion => "target_announcement_timing_version" => Some(1),
    TokenCopyValueVersion => "token_copy_value_version" => Some(1),
    TransformEventCharacteristicsVersion => "transform_event_characteristics_version" => Some(1),
    TransformTimestampVersion => "transform_timestamp_version" => Some(1),
    TreasureManaOriginVersion => "treasure_mana_origin_version" => Some(1),
    UnblockedAttackerEventVersion => "unblocked_attacker_event_version" => Some(2),
    UnearthLeaveReplacementVersion => "unearth_leave_replacement_version" => Some(1),
    WardDiscardOrderVersion => "ward_discard_order_version" => Some(1),
    WardManaOfferVersion => "ward_mana_offer_version" => Some(1),
);

markers!(ConfigMarker,
    ConniveOccurrenceTypeVersion => "connive_occurrence_type_version" => Some(1),
    IdenticalTriggerOrderVersion => "identical_trigger_order_version" => Some(2),
    MulliganBottomOnKeepVersion => "mulligan_bottom_on_keep_version" => None,
    OpeningDrawStepVersion => "opening_draw_step_version" => Some(1),
    PrioritySpecialActionsVersion => "priority_special_actions_version" => Some(1),
    TokenAttackHistoryVersion => "token_attack_history_version" => Some(1),
);

/// Each legacy marker is parsed and preserved exactly once. Keep this with
/// the verified record projection data, outside the live Game.
pub(crate) struct LegacyDialect {
    state: BTreeMap<StateMarker, MarkerPresence>,
    config: BTreeMap<ConfigMarker, MarkerPresence>,
}

/// Proof of only the versions presently implemented by the first ordinary
/// cast writer. This is not a player capability or a price/grant.
pub(crate) struct OrdinaryCastDialect(());

impl LegacyDialect {
    pub(crate) fn knows_state_marker(key: &str) -> bool {
        StateMarker::includes(key)
    }
    pub(crate) fn decode(
        verified: &VerifiedCheckpoint,
        config: &BTreeMap<String, Box<RawValue>>,
    ) -> io::Result<Self> {
        if let Some(key) = verified
            .state_member_names()
            .find(|key| key.ends_with("_version") && !StateMarker::includes(key))
        {
            return Err(unsupported(&format!("state.{key} unknown version marker")));
        }
        if let Some(key) = config
            .keys()
            .find(|key| key.ends_with("_version") && !ConfigMarker::includes(key))
        {
            return Err(unsupported(&format!("config.{key} unknown version marker")));
        }

        let state = StateMarker::ALL
            .iter()
            .copied()
            .map(|marker| {
                let presence = read_marker(
                    verified.state_member(marker.wire_name()),
                    marker.supported_value(),
                    &format!("state.{}", marker.wire_name()),
                )?;
                Ok((marker, presence))
            })
            .collect::<io::Result<_>>()?;
        let config = ConfigMarker::ALL
            .iter()
            .copied()
            .map(|marker| {
                let presence = read_marker(
                    config.get(marker.wire_name()).map(Box::as_ref),
                    marker.supported_value(),
                    &format!("config.{}", marker.wire_name()),
                )?;
                Ok((marker, presence))
            })
            .collect::<io::Result<_>>()?;
        Ok(Self { state, config })
    }

    /// Only certify the exact ordinary paid stack/cast receipt dialect.
    /// Missing or old timing flags remain eligible for the older neutral
    /// pass codec when it has its own complete witness.
    pub(crate) fn ordinary_cast(&self) -> io::Result<OrdinaryCastDialect> {
        for marker in [
            StateMarker::StateVersion,
            StateMarker::SpellManaCountsVersion,
            StateMarker::CastSourcePlacementVersion,
            StateMarker::TargetAnnouncementTimingVersion,
            StateMarker::CastEventTypeSnapshotVersion,
            StateMarker::CardPlayEventFactVersion,
            StateMarker::StackResolutionAuthorityVersion,
            StateMarker::PrintedManaCostVersion,
            StateMarker::ManaCostOrderVersion,
            StateMarker::RegisteredIdentityVersion,
            StateMarker::PermanentEntryIdentityVersion,
        ] {
            let expected = marker
                .supported_value()
                .ok_or_else(|| unsupported(marker.wire_name()))?;
            if self.state.get(&marker) != Some(&MarkerPresence::Version(expected)) {
                return Err(unsupported(&format!(
                    "state.{} ordinary cast dialect",
                    marker.wire_name()
                )));
            }
        }
        Ok(OrdinaryCastDialect(()))
    }

    pub(crate) fn write_state_markers(&self, draft: &mut CheckpointDraft<'_>) -> io::Result<()> {
        for (marker, presence) in &self.state {
            match presence {
                MarkerPresence::Absent => draft.remove(marker.wire_name())?,
                MarkerPresence::Null => draft.set(marker.wire_name(), &Value::Null)?,
                MarkerPresence::Version(value) => draft.set(marker.wire_name(), value)?,
            }
        }
        Ok(())
    }

    pub(crate) fn write_config_markers(&self, config: &mut BTreeMap<String, Value>) {
        for (marker, presence) in &self.config {
            let key = marker.wire_name();
            match presence {
                MarkerPresence::Absent => {
                    config.remove(key);
                }
                MarkerPresence::Null => {
                    config.insert(key.to_owned(), Value::Null);
                }
                MarkerPresence::Version(version) => {
                    config.insert(key.to_owned(), Value::from(*version));
                }
            }
        }
    }
}

fn read_marker(
    raw: Option<&RawValue>,
    supported: Option<u64>,
    path: &str,
) -> io::Result<MarkerPresence> {
    let Some(raw) = raw else {
        return Ok(MarkerPresence::Absent);
    };
    match serde_json::from_str::<Option<u64>>(raw.get()) {
        Ok(None) => Ok(MarkerPresence::Null),
        Ok(Some(value)) if Some(value) == supported => Ok(MarkerPresence::Version(value)),
        _ => Err(unsupported(path)),
    }
}

fn unsupported(path: &str) -> io::Error {
    io::Error::new(
        io::ErrorKind::Unsupported,
        format!("unsupported v3 dialect {path}"),
    )
}
