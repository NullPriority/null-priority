//! Executes one closed card instruction within the scheduler's transaction.

use super::actions;
use super::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, ActivationResult, ActivationTiming, CardId,
    CardType, Catalog, ControllerRelation, CounterKind, Keyword, ObjectPredicate, Operation,
    RecipientRef, TargetRequirement, TriggerEvent,
};
use super::events::{
    self, DamageContinuation, DamageProgress, DamageProposal, DamageTarget, EventKind,
    ZoneContinuation, ZoneProgress, ZoneProposal,
};
use super::layers;
use super::scheduler::{self, StackEntry, StackKind, TriggerReceiptId};
use super::state::{ObjectRef, SeatId, StackId, State, StateError, Zone};
use super::wire::{ChoiceSlot, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};

mod bindings;
mod modifiers;
mod tokens;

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
    targets: Vec<Target>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    occurrence: Option<TriggerReceiptId>,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
enum PendingInstruction {
    Damage { continuation: DamageContinuation },
    Zone { continuation: ZoneContinuation },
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
            && self.targets == entry.object.targets
            && self.occurrence == entry.trigger_occurrence
    }
}

impl EffectContinuation {
    pub fn choice_slots(&self) -> Vec<ChoiceSlot> {
        vec![match &self.pending {
            PendingInstruction::Damage { continuation } => {
                scheduler::damage_replacement_slot(continuation.choice())
            }
            PendingInstruction::Zone { .. } => scheduler::zone_replacement_slot(),
        }]
    }

    pub fn actor(&self) -> SeatId {
        match &self.pending {
            PendingInstruction::Damage { continuation } => continuation.choice().actor,
            PendingInstruction::Zone { continuation } => continuation.choice().actor,
        }
    }
}

fn invalid_state(error: impl std::fmt::Display) -> Error {
    Error::new(ErrorCode::InvalidState, error.to_string())
}

fn invalid_artifact(detail: impl Into<String>) -> Error {
    Error::new(ErrorCode::InvalidArtifact, detail)
}

fn event_error(entry: &StackEntry, capability: &str, error: events::EventError) -> Error {
    match error {
        events::EventError::Unsupported(detail) => Error::unsupported(
            capability,
            entry
                .object
                .program
                .ability
                .as_deref()
                .unwrap_or(&entry.object.program.card),
            detail,
        ),
        other => invalid_state(other),
    }
}

fn stack_activation(kind: &AbilityKind) -> bool {
    matches!(kind, AbilityKind::Activated { activation } if activation.result == ActivationResult::Stack)
}

fn battlefield_creature(predicate: &ObjectPredicate) -> bool {
    predicate.zones == [Zone::Battlefield]
        && (predicate.types_all.contains(&CardType::Creature)
            || predicate.types_any == [CardType::Creature])
}

fn operation_target_is_supported(operation: &Operation, requirement: &TargetRequirement) -> bool {
    let creature = matches!(requirement, TargetRequirement::Creature)
        || matches!(requirement, TargetRequirement::Object { predicate } if battlefield_creature(predicate));
    match operation {
        Operation::Damage { .. } => {
            creature
                || matches!(
                    requirement,
                    TargetRequirement::Player | TargetRequirement::AnyTarget
                )
        }
        Operation::CounterStackTarget { .. } => matches!(
            requirement,
            TargetRequirement::StackSpell { exclude_self: true }
        ),
        Operation::AttachSource { .. } => {
            matches!(requirement, TargetRequirement::Object { predicate }
            if battlefield_creature(predicate) && predicate.controller == ControllerRelation::ContextController)
        }
        Operation::ModifyTarget {
            modifier,
            condition,
            ..
        } => {
            let permanent = creature
                || matches!(requirement, TargetRequirement::Object { predicate }
                if predicate.zones == [Zone::Battlefield]);
            let keyword_only = modifier.power == 0 && modifier.toughness == 0;
            permanent
                && (keyword_only
                    || creature
                    || condition.as_ref().is_some_and(battlefield_creature))
        }
        _ => creature,
    }
}

pub fn uses_trigger_context(ability: &AbilityDefinition) -> bool {
    ability.instructions.iter().any(|instruction| {
        matches!(instruction, Operation::DamageTo { .. })
            || matches!(ability.kind, AbilityKind::Triggered { .. })
                && matches!(instruction, Operation::Damage { .. })
    })
}

fn has_targeted_damage_frame(catalog: &Catalog, kind: &AbilityKind) -> bool {
    matches!(kind, AbilityKind::Spell)
        || catalog.schema_version() >= 2
            && matches!(
                kind,
                AbilityKind::Triggered {
                    event: TriggerEvent::SelfEnteredBattlefield
                }
            )
}

/// Check the executable operand shape after catalog indexes have been built.
pub fn validate_ability_operations(
    catalog: &Catalog,
    ability: &AbilityDefinition,
) -> Result<(), Error> {
    if ability.targets.len() > 1 {
        return Err(invalid_artifact(format!(
            "ability {} has more than one target",
            ability.id
        )));
    }
    if !matches!(
        ability.kind,
        AbilityKind::Spell | AbilityKind::Triggered { .. }
    ) && !stack_activation(&ability.kind)
        && (!ability.instructions.is_empty() || !ability.targets.is_empty())
    {
        return Err(invalid_artifact(format!(
            "ability {} has instructions on a nonresolving ability",
            ability.id
        )));
    }
    let mut uses_target = false;
    for operation in &ability.instructions {
        if let Some(slot) = operation.target_slot() {
            let requirement = ability.targets.get(slot).ok_or_else(|| {
                invalid_artifact(format!(
                    "ability {} refers to missing target slot {slot}",
                    ability.id
                ))
            })?;
            uses_target = true;
            if !operation_target_is_supported(operation, requirement) {
                return Err(invalid_artifact(format!(
                    "ability {} has an incompatible target for {operation:?}",
                    ability.id
                )));
            }
        }
        match operation {
            Operation::Damage { .. } if !has_targeted_damage_frame(catalog, &ability.kind) => {
                return Err(Error::unsupported(
                    "damage.nonspell_source",
                    ability.id.as_str(),
                    "targeted damage requires a spell or a sealed self-entry trigger",
                ));
            }
            Operation::DamageTo {
                recipient: RecipientRef::DeclaredAttack,
                ..
            } if !matches!(
                ability.kind,
                AbilityKind::Triggered {
                    event: TriggerEvent::Attacked { .. } | TriggerEvent::SelfAttacked
                }
            ) =>
            {
                return Err(invalid_artifact(format!(
                    "ability {} lacks an attack occurrence binding",
                    ability.id
                )));
            }
            Operation::CounterStackTarget { .. } if !matches!(ability.kind, AbilityKind::Spell) => {
                return Err(invalid_artifact(format!(
                    "ability {} is outside the supported spell counter form",
                    ability.id
                )));
            }
            Operation::AttachSource { .. }
                if !matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.result == ActivationResult::Stack && activation.timing == ActivationTiming::Sorcery
                       && !activation.cost.tap_source && !activation.cost.sacrifice_source) =>
            {
                return Err(invalid_artifact(format!(
                    "ability {} does not have a supported equip payment",
                    ability.id
                )));
            }
            Operation::GainLife { amount } if i32::try_from(*amount).is_err() => {
                return Err(invalid_artifact(format!(
                    "ability {} has a life gain outside the signed life range",
                    ability.id
                )));
            }
            Operation::CreateToken { token, .. } => {
                if catalog.token(token).is_none() {
                    return Err(invalid_artifact(format!(
                        "ability {} has no token definition for {token}",
                        ability.id
                    )));
                }
            }
            Operation::ModifyTarget {
                modifier,
                condition,
                ..
            } => {
                if let Some(predicate) = condition {
                    predicate.validate()?;
                    if predicate.zones != [Zone::Battlefield] {
                        return Err(invalid_artifact(
                            "target modifier condition is outside the battlefield",
                        ));
                    }
                }
                if !modifier.is_valid() {
                    return Err(invalid_artifact("invalid temporary target modifier"));
                }
            }
            Operation::ModifySelection {
                predicate,
                modifier,
            } => {
                predicate.validate()?;
                if !battlefield_creature(predicate) || !modifier.is_valid() {
                    return Err(invalid_artifact(
                        "invalid fixed creature selection modifier",
                    ));
                }
            }
            _ => {}
        }
    }
    if !ability.targets.is_empty() && !uses_target {
        return Err(invalid_artifact(format!(
            "ability {} declares an unused target",
            ability.id
        )));
    }
    Ok(())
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
    if !matches!(
        (&entry.object.kind, &ability.kind),
        (StackKind::Spell, AbilityKind::Spell)
            | (StackKind::TriggeredAbility, AbilityKind::Triggered { .. })
    ) && !(entry.object.kind == StackKind::ActivatedAbility && stack_activation(&ability.kind))
    {
        return Err(invalid_state(format!(
            "stack entry cannot resolve ability {ability_id} of this kind"
        )));
    }
    Ok(Some(ability))
}

fn target_bindings<'a>(
    ability: Option<&'a AbilityDefinition>,
    entry: &StackEntry,
) -> Result<&'a [TargetRequirement], Error> {
    let requirements = ability.map_or(&[][..], |ability| ability.targets.as_slice());
    if entry.object.targets.len() != requirements.len() {
        return Err(invalid_state(
            "resolving entry lost its announced target slots",
        ));
    }
    Ok(requirements)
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
    for (requirement, target) in requirements.iter().zip(&entry.object.targets) {
        if actions::target_is_legal(
            state,
            catalog,
            bindings::target_context(entry),
            requirement,
            target,
        )? {
            return Ok(true);
        }
    }
    Ok(false)
}

fn next_operation<'a>(
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<Option<&'a Operation>, Error> {
    let ability = resolution_ability(catalog, entry)?;
    target_bindings(ability, entry)?;
    let operations = ability.map_or(&[][..], |ability| ability.instructions.as_slice());
    if entry.instruction > operations.len() {
        return Err(invalid_state(
            "resolving instruction cursor is out of bounds",
        ));
    }
    Ok(operations.get(entry.instruction))
}

fn object_operand(target: Option<Target>) -> Result<ObjectRef, Error> {
    match target {
        Some(Target::Object { object }) => Ok(object),
        _ => Err(invalid_state(
            "operation needs an announced object incarnation",
        )),
    }
}

fn damage_proposal(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    target: Option<Target>,
) -> Result<Option<DamageProposal>, Error> {
    let (amount, recipient) = match operation {
        Operation::Damage { amount, .. } => {
            bindings::validate_targeted_damage_source(entry)?;
            let recipient = match target {
                Some(Target::Player { seat }) => DamageTarget::Player(seat),
                Some(Target::Object { object }) => DamageTarget::Object(object),
                _ => return Err(invalid_state("damage needs an announced legal recipient")),
            };
            (*amount, Some(recipient))
        }
        Operation::DamageTo {
            amount,
            recipient: RecipientRef::DeclaredAttack,
        } => (*amount, bindings::declared_attack_recipient(state, entry)?),
        _ => {
            return Err(invalid_state(
                "damage continuation does not match the active operation",
            ));
        }
    };
    let Some(target) = recipient.filter(|_| amount != 0) else {
        return Ok(None);
    };
    let source = bindings::source_facts(state, catalog, entry)?
        .ok_or_else(|| invalid_state("damage lost its current or sealed source characteristics"))?;
    Ok(Some(DamageProposal {
        source,
        target,
        amount,
        combat: false,
    }))
}

fn finish_damage(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    progress: DamageProgress,
) -> Result<EffectProgress, Error> {
    match progress {
        DamageProgress::Complete(draft) => {
            let cause = entry
                .trigger_occurrence
                .map(|receipt| receipt.discovery.unwrap_or(receipt.cause));
            events::commit_damage_with_catalog_cause(state, catalog, draft, cause)
                .map_err(|error| event_error(entry, "damage.event", error))?;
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
    };
    EffectProgress::Pending(EffectDecision {
        actor: effect.actor(),
        continuation: effect,
    })
}

fn publish_draws(state: &mut State, entry: &StackEntry, amount: u32) -> Result<(), Error> {
    let count = usize::try_from(amount).map_err(invalid_state)?;
    let actor = entry.object.controller;
    let drawn = state.draw(actor, count).map_err(|error| match error {
        StateError::Unsupported(detail) => Error::unsupported(
            "zone.draw.library_to_hand",
            entry
                .object
                .program
                .ability
                .as_deref()
                .unwrap_or(&entry.object.program.card),
            detail,
        ),
        other => invalid_state(other),
    })?;
    for _ in drawn {
        events::emit(state, EventKind::CardDrawn { seat: actor }).map_err(invalid_state)?;
    }
    Ok(())
}

fn zone_proposal(
    state: &State,
    operation: &Operation,
    target: ObjectRef,
) -> Result<ZoneProposal, Error> {
    let destination = match operation {
        Operation::ReturnToHand { .. } => Zone::Hand,
        Operation::Destroy { .. } => Zone::Graveyard,
        Operation::Exile { .. } => Zone::Exile,
        _ => {
            return Err(invalid_state(
                "zone continuation does not match the active operation",
            ));
        }
    };
    ZoneProposal::for_object(state, target, destination, None).map_err(invalid_state)
}

fn start_zone_change(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    target: ObjectRef,
) -> Result<EffectProgress, Error> {
    if matches!(operation, Operation::Destroy { .. })
        && layers::current_characteristics(state, catalog, target)?
            .is_some_and(|facts| facts.has_keyword(Keyword::Indestructible))
    {
        return Ok(EffectProgress::Complete(InstructionOutcome::Skipped));
    }
    let proposal = zone_proposal(state, operation, target)?;
    let progress = events::prepare_zone_change(state, vec![proposal])
        .map_err(|error| event_error(entry, "zone.change", error))?;
    finish_zone_change(state, catalog, entry, progress)
}

fn finish_zone_change(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    progress: ZoneProgress,
) -> Result<EffectProgress, Error> {
    match progress {
        ZoneProgress::Complete(draft) => {
            events::commit_zone_change(state, catalog, draft)
                .map_err(|error| event_error(entry, "zone.change", error))?;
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
    let Some(operation) = next_operation(catalog, entry)? else {
        return Ok(EffectProgress::Complete(InstructionOutcome::Exhausted));
    };
    let target = if let Some(slot) = operation.target_slot() {
        let Some(target) = bindings::current_bound_target(state, entry, slot)? else {
            return Ok(completed(false));
        };
        Some(target)
    } else {
        None
    };
    let actor = entry.object.controller;
    match operation {
        Operation::Damage { .. } | Operation::DamageTo { .. } => {
            let Some(proposal) = damage_proposal(state, catalog, entry, operation, target)? else {
                return Ok(completed(false));
            };
            let progress = events::prepare_damage_with_catalog(state, catalog, vec![proposal])
                .map_err(|error| event_error(entry, "damage.event", error))?;
            return finish_damage(state, catalog, entry, progress);
        }
        Operation::Draw { amount } => publish_draws(state, entry, *amount)?,
        Operation::GainLife { amount } => {
            let source = bindings::source_facts(state, catalog, entry)?;
            events::apply_life_gain(state, catalog, actor, *amount, source)
                .map_err(|error| event_error(entry, "life.change.effect", error))?;
        }
        Operation::ReturnToHand { .. } | Operation::Destroy { .. } | Operation::Exile { .. } => {
            return start_zone_change(state, catalog, entry, operation, object_operand(target)?);
        }
        Operation::AddCounters {
            kind: CounterKind::PlusOnePlusOne,
            count,
            ..
        } => {
            if *count != 0 {
                let subject = object_operand(target)?;
                state
                    .add_counters(subject, "+1/+1", *count)
                    .map_err(invalid_state)?;
                events::emit(
                    state,
                    EventKind::CounterPlaced {
                        subject,
                        counter: "+1/+1".into(),
                        amount: *count,
                    },
                )
                .map_err(invalid_state)?;
            }
        }
        Operation::CreateToken { token, count } => {
            tokens::create(state, catalog, entry, token, *count)?;
        }
        Operation::CounterStackTarget { .. } => {
            let Some(Target::Stack { stack }) = target else {
                return Err(invalid_state("counter operation requires a stack target"));
            };
            return Ok(completed(scheduler::counter_stack(
                catalog, state, entry, stack,
            )?));
        }
        Operation::AttachSource { .. } => {
            return Ok(completed(modifiers::attach_source(
                state,
                catalog,
                entry,
                object_operand(target)?,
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
        Operation::ModifySelection {
            predicate,
            modifier,
        } => {
            return Ok(completed(modifiers::modify_selection(
                state, catalog, entry, predicate, modifier,
            )?));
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
                .map_err(|error| event_error(entry, "damage.event", error))
        }
        PendingInstruction::Zone { continuation } => {
            events::validate_zone_continuation(state, continuation)
                .map_err(|error| event_error(entry, "zone.change", error))
        }
    }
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
    let operation = next_operation(catalog, entry)?
        .ok_or_else(|| invalid_state("suspended operation is missing"))?;
    let target = if let Some(slot) = operation.target_slot() {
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
            Operation::Damage { .. } | Operation::DamageTo { .. },
        ) => {
            let expected = damage_proposal(state, catalog, entry, operation, target)?
                .ok_or_else(|| invalid_state("suspended damage lost its recipient"))?;
            if continuation.proposals() != std::slice::from_ref(&expected) {
                return Err(invalid_state(
                    "damage continuation changed the original proposal",
                ));
            }
        }
        (PendingInstruction::Zone { continuation }, operation) => {
            let expected = zone_proposal(state, operation, object_operand(target)?)?;
            if continuation.proposals() != std::slice::from_ref(&expected) {
                return Err(invalid_state(
                    "zone continuation changed the original proposal",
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

pub fn resume_instruction(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    effect: EffectContinuation,
    selection: &Selection,
) -> Result<EffectProgress, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("effects.resume");
    validate_continuation_binding(state, catalog, entry, &effect)?;
    match effect.pending {
        PendingInstruction::Damage { continuation } => {
            let selected = scheduler::decode_damage_replacement(continuation.choice(), selection)?;
            let progress =
                events::resume_damage_with_catalog(state, catalog, continuation, selected)
                    .map_err(|error| event_error(entry, "damage.event", error))?;
            finish_damage(state, catalog, entry, progress)
        }
        PendingInstruction::Zone { continuation } => {
            let selected = scheduler::decode_zone_replacement(selection)?;
            let progress = events::resume_zone_change(state, continuation, selected)
                .map_err(|error| event_error(entry, "zone.change", error))?;
            finish_zone_change(state, catalog, entry, progress)
        }
    }
}
