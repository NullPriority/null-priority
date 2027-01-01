//! Interactive attacking-token destination preparation, validation, and commit (CR 508.4).

use crate::game::artifacts::instruction::{
    AttackDestinationScope, AttackingTokenSource, CopySpecOrigin, TokenCleanup, TokenCopyException,
};
use crate::game::artifacts::quantity::AmountExpr;
use crate::game::artifacts::{CardType, Catalog, Operation};
use crate::game::combat::{self, AttackRecipient, AttackedPermanentKind};
use crate::game::effects::amounts::magnitude_with_source_counter_lki;
use crate::game::effects::bindings::current_bound_target;
use crate::game::effects::{
    EffectProgress, PendingInstruction, completed, effect_error, invalid_state, pending_effect,
};
use crate::game::events::EventId;
use crate::game::scheduler::{self, StackEntry, Step};
use crate::game::state::{ObjectRef, SeatId, State};
use crate::game::wire::{ChoiceSlot, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

const SLOT_PREFIX: &str = "attack_token_";

fn slot_id(ordinal: usize) -> String {
    format!("{SLOT_PREFIX}{ordinal}")
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", tag = "kind")]
enum PreparedEntry {
    /// Enters the battlefield legally without a combat assignment (CR 506.3).
    NonAttacking,
    /// Exactly one legal destination; committed without emitting a choice slot.
    Forced { aim: AttackRecipient },
    /// Two or more legal destinations; resolved via the matching `PreparedTokenSlot`.
    Choice,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct PreparedTokenSlot {
    ordinal: usize,
    candidates: Vec<AttackRecipient>,
}

/// Sealed, serializable continuation for `Operation::ChooseAttackingTokenDestinations`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(in crate::game::effects) struct AttackingTokenRequest {
    actor: SeatId,
    combat_epoch: EventId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    copy_target: Option<ObjectRef>,
    count_per_group: u32,
    total_tokens: usize,
    tapped: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    cleanup: Option<TokenCleanup>,
    destination_scope: AttackDestinationScope,
    entries: Vec<PreparedEntry>,
    slots: Vec<PreparedTokenSlot>,
}

struct AttackingTokenSpec<'a> {
    source: &'a AttackingTokenSource,
    amount: &'a AmountExpr,
    tapped: bool,
    cleanup: Option<TokenCleanup>,
    destination_scope: AttackDestinationScope,
}

enum PlanOutcome {
    Skip,
    Ready(AttackingTokenRequest),
    Pending(AttackingTokenRequest),
}

fn is_supported_scope(scope: AttackDestinationScope) -> bool {
    matches!(
        scope,
        AttackDestinationScope::ChooseAnyDefender
            | AttackDestinationScope::EachOpponentPlayer
            | AttackDestinationScope::EachOpponentOrTheirPlaneswalker
    )
}

fn validate_supported_contract<'a>(
    catalog: &Catalog,
    operation: &'a Operation,
) -> Result<AttackingTokenSpec<'a>, Error> {
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "choose_attacking_token_destinations requires catalog schema v6 or newer",
        ));
    }
    let Operation::ChooseAttackingTokenDestinations {
        source,
        amount,
        tapped,
        cleanup,
        destination_scope,
        declared_defender_token,
        other_attacker_token_result,
    } = operation
    else {
        return Err(invalid_state(
            "attacking token continuation lost its authored operation",
        ));
    };
    if *declared_defender_token || *other_attacker_token_result {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "unsupported attacking token declaration flags",
        ));
    }
    if !is_supported_scope(*destination_scope) {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "ambiguous legacy attacking token destination scope is denied pending re-projection",
        ));
    }
    super::validate_creation_flags(catalog, *tapped, true,
        cleanup.filter(|kind| *kind != TokenCleanup::SacrificeCreatedGroupAtEndStep))?;
    Ok(AttackingTokenSpec {
        source,
        amount,
        tapped: *tapped,
        cleanup: *cleanup,
        destination_scope: *destination_scope,
    })
}

fn can_token_def_attack(
    card_types: &[CardType],
    additional_type: Option<CardType>,
    exception: Option<&TokenCopyException>,
) -> bool {
    let is_creature = card_types.contains(&CardType::Creature)
        || additional_type == Some(CardType::Creature)
        || exception.is_some_and(|e| e.add_card_types.contains(&CardType::Creature));
    let is_battle = card_types.contains(&CardType::Battle)
        || additional_type == Some(CardType::Battle)
        || exception.is_some_and(|e| e.add_card_types.contains(&CardType::Battle));
    is_creature && !is_battle
}

fn copy_plan_can_attack(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    plan: &super::CopyPlan,
) -> Result<bool, Error> {
    let (card_types, additional_type, exception) = match plan {
        super::CopyPlan::BattlefieldPermanent {
            source,
            additional_type,
            exception,
        } => {
            let card = state
                .object(*source)
                .map_err(|error| effect_error(entry, error))?;
            let Some(def) = catalog.card(&card.definition) else {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    format!(
                        "missing definition {} for attacking token copy",
                        card.definition
                    ),
                ));
            };
            (&def.card_types, *additional_type, exception.as_ref())
        }
        super::CopyPlan::GraveyardCopiedForm(form) => {
            let Some(def) = catalog.card(&form.definition) else {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    format!(
                        "missing definition {} for attacking token copy",
                        form.definition
                    ),
                ));
            };
            (&def.card_types, form.additional_type, form.exception.as_ref())
        }
    };
    Ok(can_token_def_attack(card_types, additional_type, exception))
}

fn filter_group_candidates(
    all_candidates: &[AttackRecipient],
    scope: AttackDestinationScope,
    group_opponent: Option<SeatId>,
) -> Vec<AttackRecipient> {
    match (scope, group_opponent) {
        (AttackDestinationScope::ChooseAnyDefender, None) => all_candidates.to_vec(),
        (AttackDestinationScope::EachOpponentPlayer, Some(opponent)) => all_candidates
            .iter()
            .copied()
            .filter(|aim| matches!(aim, AttackRecipient::Player(seat) if *seat == opponent))
            .collect(),
        (AttackDestinationScope::EachOpponentOrTheirPlaneswalker, Some(opponent)) => {
            all_candidates
                .iter()
                .copied()
                .filter(|aim| match aim {
                    AttackRecipient::Player(seat) => *seat == opponent,
                    AttackRecipient::Object(object) => {
                        object.defending_player == opponent
                            && object.permanent.kind == AttackedPermanentKind::Planeswalker
                    }
                })
                .collect()
        }
        _ => Vec::new(),
    }
}

fn prepare_plan(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
) -> Result<PlanOutcome, Error> {
    if !entry.targets_checked {
        return Err(invalid_state(
            "attacking token choice has not passed resolution preflight",
        ));
    }
    let spec = validate_supported_contract(catalog, operation)?;
    let actor = entry.object.controller;
    let (copy_target, created_can_attack) = match spec.source {
        AttackingTokenSource::Fixed { token } => {
            let token_def = super::require_token(catalog, token)?;
            (None, can_token_def_attack(&token_def.card_types, None, None))
        }
        AttackingTokenSource::CopyOf {
            target,
            copy_exception,
        } => {
            let (resolved_exception, _) =
                super::resolve_copy_exception_and_keywords(copy_exception.as_ref(), &[], None)?;
            let Some(bound) = current_bound_target(state, entry, usize::from(*target))? else {
                return Ok(PlanOutcome::Skip);
            };
            let Target::Object { object: target_obj } = bound else {
                return Err(invalid_state(
                    "attacking token copy target must be a permanent object",
                ));
            };
            let plan = super::plan_token_copy(
                state,
                catalog,
                entry,
                target_obj,
                CopySpecOrigin::Target,
                resolved_exception,
            )?;
            let can_attack = copy_plan_can_attack(state, catalog, entry, &plan)?;
            (Some(target_obj), can_attack)
        }
    };
    let count_per_group = magnitude_with_source_counter_lki(state, catalog, entry, spec.amount)?;
    let count_per_group = match (spec.source, spec.cleanup) {
        (AttackingTokenSource::Fixed { token }, Some(TokenCleanup::SacrificeCreatedGroupAtEndStep)) =>
            super::resolve_grouped_attack_token_count(state, catalog, entry, token, count_per_group)?,
        _ => count_per_group,
    };
    if count_per_group == 0 {
        return Ok(PlanOutcome::Skip);
    }
    let Some(combat_epoch) = combat::beginning_combat_receipt(state) else {
        return Err(invalid_state(
            "attacking token creation requires an active combat",
        ));
    };
    if !matches!(
        scheduler::turn(state).step,
        Step::BeginningCombat
            | Step::DeclareAttackers
            | Step::DeclareBlockers
            | Step::CombatDamage
            | Step::EndCombat
    ) {
        return Err(invalid_state(
            "attacking token creation requires an active combat step",
        ));
    }
    let groups: Vec<Option<SeatId>> = match spec.destination_scope {
        AttackDestinationScope::ChooseAnyDefender => vec![None],
        AttackDestinationScope::EachOpponentPlayer
        | AttackDestinationScope::EachOpponentOrTheirPlaneswalker => {
            scheduler::apnap_order(state)
                .into_iter()
                .filter(|&seat| {
                    seat != actor && state.player(seat).is_ok_and(|player| player.in_game)
                })
                .map(Some)
                .collect()
        }
        AttackDestinationScope::AnyOpponentOrPlaneswalker
        | AttackDestinationScope::OpponentPlayer
        | AttackDestinationScope::OpponentPlayerOrPlaneswalker => {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "ambiguous legacy attacking token destination scope is denied pending re-projection",
            ));
        }
    };
    if groups.is_empty() {
        return Ok(PlanOutcome::Skip);
    }
    let total_tokens = usize::try_from(count_per_group)
        .ok()
        .and_then(|count| count.checked_mul(groups.len()))
        .ok_or_else(|| invalid_state("attacking token count overflow"))?;
    let can_attack = created_can_attack && state.active_player() == actor;
    let all_candidates = if can_attack {
        combat::attacking_entry_candidates(state, catalog, actor)
            .map_err(|error| effect_error(entry, error))?
    } else {
        Vec::new()
    };
    let mut entries = Vec::with_capacity(total_tokens);
    let mut slots = Vec::new();
    for group_opponent in groups {
        let group_candidates = if can_attack {
            filter_group_candidates(&all_candidates, spec.destination_scope, group_opponent)
        } else {
            Vec::new()
        };
        for _ in 0..count_per_group {
            let ordinal = entries.len();
            match group_candidates.as_slice() {
                [] => entries.push(PreparedEntry::NonAttacking),
                [only] => entries.push(PreparedEntry::Forced { aim: *only }),
                [_, _, ..] => {
                    entries.push(PreparedEntry::Choice);
                    slots.push(PreparedTokenSlot {
                        ordinal,
                        candidates: group_candidates.clone(),
                    });
                }
            }
        }
    }
    let request = AttackingTokenRequest {
        actor,
        combat_epoch,
        copy_target,
        count_per_group,
        total_tokens,
        tapped: spec.tapped,
        cleanup: spec.cleanup,
        destination_scope: spec.destination_scope,
        entries,
        slots,
    };
    if request.slots.is_empty() {
        Ok(PlanOutcome::Ready(request))
    } else {
        Ok(PlanOutcome::Pending(request))
    }
}

pub(in crate::game::effects) fn begin(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
) -> Result<EffectProgress, Error> {
    match prepare_plan(state, catalog, entry, operation)? {
        PlanOutcome::Skip => Ok(completed(false)),
        PlanOutcome::Ready(request) => {
            let spec = validate_supported_contract(catalog, operation)?;
            let aims = request.resolve_ready_aims()?;
            let created = super::create_attacking_tokens_with_aims(
                state,
                catalog,
                entry,
                request.actor,
                spec.source,
                request.copy_target,
                request.combat_epoch,
                &aims,
                request.tapped,
                request.cleanup,
            )?;
            Ok(completed(!created.is_empty()))
        }
        PlanOutcome::Pending(request) => Ok(pending_effect(
            entry,
            PendingInstruction::ChooseAttackingTokenDestinations { request },
        )),
    }
}

impl AttackingTokenRequest {
    pub(in crate::game::effects) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(in crate::game::effects) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
    ) -> Result<(), Error> {
        let rederived = match prepare_plan(state, catalog, entry, operation)? {
            PlanOutcome::Pending(request) => request,
            PlanOutcome::Ready(_) | PlanOutcome::Skip => {
                return Err(invalid_state(
                    "attacking token offer no longer matches current combat state",
                ));
            }
        };
        if &rederived != self {
            return Err(invalid_state(
                "attacking token offer differs from its current occurrence",
            ));
        }
        Ok(())
    }

    pub(in crate::game::effects) fn choice_slots(&self) -> Vec<ChoiceSlot> {
        self.slots
            .iter()
            .map(|slot| ChoiceSlot {
                id: slot_id(slot.ordinal),
                min: 1,
                max: 1,
                options: combat::attack_choice_values(&slot.candidates),
            })
            .collect()
    }

    fn resolve_ready_aims(&self) -> Result<Vec<Option<AttackRecipient>>, Error> {
        if !self.slots.is_empty() {
            return Err(invalid_state(
                "cannot auto-commit attacking tokens while choice slots remain",
            ));
        }
        let mut aims = Vec::with_capacity(self.total_tokens);
        for entry_kind in &self.entries {
            match *entry_kind {
                PreparedEntry::NonAttacking => aims.push(None),
                PreparedEntry::Forced { aim } => aims.push(Some(aim)),
                PreparedEntry::Choice => {
                    return Err(invalid_state(
                        "attacking token choice entry lacks a corresponding slot",
                    ));
                }
            }
        }
        Ok(aims)
    }

    fn resolve_aims_from_selection(
        &self,
        selection: &Selection,
    ) -> Result<Vec<Option<AttackRecipient>>, Error> {
        let invalid = |detail: &str| Error::new(ErrorCode::InvalidSelection, detail);
        let mut chosen = BTreeMap::<usize, AttackRecipient>::new();
        let mut seen_slots = BTreeSet::<&str>::new();
        let slots_by_id: BTreeMap<String, &PreparedTokenSlot> = self
            .slots
            .iter()
            .map(|slot| (slot_id(slot.ordinal), slot))
            .collect();
        for input in &selection.choices {
            if !seen_slots.insert(input.slot.as_str()) {
                return Err(invalid("repeated attacking token choice slot"));
            }
            let Some(&slot) = slots_by_id.get(input.slot.as_str()) else {
                return Err(invalid("unexpected attacking token choice slot"));
            };
            let [selected] = input.values.as_slice() else {
                return Err(invalid(
                    "each attacking token slot requires exactly one destination",
                ));
            };
            let offered = combat::attack_choice_values(&slot.candidates);
            let Some((aim, _)) = slot
                .candidates
                .iter()
                .copied()
                .zip(offered.iter())
                .find(|(_, value)| *value == selected)
            else {
                return Err(invalid(
                    "attacking token destination was not offered for this slot",
                ));
            };
            chosen.insert(slot.ordinal, aim);
        }
        if chosen.len() != self.slots.len() {
            return Err(invalid("missing required attacking token choice slot"));
        }
        let mut aims = Vec::with_capacity(self.total_tokens);
        for (ordinal, entry_kind) in self.entries.iter().enumerate() {
            match *entry_kind {
                PreparedEntry::NonAttacking => aims.push(None),
                PreparedEntry::Forced { aim } => aims.push(Some(aim)),
                PreparedEntry::Choice => {
                    let Some(&aim) = chosen.get(&ordinal) else {
                        return Err(invalid_state(
                            "resolved attacking token slot missing from choice map",
                        ));
                    };
                    aims.push(Some(aim));
                }
            }
        }
        if aims.len() != self.total_tokens {
            return Err(invalid_state(
                "attacking token aim vector cardinality mismatch",
            ));
        }
        Ok(aims)
    }

    pub(in crate::game::effects) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<bool, Error> {
        if actor != self.actor {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "attacking token reply actor does not match controller",
            ));
        }
        self.validate(state, catalog, entry, operation)?;
        let aims = self.resolve_aims_from_selection(selection)?;
        let spec = validate_supported_contract(catalog, operation)?;
        let created = super::create_attacking_tokens_with_aims(
            state,
            catalog,
            entry,
            self.actor,
            spec.source,
            self.copy_target,
            self.combat_epoch,
            &aims,
            self.tapped,
            self.cleanup,
        )?;
        Ok(!created.is_empty())
    }
}
