//! Executes one closed card instruction within the scheduler's transaction.

use super::actions;
use super::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use super::artifacts::library::LibraryInstruction;
use super::artifacts::quantity::{AmountExpr, ObjectRead, QueryReduction};
use super::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, ActivationResult, CardId, CardType, Catalog,
    ControllerRelation, CounterKind, Keyword, ObjectPredicate, Operation, RecipientRef, TargetRequirement,
};
use super::artifacts::instruction::{
    CopySpecOrigin, LinkedReturnDestination, StackCopySource, StackCopyTargetMode,
};
use super::layers;
use super::events::{
    self, DamageContinuation, DamageProgress, ZoneContinuation, ZoneProgress, ZoneProposal,
};
use super::scheduler::{self, StackEntry, StackKind, TriggerReceiptId};
use super::state::{ObjectRef, SeatId, StackId, State, Zone};
use super::wire::{ChoiceSlot, Error, ErrorCode, ErrorContext, Selection, Target};
use serde::{Deserialize, Serialize};

pub(crate) mod admission;
pub use admission::validate_ability_operations;
mod amounts;
mod batch;
mod bindings;
mod choose_mana;
mod choose_option;
mod conditional_counter;
mod controlled_attachment_set;
mod counter_followup;
mod cumulative_upkeep;
pub(crate) mod delayed;
mod delayed_schedule;
pub mod designations;
mod discard_hands;
mod draws;
mod echo;
mod exploit;
pub(crate) mod gain_control;
#[allow(unused_imports)]
pub(crate) use gain_control::{
    ControlEffect, eliminate_players_release, expire_end_of_turn_control,
    prune_stale_control_effects, synchronize_control_effects, validate_control_journal,
};
pub mod intrinsic;
mod library;
pub(crate) use library::AuthorizedLibraryPrompt;
pub(crate) mod linked_exile;
mod mana_op;
mod mode_body;
mod modifiers;
mod move_library;
mod normalized;
mod optional;
mod optional_payment;
mod path;
mod prevention;
mod private_selection;
mod proliferate;
mod search_named;
mod soulbond;
pub(crate) mod spell_names;
mod tap_state;
mod target_reveal;
pub(crate) mod tempt;
pub(crate) use private_selection::{AuthorizedPrivatePrompt, PrivateOperand};
pub use target_reveal::EffectResultReceipt;
pub(crate) use target_reveal::validate_previous_result;
mod tokens;
mod turn_result;
pub(crate) mod w8_attached_ops;
pub mod w9_battle_siege;
pub mod w9_cast_rules;
pub mod w9_copy_transform;
pub mod w9_counters_sets;
pub mod w9_dies_observer;
pub mod w9_goad_connive_manifest;
pub mod w9_hand_inspection;
pub mod w9_static_permissions;
pub(crate) use turn_result::{extra_turn_beneficiary, turn_skip_beneficiary};
mod zone_results;
pub(crate) use optional::OptionalAnswer;

#[cfg(test)]
mod library_tests;
#[cfg(test)]
mod ordered_tests;
#[cfg(test)]
mod private_selection_tests;
#[cfg(test)]
mod stateful_tests;
#[cfg(test)]
mod tests;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum InstructionOutcome {
    Applied,
    Skipped,
    Exhausted,
}

#[derive(Clone, Debug)]
pub enum EffectProgress {
    Complete(InstructionOutcome),
    CompleteWithReceipt {
        outcome: InstructionOutcome,
        receipt: EffectResultReceipt,
    },
    Pending(EffectDecision),
}

#[derive(Clone, Debug)]
pub struct EffectDecision {
    pub actor: SeatId,
    pub continuation: EffectContinuation,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EffectContinuation {
    frame: InstructionFrame,
    pending: PendingInstruction,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    branch: Option<optional::OptionalBranch>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    instruction_path: Option<InstructionPath>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    approved: Option<ApprovedOptional>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct ApprovedOptional {
    parent: InstructionPath,
    grant: scheduler::NativeDecisionReceipt,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct InstructionFrame {
    stack: StackId,
    card: CardId,
    ability: Option<AbilityId>,
    controller: SeatId,
    source: Option<ObjectRef>,
    instruction: usize,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    mode: Option<super::artifacts::cost::ModeId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    declared_modes: Vec<super::artifacts::cost::ModeId>,
    targets: Vec<Target>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    occurrence: Option<TriggerReceiptId>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
enum PendingInstruction {
    Damage {
        continuation: DamageContinuation,
    },
    Zone {
        continuation: ZoneContinuation,
    },
    Optional {
        request: optional::OptionalRequest,
    },
    Library {
        request: library::LibraryRequest,
    },
    Private {
        request: private_selection::PrivateChoice,
    },
    PrivateMove {
        request: private_selection::PrivateMove,
    },
    Apnap {
        request: private_selection::ApnapChoice,
    },
    ApnapMove {
        request: private_selection::ApnapMove,
    },
    Draw {
        request: draws::DrawHold,
    },
    RevealedAura {
        receipt: events::LibraryRevealReceipt,
        choice: crate::game::attachments::AuraEntryChoice,
    },
    RevealedEntry {
        receipt: events::LibraryRevealReceipt,
        continuation: ZoneContinuation,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        attachment: Option<target_reveal::AuraHost>,
    },
    Echo {
        request: actions::ResolutionManaRequest,
    },
    CounterPayment {
        request: actions::ResolutionManaRequest,
    },
    OptionalMana {
        request: optional::OptionalManaRequest,
    },
    Soulbond {
        request: soulbond::SoulbondRequest,
    },
    ControlledAttachmentSet {
        request: controlled_attachment_set::ControlledAttachmentChoice,
    },
    MadnessCast {
        exiled_object: ObjectRef,
        path: InstructionPath,
    },
    ChooseMana {
        request: choose_mana::ChooseManaRequest,
    },
    ChooseOption {
        request: choose_option::ChooseOptionRequest,
    },
    DiscardHandsMove {
        request: discard_hands::DiscardHandsMove,
    },
    Exploit {
        request: exploit::ExploitRequest,
    },
    ExploitZone {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        source: Option<ObjectRef>,
        sacrificed: ObjectRef,
        controller: SeatId,
        continuation: ZoneContinuation,
    },
    OptionalPayment {
        request: optional_payment::OptionalPaymentRequest,
    },
    Proliferate {
        request: proliferate::ProliferateChoice,
    },
    SearchNamed {
        request: search_named::SearchNamedRequest,
    },
    CumulativeUpkeep {
        request: actions::ResolutionManaRequest,
    },
    RingBearerChoice {
        request: tempt::RingBearerRequest,
    },
    EffectMana,
}

impl PendingInstruction {
    fn owned_path(&self) -> Option<&InstructionPath> {
        match self {
            Self::Library { request } => Some(request.path()),
            Self::Private { request } => Some(request.path()),
            Self::PrivateMove { request } => Some(request.path()),
            Self::Apnap { request } => Some(request.path()),
            Self::ApnapMove { request } => Some(request.path()),
            Self::OptionalMana { request } => Some(request.path()),
            Self::ChooseOption { request } => Some(request.path()),
            Self::DiscardHandsMove { request } => Some(request.path()),
            Self::OptionalPayment { request } => Some(request.path()),
            Self::SearchNamed { request } => Some(request.path()),
            Self::MadnessCast { path, .. } => Some(path),
            _ => None,
        }
    }
}

impl From<&StackEntry> for InstructionFrame {
    fn from(entry: &StackEntry) -> Self {
        Self {
            stack: entry.id,
            card: entry.object.program.card.clone(),
            ability: entry.object.program.ability.clone(),
            controller: entry.object.controller,
            source: entry.object.source,
            instruction: entry.instruction,
            mode: entry
                .paid_cost
                .as_ref()
                .and_then(|receipt| receipt.declaration.mode),
            declared_modes: declared_mode_roster(entry).to_vec(),
            targets: entry.object.targets.clone(),
            occurrence: entry.trigger_occurrence,
        }
    }
}

impl InstructionFrame {
    fn matches_entry(&self, entry: &StackEntry) -> bool {
        self.stack == entry.id
            && self.card == entry.object.program.card
            && self.ability == entry.object.program.ability
            && self.controller == entry.object.controller
            && self.source == entry.object.source
            && self.instruction == entry.instruction
            && self.mode
                == entry
                    .paid_cost
                    .as_ref()
                    .and_then(|receipt| receipt.declaration.mode)
            && self.declared_modes == declared_mode_roster(entry)
            && self.targets == entry.object.targets
            && self.occurrence == entry.trigger_occurrence
    }
}

impl EffectContinuation {
    pub fn optional_effect_body<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Option<&'a [Operation]> {
        let PendingInstruction::Optional { request } = &self.pending else {
            return None;
        };
        if self.branch.is_some() || !self.frame.matches_entry(entry) {
            return None;
        }
        let parent = if let Some(path) = &self.instruction_path {
            let Operation::OptionalControlled { optional } =
                path::operation_at(catalog, entry, path).ok()?
            else {
                return None;
            };
            optional
        } else {
            optional_parent(catalog, entry).ok()?
        };
        request.validate(entry, parent).ok()?;
        Some(&parent.body)
    }
    pub fn choice_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        Ok(vec![match &self.pending {
            PendingInstruction::Damage { continuation } => {
                scheduler::damage_replacement_slot(continuation.choice())
            }
            PendingInstruction::Zone { continuation }
            | PendingInstruction::RevealedEntry { continuation, .. } => {
                scheduler::zone_choice_slot(continuation.choice())?
            }
            PendingInstruction::PrivateMove { request } => {
                scheduler::zone_choice_slot(request.choice())?
            }
            PendingInstruction::ApnapMove { request } => {
                scheduler::zone_choice_slot(request.choice())?
            }
            PendingInstruction::Draw { request } => scheduler::zone_choice_slot(request.choice())?,
            PendingInstruction::Private { request } => request.slot(state, catalog, entry)?,
            PendingInstruction::Apnap { request } => request.slot(state, catalog, entry)?,
            PendingInstruction::RevealedAura { choice, .. } => target_reveal::aura_slot(choice),
            PendingInstruction::Soulbond { request } => {
                request.validate(state, catalog, entry)?;
                request.slot()
            }
            PendingInstruction::Echo { request }
            | PendingInstruction::CounterPayment { request }
            | PendingInstruction::CumulativeUpkeep { request } => {
                return actions::resolution_mana_slots(state, catalog, request);
            }
            PendingInstruction::OptionalMana { request } => {
                request.validate_operation(state, catalog, entry)?;
                return actions::resolution_mana_slots(state, catalog, request.mana_request());
            }
            PendingInstruction::OptionalPayment { request } => {
                let Operation::OfferOptionalPayment { payer, cost, .. } =
                    path::operation_at(catalog, entry, request.path())?
                else {
                    return Err(invalid_state(
                        "optional payment continuation lost its authored parent",
                    ));
                };
                return request.slots(state, catalog, entry, payer, cost);
            }
            PendingInstruction::ChooseMana { request } => request.slot()?,
            PendingInstruction::ChooseOption { request } => request.slot(state, catalog, entry)?,
            PendingInstruction::DiscardHandsMove { request } => {
                scheduler::zone_choice_slot(request.choice())?
            }
            PendingInstruction::Exploit { request } => {
                request.validate(state, catalog, entry)?;
                request.slot()
            }
            PendingInstruction::ExploitZone { continuation, .. } => {
                scheduler::zone_choice_slot(continuation.choice())?
            }
            PendingInstruction::Proliferate { request } => request.slot(state, entry)?,
            PendingInstruction::SearchNamed { request } => request.slot(state, catalog, entry)?,
            PendingInstruction::RingBearerChoice { request } => {
                request.validate(state, catalog, entry.object.controller)?;
                request.slot()
            }
            PendingInstruction::ControlledAttachmentSet { request } => request.slot(state, catalog, entry)?,
            PendingInstruction::MadnessCast { .. } => madness_cast_slot(),
            PendingInstruction::EffectMana => effect_mana_slot(),
            PendingInstruction::Optional { .. } => scheduler::optional_effect_slot(),
            PendingInstruction::Library { request } => return request.slots(state, catalog, entry),
        }])
    }

    pub(crate) fn authorized_library_prompt<'a>(
        &'a self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<Option<AuthorizedLibraryPrompt<'a>>, Error> {
        if !self.frame.matches_entry(entry) {
            return Err(invalid_state(
                "library inspection no longer belongs to the active frame",
            ));
        }
        match &self.pending {
            PendingInstruction::Library { request } => request
                .authorized_prompt(state, catalog, entry, viewer)
                .map(Some),
            _ => Ok(None),
        }
    }

    pub(crate) fn authorized_private_prompt(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<Option<AuthorizedPrivatePrompt>, Error> {
        if !self.frame.matches_entry(entry) {
            return Err(invalid_state(
                "private inspection no longer belongs to the active frame",
            ));
        }
        match &self.pending {
            PendingInstruction::Private { request } => {
                request.prompt(state, catalog, entry, viewer).map(Some)
            }
            _ => Ok(None),
        }
    }

    pub(crate) fn held_zone_choice(&self) -> Option<&events::ZoneChoice> {
        match &self.pending {
            PendingInstruction::Zone { continuation }
            | PendingInstruction::RevealedEntry { continuation, .. }
            | PendingInstruction::ExploitZone { continuation, .. } => Some(continuation.choice()),
            PendingInstruction::PrivateMove { request } => Some(request.choice()),
            PendingInstruction::ApnapMove { request } => Some(request.choice()),
            PendingInstruction::DiscardHandsMove { request } => Some(request.choice()),
            PendingInstruction::Draw { request } => Some(request.choice()),
            _ => None,
        }
    }

    pub(crate) fn resolution_mana_request(&self) -> Option<&actions::ResolutionManaRequest> {
        match &self.pending {
            PendingInstruction::Echo { request }
            | PendingInstruction::CounterPayment { request }
            | PendingInstruction::CumulativeUpkeep { request } => Some(request),
            PendingInstruction::OptionalMana { request } => Some(request.mana_request()),
            _ => None,
        }
    }

    pub fn actor(&self) -> SeatId {
        match &self.pending {
            PendingInstruction::Damage { continuation } => continuation.choice().actor,
            PendingInstruction::Zone { continuation }
            | PendingInstruction::RevealedEntry { continuation, .. }
            | PendingInstruction::ExploitZone { continuation, .. } => continuation.choice().actor,
            PendingInstruction::Private { request } => request.actor(),
            PendingInstruction::PrivateMove { request } => request.choice().actor,
            PendingInstruction::Apnap { request } => request.actor(),
            PendingInstruction::ApnapMove { request } => request.actor(),
            PendingInstruction::DiscardHandsMove { request } => request.actor(),
            PendingInstruction::Draw { request } => request.choice().actor,
            PendingInstruction::Echo { request }
            | PendingInstruction::CounterPayment { request }
            | PendingInstruction::CumulativeUpkeep { request } => request.payer,
            PendingInstruction::OptionalMana { request } => request.actor(),
            PendingInstruction::OptionalPayment { request } => request.actor(),
            PendingInstruction::ChooseMana { request } => request.actor(),
            PendingInstruction::ChooseOption { request } => request.actor(),
            PendingInstruction::Exploit { request } => request.actor(),
            PendingInstruction::Proliferate { request } => request.actor(),
            PendingInstruction::SearchNamed { request } => request.actor(),
            PendingInstruction::RingBearerChoice { request } => request.actor(),
            PendingInstruction::MadnessCast { .. } => self.frame.controller,
            PendingInstruction::EffectMana => self.frame.controller,
            PendingInstruction::Soulbond { request } => request.actor(),
            PendingInstruction::ControlledAttachmentSet { request } => request.actor(),
            PendingInstruction::RevealedAura { choice, .. } => choice.controller,
            PendingInstruction::Optional { request } => request.actor(),
            PendingInstruction::Library { request } => request.actor(),
        }
    }
}

fn invalid_state(error: impl std::fmt::Display) -> Error {
    Error::new(ErrorCode::InvalidState, error.to_string())
}

fn invalid_artifact(detail: impl Into<String>) -> Error {
    Error::new(ErrorCode::InvalidArtifact, detail)
}

fn effect_error(entry: &StackEntry, error: impl Into<Error>) -> Error {
    error.into().with_context(ErrorContext {
        source: entry.object.source,
        ability: entry.object.program.ability.clone(),
        controller: Some(entry.object.controller),
        ..ErrorContext::default()
    })
}

fn stack_activation(kind: &AbilityKind) -> bool {
    matches!(
        kind,
        AbilityKind::Activated { activation } | AbilityKind::GrantedEquip { activation }
            if activation.result == ActivationResult::Stack
    )
}

pub fn uses_trigger_context(ability: &AbilityDefinition) -> bool {
    ability.instructions.iter().any(|instruction| {
        matches!(instruction, Operation::DamageTo { .. })
            || matches!(ability.kind, AbilityKind::Triggered { .. })
                && instruction.uses_damage_source()
    })
}

/// Current public subjects of fixed, untargeted destruction on a publicly
/// presented stack entry. The rules-owner selection also drives resolution.
pub(crate) fn public_group_destruction(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<ObjectRef>, Error> {
    let Some(ability) = resolution_ability(catalog, entry)? else {
        return Ok(Vec::new());
    };
    let mut affected = Vec::new();
    let parts = checked_mode_parts(ability, entry)?;
    for part in parts {
        for operation in part.instructions {
            if let Operation::DestructionBatch { batch } = operation
                && matches!(batch.recipients, RecipientRef::Battlefield { .. })
            {
                affected.extend(
                    batch::destruction_proposals(state, catalog, entry, batch)?
                        .into_iter()
                        .map(|proposal| proposal.object),
                );
            }
        }
    }
    affected.sort_unstable();
    affected.dedup();
    Ok(affected)
}

fn resolution_ability<'a>(
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<Option<&'a AbilityDefinition>, Error> {
    let program = &entry.object.program;
    let card = catalog.card(&program.card).ok_or_else(|| {
        invalid_state(format!(
            "resolving card {} is absent from the catalog",
            program.card
        ))
    })?;
    let Some(ability_id) = &program.ability else {
        if !matches!(entry.object.kind, StackKind::Spell) || card.spell_ability().is_some() {
            return Err(invalid_state("resolving entry has no required ability ID"));
        }
        return Ok(None);
    };
    let ability = card
        .abilities
        .iter()
        .find(|ability| &ability.id == ability_id)
        .ok_or_else(|| {
            invalid_state(format!(
                "resolving ability {ability_id} does not belong to card {}",
                card.id
            ))
        })?;
    if matches!(&ability.kind, AbilityKind::GrantedEquip { .. }) && catalog.schema_version() < 6 {
        return Err(invalid_state(
            "granted Equip ability requires artifact schema 6",
        ));
    }
    if !matches!(
        (&entry.object.kind, &ability.kind),
        (
            StackKind::Spell,
            AbilityKind::Spell | AbilityKind::OverloadedSpell { .. }
        ) | (StackKind::TriggeredAbility, AbilityKind::Triggered { .. })
    ) && !(entry.object.kind == StackKind::ActivatedAbility && stack_activation(&ability.kind))
    {
        return Err(invalid_state(format!(
            "stack entry cannot resolve ability {ability_id} of this kind"
        )));
    }
    let overloaded = entry.paid_cost.as_ref().is_some_and(|paid| {
        paid.declaration.cast_method == super::artifacts::cast_permissions::CastMethod::Overload
    });
    if overloaded != matches!(ability.kind, AbilityKind::OverloadedSpell { .. }) {
        return Err(invalid_state(
            "spell body contradicts its sealed Overload method",
        ));
    }
    Ok(Some(ability))
}

fn declared_mode_roster(entry: &StackEntry) -> &[super::artifacts::cost::ModeId] {
    if !entry.triggered_modes.is_empty() {
        &entry.triggered_modes
    } else {
        entry
            .paid_cost
            .as_ref()
            .map_or(&[], |paid| &paid.declaration.declared_modes)
    }
}

fn selected_modes(entry: &StackEntry) -> &[super::artifacts::cost::ModeId] {
    if !entry.triggered_modes.is_empty() {
        &entry.triggered_modes
    } else {
        entry
            .paid_cost
            .as_ref()
            .map_or(&[], |paid| paid.declaration.modes())
    }
}

fn checked_mode_parts<'a>(
    ability: &'a AbilityDefinition,
    entry: &StackEntry,
) -> Result<Vec<actions::BoundAbilityBody<'a>>, Error> {
    if !entry.triggered_modes.is_empty()
        && entry
            .paid_cost
            .as_ref()
            .is_some_and(|paid| !paid.declaration.modes().is_empty())
    {
        return Err(invalid_state(
            "stack carries both triggered and paid modal choices",
        ));
    }
    actions::bound_mode_parts(ability, selected_modes(entry))
}

fn target_bindings<'a>(
    ability: Option<&'a AbilityDefinition>,
    entry: &StackEntry,
) -> Result<Vec<&'a TargetRequirement>, Error> {
    let mut requirements = Vec::new();
    if let Some(ability) = ability {
        let parts = checked_mode_parts(ability, entry)?;
        let declared = entry
            .paid_cost
            .as_ref()
            .map_or(entry.triggered_target_groups.as_slice(), |paid| {
                paid.declaration.target_groups.as_slice()
            });
        for part in parts {
            requirements.extend(part.targets.iter());
            for group in part.target_groups {
                let actual = actions::bound_group(declared, &entry.object.targets, group.id)?;
                requirements.extend(std::iter::repeat_n(&group.requirement, actual.len()));
            }
        }
    }
    if entry.object.targets.len() != requirements.len() {
        return Err(invalid_state(
            "resolving entry lost its announced target slots",
        ));
    }
    Ok(requirements)
}

/// Trusted replay diagnostics can count the legal domain of the actual top
/// frame without exposing targets or choosing an action.
pub fn resolution_target_count(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    index: usize,
) -> Result<usize, Error> {
    if scheduler::stack(state).last() != Some(entry) {
        return Err(invalid_state(
            "target count does not name the current stack frame",
        ));
    }
    let ability = resolution_ability(catalog, entry)?;
    let requirements = target_bindings(ability, entry)?;
    let requirement = requirements
        .get(index)
        .ok_or_else(|| invalid_state("target count names an undeclared occurrence"))?;
    actions::count_legal_targets(state, catalog, bindings::target_context(entry), requirement)
}

/// Check all announced targets once, before the first instruction may mutate state.
pub fn validate_resolution_targets(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    let ability = resolution_ability(catalog, entry)?;
    let requirements = target_bindings(ability, entry)?;
    if requirements.is_empty() {
        return Ok(true);
    }
    let context = bindings::target_context(entry);
    for (requirement, target) in requirements.into_iter().zip(&entry.object.targets) {
        if actions::target_is_legal(state, catalog, context, requirement, target)? {
            return Ok(true);
        }
    }
    Ok(false)
}

fn current_instruction<'a>(
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<Option<mode_body::AdmittedInstruction<'a>>, Error> {
    let Some(ability) = resolution_ability(catalog, entry)? else {
        target_bindings(None, entry)?;
        if entry.instruction == 0 {
            return Ok(None);
        }
        return Err(invalid_state("entry has no authored instruction"));
    };
    if selected_modes(entry).len() <= 1 && entry.triggered_modes.is_empty() {
        let body = actions::bound_ability_body(ability, entry.paid_cost.as_ref())?;
        if ability.target_groups.is_empty() && body.targets.len() != entry.object.targets.len() {
            return Err(invalid_state(
                "resolving entry lost its announced target slots",
            ));
        }
        return mode_body::at(
            &[mode_body::AdmittedModeBody {
                mode: body.mode,
                instructions: body.instructions,
            }],
            entry.instruction,
        );
    }
    let program = checked_mode_parts(ability, entry)?;
    let bodies = program
        .iter()
        .map(|part| mode_body::AdmittedModeBody {
            mode: part.mode,
            instructions: part.instructions,
        })
        .collect::<Vec<_>>();
    mode_body::at(&bodies, entry.instruction)
}

fn next_operation<'a>(
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<Option<&'a Operation>, Error> {
    Ok(current_instruction(catalog, entry)?.map(|current| current.operation))
}

fn object_operand(target: Option<Target>) -> Result<ObjectRef, Error> {
    match target {
        Some(Target::Object { object }) => Ok(object),
        _ => Err(invalid_state(
            "operation needs an announced object incarnation",
        )),
    }
}

pub(crate) fn cause(entry: &StackEntry) -> Option<events::EventId> {
    entry
        .trigger_occurrence
        .map(|receipt| receipt.discovery.unwrap_or(receipt.cause))
        .or(entry.action_announcement)
}

fn finish_damage(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    progress: DamageProgress,
) -> Result<EffectProgress, Error> {
    match progress {
        DamageProgress::Complete(draft) => {
            events::commit_damage_with_catalog_cause(state, catalog, draft, cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            Ok(EffectProgress::Complete(InstructionOutcome::Applied))
        }
        DamageProgress::Awaiting(continuation) => Ok(pending_effect(
            entry,
            PendingInstruction::Damage { continuation },
        )),
    }
}

fn pending_effect(entry: &StackEntry, pending: PendingInstruction) -> EffectProgress {
    let effect = EffectContinuation {
        frame: entry.into(),
        pending,
        branch: None,
        instruction_path: None,
        approved: None,
    };
    EffectProgress::Pending(EffectDecision {
        actor: effect.actor(),
        continuation: effect,
    })
}

fn publish_draws_to(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    amount: u32,
) -> Result<(), Error> {
    for _ in 0..amount {
        if state
            .draw(actor, 1)
            .map_err(|error| effect_error(entry, error))?
            .is_empty()
        {
            break;
        }
        events::publish_committed_draw(state, catalog, actor, events::DrawMode::DuringPlay)
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(())
}

fn movement_proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    target: Option<Target>,
) -> Result<Vec<ZoneProposal>, Error> {
    if let Operation::MovePublicZoneSet { selection } = operation {
        return zone_results::public_moves(state, catalog, entry, selection);
    }
    if let Operation::LinkedExileSetup { lifetime, subject } = operation {
        return linked_exile::linked_exile_setup_proposals(
            state, catalog, entry, *lifetime, subject,
        );
    }
    if let Operation::ExileTargets { targets } = operation {
        let mut seen = std::collections::BTreeSet::new();
        let mut proposals = Vec::with_capacity(targets.len());
        for &slot in targets {
            let Some(bound) = bindings::current_bound_target(state, entry, usize::from(slot))?
            else {
                continue;
            };
            let subject = object_operand(Some(bound))?;
            if !seen.insert(subject) {
                return Err(invalid_state(
                    "multi-target exile repeats an object incarnation",
                ));
            }
            let proposal = ZoneProposal::for_object(state, subject, Zone::Exile, None)
                .map_err(|error| effect_error(entry, error))?;
            proposals.push(proposal);
        }
        return Ok(proposals);
    }
    if let Operation::ReanimateTargets { targets, .. } = operation {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "multi-target reanimation requires artifact schema 6",
            ));
        }
        let mut seen = std::collections::BTreeSet::new();
        let mut proposals = Vec::with_capacity(targets.len());
        for &slot in targets {
            let Some(bound) = bindings::current_bound_target(state, entry, usize::from(slot))?
            else {
                continue;
            };
            let subject = object_operand(Some(bound))?;
            if !seen.insert(subject) {
                return Err(invalid_state(
                    "multi-target reanimation repeats an object incarnation",
                ));
            }
            let proposal = ZoneProposal::for_object(
                state,
                subject,
                Zone::Battlefield,
                Some(entry.object.controller),
            )
            .map_err(|error| effect_error(entry, error))?;
            if proposal.origin != Zone::Graveyard {
                return Err(invalid_state(
                    "multi-target reanimation lost its graveyard binding",
                ));
            }
            proposals.push(proposal);
        }
        return Ok(proposals);
    }
    if let Operation::ReturnLinkedExiled {
        lifetime,
        destination,
        tapped,
        ..
    } = operation
    {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "linked exile return requires artifact schema 6",
            ));
        }
        if *tapped && *destination == LinkedReturnDestination::Hand {
            return Err(invalid_artifact(
                "linked exile returned to hand cannot enter tapped",
            ));
        }
        let source = entry
            .object
            .source
            .ok_or_else(|| invalid_state("linked exile return lost its source incarnation"))?;
        let targets = state
            .linked_exile_return_targets_checked(source, *lifetime)
            .map_err(|error| effect_error(entry, error))?;
        return match destination {
            LinkedReturnDestination::BattlefieldOwner => targets
                .into_iter()
                .map(|(subject, owner)| {
                    ZoneProposal::for_object(state, subject, Zone::Battlefield, Some(owner))
                        .map_err(|error| effect_error(entry, error))
                })
                .collect(),
            LinkedReturnDestination::BattlefieldController => {
                if !state
                    .player(entry.object.controller)
                    .map_err(|error| effect_error(entry, error))?
                    .in_game
                {
                    return Ok(Vec::new());
                }
                targets
                    .into_iter()
                    .map(|(subject, _owner)| {
                        ZoneProposal::for_object(
                            state,
                            subject,
                            Zone::Battlefield,
                            Some(entry.object.controller),
                        )
                        .map_err(|error| effect_error(entry, error))
                    })
                    .collect()
            }
            LinkedReturnDestination::Hand => targets
                .into_iter()
                .map(|(subject, _owner)| {
                    ZoneProposal::for_object(state, subject, Zone::Hand, None)
                        .map_err(|error| effect_error(entry, error))
                })
                .collect(),
        };
    }
    if let Operation::DeathReturnWithCounter { entry_counter } = operation {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "death_return_with_counter requires artifact schema 6",
            ));
        }
        let Some(source) = entry.object.source else {
            return Ok(Vec::new());
        };
        let Some(receipt) = events::departure(state, source) else {
            return Ok(Vec::new());
        };
        if !receipt.left_battlefield_to_graveyard() {
            return Ok(Vec::new());
        }
        let Some(counters_before) = receipt.counters_before() else {
            return Err(invalid_state(
                "death_return_with_counter missing departure counter snapshot",
            ));
        };
        if counters_before
            .get(entry_counter.name())
            .copied()
            .unwrap_or(0)
            > 0
        {
            return Ok(Vec::new());
        }
        let Ok(card) = state.object(receipt.arrival) else {
            // Card moved, was exiled, or ceased to exist since dying (CR 400.7).
            return Ok(Vec::new());
        };
        if card.zone != Zone::Graveyard
            || card.kind.is_token()
            || !state
                .player(card.owner)
                .is_ok_and(|seat| seat.in_game)
        {
            return Ok(Vec::new());
        }
        let proposal = ZoneProposal::for_object(
            state,
            receipt.arrival,
            Zone::Battlefield,
            Some(card.owner),
        )
        .map_err(|error| effect_error(entry, error))?;
        return Ok(vec![proposal]);
    }
    let destination = match operation {
        Operation::ReturnToHand { .. } | Operation::ReturnSourceToHand => Zone::Hand,
        Operation::SacrificeSource => Zone::Graveyard,
        Operation::Exile { .. } => Zone::Exile,
        Operation::Reanimate { .. } | Operation::ReanimateSourceTapped => Zone::Battlefield,
        Operation::ShuffleTargetIntoOwnerLibrary { .. }
        | Operation::MoveToOwnerLibrary { .. } => Zone::Library,
        Operation::MoveSourceToOwnerZone { destination, .. } => *destination,
        _ => {
            return Err(invalid_state(
                "zone continuation does not match the active operation",
            ));
        }
    };
    let controller = (destination == Zone::Battlefield).then_some(entry.object.controller);
    let subject = if matches!(
        operation,
        Operation::ReanimateSourceTapped
            | Operation::SacrificeSource
            | Operation::ReturnSourceToHand
            | Operation::MoveSourceToOwnerZone { .. }
    ) {
        entry
            .object
            .source
            .ok_or_else(|| invalid_state("self zone move lost its announced source"))?
    } else {
        object_operand(target)?
    };
    let proposal = ZoneProposal::for_object(state, subject, destination, controller)
        .map_err(|error| effect_error(entry, error))?;
    if matches!(
        operation,
        Operation::Reanimate { .. } | Operation::ReanimateSourceTapped
    ) && (proposal.origin != Zone::Graveyard || proposal.owner != entry.object.controller)
    {
        return Err(invalid_state(
            "reanimation lost its original own graveyard binding",
        ));
    }
    Ok(vec![proposal])
}

fn ordinary_zone_options(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    proposals: &[ZoneProposal],
) -> Result<events::ZoneOptions, Error> {
    let entry_counters = match operation {
        Operation::Reanimate {
            target,
            entry_counter: Some(counter),
        } => {
            let Some(Target::Object { object }) = entry.object.targets.get(usize::from(*target))
            else {
                return Err(invalid_state(
                    "conditional entry counter lacks its authorized permanent",
                ));
            };
            vec![events::ConditionalEntryCounter {
                object: *object,
                kind: counter.kind,
                count: counter.count,
                required_type: counter.required_type,
            }]
        }
        Operation::ReanimateTargets {
            entry_counter: Some(counter),
            ..
        } => proposals
            .iter()
            .map(|proposal| events::ConditionalEntryCounter {
                object: proposal.object,
                kind: counter.kind,
                count: counter.count,
                required_type: counter.required_type,
            })
            .collect(),
        Operation::DeathReturnWithCounter { entry_counter } => {
            let required_type = entry
                .object
                .source
                .and_then(|source| events::departure(state, source))
                .and_then(|receipt| catalog.card(&receipt.before.definition))
                .and_then(|def| def.card_types.first().copied())
                .unwrap_or(CardType::Creature);
            proposals
                .iter()
                .map(|proposal| events::ConditionalEntryCounter {
                    object: proposal.object,
                    kind: *entry_counter,
                    count: 1,
                    required_type,
                })
                .collect()
        }
        _ => Vec::new(),
    };
    let enters_tapped = match operation {
        Operation::ReanimateSourceTapped => entry.object.source.into_iter().collect(),
        Operation::ReanimateTargets { tapped: true, .. }
        | Operation::ReturnLinkedExiled { tapped: true, .. } => {
            proposals.iter().map(|proposal| proposal.object).collect()
        }
        _ => Vec::new(),
    };
    let library_positions = match operation {
        Operation::MoveToOwnerLibrary { position, .. } => proposals
            .iter()
            .map(|proposal| events::LibraryPlacement {
                object: proposal.object,
                position: *position,
            })
            .collect(),
        Operation::MoveSourceToOwnerZone {
            destination: Zone::Library,
            position: Some(position),
        } => proposals
            .iter()
            .map(|proposal| events::LibraryPlacement {
                object: proposal.object,
                position: *position,
            })
            .collect(),
        _ => Vec::new(),
    };
    Ok(events::ZoneOptions {
        entry_counters,
        library_positions,
        cause: if catalog.schema_version() >= 5 {
            cause(entry)
        } else {
            None
        },
        enters_tapped,
        ..events::ZoneOptions::default()
    })
}

fn start_zone_change(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    target: Option<Target>,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    let proposals = movement_proposals(state, catalog, entry, operation, target)?;
    if proposals.is_empty() {
        if let Operation::ReturnLinkedExiled { lifetime, .. } = operation
            && let Some(source) = entry.object.source
        {
            let _ = state.drain_exile_links_for_source(source, *lifetime);
        }
        return Ok(EffectProgress::Complete(InstructionOutcome::Skipped));
    }
    let options = ordinary_zone_options(state, catalog, entry, operation, &proposals)?;
    let progress = events::prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    finish_zone_change(state, catalog, entry, Some(path), progress)
}

fn finish_zone_change(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: Option<&InstructionPath>,
    progress: ZoneProgress,
) -> Result<EffectProgress, Error> {
    match progress {
        ZoneProgress::Complete(draft) => {
            let demands = zone_results::departure_demands(catalog, entry, path)?;
            let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, demands)
                .map_err(|error| effect_error(entry, error))?;
            if let Some(path) = path {
                match path::operation_at(catalog, entry, path)? {
                    Operation::ShuffleTargetIntoOwnerLibrary { target } => {
                        let has_reveal_followup = path.children().is_empty()
                            && current_instruction(catalog, entry)?.is_some_and(|current| {
                                path.root()
                                    .checked_add(1)
                                    .and_then(|next| current.body.get(next))
                                    .is_some_and(|op| {
                                        matches!(
                                            op,
                                            Operation::RevealLibraryTopFor {
                                                recipient: RecipientRef::TargetOwner { slot },
                                            } if slot == target
                                        )
                                    })
                            });
                        if has_reveal_followup {
                            return Ok(EffectProgress::CompleteWithReceipt {
                                outcome: InstructionOutcome::Applied,
                                receipt: target_reveal::commit_target_shuffle(
                                    state, catalog, entry, path, &arrivals,
                                )?,
                            });
                        }
                        let Some(Target::Object { object }) =
                            entry.object.targets.get(usize::from(*target))
                        else {
                            return Err(invalid_state(
                                "library shuffle has no exact announced target",
                            ));
                        };
                        let [arrival] = arrivals.as_slice() else {
                            return Err(invalid_state(
                                "library shuffle expects one committed departure",
                            ));
                        };
                        if arrival.previous != *object || arrival.departure.object != *object {
                            return Err(invalid_state(
                                "library shuffle names a different committed departure",
                            ));
                        }
                        events::shuffle_library_for_effect(
                            state,
                            arrival.departure.owner,
                            Some(arrival.event),
                        )
                        .map_err(|error| effect_error(entry, error))?;
                        return Ok(completed(true));
                    }
                    Operation::ReturnLinkedExiled { lifetime, .. } => {
                        if let Some(source) = entry.object.source {
                            let _ = state.drain_exile_links_for_source(source, *lifetime);
                        }
                        return Ok(completed(!arrivals.is_empty()));
                    }
                    Operation::LinkedExileSetup { lifetime, .. } => {
                        let applied = linked_exile::commit_linked_exile_setup(
                            state, entry, *lifetime, &arrivals,
                        )?;
                        return Ok(completed(applied));
                    }
                    _ => {}
                }
            }
            Ok(EffectProgress::Complete(InstructionOutcome::Applied))
        }
        ZoneProgress::Awaiting(continuation) => Ok(pending_effect(
            entry,
            PendingInstruction::Zone { continuation },
        )),
    }
}

fn completed(applied: bool) -> EffectProgress {
    EffectProgress::Complete(if applied {
        InstructionOutcome::Applied
    } else {
        InstructionOutcome::Skipped
    })
}

pub(super) fn match_context(entry: &StackEntry) -> layers::MatchContext {
    layers::MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    }
}

fn commit_counter_legs(
    state: &mut State,
    entry: &StackEntry,
    legs: Vec<events::ResolvedCounterLeg>,
) -> Result<bool, Error> {
    if legs.is_empty() {
        return Ok(false);
    }
    let prepared = events::prepare_resolved_counters(state, legs)
        .map_err(|error| effect_error(entry, error))?;
    events::commit_counters(state, prepared).map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

fn place_counters(
    state: &mut State,
    entry: &StackEntry,
    subject: ObjectRef,
    kind: CounterKind,
    count: u32,
) -> Result<(), Error> {
    if count == 0 {
        return Ok(());
    }
    commit_counter_legs(
        state,
        entry,
        vec![events::ResolvedCounterLeg {
            object: subject,
            counter: kind,
            direction: events::CounterDirection::Place,
            amount: count,
            cause: None,
        }],
    )?;
    Ok(())
}

fn remove_all_counters(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &ObjectPredicate,
    counter: Option<CounterKind>,
) -> Result<bool, Error> {
    let targets = layers::select_battlefield(state, catalog, predicate, match_context(entry))?;
    let mut legs = Vec::new();
    for obj in targets {
        let Ok(card) = state.object(obj) else {
            continue;
        };
        for (name, &count) in &card.counters {
            if count == 0 {
                continue;
            }
            if let Some(kind) = CounterKind::for_name(name)
                && counter.is_none_or(|only| only == kind)
            {
                legs.push(events::ResolvedCounterLeg {
                    object: obj,
                    counter: kind,
                    direction: events::CounterDirection::Remove,
                    amount: count,
                    cause: None,
                });
            }
        }
    }
    commit_counter_legs(state, entry, legs)
}

fn create_token_fight_opponents(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    token: &CardId,
) -> Result<EffectProgress, Error> {
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::Opponent,
        types_any: vec![CardType::Creature],
        ..Default::default()
    };
    let opponents = layers::select_battlefield(state, catalog, &predicate, match_context(entry))?;
    if opponents.is_empty() {
        return Ok(completed(false));
    }
    let count = u32::try_from(opponents.len())
        .map_err(|_| invalid_state("too many opponent creatures for fight cohort"))?;
    let created = tokens::create(
        state,
        catalog,
        entry,
        token,
        entry.object.controller,
        count,
        false,
    )?;
    let pairs: Vec<(ObjectRef, ObjectRef)> =
        created.into_iter().zip(opponents).collect();
    let proposals =
        crate::game::combat::creature_damage::prepare_fight_cohort(state, catalog, &pairs)?;
    if proposals.is_empty() {
        return Ok(completed(false));
    }
    let progress = events::prepare_damage_with_catalog(state, catalog, proposals)
        .map_err(|error| effect_error(entry, error))?;
    finish_damage(state, catalog, entry, progress)
}

fn place_explore_counter(
    state: &mut State,
    entry: &StackEntry,
    subject: ObjectRef,
) -> Result<(), Error> {
    commit_counter_legs(
        state,
        entry,
        vec![events::ResolvedCounterLeg {
            object: subject,
            counter: CounterKind::PlusOnePlusOne,
            direction: events::CounterDirection::Place,
            amount: 1,
            cause: cause(entry),
        }],
    )?;
    Ok(())
}

fn explore_source(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    let Some(source) = bindings::live_battlefield_source(state, entry) else {
        return Ok(false);
    };
    let actor = state
        .object(source)
        .map_err(|error| effect_error(entry, error))?
        .controller;
    if !state
        .player(actor)
        .map_err(|error| effect_error(entry, error))?
        .in_game
    {
        return Ok(false);
    }
    let top = state
        .scry_candidates(actor, 1)
        .map_err(|error| effect_error(entry, error))?;
    let Some(&top_card) = top.first() else {
        // CR 701.44b: exploring with an empty library puts a +1/+1 counter on the creature.
        place_explore_counter(state, entry, source)?;
        return Ok(true);
    };
    events::publish_selected_library_reveal(state, actor, &top, cause(entry))
        .map_err(|error| effect_error(entry, error))?;
    let is_land = {
        let card = state
            .object(top_card)
            .map_err(|error| effect_error(entry, error))?;
        let definition = catalog
            .card(&card.definition)
            .ok_or_else(|| invalid_state("explored card lacks its immutable definition"))?;
        definition.has_type(CardType::Land)
    };
    if is_land {
        // CR 701.44a: put the revealed land into hand as a zone move, not a draw.
        let proposal = ZoneProposal::for_object(state, top_card, Zone::Hand, None)
            .map_err(|error| effect_error(entry, error))?;
        let ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
            state,
            catalog,
            vec![proposal],
            events::ZoneOptions::default(),
        )
        .map_err(|error| effect_error(entry, error))?
        else {
            return Err(invalid_state(
                "library zone move encountered an unrepresented destination choice",
            ));
        };
        events::commit_zone_change_with_demands(
            state,
            catalog,
            draft,
            std::collections::BTreeMap::new(),
        )
        .map_err(|error| effect_error(entry, error))?;
    } else {
        // Legacy Operation::Explore cannot suspend for the optional graveyard prompt;
        // use Operation::Library { instruction: LibraryInstruction::Explore { .. } }
        // for full CR 701.44a top-vs-graveyard selection.
        place_explore_counter(state, entry, source)?;
    }
    Ok(true)
}

fn verified_graveyard_exile_source(state: &State, entry: &StackEntry) -> Option<ObjectRef> {
    let source = entry.object.source?;
    let paid = entry.paid_cost.as_ref()?;
    if paid.payer != entry.object.controller
        || entry.object.program.ability.as_deref() != Some(paid.ability.as_str())
        || paid.announced_source != source
    {
        return None;
    }
    let payment = paid.departure_for_source()?;
    if payment.object != source {
        return None;
    }
    let receipt = events::paid_departure(
        state,
        source,
        payment.departure_event,
        paid.payer,
        &paid.ability,
        payment.slot,
        events::PaidDepartureKind::Exile,
    )
    .ok()?;
    let expected_arrival = source.incarnation.checked_add(1)?;
    (receipt.before.object == source
        && receipt.before.origin == Zone::Graveyard
        && receipt.destination == Zone::Exile
        && receipt.arrival.id == source.id
        && receipt.arrival.incarnation == expected_arrival)
        .then_some(source)
}

fn create_token_copy(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target_slot: u8,
    amount: &AmountExpr,
    recipient: Option<&RecipientRef>,
    tapped: bool,
    attacking: bool,
    cleanup: Option<super::artifacts::instruction::TokenCleanup>,
    origin: CopySpecOrigin,
    copy_exception: Option<&super::artifacts::instruction::TokenCopyException>,
    temporary_keywords: &[Keyword],
    keyword_duration: Option<super::artifacts::instruction::TokenKeywordDuration>,
) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 {
        return Err(invalid_state("token copy requires artifact schema 6"));
    }
    let source = match origin {
        CopySpecOrigin::Source => {
            if let Some(live) = bindings::live_battlefield_source(state, entry) {
                live
            } else if let Some(departed) = verified_graveyard_exile_source(state, entry) {
                departed
            } else {
                return Ok(completed(false));
            }
        }
        CopySpecOrigin::Target | CopySpecOrigin::GraveyardTarget => {
            let Some(bound) =
                bindings::current_bound_target(state, entry, usize::from(target_slot))?
            else {
                return Ok(completed(false));
            };
            object_operand(Some(bound))?
        }
    };
    let count = amounts::magnitude(state, catalog, entry, amount)?;
    if count == 0 {
        return Ok(completed(false));
    }
    let controllers = batch::token_controllers(state, catalog, entry, recipient)?;
    if controllers.is_empty() {
        return Ok(completed(false));
    }
    let mut created_any = false;
    for controller in controllers {
        let created = tokens::create_token_copy_extended(
            state,
            catalog,
            entry,
            source,
            controller,
            count,
            tapped,
            attacking,
            cleanup,
            origin,
            copy_exception,
            temporary_keywords,
            keyword_duration,
        )?;
        created_any |= !created.is_empty();
    }
    Ok(completed(created_any))
}

fn create_token_for(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    token: &CardId,
    count: u32,
    recipient: Option<&RecipientRef>,
    tapped: bool,
    attacking: bool,
    cleanup: Option<super::artifacts::instruction::TokenCleanup>,
) -> Result<EffectProgress, Error> {
    if count == 0 {
        return Ok(completed(false));
    }
    if catalog.schema_version() >= 5
        && catalog
            .token(token)
            .is_some_and(super::artifacts::token::is_exact_ability_token)
    {
        let created = tokens::create_predefined_ability_tokens_with_flags(
            state, catalog, entry, token, recipient, count, tapped, attacking, cleanup,
        )?;
        return Ok(completed(!created.is_empty()));
    }
    let controllers = batch::token_controllers(state, catalog, entry, recipient)?;
    if controllers.is_empty() {
        return Ok(completed(false));
    }
    let mut created_any = false;
    for controller in controllers {
        let created = tokens::create_with_flags(
            state, catalog, entry, token, controller, count, tapped, attacking, cleanup, false,
        )?;
        created_any |= !created.is_empty();
    }
    Ok(completed(created_any))
}

/// Execute an instruction with no outstanding decision. A suspended instruction
/// remains on the same scheduler cursor until resumed through `resume_instruction`.
pub fn resolve_next_instruction(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("effects.execute");
    if !entry.targets_checked {
        return Err(invalid_state("resolution target preflight is required"));
    }
    let Some(current) = current_instruction(catalog, entry)? else {
        return Ok(EffectProgress::Complete(InstructionOutcome::Exhausted));
    };
    if catalog.schema_version() >= 4 {
        return execute_v4_path(state, catalog, entry, current.path);
    }
    execute_instruction(state, catalog, entry, current.operation, &current.path)
}

// The original scalar execution function stays the one mutation dispatcher.
// These V4 wrappers only choose and advance an immutable child.
fn execute_v4_path(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    mut current: InstructionPath,
) -> Result<EffectProgress, Error> {
    loop {
        let operation = path::operation_at(catalog, entry, &current)?;
        let progress = match operation {
            Operation::Sequence { .. } | Operation::Conditional { .. } => {
                if let Some(child) =
                    path::select_branch(state, catalog, entry, operation, &current)?
                {
                    current = child;
                    continue;
                }
                completed(false)
            }
            Operation::Library {
                instruction:
                    LibraryInstruction::Selection { .. }
                    | LibraryInstruction::SearchTargetControllerBasic { .. },
            }
            | Operation::SelectFromHand { .. } => {
                let request = private_selection::PrivateChoice::begin(
                    state,
                    catalog,
                    entry,
                    current.clone(),
                )?;
                request.expose_look(state, entry)?;
                if request.needs_choice(state, catalog, entry)? {
                    return Ok(pending_effect(
                        entry,
                        PendingInstruction::Private { request },
                    ));
                }
                completed(false)
            }
            Operation::Library {
                instruction: LibraryInstruction::RevealLandOrHand,
            } => {
                return Err(invalid_state(
                    "public top placement requires authoritative library disclosure",
                ));
            }
            Operation::Library {
                instruction: LibraryInstruction::Shuffle,
            } => {
                events::shuffle_library_for_effect(state, entry.object.controller, cause(entry))
                    .map_err(|error| effect_error(entry, error))?;
                completed(true)
            }
            Operation::Library {
                instruction:
                    LibraryInstruction::ExileTopAndPermit {
                        count,
                        graveyard_free,
                        duration,
                    },
            } => {
                zone_results::exile_top_and_permit(
                    state,
                    catalog,
                    entry,
                    usize::from(*count),
                    *graveyard_free,
                    *duration,
                )?;
                completed(true)
            }
            Operation::Library { instruction } => {
                match library::begin(state, catalog, entry, current.clone(), instruction.clone())? {
                    library::LibraryProgress::Complete => completed(true),
                    library::LibraryProgress::Pending(request) => {
                        return Ok(pending_effect(
                            entry,
                            PendingInstruction::Library { request },
                        ));
                    }
                }
            }
            _ => execute_instruction(state, catalog, entry, operation, &current)?,
        };
        match progress {
            EffectProgress::Pending(mut decision) => {
                if decision.continuation.pending.owned_path().is_none() {
                    decision.continuation.instruction_path = Some(current);
                }
                return Ok(EffectProgress::Pending(decision));
            }
            progress @ EffectProgress::CompleteWithReceipt { .. } => {
                if !current.children().is_empty() {
                    return Err(invalid_state(
                        "receipted result requires its exact top-level adjacency",
                    ));
                }
                return Ok(progress);
            }
            EffectProgress::Complete(outcome) => {
                if let Some(next) = path::after_child_commit(catalog, entry, &current)? {
                    current = next;
                } else {
                    return Ok(EffectProgress::Complete(outcome));
                }
            }
        }
    }
}

fn execute_instruction(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    if let Some(progress) = normalized::execute(state, catalog, entry, path)? {
        return Ok(progress);
    }
    let target = if let Some(slot) = operation.target_slot().filter(|_| {
        operation.target_controller_slot().is_none()
            && !matches!(
                operation,
                Operation::RevealLibraryTopFor { .. }
                    | Operation::ExtraTurn { .. }
                    | Operation::ReanimateTargets { .. }
                    | Operation::ExileTargets { .. }
                    | Operation::AcquireMonarch { .. }
                    | Operation::PlacePlayerCounters { .. }
                    | Operation::OfferOptionalPayment { .. }
                    | Operation::LinkedExileSetup { .. }
                    | Operation::SetPublicTapState { .. }
                    | Operation::MoveToOwnerLibrary { .. }
                    | Operation::DiscardHands { .. }
                    | Operation::CounterStackFollowup { .. }
                    | Operation::GainControl { .. }
                    | Operation::ChooseOption { .. }
                    | Operation::CreateDamagePreventionShield { .. }
                    | Operation::ChooseCardsApnap { .. }
                    | Operation::PhaseOutPermanent { .. }
                    | Operation::CopyStackItem { .. }
                    | Operation::Goad { .. }
                    | Operation::Detain { .. }
                    | Operation::Suspect { .. }
                    | Operation::ManifestTop
            )
    }) {
        let Some(target) = bindings::current_bound_target(state, entry, slot)? else {
            return Ok(completed(false));
        };
        Some(target)
    } else {
        None
    };
    match operation {
        Operation::AdditionalLandPlay => {
            return Err(invalid_state(
                "additional land play requires an authoritative permission",
            ));
        }
        Operation::AllocatedDamage { .. }
        | Operation::Damage { .. }
        | Operation::DamageTo { .. }
        | Operation::DamageAmount { .. }
        | Operation::DamageBatch { .. }
        | Operation::CreaturePowerDamage { .. }
        | Operation::GainLife { .. }
        | Operation::GainLifeAmount { .. }
        | Operation::LifeBatch { .. }
        | Operation::Destroy { .. }
        | Operation::DestructionBatch { .. } => {
            return Err(invalid_state(
                "normalizable instruction has no validated canonical operand",
            ));
        }
        Operation::Draw { .. } | Operation::DrawFor { .. } => {
            return Err(invalid_state(
                "draw instruction lost its canonical recipient",
            ));
        }
        Operation::ReturnToHand { .. }
        | Operation::Exile { .. }
        | Operation::ExileTargets { .. }
        | Operation::ShuffleTargetIntoOwnerLibrary { .. }
        | Operation::Reanimate { .. }
        | Operation::ReanimateTargets { .. }
        | Operation::ReturnLinkedExiled { .. }
        | Operation::MovePublicZoneSet { .. } => {
            return start_zone_change(state, catalog, entry, operation, target, path);
        }
        Operation::SacrificeSource => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            if state
                .object(source)
                .map_err(|error| effect_error(entry, error))?
                .controller
                != entry.object.controller
            {
                return Ok(completed(false));
            }
            return start_zone_change(state, catalog, entry, operation, None, path);
        }
        Operation::ReturnSourceToHand => {
            if bindings::live_battlefield_source(state, entry).is_none() {
                return Ok(completed(false));
            }
            return start_zone_change(state, catalog, entry, operation, None, path);
        }
        Operation::ReanimateSourceTapped => {
            if !entry
                .object
                .source
                .and_then(|object| state.object(object).ok())
                .is_some_and(|card| {
                    card.zone == Zone::Graveyard && card.owner == entry.object.controller
                })
            {
                return Ok(completed(false));
            }
            return start_zone_change(state, catalog, entry, operation, None, path);
        }
        Operation::RevealLibraryTopFor { .. } => {
            let prior = entry.previous_effect_result.as_ref().ok_or_else(|| {
                invalid_state("library reveal has no authenticated earlier shuffle")
            })?;
            let Some(revealed) =
                target_reveal::begin_top_reveal(state, catalog, entry, path, prior)?
            else {
                return Ok(completed(false));
            };
            return target_reveal::prepare_revealed_entry(state, catalog, entry, revealed);
        }
        Operation::SkipNextTurn { .. } => {
            return Ok(completed(scheduler::schedule_turn_skip(
                catalog, state, entry, path,
            )?));
        }
        Operation::ExtraTurn { .. } => {
            return Ok(completed(scheduler::schedule_extra_turn(
                catalog, state, entry, path,
            )?));
        }
        Operation::GrantDeclarationRestriction { restriction, .. } => {
            crate::game::layers::add_declaration_restriction_until_end_of_turn(
                state,
                catalog,
                object_operand(target)?,
                restriction.clone(),
            )?;
        }
        Operation::GrantSelfDeclarationRestriction { restriction } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            crate::game::layers::add_declaration_restriction_until_end_of_turn(
                state,
                catalog,
                source,
                restriction.clone(),
            )?;
        }
        Operation::AddSourceTypesUntilEndOfTurn { types } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            crate::game::layers::add_card_types_until_end_of_turn(
                state,
                catalog,
                source,
                types.clone(),
            )?;
        }
        Operation::Regenerate { target } => {
            events::grant_regeneration_shield(state, catalog, entry, usize::from(*target))
                .map_err(|error| effect_error(entry, error))?;
        }
        Operation::RegenerateSource => {
            let applied = events::grant_source_regeneration_shield(state, catalog, entry)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(applied));
        }
        Operation::CounterUnlessPaid { target, price } => {
            return conditional_counter::begin(state, entry, usize::from(*target), price);
        }
        Operation::AddOneMana => return Ok(pending_effect(entry, PendingInstruction::EffectMana)),
        Operation::SoulbondChoice => {
            return Ok(match soulbond::SoulbondRequest::prepare(state, catalog, entry)? {
                Some(request) => pending_effect(entry, PendingInstruction::Soulbond { request }),
                None => completed(false),
            });
        }
        Operation::Echo { price } => {
            return echo::begin(state, catalog, entry, price);
        }
        Operation::TapTarget { .. } | Operation::UntapTarget { .. } => {
            let changed = events::commit_ordinary_tap(
                state,
                catalog,
                object_operand(target)?,
                matches!(operation, Operation::TapTarget { .. }),
                events::CommittedTapCause::Effect,
            )
            .map_err(|error| effect_error(entry, error))?
            .is_some();
            return Ok(completed(changed));
        }
        Operation::UntapSource => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let changed = events::commit_ordinary_tap(
                state,
                catalog,
                source,
                false,
                events::CommittedTapCause::Effect,
            )
            .map_err(|error| effect_error(entry, error))?
            .is_some();
            return Ok(completed(changed));
        }
        Operation::AddCounters { kind, count, .. } => {
            place_counters(state, entry, object_operand(target)?, *kind, *count)?;
        }
        Operation::AddSourceCounters { kind, count } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            place_counters(state, entry, source, *kind, *count)?;
        }
        Operation::CreateToken {
            token,
            count,
            recipient,
            tapped,
            attacking,
            cleanup,
        } => {
            return create_token_for(
                state,
                catalog,
                entry,
                token,
                *count,
                recipient.as_ref(),
                *tapped,
                *attacking,
                *cleanup,
            );
        }
        Operation::CreateTokenThenAttachSource { token } => {
            tokens::create_then_attach(state, catalog, entry, token)?;
        }
        Operation::CreateTokenFightOpponents { token } => {
            return create_token_fight_opponents(state, catalog, entry, token);
        }
        Operation::Explore => {
            return Ok(completed(explore_source(state, catalog, entry)?));
        }
        Operation::RemoveAllCounters { predicate, counter } => {
            return Ok(completed(remove_all_counters(
                state, catalog, entry, predicate, *counter,
            )?));
        }
        Operation::DrawEachPlayer { amount } => {
            if *amount == 0 {
                return Ok(completed(false));
            }
            let seats: Vec<SeatId> = state.live_seats().collect();
            if seats.is_empty() {
                return Ok(completed(false));
            }
            for seat in seats {
                publish_draws_to(state, catalog, entry, seat, *amount)?;
            }
        }
        Operation::CreateTokenAttackThisCombat { token } => {
            tokens::create(
                state,
                catalog,
                entry,
                token,
                entry.object.controller,
                1,
                true,
            )?;
        }
        Operation::CreateTokenAmount {
            token,
            amount,
            recipient,
            tapped,
            attacking,
            cleanup,
        } => {
            let count = amounts::magnitude(state, catalog, entry, amount)?;
            return create_token_for(
                state,
                catalog,
                entry,
                token,
                count,
                recipient.as_ref(),
                *tapped,
                *attacking,
                *cleanup,
            );
        }
        Operation::Library { .. }
        | Operation::SelectFromHand { .. }
        | Operation::Sequence { .. }
        | Operation::Conditional { .. } => {
            return Err(invalid_state(
                "ordered operation requires the authenticated V4 path",
            ));
        }
        Operation::OptionalControlled { optional } => {
            let Some(actor) = batch::bound_player(state, catalog, entry, &optional.actor)? else {
                return Ok(completed(false));
            };
            let request = optional::OptionalRequest::prepare(entry, optional, actor)?;
            return Ok(pending_effect(
                entry,
                PendingInstruction::Optional { request },
            ));
        }
        Operation::CounterStackTarget { destination, .. } => {
            let Some(Target::Stack { stack }) = target else {
                return Err(invalid_state("counter operation requires a stack target"));
            };
            let dest = match destination {
                crate::game::artifacts::instruction::CounterTargetDestination::Graveyard => {
                    counter_followup::CounterDestination::Graveyard
                }
                crate::game::artifacts::instruction::CounterTargetDestination::Exile => {
                    counter_followup::CounterDestination::Exile
                }
                crate::game::artifacts::instruction::CounterTargetDestination::OwnerHand => {
                    counter_followup::CounterDestination::OwnerHand
                }
                crate::game::artifacts::instruction::CounterTargetDestination::OwnerLibraryTop => {
                    counter_followup::CounterDestination::OwnerLibraryTop
                }
                crate::game::artifacts::instruction::CounterTargetDestination::OwnerLibraryBottom => {
                    counter_followup::CounterDestination::OwnerLibraryBottom
                }
            };
            if dest == counter_followup::CounterDestination::Graveyard {
                let outcome = counter_followup::counter_target_with_destination(
                    catalog, state, entry, stack, dest,
                )?;
                let countered = matches!(outcome, counter_followup::CounterOutcome::Countered { .. });
                match outcome {
                    counter_followup::CounterOutcome::Countered { snapshot, .. }
                    | counter_followup::CounterOutcome::Uncounterable { snapshot } => {
                        counter_followup::record_snapshot(state, entry.id, snapshot)?;
                    }
                    counter_followup::CounterOutcome::Missing => {}
                }
                return Ok(completed(countered));
            }
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "non-graveyard counter destination requires artifact schema 6",
                ));
            }
            let outcome = counter_followup::counter_target_with_destination(
                catalog, state, entry, stack, dest,
            )?;
            let countered = matches!(outcome, counter_followup::CounterOutcome::Countered { .. });
            match outcome {
                counter_followup::CounterOutcome::Countered { snapshot, .. }
                | counter_followup::CounterOutcome::Uncounterable { snapshot } => {
                    counter_followup::record_snapshot(state, entry.id, snapshot)?;
                }
                counter_followup::CounterOutcome::Missing => {}
            }
            return Ok(completed(countered));
        }
        Operation::ControlledAttachmentSet { .. } => {
            let Some(recipient) = target else { return Ok(completed(false)); };
            let request = controlled_attachment_set::ControlledAttachmentChoice::prepare(state, catalog, entry, recipient)?;
            return Ok(match request {
                Some(request) => pending_effect(entry, PendingInstruction::ControlledAttachmentSet { request }),
                None => completed(false),
            });
        }
        Operation::AttachSource { .. } => {
            return Ok(completed(modifiers::attach_source(
                state,
                catalog,
                entry,
                object_operand(target)?,
            )?));
        }
        Operation::UnattachSource => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "source unattachment requires artifact schema 6",
                ));
            }
            return Ok(completed(modifiers::unattach_source(
                state, catalog, entry,
            )?));
        }
        Operation::ModifyTarget {
            modifier,
            condition,
            ..
        } => {
            return Ok(completed(modifiers::modify_target(
                state,
                catalog,
                entry,
                object_operand(target)?,
                modifier,
                condition.as_ref(),
            )?));
        }
        Operation::ModifySource { modifier } => {
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid source modifier"));
            }
            return Ok(completed(modifiers::modify_source(
                state, catalog, entry, modifier,
            )?));
        }
        Operation::ModifySelection {
            predicate,
            modifier,
        } => {
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid selection modifier"));
            }
            return Ok(completed(modifiers::modify_selection(
                state, catalog, entry, predicate, modifier,
            )?));
        }
        Operation::ModifySelectionDynamic {
            predicate,
            amount,
            keywords,
        } => {
            let delta = match amount {
                AmountExpr::PublicQuery {
                    quantity,
                    read: ObjectRead::Current,
                } if matches!(quantity.reduction, QueryReduction::Maximum(_)) => {
                    amounts::snapshot_maximum_stat(state, catalog, entry, quantity)?.raw
                }
                _ => amounts::signed_value(state, catalog, entry, amount)?,
            };
            let modifier = layers::Modifier {
                power: delta,
                toughness: delta,
                keywords: keywords.clone(),
            };
            if modifier.is_empty() {
                return Ok(completed(false));
            }
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid dynamic selection modifier"));
            }
            return Ok(completed(modifiers::modify_selection(
                state, catalog, entry, predicate, &modifier,
            )?));
        }
        Operation::CreateTokenCopy {
            target,
            amount,
            recipient,
            tapped,
            attacking,
            cleanup,
            origin,
            copy_exception,
            temporary_keywords,
            keyword_duration,
        } => {
            return create_token_copy(
                state,
                catalog,
                entry,
                *target,
                amount,
                recipient.as_ref(),
                *tapped,
                *attacking,
                *cleanup,
                *origin,
                copy_exception.as_ref(),
                temporary_keywords,
                *keyword_duration,
            );
        }
        Operation::OfferOptionalManaPayment {
            payer,
            price,
            then_body,
            else_body,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "optional mana payment requires artifact schema 6",
                ));
            }
            let Some(request) = optional::OptionalManaRequest::prepare(
                state,
                entry,
                path.clone(),
                payer,
                price,
                then_body,
                else_body,
            )?
            else {
                return Ok(completed(false));
            };
            return Ok(pending_effect(
                entry,
                PendingInstruction::OptionalMana { request },
            ));
        }
        Operation::ChooseCardsApnap { selection } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "APNAP card selection requires artifact schema 6",
                ));
            }
            selection.validate()?;
            match private_selection::ApnapChoice::begin(state, catalog, entry, path.clone())? {
                private_selection::ApnapStep::Complete(applied) => return Ok(completed(applied)),
                private_selection::ApnapStep::AwaitingSeat(request) => {
                    return Ok(pending_effect(entry, PendingInstruction::Apnap { request }));
                }
                private_selection::ApnapStep::AwaitingMove(request) => {
                    return Ok(pending_effect(
                        entry,
                        PendingInstruction::ApnapMove { request },
                    ));
                }
            }
        }
        Operation::Transform { target } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state("transform requires artifact schema 6"));
            }
            return designations::execute_transform_operation(
                state, catalog, entry, *target, None,
            );
        }
        Operation::MadnessCastChoice { .. } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "madness cast choice requires artifact schema 6",
                ));
            }
            let Some(exiled_object) = entry.object.source else {
                return Ok(completed(false));
            };
            if state
                .validate_madness_exiled_card(entry.object.controller, exiled_object)
                .is_err()
                || !state.has_live_madness(entry.object.controller, exiled_object)
            {
                return Ok(completed(false));
            }
            zone_results::validate_madness_cast_choice(
                state,
                catalog,
                entry,
                path,
                exiled_object,
                false,
            )?;
            return Ok(pending_effect(
                entry,
                PendingInstruction::MadnessCast {
                    exiled_object,
                    path: path.clone(),
                },
            ));
        }
        Operation::ModifyBoundAttacker { modifier } => {
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid bound attacker modifier"));
            }
            let events::TriggerContext::Attack { attacker, .. } = entry.trigger_context else {
                return Err(invalid_state(
                    "bound attacker modifier requires an attack trigger context",
                ));
            };
            if modifier.is_empty()
                || !state
                    .object(attacker)
                    .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(completed(false));
            }
            layers::add_until_end_of_turn(state, catalog, attacker, modifier.clone())?;
        }
        Operation::ModifyOtherDeclaredAttackers { modifier } => {
            if !modifier.is_valid() {
                return Err(invalid_artifact("invalid other attackers modifier"));
            }
            let events::TriggerContext::Attack {
                declaration,
                attacker,
                ..
            } = entry.trigger_context
            else {
                return Err(invalid_state(
                    "other declared attackers modifier requires an attack trigger context",
                ));
            };
            // Mirrors `events::combat_observers::other_declared_attackers` (private module).
            let Some(events::EventKind::Combat(
                crate::game::combat::CombatEvent::AttackersDeclared {
                    declaration: Some(decl),
                    ..
                },
            )) = events::event_at(state, declaration).map(|row| &row.kind)
            else {
                return Err(invalid_state(
                    "attack observer requires an admitted AttackersDeclared event",
                ));
            };
            if !decl
                .members
                .iter()
                .any(|member| member.facts.reference == attacker)
            {
                return Err(invalid_state(
                    "attacker is absent from the committed declaration",
                ));
            }
            let recipients: Vec<ObjectRef> = decl
                .members
                .iter()
                .map(|member| member.facts.reference)
                .filter(|&other| {
                    other != attacker
                        && state
                            .object(other)
                            .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
                })
                .collect();
            if recipients.is_empty() || modifier.is_empty() {
                return Ok(completed(false));
            }
            layers::add_until_end_of_turn_set(state, catalog, &recipients, modifier.clone())?;
        }
        Operation::ModifySourcePerDistinctDefendingPlayer => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let events::TriggerContext::Attack { declaration, .. } = entry.trigger_context else {
                return Err(invalid_state(
                    "melee modifier requires an attack trigger context",
                ));
            };
            // Mirrors `events::combat_observers::distinct_defending_players_attacked` (private module).
            let Some(events::EventKind::Combat(
                crate::game::combat::CombatEvent::AttackersDeclared {
                    declaration: Some(decl),
                    ..
                },
            )) = events::event_at(state, declaration).map(|row| &row.kind)
            else {
                return Err(invalid_state(
                    "attack observer requires an admitted AttackersDeclared event",
                ));
            };
            let players: std::collections::BTreeSet<SeatId> = decl
                .members
                .iter()
                .filter_map(|member| match member.recipient {
                    crate::game::combat::AttackRecipient::Player(seat) => Some(seat),
                    crate::game::combat::AttackRecipient::Object(_) => None,
                })
                .collect();
            let delta = i32::try_from(players.len()).map_err(|_| {
                invalid_state("distinct defending player count exceeds i32 range")
            })?;
            if delta == 0 {
                return Ok(completed(false));
            }
            layers::add_until_end_of_turn(
                state,
                catalog,
                source,
                layers::Modifier {
                    power: delta,
                    toughness: delta,
                    keywords: Vec::new(),
                },
            )?;
        }
        Operation::ModifySourcePerExtraBlocker { amount } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            let blocker_count = state
                .combat()
                .blocks()
                .filter(|block| block.attacker == source)
                .count();
            let extra = blocker_count.saturating_sub(1);
            let bonus = i32::try_from(extra)
                .ok()
                .and_then(|count| i32::try_from(*amount).ok().and_then(|per| count.checked_mul(per)))
                .ok_or_else(|| invalid_state("rampage modifier exceeds i32 range"))?;
            if bonus == 0 {
                return Ok(completed(false));
            }
            layers::add_until_end_of_turn(
                state,
                catalog,
                source,
                layers::Modifier {
                    power: bonus,
                    toughness: bonus,
                    keywords: Vec::new(),
                },
            )?;
        }
        Operation::ProhibitNextUntap { steps, .. } => {
            state
                .prohibit_next_untap(object_operand(target)?, *steps)
                .map_err(|error| effect_error(entry, error))?;
        }
        Operation::Bolster { amount } => {
            if *amount == 0 {
                return Ok(completed(false));
            }
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_any: vec![CardType::Creature],
                ..Default::default()
            };
            let creatures =
                layers::select_battlefield(state, catalog, &predicate, match_context(entry))?;
            let mut best: Option<(i32, ObjectRef)> = None;
            for object in creatures {
                let Some(facts) = layers::current_characteristics(state, catalog, object)? else {
                    continue;
                };
                let Some(toughness) = facts.toughness else {
                    continue;
                };
                match best {
                    None => best = Some((toughness, object)),
                    Some((min_t, _)) if toughness < min_t => best = Some((toughness, object)),
                    _ => {}
                }
            }
            let Some((_, chosen)) = best else {
                return Ok(completed(false));
            };
            place_counters(state, entry, chosen, CounterKind::PlusOnePlusOne, *amount)?;
        }
        Operation::AcquireMonarch { recipient } => {
            let Some(player) = batch::bound_player(state, catalog, entry, recipient)? else {
                return Ok(completed(false));
            };
            if !state.player(player).is_ok_and(|seat| seat.in_game) {
                return Ok(completed(false));
            }
            let mut designations = std::mem::take(state.designations_mut());
            let result = intrinsic::IntrinsicRule::AcquireMonarch { player }.execute_monarch(
                state,
                catalog,
                &mut designations,
                Some(entry),
            );
            *state.designations_mut() = designations;
            return Ok(completed(result?));
        }
        Operation::PlacePlayerCounters {
            recipient,
            counter,
            amount,
        } => {
            return w9_counters_sets::execute_place_player_counters(
                state, catalog, entry, recipient, counter, *amount,
            );
        }
        Operation::PlaceCountersOnSet {
            predicate,
            kind,
            count,
        } => {
            return w9_counters_sets::execute_place_counters_on_set(
                state, catalog, entry, predicate, *kind, *count,
            );
        }
        Operation::OfferOptionalPayment {
            payer,
            cost,
            then_body,
            else_body,
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state(
                    "optional payment requires artifact schema 6",
                ));
            }
            let Some(request) = optional_payment::OptionalPaymentRequest::prepare(
                state,
                entry,
                path.clone(),
                payer,
                cost,
                then_body,
                else_body,
            )?
            else {
                return Ok(completed(false));
            };
            return Ok(pending_effect(
                entry,
                PendingInstruction::OptionalPayment { request },
            ));
        }
        Operation::LinkedExileSetup { lifetime, subject } => {
            return linked_exile::start_linked_exile_setup(
                state, catalog, entry, *lifetime, subject, path,
            );
        }
        Operation::SetPublicTapState {
            predicate,
            tapped,
            exclude_source,
            target_player,
        } => {
            return tap_state::execute(
                state,
                catalog,
                entry,
                predicate,
                *tapped,
                *exclude_source,
                *target_player,
            );
        }
        Operation::MoveToOwnerLibrary { target, position } => {
            return move_library::execute_move_to_owner_library(
                state,
                catalog,
                entry,
                *target,
                *position,
                Some(path),
            );
        }
        Operation::MoveSourceToOwnerZone {
            destination,
            position,
        } => {
            return move_library::execute_move_source_to_owner_zone(
                state,
                catalog,
                entry,
                *destination,
                *position,
                Some(path),
            );
        }
        Operation::DiscardHands {
            players,
            random_count,
        } => {
            return discard_hands::execute(state, catalog, entry, path, players, *random_count);
        }
        Operation::SearchNamedLibraryOrGraveyard { name, optional } => {
            match search_named::begin(
                state,
                catalog,
                entry,
                path.clone(),
                name.clone(),
                *optional,
            )? {
                search_named::SearchNamedProgress::Complete => return Ok(completed(false)),
                search_named::SearchNamedProgress::Pending(request) => {
                    return Ok(pending_effect(
                        entry,
                        PendingInstruction::SearchNamed { request },
                    ));
                }
            }
        }
        Operation::Exploit => {
            return Ok(match exploit::ExploitRequest::prepare(state, catalog, entry)? {
                Some(request) => pending_effect(entry, PendingInstruction::Exploit { request }),
                None => completed(false),
            });
        }
        Operation::TemptWithTheRing => {
            let controller = entry.object.controller;
            let mut ring_state = state.take_ring_state(controller);
            let result = tempt::begin_tempt_with_ring(&mut ring_state, state, catalog, entry);
            state.set_ring_state(controller, ring_state);
            return Ok(match result? {
                tempt::TemptProgress::Complete(_) => completed(true),
                tempt::TemptProgress::Pending(request) => {
                    pending_effect(entry, PendingInstruction::RingBearerChoice { request })
                }
            });
        }
        Operation::CumulativeUpkeep { cost_per_counter } => {
            return cumulative_upkeep::begin(state, catalog, entry, cost_per_counter);
        }
        Operation::ScheduleDelayedTrigger {
            timing,
            ability_id,
            bind_source,
        } => {
            return Ok(completed(
                delayed_schedule::execute_schedule_delayed_trigger(
                    state,
                    catalog,
                    entry,
                    *timing,
                    ability_id,
                    *bind_source,
                )?,
            ));
        }
        Operation::CounterStackFollowup {
            target,
            body,
            destination,
        } => {
            let dest = match destination {
                crate::game::artifacts::instruction::CounterTargetDestination::Graveyard => {
                    counter_followup::CounterDestination::Graveyard
                }
                crate::game::artifacts::instruction::CounterTargetDestination::Exile => {
                    counter_followup::CounterDestination::Exile
                }
                crate::game::artifacts::instruction::CounterTargetDestination::OwnerHand => {
                    counter_followup::CounterDestination::OwnerHand
                }
                crate::game::artifacts::instruction::CounterTargetDestination::OwnerLibraryTop => {
                    counter_followup::CounterDestination::OwnerLibraryTop
                }
                crate::game::artifacts::instruction::CounterTargetDestination::OwnerLibraryBottom => {
                    counter_followup::CounterDestination::OwnerLibraryBottom
                }
            };
            return counter_followup::execute_with_options(
                state,
                catalog,
                entry,
                usize::from(*target),
                body,
                path,
                dest,
                counter_followup::CounterFollowupPolicy::OnlyIfCountered,
            );
        }
        Operation::GainControl {
            target,
            duration,
            source_bound,
        } => {
            let mut journal = std::mem::take(&mut state.control_effects);
            let result = gain_control::apply_gain_control(
                state,
                &mut journal,
                entry,
                *target,
                *duration,
                *source_bound,
                None,
            );
            state.control_effects = journal;
            return Ok(completed(result?));
        }
        Operation::AddMana {
            color,
            amount,
            retain_until,
            spend_restriction,
            recipient,
        } => {
            let mana_recipient = match recipient {
                None | Some(RecipientRef::Controller) => mana_op::ManaRecipient::Controller,
                Some(RecipientRef::ContextPlayer) => mana_op::ManaRecipient::ContextPlayer,
                Some(_) => {
                    return Err(invalid_state(
                        "add_mana recipient must be controller or context_player",
                    ));
                }
            };
            return mana_op::execute_for_recipient(
                state,
                catalog,
                entry,
                *color,
                amount,
                *retain_until,
                spend_restriction.clone(),
                mana_recipient,
            )
            .map(|outcome| completed(outcome.is_some()));
        }
        Operation::ChooseOption { .. } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_state("choose_option requires artifact schema 6"));
            }
            return Ok(
                match choose_option::ChooseOptionRequest::prepare(
                    state,
                    catalog,
                    entry,
                    path.clone(),
                )? {
                    Some(request) => {
                        pending_effect(entry, PendingInstruction::ChooseOption { request })
                    }
                    None => completed(false),
                },
            );
        }
        Operation::CreateDamagePreventionShield {
            subject,
            mode,
            damage_kind,
            application_group,
            scope,
        } => {
            return Ok(completed(prevention::apply(
                state,
                catalog,
                entry,
                subject,
                mode,
                *damage_kind,
                application_group.as_deref(),
                scope.as_ref(),
            )?));
        }
        Operation::ChooseMana {
            amount,
            combination,
            colors,
        } => {
            return choose_mana::begin(state, catalog, entry, *amount, *combination, *colors);
        }
        Operation::Proliferate => {
            return Ok(match proliferate::ProliferateChoice::prepare(state, entry)? {
                Some(request) => pending_effect(entry, PendingInstruction::Proliferate { request }),
                None => completed(false),
            });
        }
        Operation::DrawAmount { amount } => {
            let count = amounts::magnitude(state, catalog, entry, amount)?;
            if count == 0 {
                return Ok(completed(false));
            }
            return draws::start(state, catalog, entry, entry.object.controller, count);
        }
        Operation::DrawEachPlayerAmount { amount } => {
            let count = amounts::magnitude(state, catalog, entry, amount)?;
            if count == 0 {
                return Ok(completed(false));
            }
            for seat in scheduler::apnap_order(state) {
                let progress = draws::start(state, catalog, entry, seat, count)?;
                if !matches!(progress, EffectProgress::Complete(_)) {
                    return Ok(progress);
                }
            }
            return Ok(completed(true));
        }
        Operation::DeathReturnWithCounter { .. } => {
            return start_zone_change(state, catalog, entry, operation, None, path);
        }
        Operation::Amass { amount, subtype } => {
            return tokens::amass(state, catalog, entry, amount, subtype);
        }
        Operation::Populate => {
            return tokens::populate(state, catalog, entry);
        }
        Operation::PhaseOutPermanent { target } => {
            let Some(bound) =
                bindings::current_bound_target(state, entry, usize::from(*target))?
            else {
                return Ok(completed(false));
            };
            let object = object_operand(Some(bound))?;
            if !state
                .object(object)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(completed(false));
            }
            let event = events::commit_effect_phase_out(
                state,
                catalog,
                entry,
                &[object],
                crate::game::layers::PhaseReturn::Untap,
            )
            .map_err(|error| effect_error(entry, error))?;
            return Ok(completed(event.is_some()));
        }
        Operation::CopyStackItem {
            source,
            target_mode,
        } => {
            let original_id: StackId = match source {
                StackCopySource::Target { slot } => {
                    let Some(bound) =
                        bindings::current_bound_target(state, entry, usize::from(*slot))?
                    else {
                        return Ok(completed(false));
                    };
                    match bound {
                        Target::Stack { stack } => stack,
                        _ => {
                            return Err(invalid_state(
                                "copy_stack_item target must be a stack item",
                            ));
                        }
                    }
                }
                StackCopySource::EventSpellCopySource => {
                    let events::TriggerContext::Cast { spell, .. } = entry.trigger_context else {
                        return Err(invalid_state(
                            "copy_stack_item event spell source requires a cast trigger context",
                        ));
                    };
                    let Some(found) = scheduler::stack(state).iter().find(|e| {
                        e.object.kind == StackKind::Spell && e.object.source == Some(spell)
                    }) else {
                        return Ok(completed(false));
                    };
                    found.id
                }
                StackCopySource::ActivationCopySource
                | StackCopySource::DeclaredAttackCopySource => {
                    return Err(Error::new(
                        ErrorCode::UnsupportedCapability,
                        "copy_stack_item context source requires TriggerContext StackId binding",
                    ));
                }
            };
            let Some(has_targets) = scheduler::stack(state)
                .iter()
                .find(|e| e.id == original_id)
                .map(|e| !e.object.targets.is_empty())
            else {
                return Ok(completed(false));
            };
            if *target_mode == StackCopyTargetMode::Retarget && has_targets {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "copy_stack_item retargeting requires PendingInstruction choice API",
                ));
            }
            let copied = scheduler::copy_stack_item(
                catalog,
                state,
                original_id,
                entry.object.controller,
                None,
            )?;
            return Ok(completed(copied.is_some()));
        }
        Operation::Goad {
            target,
            rest_of_game,
        } => {
            let Some(bound) =
                bindings::current_bound_target(state, entry, usize::from(*target))?
            else {
                return Ok(completed(false));
            };
            let permanent = object_operand(Some(bound))?;
            if !state
                .object(permanent)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(completed(false));
            }
            return w9_goad_connive_manifest::execute_goad(
                state,
                catalog,
                entry,
                permanent,
                *rest_of_game,
            );
        }
        Operation::Detain { target } => {
            let Some(bound) =
                bindings::current_bound_target(state, entry, usize::from(*target))?
            else {
                return Ok(completed(false));
            };
            let permanent = object_operand(Some(bound))?;
            if !state
                .object(permanent)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(completed(false));
            }
            let detainer = entry.object.controller;
            let player = state
                .player(detainer)
                .map_err(|error| effect_error(entry, error))?;
            if !player.in_game {
                return Ok(completed(false));
            }
            let expires_at_turn = player
                .turns_begun
                .checked_add(1)
                .ok_or_else(|| invalid_state("detain expiration turn"))?;
            let created = cause(entry);
            if state.detain_designations.iter().any(|existing| {
                existing.permanent == permanent
                    && existing.detainer == detainer
                    && existing.expires_at_turn == expires_at_turn
            }) {
                return Ok(completed(true));
            }
            state
                .detain_designations
                .push(w9_goad_connive_manifest::DetainDesignation {
                    permanent,
                    detainer,
                    expires_at_turn,
                    created,
                });
            return Ok(completed(true));
        }
        Operation::Suspect { target } => {
            let Some(bound) =
                bindings::current_bound_target(state, entry, usize::from(*target))?
            else {
                return Ok(completed(false));
            };
            let permanent = object_operand(Some(bound))?;
            if !state
                .object(permanent)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(completed(false));
            }
            state
                .object_mut(permanent)
                .map_err(|error| effect_error(entry, error))?
                .set_suspected(true);
            return Ok(completed(true));
        }
        Operation::ManifestTop => {
            let res = w9_goad_connive_manifest::execute_manifest_top(
                state,
                catalog,
                entry.object.controller,
                entry.object.controller,
                cause(entry),
            )?;
            return Ok(completed(res.is_some()));
        }
    }
    Ok(completed(true))
}

/// Validate a restored decision against its exact active stack frame and event draft.
pub fn validate_continuation(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    effect: &EffectContinuation,
) -> Result<(), Error> {
    validate_continuation_binding(state, catalog, entry, effect)?;
    match &effect.pending {
        PendingInstruction::Damage { continuation } => {
            events::validate_damage_continuation_with_catalog(state, catalog, continuation)
                .map_err(|error| effect_error(entry, error))
        }
        PendingInstruction::Zone { continuation }
        | PendingInstruction::RevealedEntry { continuation, .. }
        | PendingInstruction::ExploitZone { continuation, .. } => {
            events::validate_zone_continuation(state, catalog, continuation)
                .map_err(|error| effect_error(entry, error))
        }
        _ => Ok(()),
    }
}

fn optional_parent<'a>(
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<&'a super::artifacts::recipient::OptionalControlled, Error> {
    match next_operation(catalog, entry)? {
        Some(Operation::OptionalControlled { optional }) => Ok(optional),
        _ => Err(invalid_state(
            "optional continuation lost its parent instruction",
        )),
    }
}

fn continue_optional(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    branch: optional::OptionalBranch,
    progress: EffectProgress,
) -> Result<EffectProgress, Error> {
    let parent = optional_parent(catalog, entry)?;
    match progress {
        EffectProgress::CompleteWithReceipt { .. } => Err(invalid_state(
            "legacy optional cannot carry a new effect receipt",
        )),
        EffectProgress::Pending(mut decision) => {
            decision.continuation.branch = Some(branch);
            Ok(EffectProgress::Pending(decision))
        }
        EffectProgress::Complete(outcome) => {
            let Some(next) = branch.committed_child(entry, parent, outcome)? else {
                return Ok(EffectProgress::Complete(outcome));
            };
            let child = legacy_optional_child_path(entry)?;
            let progress = execute_instruction(
                state,
                catalog,
                entry,
                next.instruction(entry, parent)?,
                &child,
            )?;
            continue_optional(state, catalog, entry, next, progress)
        }
    }
}

fn legacy_optional_child_path(entry: &StackEntry) -> Result<InstructionPath, Error> {
    // Original V3 admission allowed exactly one fixed child.
    InstructionPath::flat(entry.instruction)
        .and_then(|parent| parent.child(InstructionBranch::Optional, 0))
        .ok_or_else(|| invalid_state("legacy optional branch has no stable authored child"))
}

fn validate_continuation_binding(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    effect: &EffectContinuation,
) -> Result<(), Error> {
    if !entry.targets_checked || !effect.frame.matches_entry(entry) {
        return Err(invalid_state(
            "effect continuation no longer belongs to the active instruction",
        ));
    }
    let active_path = if let Some(owned_path) = effect.pending.owned_path() {
        if effect.branch.is_some() || effect.instruction_path.is_some() {
            return Err(invalid_state(
                "library continuation carries a duplicate active path",
            ));
        }
        owned_path.clone()
    } else if let Some(path) = &effect.instruction_path {
        if effect.branch.is_some() || catalog.schema_version() < 4 {
            return Err(invalid_state(
                "checked instruction has two incompatible cursor forms",
            ));
        }
        path.clone()
    } else if let Some(branch) = effect.branch {
        branch.instruction(entry, optional_parent(catalog, entry)?)?;
        legacy_optional_child_path(entry)?
    } else {
        InstructionPath::flat(entry.instruction)
            .ok_or_else(|| invalid_state("effect instruction has no stable root path"))?
    };
    validate_approved_branch(state, catalog, entry, effect, &active_path)?;
    path::validate_held_conditions(state, catalog, entry, &active_path)?;
    let operation = path::operation_at(catalog, entry, &active_path)?;
    let target = if let Some(slot) = operation.target_slot().filter(|_| {
        operation.target_controller_slot().is_none()
            && !matches!(
                operation,
                Operation::RevealLibraryTopFor { .. }
                    | Operation::ReanimateTargets { .. }
                    | Operation::ExileTargets { .. }
                    | Operation::OfferOptionalManaPayment { .. }
                    | Operation::OfferOptionalPayment { .. }
                    | Operation::ChooseCardsApnap { .. }
                    | Operation::LinkedExileSetup { .. }
                    | Operation::SetPublicTapState { .. }
                    | Operation::DiscardHands { .. }
                    | Operation::CounterStackFollowup { .. }
                    | Operation::GainControl { .. }
                    | Operation::ChooseOption { .. }
                    | Operation::CreateDamagePreventionShield { .. }
            )
    }) {
        Some(
            bindings::current_bound_target(state, entry, slot)?
                .ok_or_else(|| invalid_state("suspended operation lost its announced target"))?,
        )
    } else {
        None
    };
    match (&effect.pending, operation) {
        (
            PendingInstruction::Damage { continuation },
            Operation::AllocatedDamage { .. }
            | Operation::Damage { .. }
            | Operation::DamageTo { .. }
            | Operation::DamageAmount { .. }
            | Operation::DamageBatch { .. }
            | Operation::CreaturePowerDamage { .. },
        ) => {
            let Some(batch::canonical::PreparedCanonicalEffect::Damage(expected)) =
                normalized::prepare(state, catalog, entry, &active_path)?
            else {
                return Err(invalid_state(
                    "suspended damage lost its normalized operand",
                ));
            };
            if expected.is_empty() || continuation.proposals() != expected.as_slice() {
                return Err(invalid_state(
                    "damage continuation changed the original proposal",
                ));
            }
        }
        (
            PendingInstruction::Damage { continuation },
            Operation::CreateTokenFightOpponents { .. },
        ) => {
            if continuation.proposals().is_empty()
                || continuation.proposals().iter().any(|proposal| {
                    proposal.combat
                        || proposal.source.object.is_none()
                        || !matches!(proposal.target, events::DamageTarget::Object(_))
                })
            {
                return Err(invalid_state(
                    "fight-cohort damage continuation lost its creature-only proposals",
                ));
            }
        }
        (PendingInstruction::Zone { continuation }, operation) => {
            let expected = movement_proposals(state, catalog, entry, operation, target)?;
            let options = ordinary_zone_options(state, catalog, entry, operation, &expected)?;
            if expected.is_empty()
                || continuation.proposals() != expected.as_slice()
                || continuation.options() != &options
            {
                return Err(invalid_state(
                    "zone continuation changed the original proposal or cause",
                ));
            }
        }
        (PendingInstruction::Library { request }, Operation::Library { .. }) => {
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::Private { request },
            Operation::SelectFromHand { .. }
            | Operation::Library {
                instruction:
                    LibraryInstruction::Selection { .. }
                    | LibraryInstruction::SearchTargetControllerBasic { .. },
            },
        ) => request.validate(state, catalog, entry)?,
        (
            PendingInstruction::PrivateMove { request },
            Operation::SelectFromHand { .. }
            | Operation::Library {
                instruction:
                    LibraryInstruction::Selection { .. }
                    | LibraryInstruction::SearchTargetControllerBasic { .. },
            },
        ) => request.validate(state, catalog, entry)?,
        (PendingInstruction::Apnap { request }, Operation::ChooseCardsApnap { .. }) => {
            request.validate(state, catalog, entry)?;
        }
        (PendingInstruction::ApnapMove { request }, Operation::ChooseCardsApnap { .. }) => {
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::RevealedAura { receipt, choice },
            Operation::RevealLibraryTopFor { .. },
        ) => {
            target_reveal::validate_aura_choice(
                state,
                catalog,
                entry,
                &active_path,
                receipt,
                choice,
            )?;
        }
        (
            PendingInstruction::RevealedEntry {
                receipt,
                continuation,
                attachment,
            },
            Operation::RevealLibraryTopFor { .. }
            | Operation::Library {
                instruction: LibraryInstruction::RevealLandOrHand,
            },
        ) => {
            target_reveal::validate_revealed_entry(
                state,
                catalog,
                entry,
                &active_path,
                receipt,
                continuation,
            )?;
            if let Some(host) = attachment {
                target_reveal::validate_aura_host(
                    state,
                    catalog,
                    entry,
                    &active_path,
                    receipt,
                    host,
                )?;
            }
        }
        (
            PendingInstruction::Draw { request },
            Operation::Draw { .. } | Operation::DrawFor { .. },
        ) => {
            request.validate(state, catalog, entry, &active_path)?;
        }
        (
            PendingInstruction::CounterPayment { request },
            Operation::CounterUnlessPaid { target, price },
        ) => {
            conditional_counter::validate(state, entry, request, usize::from(*target), price)?;
        }
        (
            PendingInstruction::OptionalMana { request },
            Operation::OfferOptionalManaPayment { .. },
        ) => {
            request.validate_operation(state, catalog, entry)?;
        }
        (PendingInstruction::ControlledAttachmentSet { request }, Operation::ControlledAttachmentSet { target: 0 }) => {
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::MadnessCast {
                exiled_object,
                path,
            },
            Operation::MadnessCastChoice { .. },
        ) => {
            if entry.object.source != Some(*exiled_object) {
                return Err(invalid_state(
                    "madness cast choice lost its bound exiled card",
                ));
            }
            state
                .validate_madness_exiled_card(entry.object.controller, *exiled_object)
                .map_err(|error| effect_error(entry, error))?;
            zone_results::validate_madness_cast_choice(
                state,
                catalog,
                entry,
                path,
                *exiled_object,
                false,
            )?;
        }
        (PendingInstruction::EffectMana, Operation::AddOneMana) => {}
        (PendingInstruction::Soulbond { request }, Operation::SoulbondChoice) => {
            request.validate(state, catalog, entry)?;
        }
        (PendingInstruction::Echo { request }, Operation::Echo { price }) => {
            echo::validate(state, catalog, entry, request, price)?
        }
        (
            PendingInstruction::ChooseMana { request },
            Operation::ChooseMana {
                amount,
                combination,
                colors,
            },
        ) => {
            choose_mana::validate(state, catalog, entry, request, *amount, *combination, *colors)?;
        }
        (PendingInstruction::ChooseOption { request }, Operation::ChooseOption { .. }) => {
            request.validate(state, catalog, entry)?;
        }
        (PendingInstruction::DiscardHandsMove { request }, Operation::DiscardHands { .. }) => {
            request.validate(state, catalog, entry)?;
        }
        (PendingInstruction::Exploit { request }, Operation::Exploit) => {
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::ExploitZone {
                sacrificed,
                controller,
                continuation,
                ..
            },
            Operation::Exploit,
        ) => {
            if *controller != entry.object.controller {
                return Err(invalid_state(
                    "exploit zone continuation belongs to a different controller",
                ));
            }
            let expected = ZoneProposal::for_object(state, *sacrificed, Zone::Graveyard, None)
                .map_err(|error| effect_error(entry, error))?;
            let options = events::ZoneOptions {
                cause: cause(entry),
                ..events::ZoneOptions::default()
            };
            if expected.origin != Zone::Battlefield
                || continuation.proposals() != [expected]
                || continuation.options() != &options
            {
                return Err(invalid_state(
                    "exploit zone continuation changed its original proposal or cause",
                ));
            }
        }
        (
            PendingInstruction::OptionalPayment { request },
            Operation::OfferOptionalPayment { .. },
        ) => {
            request.validate_operation(state, catalog, entry)?;
        }
        (PendingInstruction::Proliferate { request }, Operation::Proliferate) => {
            request.validate(state, entry)?;
        }
        (
            PendingInstruction::SearchNamed { request },
            Operation::SearchNamedLibraryOrGraveyard { .. },
        ) => {
            request.validate(state, catalog, entry)?;
        }
        (
            PendingInstruction::CumulativeUpkeep { request },
            Operation::CumulativeUpkeep { cost_per_counter },
        ) => {
            cumulative_upkeep::validate(state, catalog, entry, request, cost_per_counter)?;
        }
        (PendingInstruction::RingBearerChoice { request }, Operation::TemptWithTheRing) => {
            request.validate(state, catalog, entry.object.controller)?;
        }
        (PendingInstruction::Optional { request }, Operation::OptionalControlled { optional })
            if effect.branch.is_none() =>
        {
            request.validate(entry, optional)?;
            if batch::bound_player(state, catalog, entry, &optional.actor)? != Some(request.actor())
            {
                return Err(invalid_state(
                    "optional reply belongs to a different affected player",
                ));
            }
        }
        _ => {
            return Err(invalid_state(
                "effect continuation does not match the active operation",
            ));
        }
    }
    Ok(())
}

pub(crate) fn resume_instruction(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    effect: EffectContinuation,
    selection: &Selection,
    grant: scheduler::NativeDecisionReceipt,
) -> Result<EffectProgress, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("effects.resume");
    validate_continuation_binding(state, catalog, entry, &effect)?;
    let ordered = effect
        .pending
        .owned_path()
        .cloned()
        .or_else(|| effect.instruction_path.clone());
    let approved = effect.approved;
    let progress = match effect.pending {
        PendingInstruction::Damage { continuation } => {
            let selected = scheduler::decode_damage_replacement(continuation.choice(), selection)?;
            let progress =
                events::resume_damage_with_catalog(state, catalog, continuation, selected)
                    .map_err(|error| effect_error(entry, error))?;
            finish_damage(state, catalog, entry, progress)
        }
        PendingInstruction::Zone { continuation } => {
            let selected = scheduler::decode_zone_choice(continuation.choice(), selection)?;
            let progress = events::resume_zone_change(state, catalog, continuation, selected)
                .map_err(|error| effect_error(entry, error))?;
            finish_zone_change(state, catalog, entry, ordered.as_ref(), progress)
        }
        PendingInstruction::Library { request } => {
            request.resume(state, catalog, entry, selection)?;
            Ok(completed(true))
        }
        PendingInstruction::Private { request } => {
            request.commit_reply(state, catalog, entry, selection, grant)
        }
        PendingInstruction::PrivateMove { request } => {
            let answer = scheduler::decode_zone_choice(request.choice(), selection)?;
            request.resume(state, catalog, entry, answer)
        }
        PendingInstruction::Apnap { request } => {
            match request.commit_reply(state, catalog, entry, selection, grant)? {
                private_selection::ApnapStep::Complete(applied) => Ok(completed(applied)),
                private_selection::ApnapStep::AwaitingSeat(next) => {
                    Ok(pending_effect(entry, PendingInstruction::Apnap { request: next }))
                }
                private_selection::ApnapStep::AwaitingMove(next) => {
                    Ok(pending_effect(
                        entry,
                        PendingInstruction::ApnapMove { request: next },
                    ))
                }
            }
        }
        PendingInstruction::ApnapMove { request } => {
            let answer = scheduler::decode_zone_choice(request.choice(), selection)?;
            match request.resume(state, catalog, entry, answer)? {
                private_selection::ApnapStep::Complete(applied) => Ok(completed(applied)),
                private_selection::ApnapStep::AwaitingSeat(next) => {
                    Ok(pending_effect(entry, PendingInstruction::Apnap { request: next }))
                }
                private_selection::ApnapStep::AwaitingMove(next) => {
                    Ok(pending_effect(
                        entry,
                        PendingInstruction::ApnapMove { request: next },
                    ))
                }
            }
        }
        PendingInstruction::Draw { request } => {
            let answer = scheduler::decode_zone_choice(request.choice(), selection)?;
            request.resume(state, catalog, entry, answer)
        }
        PendingInstruction::RevealedAura { receipt, choice } => {
            let selected =
                scheduler::replies::decode_selection_cards(selection, &choice.candidates, 1, 1)?;
            let authored = ordered
                .as_ref()
                .ok_or_else(|| invalid_state("Aura host reply has no authored path"))?;
            target_reveal::accepted_aura_host(
                state,
                catalog,
                entry,
                receipt,
                choice,
                selected[0],
                authored,
                grant,
            )
        }
        PendingInstruction::RevealedEntry {
            receipt,
            continuation,
            attachment,
        } => {
            let answer = scheduler::decode_zone_choice(continuation.choice(), selection)?;
            let progress = events::resume_zone_change(state, catalog, continuation, answer)
                .map_err(|error| effect_error(entry, error))?;
            target_reveal::finish_revealed_entry(
                state, catalog, entry, receipt, attachment, progress,
            )
        }
        PendingInstruction::CounterPayment { request } => {
            conditional_counter::resume(state, catalog, entry, request, selection)
        }
        PendingInstruction::OptionalMana { request } => {
            let mut progress = request.resume(state, catalog, entry, selection)?;
            if let EffectProgress::Pending(decision) = &mut progress {
                decision.continuation.approved = approved;
            }
            return Ok(progress);
        }
        PendingInstruction::Soulbond { request } => {
            let paired = request.resume(state, catalog, entry, selection, grant.actor())?;
            Ok(completed(paired))
        }
        PendingInstruction::ControlledAttachmentSet { request } => request.resolve(state, catalog, entry, selection),
        PendingInstruction::MadnessCast {
            exiled_object,
            path,
        } => {
            let cast_instead = scheduler::replies::decode_binary_choice(
                selection,
                scheduler::replies::MADNESS_CAST,
                "cast",
                "decline",
            )?;
            let redirect = zone_results::validate_madness_cast_choice(
                state,
                catalog,
                entry,
                &path,
                exiled_object,
                cast_instead,
            )?;
            if redirect.is_some() {
                if !state.has_live_madness(entry.object.controller, exiled_object) {
                    return Err(invalid_state(
                        "madness cast selection lost its live exile designation",
                    ));
                }
                Ok(completed(true))
            } else {
                let proposal =
                    zone_results::decline_madness_to_graveyard(state, entry, exiled_object)?;
                let options = events::ZoneOptions {
                    cause: cause(entry),
                    ..events::ZoneOptions::default()
                };
                let progress =
                    events::prepare_zone_with_options(state, catalog, vec![proposal], options)
                        .map_err(|error| effect_error(entry, error))?;
                let events::ZoneProgress::Complete(draft) = progress else {
                    return Err(effect_error(
                        entry,
                        events::EventError::Unsupported(
                            "madness decline encountered an unresolved zone replacement choice",
                        ),
                    ));
                };
                let arrivals = events::commit_zone_change_with_demands(
                    state,
                    catalog,
                    draft,
                    std::collections::BTreeMap::new(),
                )
                .map_err(|error| effect_error(entry, error))?;
                Ok(completed(!arrivals.is_empty()))
            }
        }
        PendingInstruction::EffectMana => {
            let bundle = effect_mana_selection(selection)?;
            events::produce_effect_mana(state, catalog, entry, bundle)
                .map_err(|error| effect_error(entry, error))?;
            Ok(completed(true))
        }
        PendingInstruction::Echo { request } => {
            echo::resume(state, catalog, entry, request, selection)
        }
        PendingInstruction::ChooseMana { request } => {
            choose_mana::resume(state, catalog, entry, request, selection)
        }
        PendingInstruction::ChooseOption { request } => {
            let mut progress = request.resume(state, catalog, entry, selection, grant.actor())?;
            if let EffectProgress::Pending(decision) = &mut progress {
                decision.continuation.approved = approved;
            }
            return Ok(progress);
        }
        PendingInstruction::DiscardHandsMove { request } => {
            let answer = scheduler::decode_zone_choice(request.choice(), selection)?;
            request.resume(state, catalog, entry, answer)
        }
        PendingInstruction::Exploit { request } => {
            match request.resume(state, catalog, entry, selection, grant.actor())? {
                exploit::ExploitStep::Complete(outcome) => Ok(completed(outcome.applied())),
                exploit::ExploitStep::AwaitingZone {
                    source,
                    sacrificed,
                    controller,
                    continuation,
                } => Ok(pending_effect(
                    entry,
                    PendingInstruction::ExploitZone {
                        source,
                        sacrificed,
                        controller,
                        continuation,
                    },
                )),
            }
        }
        PendingInstruction::ExploitZone {
            source,
            sacrificed,
            controller,
            continuation,
        } => {
            let selected = scheduler::decode_zone_choice(continuation.choice(), selection)?;
            match events::resume_zone_change(state, catalog, continuation, selected)
                .map_err(|error| effect_error(entry, error))?
            {
                ZoneProgress::Complete(draft) => {
                    let arrivals = events::commit_zone_change_with_demands(
                        state,
                        catalog,
                        draft,
                        std::collections::BTreeMap::new(),
                    )
                    .map_err(|error| effect_error(entry, error))?;
                    let outcome =
                        exploit::finish_sacrifice(source, sacrificed, controller, &arrivals);
                    Ok(completed(outcome.applied()))
                }
                ZoneProgress::Awaiting(continuation) => Ok(pending_effect(
                    entry,
                    PendingInstruction::ExploitZone {
                        source,
                        sacrificed,
                        controller,
                        continuation,
                    },
                )),
            }
        }
        PendingInstruction::OptionalPayment { request } => {
            let mut progress = request.resume(state, catalog, entry, grant.actor(), selection)?;
            if let EffectProgress::Pending(decision) = &mut progress {
                decision.continuation.approved = approved;
            }
            return Ok(progress);
        }
        PendingInstruction::Proliferate { request } => {
            request.resolve(state, catalog, entry, selection, grant.actor())
        }
        PendingInstruction::SearchNamed { request } => {
            let applied = request.resume(state, catalog, entry, selection)?;
            Ok(completed(applied))
        }
        PendingInstruction::CumulativeUpkeep { request } => {
            cumulative_upkeep::resume(state, catalog, entry, request, selection)
        }
        PendingInstruction::RingBearerChoice { request } => {
            let actor = grant.actor();
            let mut ring_state = state.take_ring_state(actor);
            let result = request.resume(&mut ring_state, state, catalog, selection, actor);
            state.set_ring_state(actor, ring_state);
            let _outcome = result?;
            Ok(completed(true))
        }
        PendingInstruction::Optional { request } => {
            if let Some(active_path) = &ordered {
                let actual = path::operation_at(catalog, entry, active_path)?;
                let Operation::OptionalControlled { optional } = actual else {
                    return Err(invalid_state("optional reply lost its authored parent"));
                };
                let reply = scheduler::decode_optional_effect(selection)?;
                if request.choose(entry, optional, reply)?.is_some() {
                    let child =
                        path::enter_branch(actual, active_path, InstructionBranch::Optional)?
                            .ok_or_else(|| invalid_state("accepted optional body has no child"))?;
                    let mut progress = execute_v4_path(state, catalog, entry, child)?;
                    if let EffectProgress::Pending(decision) = &mut progress {
                        if grant.actor() != request.actor() {
                            return Err(invalid_state(
                                "optional reply actor differs from bound offer",
                            ));
                        }
                        let grant = grant.seal_optional_effect(state, entry, active_path)?;
                        decision.continuation.approved = Some(ApprovedOptional {
                            parent: active_path.clone(),
                            grant,
                        });
                    }
                    return Ok(progress);
                }
                if let Some(next) = path::after_child_commit(catalog, entry, active_path)? {
                    return execute_v4_path(state, catalog, entry, next);
                }
                return Ok(completed(false));
            }
            let parent = optional_parent(catalog, entry)?;
            let reply = scheduler::decode_optional_effect(selection)?;
            let Some(branch) = request.choose(entry, parent, reply)? else {
                return Ok(completed(false));
            };
            let child = legacy_optional_child_path(entry)?;
            let progress = execute_instruction(
                state,
                catalog,
                entry,
                branch.instruction(entry, parent)?,
                &child,
            )?;
            return continue_optional(state, catalog, entry, branch, progress);
        }
    }?;
    if let Some(active_path) = ordered {
        match progress {
            EffectProgress::Pending(mut decision) => {
                if decision.continuation.pending.owned_path().is_none() {
                    decision.continuation.instruction_path = Some(active_path);
                }
                decision.continuation.approved = approved;
                return Ok(EffectProgress::Pending(decision));
            }
            progress @ EffectProgress::CompleteWithReceipt { .. } => return Ok(progress),
            EffectProgress::Complete(outcome) => {
                if let Some(next) = path::after_child_commit(catalog, entry, &active_path)? {
                    let mut progress = execute_v4_path(state, catalog, entry, next)?;
                    if let EffectProgress::Pending(decision) = &mut progress {
                        decision.continuation.approved = approved;
                    }
                    return Ok(progress);
                }
                return Ok(EffectProgress::Complete(outcome));
            }
        }
    }
    if let Some(branch) = effect.branch {
        continue_optional(state, catalog, entry, branch, progress)
    } else {
        Ok(progress)
    }
}

fn validate_approved_branch(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    effect: &EffectContinuation,
    active: &InstructionPath,
) -> Result<(), Error> {
    let first = active
        .children()
        .iter()
        .position(|child| child.branch == InstructionBranch::Optional);
    if effect.branch.is_some() {
        return if effect.approved.is_none() {
            Ok(())
        } else {
            Err(invalid_state("legacy optional has a new approval receipt"))
        };
    }
    match (&effect.approved, first) {
        (None, None) => Ok(()),
        (Some(approval), Some(index))
            if approval.parent.root() == active.root()
                && approval.parent.children() == &active.children()[..index] =>
        {
            let Operation::OptionalControlled { optional } =
                path::operation_at(catalog, entry, &approval.parent)?
            else {
                return Err(invalid_state(
                    "private acceptance no longer identifies a real may",
                ));
            };
            if batch::bound_player(state, catalog, entry, &optional.actor)?
                != Some(approval.grant.actor())
            {
                return Err(invalid_state(
                    "private acceptance changed its exact chooser",
                ));
            }
            approval
                .grant
                .validate_optional_effect(state, entry, &approval.parent)
        }
        _ => Err(invalid_state(
            "held optional child lacks its exact accepted parent grant",
        )),
    }
}

const EFFECT_MANA_COLORS: [&str; 5] = ["W", "U", "B", "R", "G"];

fn effect_mana_slot() -> ChoiceSlot {
    ChoiceSlot {
        id: "effect_mana_color".into(),
        min: 1,
        max: 1,
        options: EFFECT_MANA_COLORS
            .iter()
            .map(|id| super::wire::ChoiceValue::Option { id: (*id).into() })
            .collect(),
    }
}

fn effect_mana_selection(selection: &Selection) -> Result<[u32; 6], Error> {
    let error = || {
        Error::new(
            ErrorCode::InvalidSelection,
            "Select one offered color of mana",
        )
    };
    let [choice] = selection.choices.as_slice() else {
        return Err(error());
    };
    let [super::wire::ChoiceValue::Option { id }] = choice.values.as_slice() else {
        return Err(error());
    };
    if choice.slot != "effect_mana_color" {
        return Err(error());
    }
    let color = EFFECT_MANA_COLORS
        .iter()
        .position(|symbol| *symbol == id)
        .ok_or_else(error)?;
    let mut bundle = [0; 6];
    bundle[color] = 1;
    Ok(bundle)
}

/// Matches `scheduler::choices::madness_cast_slot()` (`scheduler::choices` is
/// currently private to `scheduler`).
fn madness_cast_slot() -> ChoiceSlot {
    ChoiceSlot {
        id: scheduler::replies::MADNESS_CAST.into(),
        min: 1,
        max: 1,
        options: vec![
            super::wire::ChoiceValue::Option { id: "cast".into() },
            super::wire::ChoiceValue::Option {
                id: "decline".into(),
            },
        ],
    }
}

#[cfg(test)]
mod modify_selection_dynamic_tests {
    use super::*;
    use crate::game::artifacts::quantity::{AmountArithmetic, QueryDomain, QueryQuantity};
    use crate::game::artifacts::{
        CardDefinition, CardProvenance, ManaColor, ManaCost, fixture_catalog_v6,
    };
    use crate::game::scheduler::{ProgramRef, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SPELL_ID: &str = "20000000-0000-0000-0000-000000000001";
    const CREATURE_ID: &str = "20000000-0000-0000-0000-000000000002";

    fn card_def(id: &str, card_type: CardType, instructions: Vec<Operation>) -> CardDefinition {
        let is_creature = card_type == CardType::Creature;
        let pin = "1".repeat(64);
        CardDefinition {
            snow: false,
            world: false,
            id: id.into(),
            name: if is_creature {
                "Fixture creature"
            } else {
                "Fixture sweeper"
            }
            .into(),
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(3),
            toughness: is_creature.then_some(3),
            keywords: vec![],
            colors: vec![ManaColor::Black],
            color_identity: vec![ManaColor::Black],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 1, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions,
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                target_groups: Vec::new(),
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn run_dynamic_modifier(amount: AmountExpr) -> Vec<(Option<i32>, Option<i32>)> {
        let creatures = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        let spell = card_def(
            SPELL_ID,
            CardType::Sorcery,
            vec![Operation::ModifySelectionDynamic {
                predicate: creatures,
                amount,
                keywords: Vec::new(),
            }],
        );
        let creature = card_def(CREATURE_ID, CardType::Creature, Vec::new());
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "modify-selection-dynamic-signed".into(),
                seed: 7,
                first_player: CASTER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: SPELL_ID.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE_ID.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE_ID.into(),
                        owner: OPPONENT,
                        controller: OPPONENT,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let spell_id = state.objects_in(CASTER, Zone::Hand)[0];
        let spell_ref = state.card(spell_id).unwrap().reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(stack_source),
                program: ProgramRef {
                    card: SPELL_ID.into(),
                    ability: Some(format!("{SPELL_ID}:spell")),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
        };
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        state
            .battlefield()
            .map(|card| {
                let facts = layers::current_characteristics(&state, &catalog, card.reference())
                    .unwrap()
                    .unwrap();
                (facts.power, facts.toughness)
            })
            .collect()
    }

    #[test]
    fn dynamic_selection_modifier_preserves_signed_negative_and_positive_deltas() {
        let creatures = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        let count_expr = AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: creatures,
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        };
        let negative_expr = AmountExpr::Adjusted {
            expr: Box::new(count_expr.clone()),
            arithmetic: AmountArithmetic {
                multiplier: -1,
                ..AmountArithmetic::default()
            },
        };
        // Two 3/3 creatures on the battlefield: -X/-X gives 1/1, +X/+X gives 5/5.
        assert_eq!(
            run_dynamic_modifier(negative_expr),
            vec![(Some(1), Some(1)), (Some(1), Some(1))]
        );
        assert_eq!(
            run_dynamic_modifier(count_expr),
            vec![(Some(5), Some(5)), (Some(5), Some(5))]
        );
    }
}
