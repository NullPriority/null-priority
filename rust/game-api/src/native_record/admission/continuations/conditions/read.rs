//! Strict read-side admission validator for the 20 `conditions` continuation
//! fields (Unit 9): shields and redirections, designations, counters,
//! temporary keywords, and typed annotations.
//!
//! Reuses `admission/mod.rs` exact literal parsers,
//! `admission/characteristics/read.rs::ValidatedCounterTimestamps`,
//! `native_record_state::{malformed, unsupported}`, and existing
//! `rules-runtime` types (`Keyword`, `ManaColor`, `Duration`,
//! `DamageModifierEffect`, `DamageScope`, `DamageTarget`, `NewDamageModifier`,
//! `PreventionAmount`).
//!
//! No parallel game state model is built here. Missing core owners
//! (`monarch`, `monarch_exiles`, `initiative`, `day_night`, `planar_table`,
//! `dungeon_journey`, `goaded_by`, `suspected_at`, `monstrous_value`,
//! `renowned`, `harnessed`, `class_level`, `unearthed`,
//! `keyword_counter_timestamps`, extended shield/redirection shapes, unknown
//! annotation entries, and non-`until_end_of_turn` temporary keywords) are
//! explicitly rejected as `io::ErrorKind::Unsupported`.

use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _np_rules_native::game::artifacts::object_predicate::{
    ControllerRelation, ManaValueFilter, ObjectPredicate, ObjectStatePredicate, SeatRelation,
};
use _np_rules_native::game::artifacts::quantity::{
    ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
};
use _np_rules_native::game::artifacts::{CardType, Keyword, ManaColor};
use _np_rules_native::game::events::{InterveningCondition, PreventionAmount, counter_name};
use _np_rules_native::game::layers::Duration;
use _np_rules_native::game::state::Zone;
use serde_json::Value;
use serde_json::value::RawValue;

use crate::VerifiedCheckpoint;
use crate::native_record::admission::characteristics::read::ValidatedCounterTimestamps;
use crate::native_record::admission::{
    is_json_null, parse_exact_bool, parse_exact_i64, parse_exact_string, parse_exact_u64,
    read_checkpoint_object, read_unique_raw_map,
};
use crate::native_record_state::{malformed, unsupported};

/// Closed stock wire representation of `DamageSubject`
/// (`quorune/damage_modifier_state.py`).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ValidatedDamageSubject {
    pub(crate) reference: String,
    pub(crate) kind: String,
    pub(crate) controller: String,
    pub(crate) object_id: Option<String>,
    pub(crate) logical_object_id: Option<String>,
    pub(crate) owner: Option<String>,
}

/// Supported subset of a serialized `DamagePreventionShield`.
///
/// Maps directly onto `game::events::NewDamageModifier` with
/// `DamageModifierEffect::Prevent` once object/seat IDs are bound by the
/// live-state loader. Extended Python fields (`chosen_source`,
/// `application_group_id`, `triggered_ability`, `planar_origin: true`,
/// `source_next_instance_batch_version`, nontrivial `scope` objects) are
/// rejected as `Unsupported`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ValidatedDamageShield {
    pub(crate) shield_id: String,
    pub(crate) source_id: String,
    pub(crate) controller: String,
    pub(crate) subject: ValidatedDamageSubject,
    pub(crate) amount: PreventionAmount,
    pub(crate) duration: Duration,
    pub(crate) damage_kind: String,
    pub(crate) recipient_kind: String,
    pub(crate) scope_json: Option<String>,
    pub(crate) planar_origin: bool,
    pub(crate) raw: Value,
}

/// Supported subset of a serialized `DamageRedirectionEffect`.
///
/// Maps directly onto `game::events::DamageModifierEffect::Redirect` once
/// original subject and destination IDs are bound by the live-state loader.
/// Extended Python fields (`maximum_damage`, `controller_scope`,
/// `creature_destination_only: true`, `chosen_source`,
/// `chosen_source_scope_version`) are rejected as `Unsupported`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ValidatedDamageRedirection {
    pub(crate) redirection_id: String,
    pub(crate) source_id: String,
    pub(crate) controller: String,
    pub(crate) subject: ValidatedDamageSubject,
    pub(crate) destination: ValidatedDamageSubject,
    pub(crate) duration: Duration,
    pub(crate) consume_on_application: bool,
    pub(crate) creature_destination_only: bool,
    pub(crate) raw: Value,
}

/// Validated temporary keyword entry scoped to a card's current incarnation.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ValidatedTempKeyword {
    pub(crate) object_id: String,
    pub(crate) keyword: Keyword,
    pub(crate) wire_name: String,
    pub(crate) duration: Duration,
}

/// Closed read-side projection of card attributes needed to validate and
/// evaluate public, intervening, source-counter, commander, equipped,
/// attached, counter-absence, and mana-value conditions without inventing a
/// parallel game state model.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ValidatedConditionCardFacts {
    pub(crate) object_id: String,
    pub(crate) zone: String,
    pub(crate) controller: Option<String>,
    pub(crate) owner: Option<String>,
    pub(crate) phased_out: bool,
    pub(crate) token: Option<bool>,
    pub(crate) tapped: Option<bool>,
    pub(crate) is_commander: bool,
    pub(crate) mana_value: Option<u32>,
    pub(crate) attached_to: Option<String>,
    pub(crate) attachments: BTreeSet<String>,
    pub(crate) card_types: BTreeSet<String>,
    pub(crate) subtypes: BTreeSet<String>,
    pub(crate) goaded: Option<bool>,
    pub(crate) entered_this_turn: Option<bool>,
}

impl ValidatedConditionCardFacts {
    pub(crate) fn is_equipment(&self) -> bool {
        self.subtypes.contains("equipment")
    }

    pub(crate) fn is_aura(&self) -> bool {
        self.subtypes.contains("aura")
    }

    pub(crate) fn is_equipped(&self, all_cards: &BTreeMap<String, Self>) -> bool {
        self.attachments.iter().any(|id| {
            all_cards
                .get(id)
                .is_some_and(|att| att.zone == "battlefield" && !att.phased_out && att.is_equipment())
        })
    }

    pub(crate) fn is_enchanted(&self, all_cards: &BTreeMap<String, Self>) -> bool {
        self.attachments.iter().any(|id| {
            all_cards
                .get(id)
                .is_some_and(|att| att.zone == "battlefield" && !att.phased_out && att.is_aura())
        })
    }
}

/// Strictly read optional condition-relevant card attributes from
/// `state.cards` and validate attachment, commander, and mana-value
/// consistency across the checkpoint.
pub(crate) fn read_condition_card_facts(
    verified: &VerifiedCheckpoint,
) -> io::Result<BTreeMap<String, ValidatedConditionCardFacts>> {
    let cards = read_checkpoint_object(verified, "cards")?;
    let mut facts = BTreeMap::new();
    let mut explicit_attachments_key = BTreeSet::new();
    let mut explicit_attached_to_key = BTreeSet::new();

    for (card_id, card_raw) in &cards {
        let card_path = format!("state.cards.{card_id}");
        let card = read_unique_raw_map(card_raw, &card_path)?;

        let zone = match card.get("zone") {
            Some(raw) => parse_exact_string(raw, &format!("{card_path}.zone"))?,
            None => return Err(malformed(&format!("{card_path}.zone"))),
        };
        let phased_out = match card.get("phased_out") {
            Some(raw) if !is_json_null(raw) => {
                parse_exact_bool(raw, &format!("{card_path}.phased_out"))?
            }
            _ => false,
        };
        let controller = read_optional_nullable_non_empty_string(
            &card,
            "controller",
            &format!("{card_path}.controller"),
        )?;
        let owner =
            read_optional_nullable_non_empty_string(&card, "owner", &format!("{card_path}.owner"))?;
        let token = read_optional_bool(&card, "is_token", &format!("{card_path}.is_token"))?;
        let tapped = read_optional_bool(&card, "tapped", &format!("{card_path}.tapped"))?;
        let is_commander =
            read_optional_bool(&card, "is_commander", &format!("{card_path}.is_commander"))?
                .unwrap_or(false);
        let mana_value = match card.get("mana_value") {
            None => None,
            Some(raw) if is_json_null(raw) => None,
            Some(raw) => {
                let value = parse_exact_u64(raw, &format!("{card_path}.mana_value"))?;
                if value > u64::from(u32::MAX) {
                    return Err(malformed(&format!("{card_path}.mana_value")));
                }
                Some(value as u32)
            }
        };
        let attached_to = if let Some(raw) = card.get("attached_to") {
            explicit_attached_to_key.insert(card_id.clone());
            if is_json_null(raw) {
                None
            } else {
                let target = parse_exact_string(raw, &format!("{card_path}.attached_to"))?;
                if target.trim().is_empty() || target == *card_id {
                    return Err(malformed(&format!("{card_path}.attached_to")));
                }
                if zone != "battlefield" || phased_out {
                    return Err(malformed(&format!("{card_path}.attached_to")));
                }
                Some(target)
            }
        } else {
            None
        };
        let attachments = if let Some(raw) = card.get("attachments") {
            explicit_attachments_key.insert(card_id.clone());
            if is_json_null(raw) {
                return Err(malformed(&format!("{card_path}.attachments")));
            }
            let items = read_raw_array(raw, &format!("{card_path}.attachments"))?;
            let mut set = BTreeSet::new();
            for (idx, item) in items.into_iter().enumerate() {
                let item_path = format!("{card_path}.attachments[{idx}]");
                let att_id = parse_exact_string(item, &item_path)?;
                if att_id.trim().is_empty() || att_id == *card_id || !set.insert(att_id) {
                    return Err(malformed(&item_path));
                }
            }
            if !set.is_empty() && (zone != "battlefield" || phased_out) {
                return Err(malformed(&format!("{card_path}.attachments")));
            }
            set
        } else {
            BTreeSet::new()
        };
        let card_types = read_optional_normalized_string_set(
            &card,
            "card_types",
            &format!("{card_path}.card_types"),
        )?;
        let subtypes = read_optional_normalized_string_set(
            &card,
            "subtypes",
            &format!("{card_path}.subtypes"),
        )?;
        let goaded = read_optional_bool(&card, "goaded", &format!("{card_path}.goaded"))?;
        let entered_this_turn = read_optional_bool(
            &card,
            "entered_this_turn",
            &format!("{card_path}.entered_this_turn"),
        )?;

        facts.insert(
            card_id.clone(),
            ValidatedConditionCardFacts {
                object_id: card_id.clone(),
                zone,
                controller,
                owner,
                phased_out,
                token,
                tapped,
                is_commander,
                mana_value,
                attached_to,
                attachments,
                card_types,
                subtypes,
                goaded,
                entered_this_turn,
            },
        );
    }

    // Cross-check attachment targets and bidirectional links where both sides declare them.
    for (card_id, card) in &facts {
        if let Some(target_id) = card.attached_to.as_deref() {
            let target = facts
                .get(target_id)
                .ok_or_else(|| malformed(&format!("state.cards.{card_id}.attached_to")))?;
            if target.zone != "battlefield" || target.phased_out {
                return Err(malformed(&format!("state.cards.{card_id}.attached_to")));
            }
            if explicit_attachments_key.contains(target_id) && !target.attachments.contains(card_id)
            {
                return Err(malformed(&format!("state.cards.{target_id}.attachments")));
            }
        }
        for att_id in &card.attachments {
            let att = facts
                .get(att_id)
                .ok_or_else(|| malformed(&format!("state.cards.{card_id}.attachments")))?;
            if att.zone != "battlefield" || att.phased_out {
                return Err(malformed(&format!("state.cards.{card_id}.attachments")));
            }
            if explicit_attached_to_key.contains(att_id)
                && att.attached_to.as_deref() != Some(card_id.as_str())
            {
                return Err(malformed(&format!("state.cards.{att_id}.attached_to")));
            }
        }
    }

    Ok(facts)
}

/// Validate a `PublicCondition` directly through `rules-runtime`'s owner.
pub(crate) fn validate_public_condition(condition: &PublicCondition) -> io::Result<()> {
    condition.validate().map_err(|err| {
        unsupported(&format!("conditions.public: {}", err.detail))
    })
}

fn is_valid_counter_name(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 64
        && value.trim() == value
        && value.to_lowercase() == value
        && value.bytes().all(|byte| {
            byte.is_ascii_lowercase()
                || byte.is_ascii_digit()
                || matches!(byte, b'+' | b'-' | b'/' | b' ')
        })
}

/// Validate an `InterveningCondition` using the same closed domain/reduction
/// and counter-name invariants enforced by `rules-runtime::game::events::subscriptions`.
pub(crate) fn validate_intervening_condition(condition: &InterveningCondition) -> io::Result<()> {
    let (quantity, bound) = match condition {
        InterveningCondition::EnteringOpponentHadOtherLand
        | InterveningCondition::EnteringOpponentHasMoreLands
        | InterveningCondition::OpponentHasMoreLands
        | InterveningCondition::SoulbondOwnEntry
        | InterveningCondition::SoulbondOtherEntry
        | InterveningCondition::EntrantNameAbsent
        | InterveningCondition::EvolveEntrantLarger
        | InterveningCondition::EntryComparison { .. }
        | InterveningCondition::ControllerOwnMainPhase
        | InterveningCondition::SourceNotRenowned
        | InterveningCondition::ControllerHasMoreCardsThanEachOpponent
        | InterveningCondition::AnyOpponentHasEmptyHand
        | InterveningCondition::ControllerPutCounterOnCreatureThisTurn
        | InterveningCondition::SourceRenowned
        | InterveningCondition::SourceEntryCastPopulation { .. }
        | InterveningCondition::ToSolveEmptyHand
        | InterveningCondition::CaseSolved
        | InterveningCondition::SourceInZone { .. } => return Ok(()),
        InterveningCondition::ToSolveCase { condition } => {
            if !condition.is_valid() {
                return Err(unsupported("conditions.intervening: invalid Case threshold"));
            }
            return Ok(());
        }
        InterveningCondition::ToSolveGraveyardCount { minimum } => {
            if *minimum == 0 {
                return Err(unsupported("conditions.intervening: zero graveyard threshold"));
            }
            return Ok(());
        }
        InterveningCondition::OtherEnteredLandSubtypeCount { subtype, minimum } => {
            if subtype.is_empty() || !subtype.bytes().all(|b| b.is_ascii_lowercase() || b == b'-')
                || *minimum <= 0
            {
                return Err(unsupported("conditions.intervening: invalid other-land entry condition"));
            }
            return Ok(());
        }
        InterveningCondition::SourceHasTypes { types_all, .. } => {
            if types_all.is_empty() {
                return Err(unsupported(
                    "conditions.intervening: source-type condition requires at least one card type",
                ));
            }
            return Ok(());
        }
        InterveningCondition::SourceCounterAtLeast { counter, minimum } => {
            if !is_valid_counter_name(counter) || *minimum == 0 {
                return Err(unsupported(
                    "conditions.intervening: source counter condition needs a normalized name and positive bound",
                ));
            }
            return Ok(());
        }
        InterveningCondition::SourceCounterAbsent { counter } => {
            if !is_valid_counter_name(counter) {
                return Err(unsupported(
                    "conditions.intervening: source counter absence needs a normalized name",
                ));
            }
            return Ok(());
        }
        InterveningCondition::Public { condition } => {
            return validate_public_condition(condition);
        }
        InterveningCondition::SourceEntryCast { origin, .. } => {
            if origin.is_some_and(|zone| {
                !matches!(
                    zone,
                    Zone::Library | Zone::Hand | Zone::Graveyard | Zone::Exile | Zone::Command
                )
            }) {
                return Err(unsupported(
                    "conditions.intervening: source entry cast origin must be a castable non-battlefield zone",
                ));
            }
            return Ok(());
        }
        InterveningCondition::RavenousEntry | InterveningCondition::TributeUnpaid
        | InterveningCondition::SourceSurgePaid
        | InterveningCondition::SourceMadnessPaid | InterveningCondition::SourceEvoked | InterveningCondition::SourceGiftPromised => return Ok(()),
        InterveningCondition::SourceEntryDeclaredCastCost { instance_ids } => {
            if instance_ids.is_empty() || instance_ids.iter().any(|id| id.is_empty()) {
                return Err(unsupported(
                    "conditions.intervening: source entry declared-cost requires non-empty instance ids",
                ));
            }
            return Ok(());
        }
        InterveningCondition::BattlefieldCountAtMost { quantity, maximum } => (quantity, *maximum),
        InterveningCondition::BattlefieldCountAtLeast { quantity, minimum } => (quantity, *minimum),
    };
    quantity
        .validate()
        .map_err(|err| unsupported(&format!("conditions.intervening: {}", err.detail)))?;
    if bound < 0
        || quantity.domain != QueryDomain::Battlefield
        || quantity.reduction != QueryReduction::Count
    {
        return Err(unsupported(
            "conditions.intervening (requires non-negative battlefield count)",
        ));
    }
    Ok(())
}

/// Check counter absence on a restored card using normalized lowercase tokens.
pub(crate) fn counter_is_absent(
    admitted: &ConditionsAdmission,
    card_id: &str,
    counter: &str,
) -> io::Result<bool> {
    if counter.is_empty()
        || counter.trim() != counter
        || counter != counter.to_ascii_lowercase()
    {
        return Err(malformed("conditions.counter_absence"));
    }
    if !admitted.card_ids.contains(card_id) {
        return Err(malformed(&format!("state.cards.{card_id}")));
    }
    let count = admitted
        .counters
        .get(card_id)
        .and_then(|map| map.get(counter))
        .copied()
        .unwrap_or(0);
    Ok(count == 0)
}

/// Evaluate a `ManaValueFilter` strictly without defaulting absent mana values to `0`.
pub(crate) fn matches_mana_value(
    filter: ManaValueFilter,
    mana_value: Option<u32>,
    path: &str,
) -> io::Result<bool> {
    let mv = mana_value.ok_or_else(|| malformed(path))?;
    Ok(filter.matches(mv))
}

/// Evaluate a restored `PublicCondition` against `ConditionsAdmission` and
/// validated checkpoint card facts. Fails closed (`Unsupported`) for any
/// predicate axis or query domain that requires full live continuous layers.
pub(crate) fn evaluate_restored_public_condition(
    condition: &PublicCondition,
    admitted: &ConditionsAdmission,
    card_facts: &BTreeMap<String, ValidatedConditionCardFacts>,
    source_id: &str,
    recipient_id: Option<&str>,
    controller_created_token_this_turn: Option<bool>,
) -> io::Result<bool> {
    validate_public_condition(condition)?;
    match condition {
        PublicCondition::Not { condition } => evaluate_restored_public_condition(
            condition, admitted, card_facts, source_id, recipient_id,
            controller_created_token_this_turn,
        ).map(|holds| !holds),
        // These conditions require live history or per-seat facts absent from this record.
        PublicCondition::AnyHandCountAtMost { .. } => Err(unsupported(
            "conditions.public.any_hand_count_at_most",
        )),
        PublicCondition::OpponentGraveyardCountAtLeast { .. } => Err(unsupported(
            "conditions.public.opponent_graveyard_count_at_least",
        )),
        PublicCondition::SourceCaseSolved => Err(unsupported(
            "conditions.public.source_case_solved",
        )),
        PublicCondition::ControllerCompletedDungeon => Err(unsupported(
            "conditions.public.controller_completed_dungeon",
        )),
        PublicCondition::ControlledCreatureCounterTotalAtLeast { .. } => Err(unsupported(
            "conditions.public.controlled_creature_counter_total_at_least",
        )),
        PublicCondition::ControllerAttackedWithDistinctCreaturesAtLeast { .. } => Err(unsupported(
            "conditions.public.controller_attacked_with_distinct_creatures_at_least",
        )),
        PublicCondition::ControllerPutPlusOneOnRecipientThisTurn => Err(unsupported(
            "conditions.public.controller_put_plus_one_on_recipient_this_turn",
        )),
        PublicCondition::ControllerUnlockedRoomDoorsAtLeast { .. } => Err(unsupported(
            "conditions.public.controller_unlocked_room_doors_at_least",
        )),
        PublicCondition::CurrentCombatAfterBlockers => Err(unsupported(
            "conditions.public.current_combat_after_blockers",
        )),
        PublicCondition::FirstCombatBeforeDamage => Err(unsupported(
            "conditions.public.first_combat_before_damage",
        )),
        PublicCondition::OpponentHasEmptyHand => Err(unsupported(
            "conditions.public.opponent_has_empty_hand",
        )),
        PublicCondition::SourceAttackedBattleThisTurn => Err(unsupported(
            "conditions.public.source_attacked_battle_this_turn",
        )),
        PublicCondition::ControllerAttackedWithSubtypeAtLeast { .. } => Err(unsupported(
            "conditions.public.controller_attacked_with_subtype_at_least",
        )),
        PublicCondition::ControllerAttackedWithTwoDistinctCreatures => Err(unsupported(
            "conditions.public.controller_attacked_with_two_distinct_creatures",
        )),
        PublicCondition::OpponentHasLargerHand => Err(unsupported(
            "conditions.public.opponent_has_larger_hand",
        )),
        PublicCondition::AnyLibraryCountAtMost { .. } => Err(unsupported(
            "conditions.public.any_library_count_at_most",
        )),
        PublicCondition::AnyGraveyardCountAtLeast { .. } => Err(unsupported(
            "conditions.public.any_graveyard_count_at_least",
        )),
        PublicCondition::ControllerHasLargestHand => Err(unsupported(
            "conditions.public.controller_has_largest_hand",
        )),
        PublicCondition::ControllerPutPlusOneOnSourceThisTurn => Err(unsupported(
            "conditions.public.controller_put_plus_one_on_source_this_turn",
        )),
        PublicCondition::ControlledSubtypeEnteredThisTurn { .. } => Err(unsupported(
            "conditions.public.controlled_subtype_entered_this_turn",
        )),
        PublicCondition::ControllerLostLifePreviousTurn => Err(unsupported(
            "conditions.public.controller_lost_life_previous_turn",
        )),
        PublicCondition::ControllerPutPlusOneOnCreatureThisTurn => Err(unsupported(
            "conditions.public.controller_put_plus_one_on_creature_this_turn",
        )),
        PublicCondition::ControllerCreatedTokenThisTurn => controller_created_token_this_turn
            .ok_or_else(|| unsupported("conditions.public.controller_created_token_this_turn")),
        PublicCondition::SourceCounterAtLeast { counter, minimum } => {
            if *minimum == 0 {
                return Err(malformed("conditions.public.source_counter_at_least"));
            }
            if !admitted.card_ids.contains(source_id) {
                return Err(malformed(&format!("state.cards.{source_id}")));
            }
            let count = admitted
                .counters
                .get(source_id)
                .and_then(|map| map.get(counter_name(*counter)))
                .copied()
                .unwrap_or(0);
            Ok(count >= *minimum)
        }
        PublicCondition::ControllerControlsOwnCommander => {
            let source = card_facts
                .get(source_id)
                .ok_or_else(|| malformed(&format!("state.cards.{source_id}")))?;
            let controller = source
                .controller
                .as_deref()
                .ok_or_else(|| malformed(&format!("state.cards.{source_id}.controller")))?;
            Ok(card_facts.values().any(|card| {
                card.zone == "battlefield"
                    && !card.phased_out
                    && card.is_commander
                    && card.owner.as_deref() == Some(controller)
                    && card.controller.as_deref() == Some(controller)
            }))
        }
        PublicCondition::ObjectMatches { subject, predicate } => {
            let target_id = resolve_condition_subject(*subject, source_id, recipient_id)?;
            let target = card_facts
                .get(target_id)
                .ok_or_else(|| malformed(&format!("state.cards.{target_id}")))?;
            matches_restored_predicate(predicate, admitted, target, card_facts, source_id)
        }
        PublicCondition::QuantityAtLeast {
            subject,
            quantity,
            minimum,
        } => {
            let target_id = resolve_condition_subject(*subject, source_id, recipient_id)?;
            let count = evaluate_restored_attached_quantity(
                quantity, admitted, card_facts, target_id, source_id,
            )?;
            Ok(count >= *minimum)
        }
        PublicCondition::QuantityAtMost { quantity, maximum } => {
            let count = evaluate_restored_attached_quantity(
                quantity, admitted, card_facts, source_id, source_id,
            )?;
            Ok(count <= *maximum)
        }
        PublicCondition::SourceTotalCountersAtLeast { minimum } => {
            if *minimum == 0 {
                return Err(malformed("conditions.public.source_total_counters_at_least"));
            }
            if !admitted.card_ids.contains(source_id) {
                return Err(malformed(&format!("state.cards.{source_id}")));
            }
            let total: u32 = admitted
                .counters
                .get(source_id)
                .into_iter()
                .flat_map(|map| map.values().copied())
                .try_fold(0u32, |acc, count| {
                    acc.checked_add(count).ok_or_else(|| {
                        malformed("conditions.public.source_total_counters_overflow")
                    })
                })?;
            Ok(total >= *minimum)
        }
        // The legacy continuation reader does not accept renowned state.
        PublicCondition::SourceRenowned => Err(unsupported("conditions.public.source_renowned")),
        PublicCondition::SourceEnteredThisTurn => {
            let source = card_facts
                .get(source_id)
                .ok_or_else(|| malformed(&format!("state.cards.{source_id}")))?;
            source
                .entered_this_turn
                .ok_or_else(|| unsupported(&format!("state.cards.{source_id}.entered_this_turn")))
        }
        PublicCondition::All { conditions } => {
            let mut all_true = true;
            for child in conditions {
                if !evaluate_restored_public_condition(
                    child,
                    admitted,
                    card_facts,
                    source_id,
                    recipient_id,
                    controller_created_token_this_turn,
                )? {
                    all_true = false;
                }
            }
            Ok(all_true)
        }
        PublicCondition::Any { conditions } => {
            let mut any_true = false;
            for child in conditions {
                if evaluate_restored_public_condition(
                    child,
                    admitted,
                    card_facts,
                    source_id,
                    recipient_id,
                    controller_created_token_this_turn,
                )? {
                    any_true = true;
                }
            }
            Ok(any_true)
        }
        PublicCondition::ControllerTurn => Err(unsupported("conditions.public.controller_turn")),
        PublicCondition::OtherTurn => Err(unsupported("conditions.public.other_turn")),
        PublicCondition::OpponentPoisonAtLeast { .. } => {
            Err(unsupported("conditions.public.opponent_poison_at_least"))
        }
        PublicCondition::ControllerHasCitysBlessing => {
            Err(unsupported("conditions.public.controller_has_citys_blessing"))
        }
        // Restored card facts lack the live catalog and effective mana symbols.
        PublicCondition::ControllerDevotionAtLeastLibrarySize { .. } => Err(unsupported(
            "conditions.public.controller_devotion_at_least_library_size",
        )),
        PublicCondition::ControllerMaxSpeed => {
            Err(unsupported("conditions.public.controller_max_speed"))
        }
        PublicCondition::ControllerIsMonarch => {
            Err(unsupported("conditions.public.controller_is_monarch"))
        }
        PublicCondition::ControllerLifeAtLeast { .. } => {
            Err(unsupported("conditions.public.controller_life_at_least"))
        }
        PublicCondition::ControllerLifeAtMost { .. } => {
            Err(unsupported("conditions.public.controller_life_at_most"))
        }
        PublicCondition::OpponentLifeAtMost { .. } => {
            Err(unsupported("conditions.public.opponent_life_at_most"))
        }
        PublicCondition::AllPlayersLifeAtMost { .. } => {
            Err(unsupported("conditions.public.all_players_life_at_most"))
        }
        PublicCondition::ControllerGraveyardReceivedPermanentTypeThisTurn { .. } => Err(unsupported(
            "conditions.public.controller_graveyard_received_permanent_type_this_turn",
        )),
        PublicCondition::ControllerControlsGreatestCreatureStat { .. } => Err(unsupported(
            "conditions.public.controller_controls_greatest_creature_stat",
        )),
        PublicCondition::ControllerAttackedThisTurn => {
            Err(unsupported("conditions.public.controller_attacked_this_turn"))
        }
        PublicCondition::UpkeepParticipantHandCount { .. } => {
            Err(unsupported("conditions.public.upkeep_participant_hand_count"))
        }
        PublicCondition::ControllerControlsDistinctCreaturePowersAtLeast { .. } => {
            Err(unsupported("conditions.public.controller_controls_distinct_creature_powers_at_least"))
        }
        PublicCondition::ManaSpentAtLeast { .. } => {
            Err(unsupported("conditions.public.mana_spent_at_least"))
        }
        PublicCondition::CastDuringOwnMainPhase => {
            Err(unsupported("conditions.public.cast_during_own_main_phase"))
        }
        PublicCondition::CastFromOrigin { .. } => {
            Err(unsupported("conditions.public.cast_from_origin"))
        }
        PublicCondition::PaidSacrificeCharacteristic { .. } => {
            Err(unsupported("conditions.public.paid_sacrifice_characteristic"))
        }
        PublicCondition::DeclaredCastCost { .. } => {
            Err(unsupported("conditions.public.declared_cast_cost"))
        }
        PublicCondition::AbilityResolutionOrdinal { .. } => {
            Err(unsupported("conditions.public.ability_resolution_ordinal"))
        }
        PublicCondition::PreviousTurnSpellCondition { .. } => {
            Err(unsupported("conditions.public.previous_turn_spell_condition"))
        }
        PublicCondition::ControllerCreatureNumericExists { .. } => {
            Err(unsupported("conditions.public.controller_creature_numeric_exists"))
        }
        PublicCondition::PublicPowerAggregateAtLeast { .. } => {
            Err(unsupported("conditions.public.public_power_aggregate_at_least"))
        }
        PublicCondition::SourceAttackedThisTurn => {
            Err(unsupported("conditions.public.source_attacked_this_turn"))
        }
        PublicCondition::PermanentColorIsMostCommon { .. } => {
            Err(unsupported("conditions.public.permanent_color_is_most_common"))
        }
        PublicCondition::ControllerMoreLifeThanOpponent => {
            Err(unsupported("conditions.public.controller_more_life_than_opponent"))
        }
        PublicCondition::UniquePlayerMaximum { .. } => {
            Err(unsupported("conditions.public.unique_player_maximum"))
        }
        PublicCondition::IsNight => {
            Err(unsupported("conditions.public.is_night"))
        }
        PublicCondition::TargetMatches { .. } => {
            Err(unsupported("conditions.public.target_matches"))
        }
        PublicCondition::TargetEnteredThisTurn { .. } => {
            Err(unsupported("conditions.public.target_entered_this_turn"))
        }
        PublicCondition::TargetCharacteristicAtMost { .. } => {
            Err(unsupported("conditions.public.target_characteristic_at_most"))
        }
        PublicCondition::OriginalTargetControllerEqualsResolver { .. } => {
            Err(unsupported("conditions.public.original_target_controller_equals_resolver"))
        }
        PublicCondition::SourceDealtDamageToOpponentThisTurn { .. } => Err(unsupported(
            "conditions.public.source_dealt_damage_to_opponent_this_turn",
        )),
        PublicCondition::SourceEnteredBeforeThisTurn => {
            Err(unsupported("conditions.public.source_entered_before_this_turn"))
        }
        PublicCondition::ControllerLifeAboveStartingAtLeast { .. } => Err(unsupported(
            "conditions.public.controller_life_above_starting_at_least",
        )),
        PublicCondition::OpponentIsMonarch => {
            Err(unsupported("conditions.public.opponent_is_monarch"))
        }
        PublicCondition::AnyOpponentCreatureCountAtLeast { .. } => Err(unsupported(
            "conditions.public.any_opponent_creature_count_at_least",
        )),
        PublicCondition::SourceReceivedCounterThisTurn => {
            Err(unsupported("conditions.public.source_received_counter_this_turn"))
        }
        PublicCondition::OtherCreatureEnteredThisTurnAtLeast { .. } => Err(unsupported(
            "conditions.public.other_creature_entered_this_turn_at_least",
        )),
        PublicCondition::ControlsGreatestManaValueArtifact => Err(unsupported(
            "conditions.public.controls_greatest_mana_value_artifact",
        )),
        PublicCondition::ControlsEachGreatestPowerCreature => Err(unsupported(
            "conditions.public.controls_each_greatest_power_creature",
        )),
        PublicCondition::OtherPermanentSubtypeEnteredThisTurn { .. } => Err(unsupported(
            "conditions.public.other_permanent_subtype_entered_this_turn",
        )),
        PublicCondition::OtherPermanentSubtypeDiedThisTurn { .. } => Err(unsupported(
            "conditions.public.other_permanent_subtype_died_this_turn",
        )),
        PublicCondition::ArtifactSubtypeSacrificedThisTurn { .. } => Err(unsupported(
            "conditions.public.artifact_subtype_sacrificed_this_turn",
        )),
        PublicCondition::ControllerAtOrBelowHalfStartingLife => Err(unsupported(
            "conditions.public.controller_at_or_below_half_starting_life",
        )),
        PublicCondition::OpponentLandCountAtLeast { .. } => Err(unsupported("conditions.public.opponent_land_count_at_least")),
        PublicCondition::ControllerBelowStartingLife => Err(unsupported(
            "conditions.public.controller_below_starting_life",
        )),
        PublicCondition::OpponentHasGreaterMetric { .. } => Err(unsupported(
            "conditions.public.opponent_has_greater_metric",
        )),
        PublicCondition::ControllerLargestCreatureTypeGroup { .. } => Err(unsupported(
            "conditions.public.controller_largest_creature_type_group",
        )),
        PublicCondition::NamedEquipmentOnControlledCreature { .. } => Err(unsupported(
            "conditions.public.named_equipment_on_controlled_creature",
        )),
        PublicCondition::ControllerHasOtherNamedCreature { .. } => Err(unsupported(
            "conditions.public.controller_has_other_named_creature",
        )),
        PublicCondition::AttachedControllerHasOtherCreature { .. } => Err(unsupported(
            "conditions.public.attached_controller_has_other_creature",
        )),
        PublicCondition::AttachedCreatureHasGreatestPower => Err(unsupported(
            "conditions.public.attached_creature_has_greatest_power",
        )),
        PublicCondition::ControllerLacksRingBearer => Err(unsupported(
            "conditions.public.controller_lacks_ring_bearer requires an intervening guard",
        )),
        PublicCondition::NoCurrentMonarch => Err(unsupported(
            "conditions.public.no_current_monarch",
        )),
        PublicCondition::ControllerHasTheInitiative => Err(unsupported(
            "conditions.public.controller_has_the_initiative",
        )),
        PublicCondition::SourceSiegeModeEquals { .. } => Err(unsupported(
            "conditions.public.source_siege_mode_equals",
        )),
        PublicCondition::ActivePlayerControlsMoreOfTypeThanController { .. } => Err(unsupported(
            "conditions.public.active_player_controls_more_of_type_than_controller",
        )),
    }
}

fn resolve_condition_subject<'a>(
    subject: ConditionSubject,
    source_id: &'a str,
    recipient_id: Option<&'a str>,
) -> io::Result<&'a str> {
    match subject {
        ConditionSubject::Source => Ok(source_id),
        ConditionSubject::SourceAttachment => Err(unsupported("conditions.public.source_attachment")),
        ConditionSubject::Recipient => recipient_id
            .ok_or_else(|| malformed("conditions.public.recipient")),
    }
}

fn evaluate_restored_attached_quantity(
    quantity: &QueryQuantity,
    admitted: &ConditionsAdmission,
    card_facts: &BTreeMap<String, ValidatedConditionCardFacts>,
    host_id: &str,
    source_id: &str,
) -> io::Result<i32> {
    if quantity.domain != QueryDomain::AttachedToSource
        || quantity.reduction != QueryReduction::Count
    {
        return Err(unsupported("conditions.public.quantity_domain"));
    }
    let host = card_facts
        .get(host_id)
        .ok_or_else(|| malformed(&format!("state.cards.{host_id}")))?;
    let mut count: i32 = 0;
    for att_id in &host.attachments {
        let att = card_facts
            .get(att_id)
            .ok_or_else(|| malformed(&format!("state.cards.{att_id}")))?;
        if matches_restored_predicate(&quantity.predicate, admitted, att, card_facts, source_id)? {
            count = count
                .checked_add(1)
                .ok_or_else(|| malformed("conditions.public.quantity_overflow"))?;
        }
    }
    Ok(count)
}

fn matches_restored_predicate(
    predicate: &ObjectPredicate,
    admitted: &ConditionsAdmission,
    card: &ValidatedConditionCardFacts,
    all_cards: &BTreeMap<String, ValidatedConditionCardFacts>,
    source_id: &str,
) -> io::Result<bool> {
    predicate
        .validate()
        .map_err(|err| malformed(&format!("conditions.predicate: {}", err.detail)))?;

    // Fail closed on predicate axes that require live layers, colors, or seat relations.
    if predicate.controller != ControllerRelation::Any
        || predicate.owner.is_some()
        || !predicate.excluded_controllers.is_empty()
        || !predicate.kindred.is_empty()
        || predicate.known_to_actor.is_some()
        || predicate.controlled_by_nonowner
        || !predicate.supertypes_all.is_empty()
        || !predicate.supertypes_none.is_empty()
        || !predicate.colors_all.is_empty()
        || !predicate.colors_any.is_empty()
        || !predicate.colors_none.is_empty()
        || predicate.colorless.is_some()
        || predicate.minimum_color_count.is_some()
        || !predicate.keywords_all.is_empty()
        || !predicate.keywords_none.is_empty()
        || predicate.legendary.is_some()
        || predicate.target_predicate.is_some()
        || predicate.power.is_some()
    {
        return Err(unsupported("conditions.predicate.axis"));
    }
    // Keep SeatRelation import checked explicitly if caller uses it.
    let _ = SeatRelation::Any;

    if !predicate.any_of.is_empty() {
        for branch in &predicate.any_of {
            if matches_restored_predicate(branch, admitted, card, all_cards, source_id)? {
                return Ok(true);
            }
        }
        return Ok(false);
    }

    if predicate.exclude_source && card.object_id == source_id {
        return Ok(false);
    }
    if !predicate.include_phased_out && card.phased_out {
        return Ok(false);
    }
    let zone_match = predicate
        .zones
        .iter()
        .any(|z| zone_wire(*z) == card.zone.as_str());
    if !zone_match {
        return Ok(false);
    }
    if let Some(expect_token) = predicate.token {
        let actual = card
            .token
            .ok_or_else(|| malformed(&format!("state.cards.{}.is_token", card.object_id)))?;
        if actual != expect_token {
            return Ok(false);
        }
    }
    if let Some(expect_commander) = predicate.commander
        && card.is_commander != expect_commander
    {
        return Ok(false);
    }
    if let Some(expect_tapped) = predicate.tapped {
        let actual = card
            .tapped
            .ok_or_else(|| malformed(&format!("state.cards.{}.tapped", card.object_id)))?;
        if actual != expect_tapped {
            return Ok(false);
        }
    }
    if !predicate
        .types_all
        .iter()
        .all(|t| card.card_types.contains(card_type_wire(*t)))
    {
        return Ok(false);
    }
    if !predicate.types_any.is_empty()
        && !predicate
            .types_any
            .iter()
            .any(|t| card.card_types.contains(card_type_wire(*t)))
    {
        return Ok(false);
    }
    if predicate
        .types_none
        .iter()
        .any(|t| card.card_types.contains(card_type_wire(*t)))
    {
        return Ok(false);
    }
    if !predicate.subtypes_all.iter().all(|s| card.subtypes.contains(s)) {
        return Ok(false);
    }
    if !predicate.subtypes_any.is_empty()
        && !predicate.subtypes_any.iter().any(|s| card.subtypes.contains(s))
    {
        return Ok(false);
    }
    if predicate.subtypes_none.iter().any(|s| card.subtypes.contains(s)) {
        return Ok(false);
    }
    if let Some(filter) = predicate.mana_value
        && !matches_mana_value(
            filter,
            card.mana_value,
            &format!("state.cards.{}.mana_value", card.object_id),
        )?
    {
        return Ok(false);
    }
    if let Some(absent_counter) = predicate.counter_absence.as_deref()
        && !counter_is_absent(admitted, &card.object_id, absent_counter)?
    {
        return Ok(false);
    }
    if let Some(state_pred) = &predicate.state_predicate
        && !matches_state_predicate(state_pred, admitted, card, all_cards)?
    {
        return Ok(false);
    }
    Ok(true)
}

fn matches_state_predicate(
    pred: &ObjectStatePredicate,
    admitted: &ConditionsAdmission,
    card: &ValidatedConditionCardFacts,
    all_cards: &BTreeMap<String, ValidatedConditionCardFacts>,
) -> io::Result<bool> {
    if let Some(expect_equipped) = pred.equipped
        && card.is_equipped(all_cards) != expect_equipped
    {
        return Ok(false);
    }
    if let Some(expect_enchanted) = pred.enchanted
        && card.is_enchanted(all_cards) != expect_enchanted
    {
        return Ok(false);
    }
    if let Some(expect_goaded) = pred.goaded {
        let actual = card
            .goaded
            .ok_or_else(|| unsupported(&format!("state.cards.{}.goaded", card.object_id)))?;
        if actual != expect_goaded {
            return Ok(false);
        }
    }
    if let Some(expect_entered) = pred.entered_this_turn {
        let actual = card.entered_this_turn.ok_or_else(|| {
            unsupported(&format!("state.cards.{}.entered_this_turn", card.object_id))
        })?;
        if actual != expect_entered {
            return Ok(false);
        }
    }
    if let Some(expect_any) = pred.has_any_counter {
        let has_any = admitted
            .counters
            .get(&card.object_id)
            .is_some_and(|m| m.values().any(|&v| v > 0));
        if has_any != expect_any {
            return Ok(false);
        }
    }
    if let Some(absent_counter) = pred.counter_absence.as_deref()
        && !counter_is_absent(admitted, &card.object_id, absent_counter)?
    {
        return Ok(false);
    }
    Ok(true)
}

fn read_optional_bool(
    card: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
) -> io::Result<Option<bool>> {
    let Some(raw) = card.get(key) else {
        return Ok(None);
    };
    if is_json_null(raw) {
        return Ok(None);
    }
    parse_exact_bool(raw, path).map(Some)
}

fn read_optional_normalized_string_set(
    card: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
) -> io::Result<BTreeSet<String>> {
    let Some(raw) = card.get(key) else {
        return Ok(BTreeSet::new());
    };
    if is_json_null(raw) {
        return Ok(BTreeSet::new());
    }
    let items = read_raw_array(raw, path)?;
    let mut set = BTreeSet::new();
    for (idx, item) in items.into_iter().enumerate() {
        let val = parse_exact_string(item, &format!("{path}[{idx}]"))?;
        let trimmed = val.trim().to_ascii_lowercase();
        if trimmed.is_empty() {
            return Err(malformed(&format!("{path}[{idx}]")));
        }
        set.insert(trimmed);
    }
    Ok(set)
}

const fn card_type_wire(card_type: CardType) -> &'static str {
    match card_type {
        CardType::Land => "land",
        CardType::Creature => "creature",
        CardType::Artifact => "artifact",
        CardType::Enchantment => "enchantment",
        CardType::Instant => "instant",
        CardType::Sorcery => "sorcery",
        CardType::Planeswalker => "planeswalker",
        CardType::Battle => "battle",
        CardType::Kindred => "kindred",
        CardType::Dungeon => "dungeon",
    }
}

const fn zone_wire(zone: Zone) -> &'static str {
    match zone {
        Zone::Library => "library",
        Zone::Hand => "hand",
        Zone::Battlefield => "battlefield",
        Zone::Graveyard => "graveyard",
        Zone::Exile => "exile",
        Zone::Command => "command",
        Zone::Stack => "stack",
        Zone::Outside => "outside",
    }
}

/// Complete validated read-side admission payload for the 20 `conditions`
/// fields.
///
/// Holds only validated projections of fields owned by existing
/// `rules-runtime` structures (plus empty/absent confirmations for gated
/// missing-core fields so `apply_to_draft` can restore dropped keys without
/// building a parallel state model).
///
/// Runtime `damage_prevention_shields` and `damage_redirections` are state-level
/// modifier records (`events/damage.rs`), distinct from static card-definition
/// `artifacts::DamageRule` rules (`AddAmount`, `Multiply`, `PreventAmount`,
/// `PreventAll`, `ProhibitPrevention`, `ProhibitPreventionScoped`).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ConditionsAdmission {
    pub(crate) damage_prevention_shields: Vec<ValidatedDamageShield>,
    pub(crate) damage_redirections: Vec<ValidatedDamageRedirection>,
    pub(crate) monarch_present_as_null: bool,
    pub(crate) initiative_present_as_null: bool,
    pub(crate) day_night_present_as_null: bool,
    pub(crate) planar_table_present_as_null: bool,
    pub(crate) has_monarch_exiles_key: bool,
    pub(crate) has_annotations_key: bool,
    pub(crate) dungeon_journey_null_players: BTreeSet<String>,
    pub(crate) counters: BTreeMap<String, BTreeMap<String, u32>>,
    pub(crate) temporary_keywords: Vec<ValidatedTempKeyword>,
    pub(crate) last_activation_turns: BTreeMap<String, u64>,
    pub(crate) chosen_colors: BTreeMap<String, ManaColor>,
    pub(crate) counter_timestamps: ValidatedCounterTimestamps,
    pub(crate) card_ids: BTreeSet<String>,
}

/// Validate all 20 `conditions` fields from a verified checkpoint.
///
/// Reuses `counter_timestamps` from `CharacteristicsAdmission` rather than
/// re-parsing `keyword_counter_timestamp_version` rules independently.
pub(crate) fn read_conditions(
    verified: &VerifiedCheckpoint,
    counter_timestamps: &ValidatedCounterTimestamps,
) -> io::Result<ConditionsAdmission> {
    let damage_prevention_shields = read_damage_prevention_shields(verified)?;
    let damage_redirections = read_damage_redirections(verified)?;

    let monarch_present_as_null =
        reject_non_null_unsupported(verified, "monarch", "state.monarch")?;
    let has_monarch_exiles_key =
        reject_non_empty_array_unsupported(verified, "monarch_exiles", "state.monarch_exiles")?;
    let initiative_present_as_null =
        reject_non_null_unsupported(verified, "initiative", "state.initiative")?;
    let day_night_present_as_null = read_day_night(verified)?;
    let has_annotations_key =
        reject_non_empty_object_array_unsupported(verified, "annotations", "state.annotations")?;
    let planar_table_present_as_null =
        reject_non_null_unsupported(verified, "planar_table", "state.planar_table")?;

    let players = read_checkpoint_object(verified, "players")?;
    let dungeon_journey_null_players = read_player_dungeon_journeys(&players)?;

    let cards = read_checkpoint_object(verified, "cards")?;
    let mut counters = BTreeMap::new();
    let mut temporary_keywords = Vec::new();
    let mut last_activation_turns = BTreeMap::new();
    let mut chosen_colors = BTreeMap::new();
    let mut card_ids = BTreeSet::new();

    for (card_id, card_raw) in &cards {
        card_ids.insert(card_id.clone());
        let card_path = format!("state.cards.{card_id}");
        let card = read_unique_raw_map(card_raw, &card_path)?;

        let zone = match card.get("zone") {
            Some(raw) => parse_exact_string(raw, &format!("{card_path}.zone"))?,
            None => return Err(malformed(&format!("{card_path}.zone"))),
        };
        let phased_out = match card.get("phased_out") {
            Some(raw) if !is_json_null(raw) => {
                parse_exact_bool(raw, &format!("{card_path}.phased_out"))?
            }
            _ => false,
        };

        let card_counters = read_card_counters(&card, &card_path, &zone, phased_out)?;
        if !card_counters.is_empty() {
            counters.insert(card_id.clone(), card_counters.clone());
        }

        let card_temp_keywords = read_card_temporary_keywords(&card, card_id, &card_path)?;
        temporary_keywords.extend(card_temp_keywords);

        reject_card_array_unsupported(&card, "goaded_by", &format!("{card_path}.goaded_by"))?;
        reject_card_non_null_unsupported(
            &card,
            "suspected_at",
            &format!("{card_path}.suspected_at"),
        )?;
        reject_card_non_null_unsupported(
            &card,
            "monstrous_value",
            &format!("{card_path}.monstrous_value"),
        )?;
        reject_card_true_unsupported(&card, "renowned", &format!("{card_path}.renowned"))?;
        reject_card_true_unsupported(&card, "harnessed", &format!("{card_path}.harnessed"))?;
        reject_card_non_null_unsupported(
            &card,
            "class_level",
            &format!("{card_path}.class_level"),
        )?;
        reject_card_true_unsupported(&card, "unearthed", &format!("{card_path}.unearthed"))?;

        let (last_turn, chosen_color) = read_card_annotations(&card, &card_path, &zone)?;
        if let Some(turn) = last_turn {
            last_activation_turns.insert(card_id.clone(), turn);
        }
        if let Some(color) = chosen_color {
            chosen_colors.insert(card_id.clone(), color);
        }

        read_card_keyword_counter_timestamps(&card, &card_path, &card_counters)?;
    }

    Ok(ConditionsAdmission {
        damage_prevention_shields,
        damage_redirections,
        monarch_present_as_null,
        initiative_present_as_null,
        day_night_present_as_null,
        planar_table_present_as_null,
        has_monarch_exiles_key,
        has_annotations_key,
        dungeon_journey_null_players,
        counters,
        temporary_keywords,
        last_activation_turns,
        chosen_colors,
        counter_timestamps: counter_timestamps.clone(),
        card_ids,
    })
}

fn read_raw_array<'a>(raw: &'a RawValue, path: &str) -> io::Result<Vec<&'a RawValue>> {
    let text = raw.get().trim();
    if !text.starts_with('[') {
        return Err(malformed(path));
    }
    serde_json::from_str::<Vec<&RawValue>>(text).map_err(|_| malformed(path))
}

fn read_non_empty_string_field(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
) -> io::Result<String> {
    let raw = map.get(key).ok_or_else(|| malformed(path))?;
    let value = parse_exact_string(raw, path)?;
    if value.trim().is_empty() {
        return Err(malformed(path));
    }
    Ok(value)
}

fn read_duration(raw: &RawValue, path: &str) -> io::Result<Duration> {
    let value = parse_exact_string(raw, path)?;
    match value.as_str() {
        "until_end_of_turn" | "UNTIL_END_OF_TURN" => Ok(Duration::UntilEndOfTurn),
        "" => Err(malformed(path)),
        _ => Err(unsupported(path)),
    }
}

fn read_optional_nullable_non_empty_string(
    map: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
) -> io::Result<Option<String>> {
    let Some(raw) = map.get(key) else {
        return Ok(None);
    };
    if is_json_null(raw) {
        return Ok(None);
    }
    let value = parse_exact_string(raw, path)?;
    if value.trim().is_empty() {
        return Err(malformed(path));
    }
    Ok(Some(value))
}

fn read_damage_subject(raw: &RawValue, path: &str) -> io::Result<ValidatedDamageSubject> {
    const SUBJECT_KEYS: &[&str] = &[
        "ref",
        "kind",
        "controller",
        "object_id",
        "logical_object_id",
        "owner",
    ];
    let map = read_unique_raw_map(raw, path)?;
    for key in map.keys() {
        if !SUBJECT_KEYS.contains(&key.as_str()) {
            return Err(malformed(&format!("{path}.{key}")));
        }
    }
    for req in SUBJECT_KEYS {
        if !map.contains_key(*req) {
            return Err(malformed(&format!("{path}.{req}")));
        }
    }

    let reference = read_non_empty_string_field(&map, "ref", &format!("{path}.ref"))?;
    let kind = read_non_empty_string_field(&map, "kind", &format!("{path}.kind"))?;
    if !matches!(kind.as_str(), "any" | "player" | "permanent") {
        return Err(malformed(&format!("{path}.kind")));
    }
    let controller =
        read_non_empty_string_field(&map, "controller", &format!("{path}.controller"))?;
    let object_id =
        read_optional_nullable_non_empty_string(&map, "object_id", &format!("{path}.object_id"))?;
    let logical_object_id = read_optional_nullable_non_empty_string(
        &map,
        "logical_object_id",
        &format!("{path}.logical_object_id"),
    )?;
    let owner = read_optional_nullable_non_empty_string(&map, "owner", &format!("{path}.owner"))?;

    if matches!(kind.as_str(), "any" | "player") {
        if object_id.is_some() || logical_object_id.is_some() || owner.is_some() {
            return Err(malformed(path));
        }
    } else if object_id.is_none() || logical_object_id.is_none() || owner.is_none() {
        return Err(malformed(path));
    }

    Ok(ValidatedDamageSubject {
        reference,
        kind,
        controller,
        object_id,
        logical_object_id,
        owner,
    })
}

fn read_damage_prevention_shields(
    verified: &VerifiedCheckpoint,
) -> io::Result<Vec<ValidatedDamageShield>> {
    let Some(raw) = verified.state_member("damage_prevention_shields") else {
        return Ok(Vec::new());
    };
    if is_json_null(raw) {
        return Err(malformed("state.damage_prevention_shields"));
    }
    let items = read_raw_array(raw, "state.damage_prevention_shields")?;
    let mut out = Vec::with_capacity(items.len());
    let mut seen_ids = BTreeSet::new();

    for (idx, item_raw) in items.into_iter().enumerate() {
        let path = format!("state.damage_prevention_shields[{idx}]");
        let map = read_unique_raw_map(item_raw, &path)?;

        let shield_id = read_non_empty_string_field(&map, "shield_id", &format!("{path}.shield_id"))?;
        if !seen_ids.insert(shield_id.clone()) {
            return Err(malformed(&format!("{path}.shield_id")));
        }
        let source_id = read_non_empty_string_field(&map, "source_id", &format!("{path}.source_id"))?;
        let controller =
            read_non_empty_string_field(&map, "controller", &format!("{path}.controller"))?;

        let subject_raw = map
            .get("subject")
            .ok_or_else(|| malformed(&format!("{path}.subject")))?;
        let subject = read_damage_subject(subject_raw, &format!("{path}.subject"))?;

        let mode_raw = map
            .get("mode")
            .ok_or_else(|| malformed(&format!("{path}.mode")))?;
        let mode = parse_exact_string(mode_raw, &format!("{path}.mode"))?;
        let amount = match mode.as_str() {
            "amount" | "AMOUNT" => {
                let rem_raw = map
                    .get("remaining")
                    .ok_or_else(|| malformed(&format!("{path}.remaining")))?;
                let remaining = parse_exact_u64(rem_raw, &format!("{path}.remaining"))?;
                if remaining < 1 || remaining > u64::from(u32::MAX) {
                    return Err(malformed(&format!("{path}.remaining")));
                }
                PreventionAmount::Shield {
                    remaining: remaining as u32,
                }
            }
            "all" | "ALL" => PreventionAmount::All,
            "half_rounded_up" | "HALF_ROUNDED_UP" => PreventionAmount::HalfRoundedUp,
            "" => return Err(malformed(&format!("{path}.mode"))),
            _ => return Err(unsupported(&format!("{path}.mode"))),
        };

        let duration_raw = map
            .get("duration")
            .ok_or_else(|| malformed(&format!("{path}.duration")))?;
        let duration = read_duration(duration_raw, &format!("{path}.duration"))?;

        let damage_kind = match map.get("damage_kind") {
            None => "any".to_owned(),
            Some(dk_raw) => {
                let value = parse_exact_string(dk_raw, &format!("{path}.damage_kind"))?;
                match value.as_str() {
                    "any" | "combat" | "noncombat" => value,
                    "" => return Err(malformed(&format!("{path}.damage_kind"))),
                    _ => return Err(unsupported(&format!("{path}.damage_kind"))),
                }
            }
        };
        let recipient_kind = match map.get("recipient_kind") {
            None => "any".to_owned(),
            Some(rk_raw) => {
                let value = parse_exact_string(rk_raw, &format!("{path}.recipient_kind"))?;
                match value.as_str() {
                    "any" | "player" => value,
                    "" => return Err(malformed(&format!("{path}.recipient_kind"))),
                    _ => return Err(unsupported(&format!("{path}.recipient_kind"))),
                }
            }
        };
        let scope_json = match map.get("scope") {
            None => None,
            Some(scope_raw) if is_json_null(scope_raw) => None,
            Some(scope_raw) => {
                let scope_map = read_unique_raw_map(scope_raw, &format!("{path}.scope"))?;
                if !scope_map.is_empty() {
                    return Err(unsupported(&format!("{path}.scope")));
                }
                Some(scope_raw.get().trim().to_owned())
            }
        };

        let planar_origin = match map.get("planar_origin") {
            None => false,
            Some(planar_origin_raw) => {
                parse_exact_bool(planar_origin_raw, &format!("{path}.planar_origin"))?
            }
        };

        // Extended Python-only fields have no core owner in `events/damage.rs`.
        if planar_origin {
            return Err(unsupported(&format!("{path}.planar_origin")));
        }
        for ext_key in [
            "chosen_source",
            "application_group_id",
            "triggered_ability",
            "source_next_instance_batch_version",
        ] {
            if let Some(ext_raw) = map.get(ext_key)
                && !is_json_null(ext_raw)
            {
                return Err(unsupported(&format!("{path}.{ext_key}")));
            }
        }

        let raw_value: Value = serde_json::from_str(item_raw.get()).map_err(|_| malformed(&path))?;
        out.push(ValidatedDamageShield {
            shield_id,
            source_id,
            controller,
            subject,
            amount,
            duration,
            damage_kind,
            recipient_kind,
            scope_json,
            planar_origin,
            raw: raw_value,
        });
    }
    Ok(out)
}

fn read_damage_redirections(
    verified: &VerifiedCheckpoint,
) -> io::Result<Vec<ValidatedDamageRedirection>> {
    let Some(raw) = verified.state_member("damage_redirections") else {
        return Ok(Vec::new());
    };
    if is_json_null(raw) {
        return Err(malformed("state.damage_redirections"));
    }
    let items = read_raw_array(raw, "state.damage_redirections")?;
    let mut out = Vec::with_capacity(items.len());
    let mut seen_ids = BTreeSet::new();

    for (idx, item_raw) in items.into_iter().enumerate() {
        let path = format!("state.damage_redirections[{idx}]");
        let map = read_unique_raw_map(item_raw, &path)?;

        let redirection_id =
            read_non_empty_string_field(&map, "redirection_id", &format!("{path}.redirection_id"))?;
        if !seen_ids.insert(redirection_id.clone()) {
            return Err(malformed(&format!("{path}.redirection_id")));
        }
        let source_id = read_non_empty_string_field(&map, "source_id", &format!("{path}.source_id"))?;
        let controller =
            read_non_empty_string_field(&map, "controller", &format!("{path}.controller"))?;

        let subject_raw = map
            .get("subject")
            .ok_or_else(|| malformed(&format!("{path}.subject")))?;
        let subject = read_damage_subject(subject_raw, &format!("{path}.subject"))?;

        let dest_raw = map
            .get("destination")
            .ok_or_else(|| malformed(&format!("{path}.destination")))?;
        let destination = read_damage_subject(dest_raw, &format!("{path}.destination"))?;
        if destination.kind == "any" {
            return Err(malformed(&format!("{path}.destination.kind")));
        }

        let duration_raw = map
            .get("duration")
            .ok_or_else(|| malformed(&format!("{path}.duration")))?;
        let duration = read_duration(duration_raw, &format!("{path}.duration"))?;

        let consume_on_application = match map.get("consume_on_application") {
            None => true,
            Some(consume_raw) => {
                parse_exact_bool(consume_raw, &format!("{path}.consume_on_application"))?
            }
        };

        let creature_destination_only = match map.get("creature_destination_only") {
            None => false,
            Some(creature_only_raw) => {
                parse_exact_bool(creature_only_raw, &format!("{path}.creature_destination_only"))?
            }
        };

        let has_maximum_damage = match map.get("maximum_damage") {
            None => false,
            Some(max_raw) if is_json_null(max_raw) => false,
            Some(max_raw) => {
                let max_dmg = parse_exact_u64(max_raw, &format!("{path}.maximum_damage"))?;
                if max_dmg != 1 || !consume_on_application || duration != Duration::UntilEndOfTurn {
                    return Err(malformed(&format!("{path}.maximum_damage")));
                }
                true
            }
        };
        if creature_destination_only && !has_maximum_damage {
            return Err(malformed(&format!("{path}.creature_destination_only")));
        }
        if has_maximum_damage {
            return Err(unsupported(&format!("{path}.maximum_damage")));
        }
        for ext_key in ["controller_scope", "chosen_source", "chosen_source_scope_version"] {
            if let Some(ext_raw) = map.get(ext_key)
                && !is_json_null(ext_raw)
            {
                return Err(unsupported(&format!("{path}.{ext_key}")));
            }
        }

        let raw_value: Value = serde_json::from_str(item_raw.get()).map_err(|_| malformed(&path))?;
        out.push(ValidatedDamageRedirection {
            redirection_id,
            source_id,
            controller,
            subject,
            destination,
            duration,
            consume_on_application,
            creature_destination_only,
            raw: raw_value,
        });
    }
    Ok(out)
}

fn reject_non_null_unsupported(
    verified: &VerifiedCheckpoint,
    key: &str,
    path: &str,
) -> io::Result<bool> {
    let Some(raw) = verified.state_member(key) else {
        return Ok(false);
    };
    if is_json_null(raw) {
        return Ok(true);
    }
    Err(unsupported(path))
}

fn reject_non_empty_array_unsupported(
    verified: &VerifiedCheckpoint,
    key: &str,
    path: &str,
) -> io::Result<bool> {
    let Some(raw) = verified.state_member(key) else {
        return Ok(false);
    };
    if is_json_null(raw) {
        return Err(malformed(path));
    }
    let items = read_raw_array(raw, path)?;
    if !items.is_empty() {
        return Err(unsupported(path));
    }
    Ok(true)
}

fn reject_non_empty_object_array_unsupported(
    verified: &VerifiedCheckpoint,
    key: &str,
    path: &str,
) -> io::Result<bool> {
    let Some(raw) = verified.state_member(key) else {
        return Ok(false);
    };
    if is_json_null(raw) {
        return Err(malformed(path));
    }
    let items = read_raw_array(raw, path)?;
    for (idx, item_raw) in items.iter().enumerate() {
        let _ = read_unique_raw_map(item_raw, &format!("{path}[{idx}]"))?;
    }
    if !items.is_empty() {
        return Err(unsupported(path));
    }
    Ok(true)
}

fn read_day_night(verified: &VerifiedCheckpoint) -> io::Result<bool> {
    let Some(raw) = verified.state_member("day_night") else {
        return Ok(false);
    };
    if is_json_null(raw) {
        return Ok(true);
    }
    let value = parse_exact_string(raw, "state.day_night")?;
    match value.as_str() {
        "day" | "night" => Err(unsupported("state.day_night")),
        _ => Err(malformed("state.day_night")),
    }
}

fn read_player_dungeon_journeys(
    players: &BTreeMap<String, Box<RawValue>>,
) -> io::Result<BTreeSet<String>> {
    let mut null_players = BTreeSet::new();
    for (seat, player_raw) in players {
        let player_path = format!("state.players.{seat}");
        let player = read_unique_raw_map(player_raw, &player_path)?;
        let Some(raw) = player.get("dungeon_journey") else {
            continue;
        };
        if is_json_null(raw) {
            null_players.insert(seat.clone());
            continue;
        }
        let path = format!("{player_path}.dungeon_journey");
        let map = read_unique_raw_map(raw, &path)?;
        let completed_raw = map
            .get("completed")
            .ok_or_else(|| malformed(&format!("{path}.completed")))?;
        let completed = parse_exact_u64(completed_raw, &format!("{path}.completed"))?;

        if let Some(active_raw) = map.get("active")
            && !is_json_null(active_raw)
        {
            let active = read_unique_raw_map(active_raw, &format!("{path}.active"))?;
            let incarnation_raw = active
                .get("incarnation")
                .ok_or_else(|| malformed(&format!("{path}.active.incarnation")))?;
            let incarnation =
                parse_exact_u64(incarnation_raw, &format!("{path}.active.incarnation"))?;
            if incarnation != completed.saturating_add(1) {
                return Err(malformed(&format!("{path}.active.incarnation")));
            }
        }

        if let Some(by_dungeon_raw) = map.get("completed_by_dungeon")
            && !is_json_null(by_dungeon_raw)
        {
            let by_dungeon =
                read_unique_raw_map(by_dungeon_raw, &format!("{path}.completed_by_dungeon"))?;
            let mut sum: u64 = 0;
            for (dungeon_id, count_raw) in &by_dungeon {
                if dungeon_id.trim().is_empty() {
                    return Err(malformed(&format!("{path}.completed_by_dungeon")));
                }
                let count = parse_exact_u64(
                    count_raw,
                    &format!("{path}.completed_by_dungeon.{dungeon_id}"),
                )?;
                if count == 0 {
                    return Err(malformed(&format!(
                        "{path}.completed_by_dungeon.{dungeon_id}"
                    )));
                }
                sum = sum
                    .checked_add(count)
                    .ok_or_else(|| malformed(&format!("{path}.completed_by_dungeon")))?;
            }
            if sum > completed {
                return Err(malformed(&format!("{path}.completed_by_dungeon")));
            }
        }

        return Err(unsupported(&path));
    }
    Ok(null_players)
}

fn read_card_counters(
    card: &BTreeMap<String, Box<RawValue>>,
    card_path: &str,
    zone: &str,
    phased_out: bool,
) -> io::Result<BTreeMap<String, u32>> {
    let path = format!("{card_path}.counters");
    let Some(raw) = card.get("counters") else {
        return Ok(BTreeMap::new());
    };
    if is_json_null(raw) {
        return Err(malformed(&path));
    }
    let map = read_unique_raw_map(raw, &path)?;
    let mut out = BTreeMap::new();
    for (name, count_raw) in map {
        let trimmed = name.trim();
        if trimmed.is_empty() || trimmed != name || trimmed != trimmed.to_ascii_lowercase() {
            return Err(malformed(&path));
        }
        let value = parse_exact_u64(count_raw.as_ref(), &format!("{path}.{name}"))?;
        if value == 0 || value > u64::from(u32::MAX) {
            return Err(malformed(&format!("{path}.{name}")));
        }
        if zone != "battlefield" || phased_out {
            return Err(malformed(&path));
        }
        out.insert(name, value as u32);
    }
    Ok(out)
}

fn parse_supported_keyword(name: &str) -> Option<Keyword> {
    match name {
        "flying" => Some(Keyword::Flying),
        "reach" => Some(Keyword::Reach),
        "vigilance" => Some(Keyword::Vigilance),
        "haste" => Some(Keyword::Haste),
        "defender" => Some(Keyword::Defender),
        "first_strike" | "first strike" => Some(Keyword::FirstStrike),
        "double_strike" | "double strike" => Some(Keyword::DoubleStrike),
        "trample" => Some(Keyword::Trample),
        "deathtouch" => Some(Keyword::Deathtouch),
        "lifelink" => Some(Keyword::Lifelink),
        "menace" => Some(Keyword::Menace),
        "hexproof" => Some(Keyword::Hexproof),
        "shroud" => Some(Keyword::Shroud),
        "indestructible" => Some(Keyword::Indestructible),
        _ => None,
    }
}

fn read_card_temporary_keywords(
    card: &BTreeMap<String, Box<RawValue>>,
    card_id: &str,
    card_path: &str,
) -> io::Result<Vec<ValidatedTempKeyword>> {
    let path = format!("{card_path}.temporary_keywords");
    let Some(raw) = card.get("temporary_keywords") else {
        return Ok(Vec::new());
    };
    if is_json_null(raw) {
        return Err(malformed(&path));
    }
    let items = read_raw_array(raw, &path)?;
    let mut out = Vec::with_capacity(items.len());
    for (idx, item_raw) in items.into_iter().enumerate() {
        let item_path = format!("{path}[{idx}]");
        let name = parse_exact_string(item_raw, &item_path)?;
        let normalized = name.trim().to_ascii_lowercase();
        if normalized.is_empty() {
            return Err(malformed(&item_path));
        }
        let Some(keyword) = parse_supported_keyword(&normalized) else {
            return Err(unsupported(&item_path));
        };
        out.push(ValidatedTempKeyword {
            object_id: card_id.to_owned(),
            keyword,
            wire_name: name,
            duration: Duration::UntilEndOfTurn,
        });
    }
    Ok(out)
}

fn reject_card_array_unsupported(
    card: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
) -> io::Result<()> {
    let Some(raw) = card.get(key) else {
        return Ok(());
    };
    if is_json_null(raw) {
        return Err(malformed(path));
    }
    let items = read_raw_array(raw, path)?;
    if !items.is_empty() {
        return Err(unsupported(path));
    }
    Ok(())
}

fn reject_card_non_null_unsupported(
    card: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
) -> io::Result<()> {
    let Some(raw) = card.get(key) else {
        return Ok(());
    };
    if is_json_null(raw) {
        return Ok(());
    }
    Err(unsupported(path))
}

fn reject_card_true_unsupported(
    card: &BTreeMap<String, Box<RawValue>>,
    key: &str,
    path: &str,
) -> io::Result<()> {
    let Some(raw) = card.get(key) else {
        return Ok(());
    };
    if parse_exact_bool(raw, path)? {
        return Err(unsupported(path));
    }
    Ok(())
}

fn parse_chosen_color(raw: &RawValue, path: &str) -> io::Result<ManaColor> {
    let name = parse_exact_string(raw, path)?;
    match name.to_ascii_lowercase().as_str() {
        "white" | "w" => Ok(ManaColor::White),
        "blue" | "u" => Ok(ManaColor::Blue),
        "black" | "b" => Ok(ManaColor::Black),
        "red" | "r" => Ok(ManaColor::Red),
        "green" | "g" => Ok(ManaColor::Green),
        _ => Err(malformed(path)),
    }
}

fn read_card_annotations(
    card: &BTreeMap<String, Box<RawValue>>,
    card_path: &str,
    zone: &str,
) -> io::Result<(Option<u64>, Option<ManaColor>)> {
    let path = format!("{card_path}.annotations");
    let Some(raw) = card.get("annotations") else {
        return Ok((None, None));
    };
    if is_json_null(raw) {
        return Err(malformed(&path));
    }
    let map = read_unique_raw_map(raw, &path)?;
    let mut last_activation_turn = None;
    let mut chosen_color = None;

    for (key, value_raw) in map {
        let entry_path = format!("{path}.{key}");
        match key.as_str() {
            "last_activation_turn" => {
                if !is_json_null(value_raw.as_ref()) {
                    let turn = parse_exact_u64(value_raw.as_ref(), &entry_path)?;
                    last_activation_turn = Some(turn);
                }
            }
            "chosen_color" => {
                if !is_json_null(value_raw.as_ref()) {
                    let color = parse_chosen_color(value_raw.as_ref(), &entry_path)?;
                    if zone != "battlefield" {
                        return Err(malformed(&entry_path));
                    }
                    chosen_color = Some(color);
                }
            }
            _ => return Err(unsupported(&entry_path)),
        }
    }
    Ok((last_activation_turn, chosen_color))
}

fn read_card_keyword_counter_timestamps(
    card: &BTreeMap<String, Box<RawValue>>,
    card_path: &str,
    card_counters: &BTreeMap<String, u32>,
) -> io::Result<()> {
    let path = format!("{card_path}.keyword_counter_timestamps");
    let Some(raw) = card.get("keyword_counter_timestamps") else {
        return Ok(());
    };
    if is_json_null(raw) {
        return Err(malformed(&path));
    }
    let map = read_unique_raw_map(raw, &path)?;
    if map.is_empty() {
        return Ok(());
    }
    for (name, stamp_raw) in &map {
        let trimmed = name.trim();
        if trimmed.is_empty() || trimmed != name {
            return Err(malformed(&path));
        }
        let stamp = parse_exact_i64(stamp_raw.as_ref(), &format!("{path}.{name}"))?;
        if stamp <= 0 {
            return Err(malformed(&format!("{path}.{name}")));
        }
        if card_counters.get(name).copied().unwrap_or(0) == 0 {
            return Err(malformed(&format!("{path}.{name}")));
        }
    }
    Err(unsupported(&path))
}
