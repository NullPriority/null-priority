//! Executes one closed card instruction within the scheduler's transaction.

use super::actions;
use super::artifacts::quantity::{AmountExpr, BoundAmountRef};
use super::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, ActivationResult, ActivationTiming, CardId,
    CardType, Catalog, ControllerRelation, CounterKind, ObjectPredicate, Operation, RecipientRef,
    TargetRequirement, TriggerEvent,
};
use super::events::{
    self, DamageContinuation, DamageProgress, DamageProposal, DamageTarget, EventKind,
    ZoneContinuation, ZoneProgress, ZoneProposal,
};
use super::scheduler::{self, StackEntry, StackKind, TriggerReceiptId};
use super::state::{ObjectRef, SeatId, StackId, State, Zone};
use super::wire::{ChoiceSlot, Error, ErrorCode, ErrorContext, Selection, Target};
use serde::{Deserialize, Serialize};

mod amounts;
mod batch;
mod bindings;
mod modifiers;
mod optional;
mod tokens;
pub(crate) use optional::OptionalAnswer;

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
    Optional { request: optional::OptionalRequest },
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
        let parent = optional_parent(catalog, entry).ok()?;
        request.validate(entry, parent).ok()?;
        Some(&parent.body)
    }
    pub fn choice_slots(&self) -> Vec<ChoiceSlot> {
        vec![match &self.pending {
            PendingInstruction::Damage { continuation } => {
                scheduler::damage_replacement_slot(continuation.choice())
            }
            PendingInstruction::Zone { .. } => scheduler::zone_replacement_slot(),
            PendingInstruction::Optional { .. } => scheduler::optional_effect_slot(),
        }]
    }

    pub fn actor(&self) -> SeatId {
        match &self.pending {
            PendingInstruction::Damage { continuation } => continuation.choice().actor,
            PendingInstruction::Zone { continuation } => continuation.choice().actor,
            PendingInstruction::Optional { request } => request.actor(),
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
        Operation::Damage { .. } | Operation::DamageAmount { .. } => {
            creature
                || matches!(
                    requirement,
                    TargetRequirement::Player | TargetRequirement::AnyTarget
                )
        }
        Operation::ReturnToHand { .. } => {
            creature || matches!(requirement, TargetRequirement::OwnGraveyard { .. })
        }
        Operation::DestructionBatch { .. }
        | Operation::CreateToken { .. }
        | Operation::CreateTokenAmount { .. } => {
            creature
                || matches!(requirement, TargetRequirement::Object { predicate } if predicate.zones == [Zone::Battlefield])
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
                && instruction.uses_damage_source()
    })
}

fn has_targeted_damage_frame(catalog: &Catalog, kind: &AbilityKind) -> bool {
    matches!(kind, AbilityKind::Spell)
        || catalog.schema_version() >= 3
            && matches!(kind, AbilityKind::Activated { activation }
                if activation.result == ActivationResult::Stack
                    && activation.timing == ActivationTiming::Priority
                    && activation.cost.reserves_source() && !activation.cost.costs_mana())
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
    for (index, operation) in ability.instructions.iter().enumerate() {
        let expanded = matches!(
            operation,
            Operation::DamageAmount { .. }
                | Operation::DamageBatch { .. }
                | Operation::LifeBatch { .. }
                | Operation::DestructionBatch { .. }
                | Operation::OptionalControlled { .. }
                | Operation::AddSourceCounters { .. }
                | Operation::ModifySource { .. }
                | Operation::CreateTokenAmount { .. }
                | Operation::CreateToken {
                    recipient: Some(_),
                    ..
                }
        );
        if expanded && catalog.schema_version() < 3 {
            return Err(invalid_artifact(format!(
                "ability {} needs a versioned effect operand",
                ability.id
            )));
        }
        for amount in operation.amount_operands() {
            amount.validate()?;
            if matches!(
                amount,
                AmountExpr::Captured(
                    BoundAmountRef::AnnouncedX | BoundAmountRef::CommittedCastManaValue
                )
            ) {
                return Err(invalid_artifact(format!(
                    "ability {} lacks the declared amount scope",
                    ability.id
                )));
            }
            if let AmountExpr::Captured(BoundAmountRef::PaidObject { slot, .. }) = amount {
                if !ability
                    .costs
                    .as_ref()
                    .and_then(|cost| cost.object(*slot))
                    .is_some_and(|object| {
                        matches!(object, super::artifacts::cost::ObjectCost::Sacrifice { .. })
                    })
                {
                    return Err(invalid_artifact(
                        "paid amount requires its declared creature sacrifice slot",
                    ));
                }
            }
        }
        if let Some(slot) = operation.target_controller_slot() {
            if !index
                .checked_sub(1)
                .and_then(|previous| ability.instructions.get(previous))
                .is_some_and(|previous| {
                    matches!(
                        previous,
                        Operation::Destroy { .. } | Operation::DestructionBatch { .. }
                    ) && previous.target_slot() == Some(slot)
                })
            {
                return Err(invalid_artifact(
                    "target-controller token lacks preceding destruction of the same target",
                ));
            }
        }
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
            Operation::Damage { .. } | Operation::DamageAmount { .. }
                if !has_targeted_damage_frame(catalog, &ability.kind) =>
            {
                return Err(Error::unsupported(
                    "damage.nonspell_source",
                    ability.id.as_str(),
                    "targeted damage requires a spell, a sealed self-entry trigger, or a sealed V3 activation",
                ));
            }
            Operation::DamageTo { recipient, .. } if *recipient != RecipientRef::DeclaredAttack => {
                return Err(invalid_artifact(
                    "retained damage recipient is not its declared attack",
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
                       && !activation.cost.tap_source && !activation.cost.sacrifice_source)
                    && !(catalog.schema_version() >= 3
                        && matches!(
                            ability.kind,
                            AbilityKind::Triggered {
                                event: TriggerEvent::SelfEnteredBattlefield
                            }
                        )) =>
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
            Operation::CreateToken {
                token, recipient, ..
            }
            | Operation::CreateTokenAmount {
                token, recipient, ..
            } => {
                if recipient.as_ref().is_some_and(|value| {
                    !matches!(
                        value,
                        RecipientRef::Controller | RecipientRef::TargetController { .. }
                    )
                }) {
                    return Err(invalid_artifact(
                        "token creation has an unsupported controller binding",
                    ));
                }
                if catalog.token(token).is_none() {
                    return Err(invalid_artifact(format!(
                        "ability {} has no token definition for {token}",
                        ability.id
                    )));
                }
            }
            Operation::DamageBatch { batch }
                if !batch.has_closed_groups()
                    || !matches!(
                        ability.kind,
                        AbilityKind::Spell | AbilityKind::Triggered { .. }
                    ) =>
            {
                return Err(invalid_artifact(
                    "scoped damage lacks a proved source or disjoint group",
                ));
            }
            Operation::LifeBatch { batch }
                if !batch.has_closed_recipients()
                    || !matches!(
                        ability.kind,
                        AbilityKind::Spell | AbilityKind::Triggered { .. }
                    ) =>
            {
                return Err(invalid_artifact(
                    "scoped life lacks a proved source or recipients",
                ));
            }
            Operation::DestructionBatch { batch } if !batch.has_closed_recipients() => {
                return Err(invalid_artifact("destruction lacks a closed permanent set"));
            }
            Operation::OptionalControlled { optional }
                if !ability.targets.is_empty() || !optional.has_closed_body() =>
            {
                return Err(invalid_artifact(
                    "optional instruction lacks its proved controller or closed free body",
                ));
            }
            Operation::AddSourceCounters { .. }
                if !matches!(ability.kind, AbilityKind::Triggered { .. }) =>
            {
                return Err(invalid_artifact(
                    "source counter lacks its triggered battlefield binding",
                ));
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
                let keyword_only = modifier.power == 0 && modifier.toughness == 0;
                if predicate.zones != [Zone::Battlefield]
                    || (!keyword_only && !battlefield_creature(predicate))
                    || !modifier.is_valid()
                {
                    return Err(invalid_artifact(
                        "invalid fixed creature selection modifier",
                    ));
                }
            }
            Operation::ModifySource { modifier } => {
                if !modifier.is_valid()
                    || !ability.targets.is_empty()
                    || !(stack_activation(&ability.kind)
                        || matches!(ability.kind, AbilityKind::Triggered { .. }))
                {
                    return Err(invalid_artifact(
                        "fixed source modifier lacks a supported source frame",
                    ));
                }
            }
            _ => {}
        }
    }
    let aura_target = matches!(ability.kind, AbilityKind::Spell)
        && ability.targets.len() == 1
        && catalog
            .card_for_ability(&ability.id)
            .is_some_and(|card| card.aura_enchant.is_some());
    if !ability.targets.is_empty() && !uses_target && !aura_target {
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

fn damage_proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    target: Option<Target>,
) -> Result<Vec<DamageProposal>, Error> {
    let (amount, recipient) = match operation {
        Operation::Damage { .. } | Operation::DamageAmount { .. } => {
            bindings::validate_targeted_damage_source(entry)?;
            let recipient = match target {
                Some(Target::Player { seat }) => DamageTarget::Player(seat),
                Some(Target::Object { object }) => DamageTarget::Object(object),
                _ => return Err(invalid_state("damage needs an announced legal recipient")),
            };
            let amount = match operation {
                Operation::Damage { amount, .. } => *amount,
                Operation::DamageAmount { amount, .. } => {
                    amounts::magnitude(state, catalog, entry, amount)?
                }
                _ => unreachable!(),
            };
            (amount, Some(recipient))
        }
        Operation::DamageTo {
            amount,
            recipient: RecipientRef::DeclaredAttack,
        } => (*amount, bindings::declared_attack_recipient(state, entry)?),
        Operation::DamageBatch { batch } => {
            return batch::damage_proposals(state, catalog, entry, batch);
        }
        _ => {
            return Err(invalid_state(
                "damage continuation does not match the active operation",
            ));
        }
    };
    let Some(target) = recipient.filter(|_| amount != 0) else {
        return Ok(Vec::new());
    };
    let source = bindings::source_facts(state, catalog, entry)?
        .ok_or_else(|| invalid_state("damage lost its current or sealed source characteristics"))?;
    Ok(vec![DamageProposal {
        source,
        target,
        amount,
        combat: false,
    }])
}

fn cause(entry: &StackEntry) -> Option<events::EventId> {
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
    };
    EffectProgress::Pending(EffectDecision {
        actor: effect.actor(),
        continuation: effect,
    })
}

fn publish_draws(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    amount: u32,
) -> Result<(), Error> {
    let actor = entry.object.controller;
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
    let destination = match operation {
        Operation::ReturnToHand { .. } => Zone::Hand,
        Operation::Exile { .. } => Zone::Exile,
        Operation::DestructionBatch { batch } => {
            return batch::destruction_proposals(state, catalog, entry, batch);
        }
        Operation::Destroy { target } => {
            return batch::destruction_proposals(
                state,
                catalog,
                entry,
                &super::artifacts::recipient::DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot: *target },
                    regeneration: super::artifacts::recipient::RegenerationPolicy::Allowed,
                },
            );
        }
        _ => {
            return Err(invalid_state(
                "zone continuation does not match the active operation",
            ));
        }
    };
    Ok(vec![
        ZoneProposal::for_object(state, object_operand(target)?, destination, None)
            .map_err(invalid_state)?,
    ])
}

fn start_zone_change(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    target: Option<Target>,
) -> Result<EffectProgress, Error> {
    let proposals = movement_proposals(state, catalog, entry, operation, target)?;
    if proposals.is_empty() {
        return Ok(EffectProgress::Complete(InstructionOutcome::Skipped));
    }
    let progress = events::prepare_zone_change(state, proposals)
        .map_err(|error| effect_error(entry, error))?;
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
                .map_err(|error| effect_error(entry, error))?;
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

fn place_counters(
    state: &mut State,
    subject: ObjectRef,
    kind: CounterKind,
    count: u32,
) -> Result<(), Error> {
    if count == 0 {
        return Ok(());
    }
    let CounterKind::PlusOnePlusOne = kind;
    state
        .add_counters(subject, "+1/+1", count)
        .map_err(invalid_state)?;
    events::emit(
        state,
        EventKind::CounterPlaced {
            subject,
            counter: "+1/+1".into(),
            amount: count,
        },
    )
    .map_err(invalid_state)?;
    Ok(())
}

fn create_token_for(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    token: &CardId,
    count: u32,
    recipient: Option<&RecipientRef>,
) -> Result<EffectProgress, Error> {
    if count == 0 {
        return Ok(completed(false));
    }
    let Some(controller) = batch::token_controller(state, catalog, entry, recipient)? else {
        return Ok(completed(false));
    };
    tokens::create(state, catalog, entry, token, controller, count)?;
    Ok(completed(true))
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
    execute_instruction(state, catalog, entry, operation)
}

fn execute_instruction(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
) -> Result<EffectProgress, Error> {
    let target = if let Some(slot) = operation
        .target_slot()
        .filter(|_| operation.target_controller_slot().is_none())
    {
        let Some(target) = bindings::current_bound_target(state, entry, slot)? else {
            return Ok(completed(false));
        };
        Some(target)
    } else {
        None
    };
    let actor = entry.object.controller;
    match operation {
        Operation::Damage { .. }
        | Operation::DamageTo { .. }
        | Operation::DamageAmount { .. }
        | Operation::DamageBatch { .. } => {
            let proposals = damage_proposals(state, catalog, entry, operation, target)?;
            if proposals.is_empty() {
                return Ok(completed(false));
            }
            let progress = events::prepare_damage_with_catalog(state, catalog, proposals)
                .map_err(|error| effect_error(entry, error))?;
            return finish_damage(state, catalog, entry, progress);
        }
        Operation::Draw { amount } => publish_draws(state, catalog, entry, *amount)?,
        Operation::GainLife { amount } => {
            let source = bindings::source_facts(state, catalog, entry)?;
            events::apply_life_gain(state, catalog, actor, *amount, source)
                .map_err(|error| effect_error(entry, error))?;
        }
        Operation::LifeBatch { batch } => {
            batch::apply_life(state, catalog, entry, batch, cause(entry))?;
        }
        Operation::ReturnToHand { .. }
        | Operation::Destroy { .. }
        | Operation::Exile { .. }
        | Operation::DestructionBatch { .. } => {
            return start_zone_change(state, catalog, entry, operation, target);
        }
        Operation::AddCounters { kind, count, .. } => {
            place_counters(state, object_operand(target)?, *kind, *count)?;
        }
        Operation::AddSourceCounters { kind, count } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            place_counters(state, source, *kind, *count)?;
        }
        Operation::CreateToken {
            token,
            count,
            recipient,
        } => {
            return create_token_for(state, catalog, entry, token, *count, recipient.as_ref());
        }
        Operation::CreateTokenAmount {
            token,
            amount,
            recipient,
        } => {
            let count = amounts::magnitude(state, catalog, entry, amount)?;
            return create_token_for(state, catalog, entry, token, count, recipient.as_ref());
        }
        Operation::OptionalControlled { optional } => {
            let request = optional::OptionalRequest::prepare(entry, optional)?;
            return Ok(pending_effect(
                entry,
                PendingInstruction::Optional { request },
            ));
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
        Operation::ModifySource { modifier } => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(completed(false));
            };
            return Ok(completed(modifiers::modify_target(
                state, catalog, entry, source, modifier, None,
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
                .map_err(|error| effect_error(entry, error))
        }
        PendingInstruction::Zone { continuation } => {
            events::validate_zone_continuation(state, continuation)
                .map_err(|error| effect_error(entry, error))
        }
        PendingInstruction::Optional { .. } => Ok(()),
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
        EffectProgress::Pending(mut decision) => {
            decision.continuation.branch = Some(branch);
            Ok(EffectProgress::Pending(decision))
        }
        EffectProgress::Complete(outcome) => {
            let Some(next) = branch.committed_child(entry, parent, outcome)? else {
                return Ok(EffectProgress::Complete(outcome));
            };
            let progress =
                execute_instruction(state, catalog, entry, next.instruction(entry, parent)?)?;
            continue_optional(state, catalog, entry, next, progress)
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
    let operation = if let Some(branch) = effect.branch {
        branch.instruction(entry, optional_parent(catalog, entry)?)?
    } else {
        next_operation(catalog, entry)?
            .ok_or_else(|| invalid_state("suspended operation is missing"))?
    };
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
            Operation::Damage { .. }
            | Operation::DamageTo { .. }
            | Operation::DamageAmount { .. }
            | Operation::DamageBatch { .. },
        ) => {
            let expected = damage_proposals(state, catalog, entry, operation, target)?;
            if expected.is_empty() || continuation.proposals() != expected.as_slice() {
                return Err(invalid_state(
                    "damage continuation changed the original proposal",
                ));
            }
        }
        (PendingInstruction::Zone { continuation }, operation) => {
            let expected = movement_proposals(state, catalog, entry, operation, target)?;
            if expected.is_empty() || continuation.proposals() != expected.as_slice() {
                return Err(invalid_state(
                    "zone continuation changed the original proposal",
                ));
            }
        }
        (PendingInstruction::Optional { request }, Operation::OptionalControlled { optional })
            if effect.branch.is_none() =>
        {
            request.validate(entry, optional)?;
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
    let progress = match effect.pending {
        PendingInstruction::Damage { continuation } => {
            let selected = scheduler::decode_damage_replacement(continuation.choice(), selection)?;
            let progress =
                events::resume_damage_with_catalog(state, catalog, continuation, selected)
                    .map_err(|error| effect_error(entry, error))?;
            finish_damage(state, catalog, entry, progress)
        }
        PendingInstruction::Zone { continuation } => {
            let selected = scheduler::decode_zone_replacement(selection)?;
            let progress = events::resume_zone_change(state, continuation, selected)
                .map_err(|error| effect_error(entry, error))?;
            finish_zone_change(state, catalog, entry, progress)
        }
        PendingInstruction::Optional { request } => {
            let parent = optional_parent(catalog, entry)?;
            let reply = scheduler::decode_optional_effect(selection)?;
            let Some(branch) = request.choose(entry, parent, reply)? else {
                return Ok(completed(false));
            };
            let progress =
                execute_instruction(state, catalog, entry, branch.instruction(entry, parent)?)?;
            return continue_optional(state, catalog, entry, branch, progress);
        }
    }?;
    if let Some(branch) = effect.branch {
        continue_optional(state, catalog, entry, branch, progress)
    } else {
        Ok(progress)
    }
}
