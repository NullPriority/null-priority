#![forbid(unsafe_code)]
#![allow(missing_docs, clippy::all, unused_imports, unreachable_pub, dead_code)]
//! Shared effect admission, amounts, batch, bindings, cases, mode_body,
//! modal_occurrence, normalized, path, selection_targets, optional,
//! optional_payment, prevention, mana_op, target_reveal, and turn_result
//! handlers extracted from `rules-runtime/src/game/effects/`.

#[cfg(feature = "native-game")]
pub mod compat;
#[cfg(feature = "native-game")]
mod ext_prelude;
#[cfg(feature = "native-game")]
pub mod host;
#[cfg(all(test, feature = "native-game"))]
mod test_host;

#[cfg(feature = "native-game")]
pub use host::{
    AuraEntry, AuraEntryFailure, AuraEntryProgress, AuraPlacement, BASIC_LAND_TYPES,
    BoundAbilityBody, CounterAmountUpdate, CounterDirection, CounterReceipt, CreatureDamageMode,
    DamageDraft, DamageProgress, DepartureDemand, DestructionDraft, DestructionOutcome, Duration,
    EffectsCoreHost, EventTimeInfo, ExtendedReduction, LifeBatch, LifeGainPlan, MatchContext,
    Modifier, PaidCounterRemoval, PaymentQuote, PermanentStatusChange, PreparedAuraAttachment,
    PreparedCounters, QuoteDomainUpdate, QuotedSlotDomain, ReadStage, ResolutionPaymentAnswer,
    ResolvedCounterLeg, RevealedCreature, SELECTION_CARDS, SourceAuraAttachment, ZoneDraft,
    ZoneProgress,
};

#[cfg(feature = "native-game")]
pub use np_rules_state_data::effects::{
    ApprovedOptional, ChooseDamageSourceRequest, EffectContinuation, InstructionFrame,
    PendingInstruction,
};

#[cfg(feature = "native-game")]
use np_card_program::artifacts::action_targets::{DeclaredTargetGroup, TargetGroup, TargetGroupId};
#[cfg(feature = "native-game")]
use np_card_program::artifacts::instruction::Operation;
#[cfg(feature = "native-game")]
use np_card_program::artifacts::instruction_path::{InstructionPath, MAX_CHILD_DEPTH};
#[cfg(feature = "native-game")]
use np_card_program::artifacts::{AbilityDefinition, TargetRequirement};
#[cfg(feature = "native-game")]
use np_rules_state_data::artifacts::Catalog;
#[cfg(feature = "native-game")]
use np_rules_state_data::events::EventId;
#[cfg(feature = "native-game")]
use np_rules_state_data::scheduler::StackEntry;
#[cfg(feature = "native-game")]
use np_rules_state_data::state::SeatId;
#[cfg(feature = "native-game")]
use crate::compat::CostDeclarationExt as _;
#[cfg(feature = "native-game")]
use np_rules_state_data::wire::{Error, ErrorCode, ErrorContext, Target};

#[cfg(feature = "native-game")]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum InstructionOutcome {
    ControllerLoses,
    Applied,
    Skipped,
    Exhausted,
}

#[cfg(feature = "native-game")]
#[derive(Clone, Debug)]
pub enum EffectProgress {
    Complete(InstructionOutcome),
    CompleteWithReceipt {
        outcome: InstructionOutcome,
        receipt: EffectResultReceipt,
    },
    Pending(EffectDecision),
}

#[cfg(feature = "native-game")]
#[derive(Clone, Debug)]
pub struct EffectDecision {
    pub actor: SeatId,
    pub continuation: EffectContinuation,
}

#[cfg(feature = "native-game")]
pub mod admission;
#[cfg(feature = "native-game")]
pub mod amounts;
#[cfg(feature = "native-game")]
pub mod batch;
#[cfg(feature = "native-game")]
pub mod bindings;
#[cfg(feature = "native-game")]
pub mod cases;
#[cfg(feature = "native-game")]
pub mod mana_op;
#[cfg(feature = "native-game")]
pub mod modal_occurrence;
#[cfg(feature = "native-game")]
pub mod mode_body;
#[cfg(feature = "native-game")]
pub mod normalized;
#[cfg(feature = "native-game")]
pub mod optional;
#[cfg(feature = "native-game")]
pub mod optional_payment;
#[cfg(feature = "native-game")]
pub mod path;
#[cfg(feature = "native-game")]
pub mod prevention;
#[cfg(feature = "native-game")]
pub mod selection_targets;
#[cfg(feature = "native-game")]
pub mod target_reveal;
#[cfg(feature = "native-game")]
pub mod turn_result;

#[cfg(feature = "native-game")]
pub use self::admission::validate_ability_operations;
#[cfg(feature = "native-game")]
pub use self::cases::{is_case, is_printed_case, solve_condition_holds, valid_solve_ability, validate_card_roles};
#[cfg(feature = "native-game")]
pub use self::optional::{
    OptionalAnswer, OptionalBranchExt, OptionalManaOutcome, OptionalManaRequestExt,
    OptionalRequestExt,
};
#[cfg(feature = "native-game")]
pub use self::optional_payment::{
    OPTIONAL_PAYMENT_ANSWER, OPTIONAL_PAYMENT_OBJECTS, OptionalPaymentOutcome,
    OptionalPaymentRequestExt,
};
#[cfg(feature = "native-game")]
pub use self::target_reveal::{EffectResultReceipt, validate_previous_result};
#[cfg(feature = "native-game")]
pub use self::turn_result::{
    EndTurnPlan, authored_turn_operation, extra_turn_beneficiary, plan_end_the_turn,
    turn_skip_beneficiary, turn_skip_plan, turn_skip_request,
};

#[cfg(feature = "native-game")]
pub use np_card_program::admission::invalid_artifact;

#[cfg(feature = "native-game")]
pub fn invalid_state(error: impl std::fmt::Display) -> Error {
    Error::new(ErrorCode::InvalidState, error.to_string())
}

#[cfg(feature = "native-game")]
pub fn effect_error(entry: &StackEntry, error: impl Into<Error>) -> Error {
    error.into().with_context(ErrorContext {
        source: entry.object.source,
        ability: entry.object.program.ability.clone(),
        controller: Some(entry.object.controller),
        ..ErrorContext::default()
    })
}

#[cfg(feature = "native-game")]
pub fn completed(applied: bool) -> EffectProgress {
    EffectProgress::Complete(if applied {
        InstructionOutcome::Applied
    } else {
        InstructionOutcome::Skipped
    })
}

#[cfg(feature = "native-game")]
pub fn pending_effect(
    entry: &StackEntry,
    pending: PendingInstruction,
) -> EffectProgress {
    pending_effect_for(entry, entry.object.controller, pending)
}

#[cfg(feature = "native-game")]
pub fn pending_effect_for(
    entry: &StackEntry,
    actor: SeatId,
    pending: PendingInstruction,
) -> EffectProgress {
    EffectProgress::Pending(EffectDecision {
        actor,
        continuation: EffectContinuation {
            frame: InstructionFrame::from(entry),
            pending,
            branch: None,
            instruction_path: None,
            approved: None,
        },
    })
}

#[cfg(feature = "native-game")]
pub fn match_context(entry: &StackEntry) -> MatchContext {
    MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    }
}

#[cfg(feature = "native-game")]
pub fn cause(entry: &StackEntry) -> Option<EventId> {
    entry
        .trigger_occurrence
        .map(|receipt| receipt.discovery.unwrap_or(receipt.cause))
        .or(entry.action_announcement)
}

#[cfg(feature = "native-game")]
pub fn bound_group<'a>(
    declared: &[DeclaredTargetGroup],
    targets: &'a [Target],
    group: TargetGroupId,
) -> Result<&'a [Target], Error> {
    let mut start = 0usize;
    for row in declared {
        let len = usize::from(row.count);
        let end = start
            .checked_add(len)
            .ok_or_else(|| invalid_state("declared target group length overflow"))?;
        if row.group == group {
            return targets
                .get(start..end)
                .ok_or_else(|| invalid_state("declared target group exceeds announced targets"));
        }
        start = end;
    }
    Err(invalid_state("declared target group is absent"))
}

#[cfg(feature = "native-game")]
pub fn single_declared_target_group_len(entry: &StackEntry) -> Result<Option<usize>, Error> {
    let declared = bindings::declared_target_groups(entry)?;
    let [group] = declared else {
        return Ok(None);
    };
    let bound = bound_group(declared, &entry.object.targets, group.group)?;
    Ok(Some(bound.len()))
}

#[cfg(feature = "native-game")]
pub fn reflexive_trigger_parts(
    reflexive_body: &[Operation],
) -> (&[Operation], &[TargetRequirement], &[TargetGroup]) {
    match reflexive_body {
        [
            Operation::ReflexiveTrigger {
                targets,
                target_groups,
                body,
                ..
            },
        ] if !targets.is_empty() || !target_groups.is_empty() => {
            (body.as_slice(), targets.as_slice(), target_groups.as_slice())
        }
        other => (other, &[], &[]),
    }
}

#[cfg(feature = "native-game")]
pub fn reflexive_operation_at<'a>(
    entry: &'a StackEntry,
    path: &InstructionPath,
) -> Result<&'a Operation, Error> {
    if path.children().len() > MAX_CHILD_DEPTH {
        return Err(invalid_state(
            "reflexive instruction path exceeds maximum child depth",
        ));
    }
    let (body, _, _) = reflexive_trigger_parts(&entry.reflexive_body);
    let mut operation = body
        .get(path.root())
        .ok_or_else(|| invalid_state("reflexive instruction path has no active root"))?;
    for child in path.children() {
        operation = child
            .branch
            .body(operation)
            .and_then(|body| body.get(usize::from(child.slot)))
            .ok_or_else(|| {
                invalid_state("reflexive instruction path names an absent authored child")
            })?;
    }
    Ok(operation)
}

#[cfg(feature = "native-game")]
pub fn resolution_ability<'a>(
    host: &dyn EffectsCoreHost,
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<Option<&'a AbilityDefinition>, Error> {
    host.resolution_ability(catalog, entry)
}

#[cfg(feature = "native-game")]
pub fn checked_mode_parts<'a>(
    host: &dyn EffectsCoreHost,
    ability: &'a AbilityDefinition,
    entry: &StackEntry,
) -> Result<Vec<BoundAbilityBody<'a>>, Error> {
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
    host.bound_mode_parts_for_entry(ability, entry)
}

#[cfg(feature = "native-game")]
pub fn target_bindings<'a>(
    host: &dyn EffectsCoreHost,
    catalog: &'a Catalog,
    ability: Option<&'a AbilityDefinition>,
    entry: &'a StackEntry,
) -> Result<Vec<&'a TargetRequirement>, Error> {
    if !entry.reflexive_body.is_empty() {
        let (_, r_targets, r_groups) = reflexive_trigger_parts(&entry.reflexive_body);
        let mut requirements = Vec::new();
        if !r_targets.is_empty() {
            requirements.extend(r_targets.iter());
        } else if !r_groups.is_empty() {
            for group in r_groups {
                let actual = bound_group(
                    entry.triggered_target_groups.as_slice(),
                    &entry.object.targets,
                    group.id,
                )?;
                requirements.extend(std::iter::repeat_n(&group.requirement, actual.len()));
            }
        }
        if entry.object.targets.len() != requirements.len() {
            return Err(invalid_state(
                "resolving entry lost its announced target slots",
            ));
        }
        return Ok(requirements);
    }
    let mut requirements = Vec::new();
    if let Some(ability) = ability {
        let parts = checked_mode_parts(host, ability, entry)?;
        let declared = entry
            .paid_cost
            .as_ref()
            .map_or(entry.triggered_target_groups.as_slice(), |paid| {
                paid.declaration.target_groups.as_slice()
            });
        for part in parts {
            requirements.extend(part.targets.iter());
            for group in part.target_groups {
                let actual = bound_group(declared, &entry.object.targets, group.id)?;
                requirements.extend(std::iter::repeat_n(&group.requirement, actual.len()));
            }
        }
    }
    if let Some(paid) = entry.paid_cost.as_ref() {
        for sp in &paid.declaration.splice_paid {
            let sp_card = catalog
                .card(&sp.card)
                .ok_or_else(|| invalid_state("spliced card definition missing from catalog"))?;
            let sp_ability = sp_card
                .spell_ability()
                .ok_or_else(|| invalid_state("spliced card lacks an authored spell ability"))?;
            requirements.extend(sp_ability.targets.iter());
        }
    }
    if entry.object.targets.len() != requirements.len() {
        return Err(invalid_state(
            "resolving entry lost its announced target slots",
        ));
    }
    Ok(requirements)
}

#[cfg(feature = "native-game")]
pub fn instruction_target_bindings<'a>(
    host: &dyn EffectsCoreHost,
    catalog: &'a Catalog,
    ability: Option<&'a AbilityDefinition>,
    entry: &'a StackEntry,
) -> Result<Vec<&'a TargetRequirement>, Error> {
    if let Some(ability) = ability
        && let Some(active) = modal_occurrence::active(host, catalog, ability, entry)?
    {
        if entry.object.targets.len() != active.requirements.len() {
            return Err(invalid_state(
                "instruction does not hold its local mode targets",
            ));
        }
        return Ok(active.requirements.iter().collect());
    }
    target_bindings(host, catalog, ability, entry)
}

#[cfg(feature = "native-game")]
pub fn current_instruction<'a>(
    host: &dyn EffectsCoreHost,
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<Option<mode_body::AdmittedInstruction<'a>>, Error> {
    let Some(ability) = resolution_ability(host, catalog, entry)? else {
        target_bindings(host, catalog, None, entry)?;
        if entry.instruction == 0 {
            return Ok(None);
        }
        return Err(invalid_state("entry has no authored instruction"));
    };
    if entry.paid_cost.as_ref().is_some_and(|paid| {
        paid.declaration.cast_method == np_card_program::artifacts::CastMethod::Bestow
    }) {
        let valid_shell = catalog
            .card(&entry.object.program.card)
            .is_some_and(|definition| {
                np_card_program::artifacts::attachment::bestow_enchant(definition).is_some()
                    && definition
                        .spell_ability()
                        .is_some_and(|spell| spell.id == ability.id)
            });
        if entry.object.kind != np_rules_state_data::scheduler::StackKind::Spell
            || !valid_shell
            || entry.instruction != 0
            || !matches!(
                entry.object.targets.as_slice(),
                [np_rules_state_data::wire::Target::Object { .. }]
            )
        {
            return Err(invalid_state("Bestow lost its exact permanent spell shell"));
        }
        return Ok(None);
    }
    let selected_modes = if !entry.triggered_modes.is_empty() {
        entry.triggered_modes.as_slice()
    } else {
        entry
            .paid_cost
            .as_ref()
            .map_or(&[][..], |paid| paid.declaration.modes())
    };
    if selected_modes.len() <= 1 && entry.triggered_modes.is_empty() {
        let body = host.bound_ability_body(ability, entry.paid_cost.as_ref())?;
        if body.target_groups.is_empty() && body.targets.len() != entry.object.targets.len() {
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
    let program = checked_mode_parts(host, ability, entry)?;
    let bodies = program
        .iter()
        .map(|part| mode_body::AdmittedModeBody {
            mode: part.mode,
            instructions: part.instructions,
        })
        .collect::<Vec<_>>();
    if np_card_program::artifacts::target_plan::uses_occurrence_local_modes(
        ability,
        catalog.schema_version(),
    ) {
        mode_body::at_checked_occurrence(&bodies, entry.instruction)
    } else {
        mode_body::at(&bodies, entry.instruction)
    }
}

#[cfg(feature = "native-game")]
pub fn next_operation<'a>(
    host: &dyn EffectsCoreHost,
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<Option<&'a Operation>, Error> {
    Ok(current_instruction(host, catalog, entry)?.map(|current| current.operation))
}

#[cfg(feature = "native-game")]
pub fn execute_v4_path(
    host: &dyn EffectsCoreHost,
    state: &mut np_rules_state_data::state::State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
) -> Result<EffectProgress, Error> {
    host.execute_v4_path(state, catalog, entry, path)
}

#[cfg(feature = "native-game")]
pub fn enqueue_reflexive_after(
    host: &dyn EffectsCoreHost,
    state: &mut np_rules_state_data::state::State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    committed_cause: Option<EventId>,
) -> Result<bool, Error> {
    host.enqueue_reflexive_after(state, catalog, entry, operation, committed_cause)
}

#[cfg(feature = "native-game")]
pub fn finish_damage(
    host: &dyn EffectsCoreHost,
    state: &mut np_rules_state_data::state::State,
    catalog: &Catalog,
    entry: &StackEntry,
    progress: DamageProgress,
) -> Result<EffectProgress, Error> {
    host.finish_damage(state, catalog, entry, progress)
}

#[cfg(feature = "native-game")]
pub fn finish_zone_change(
    host: &dyn EffectsCoreHost,
    state: &mut np_rules_state_data::state::State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: Option<&InstructionPath>,
    progress: ZoneProgress,
) -> Result<EffectProgress, Error> {
    host.finish_zone_change(state, catalog, entry, path, progress)
}

#[cfg(feature = "native-game")]
pub fn publish_draws_to(
    host: &dyn EffectsCoreHost,
    state: &mut np_rules_state_data::state::State,
    catalog: &Catalog,
    entry: &StackEntry,
    seat: SeatId,
    amount: u32,
) -> Result<(), Error> {
    host.publish_draws_to(state, catalog, entry, seat, amount)
}
