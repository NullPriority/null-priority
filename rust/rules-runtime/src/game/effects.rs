//! Executes one closed card instruction within the scheduler's transaction.

use super::actions;
use super::artifacts::instruction_path::{InstructionBranch, InstructionPath, MAX_CHILD_DEPTH};
use super::artifacts::library::LibraryInstruction;
use super::artifacts::quantity::{AmountExpr, BoundAmountRef};
use super::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, ActivationResult, ActivationTiming, CardId,
    CardType, Catalog, ControllerRelation, CounterKind, ObjectPredicate, Operation, RecipientRef,
    TargetRequirement, TriggerEvent,
};
use super::events::{
    self, DamageContinuation, DamageProgress, ZoneContinuation, ZoneProgress, ZoneProposal,
};
use super::scheduler::{self, StackEntry, StackKind, TriggerReceiptId};
use super::state::{ObjectRef, SeatId, StackId, State, Zone};
use super::wire::{ChoiceSlot, Error, ErrorCode, ErrorContext, Selection, Target};
use serde::{Deserialize, Serialize};

mod amounts;
mod batch;
mod bindings;
mod library;
pub(crate) use library::AuthorizedLibraryPrompt;
mod modifiers;
mod normalized;
mod optional;
mod path;
mod tokens;
mod zone_results;
pub(crate) use optional::OptionalAnswer;

#[cfg(test)]
mod library_tests;
#[cfg(test)]
mod ordered_tests;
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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    instruction_path: Option<InstructionPath>,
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
    Library { request: library::LibraryRequest },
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
            PendingInstruction::Zone { .. } => scheduler::zone_replacement_slot(),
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

    pub fn actor(&self) -> SeatId {
        match &self.pending {
            PendingInstruction::Damage { continuation } => continuation.choice().actor,
            PendingInstruction::Zone { continuation } => continuation.choice().actor,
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
        Operation::TapTarget { .. } => {
            matches!(requirement, TargetRequirement::Object { predicate }
            if battlefield_creature(predicate) && predicate.controller == ControllerRelation::Opponent)
        }
        Operation::Reanimate { .. } => {
            matches!(requirement, TargetRequirement::OwnGraveyard { predicate, maximum_mana_value: Some(3) }
            if predicate.zones == [Zone::Graveyard] && predicate.types_any == [CardType::Creature])
        }
        Operation::OptionalControlled { optional } => optional
            .body
            .first()
            .is_some_and(|child| operation_target_is_supported(child, requirement)),
        Operation::Damage { .. } | Operation::DamageAmount { .. } => {
            creature
                || matches!(
                    requirement,
                    TargetRequirement::Player | TargetRequirement::AnyTarget
                )
        }
        Operation::Exile { .. } => {
            creature
                || matches!(requirement, TargetRequirement::Object { predicate }
                if predicate.zones == [Zone::Graveyard])
        }
        Operation::ReturnToHand { .. } => {
            creature
                || matches!(requirement, TargetRequirement::OwnGraveyard { .. })
                || matches!(requirement, TargetRequirement::Object { predicate } if predicate.zones == [Zone::Battlefield])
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

fn tapped_controller_source(kind: &AbilityKind) -> bool {
    matches!(kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) }
        if subscription.source == events::SourceRoster::Battlefield
            && subscription.cardinality == events::Cardinality::EachMember
            && subscription.limit.is_none()
            && subscription.intervening.is_none()
            && matches!(&subscription.timing, events::Timing::Tap {
                subject: events::SubjectRelation::Source,
                predicate,
                becomes_tapped: true,
                mana_scope: events::TapManaScope::AnyTap,
            } if predicate == &ObjectPredicate { zones: vec![Zone::Battlefield], ..ObjectPredicate::default() }))
}

/// Check the executable operand shape after catalog indexes have been built.
pub fn validate_ability_operations(
    catalog: &Catalog,
    ability: &AbilityDefinition,
) -> Result<(), Error> {
    validate_instruction_body(catalog, ability, &ability.targets, &ability.instructions)?;
    for mode in &ability.modes {
        validate_instruction_body(catalog, ability, &mode.targets, &mode.instructions)?;
    }
    Ok(())
}

fn validate_instruction_body(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
) -> Result<(), Error> {
    let current = catalog.schema_version() >= 4;
    let creature_damage =
        current && matches!(instructions, [Operation::CreaturePowerDamage { .. }]);
    if targets.len() > if creature_damage { 2 } else { 1 } {
        return Err(invalid_artifact(format!(
            "ability {} has more targets than its represented body",
            ability.id
        )));
    }
    if !matches!(
        ability.kind,
        AbilityKind::Spell | AbilityKind::Triggered { .. }
    ) && !stack_activation(&ability.kind)
        && (!instructions.is_empty() || !targets.is_empty())
    {
        return Err(invalid_artifact(format!(
            "ability {} has instructions on a nonresolving ability",
            ability.id
        )));
    }
    let mut uses_target = false;
    for (index, operation) in instructions.iter().enumerate() {
        validate_result_operands(catalog, ability, targets, instructions, operation)?;
        uses_target |= matches!(operation, Operation::CreaturePowerDamage { .. });
        if matches!(
            operation,
            Operation::Library { .. } | Operation::Sequence { .. } | Operation::Conditional { .. }
        ) {
            if catalog.schema_version() < 4 {
                return Err(invalid_artifact(
                    "ordered and library operands require the current artifact version",
                ));
            }
            validate_v4_body(ability, targets, operation, 0)?;
        }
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
            if matches!(amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX))
                && (catalog.schema_version() < 4
                    || !matches!(ability.kind, AbilityKind::Spell)
                    || !ability
                        .costs
                        .as_ref()
                        .is_some_and(|costs| costs.x_units > 0))
            {
                return Err(invalid_artifact(
                    "X operand lacks its exact declared spell price",
                ));
            }
            if matches!(
                amount,
                AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue)
            ) {
                return Err(invalid_artifact(format!(
                    "ability {} lacks the declared amount scope",
                    ability.id
                )));
            }
            if matches!(
                amount,
                AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat { .. })
            ) && !matches!(operation, Operation::GainLifeAmount { .. })
            {
                return Err(invalid_artifact(
                    "retained zone result is outside its authorized life operand",
                ));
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
                .and_then(|previous| instructions.get(previous))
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
            let requirement = targets.get(slot).ok_or_else(|| {
                invalid_artifact(format!(
                    "ability {} refers to missing target slot {slot}",
                    ability.id
                ))
            })?;
            uses_target = true;
            let graveyard_exile = matches!(operation, Operation::Exile { .. })
                && matches!(requirement, TargetRequirement::Object { predicate } if predicate.zones == [Zone::Graveyard]);
            if !operation_target_is_supported(operation, requirement)
                || (graveyard_exile && (!current || !matches!(ability.kind, AbilityKind::Spell)))
                || (!current
                    && matches!(operation, Operation::ReturnToHand { .. })
                    && matches!(requirement, TargetRequirement::Object { predicate } if !battlefield_creature(predicate)))
            {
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
            Operation::DamageTo {
                amount,
                recipient: RecipientRef::Controller,
            } if !current
                || *amount == 0
                || !targets.is_empty()
                || !tapped_controller_source(&ability.kind) =>
            {
                return Err(invalid_artifact(
                    "controller damage requires its exact committed self-tap subscription",
                ));
            }
            Operation::DamageTo { recipient, .. }
                if !matches!(
                    recipient,
                    RecipientRef::DeclaredAttack | RecipientRef::Controller
                ) =>
            {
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
                if !optional.has_closed_body()
                    || (optional.body[0].target_slot().is_some() != !targets.is_empty())
                    || (!targets.is_empty()
                        && (!current
                            || !matches!(
                                ability.kind,
                                AbilityKind::Triggered {
                                    event: TriggerEvent::SelfEnteredBattlefield
                                }
                            ))) =>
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
                    || !targets.is_empty()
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
        && targets.len() == 1
        && catalog
            .card_for_ability(&ability.id)
            .is_some_and(|card| card.aura_enchant.is_some());
    if !targets.is_empty() && !uses_target && !aura_target {
        return Err(invalid_artifact(format!(
            "ability {} declares an unused target",
            ability.id
        )));
    }
    Ok(())
}

fn validate_result_operands(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    operation: &Operation,
) -> Result<(), Error> {
    use crate::game::combat::creature_damage::CreatureDamageMode;
    let source = matches!(ability.kind, AbilityKind::Spell);
    let supported = match operation {
        Operation::GainLifeAmount { .. } => {
            source
                && matches!(
                    instructions,
                    [
                        Operation::Exile { target: 0 },
                        Operation::GainLifeAmount {
                            amount: AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
                                slot: 0,
                                characteristic: super::artifacts::quantity::EffectiveStat::Power
                            }),
                            recipient: RecipientRef::TargetController { slot: 0 }
                        }
                    ]
                )
                && (targets == [TargetRequirement::Creature]
                    || matches!(targets, [TargetRequirement::Object { predicate }] if battlefield_creature(predicate)))
        }
        Operation::Reanimate { .. } => source,
        Operation::TapTarget { .. } => matches!(
            ability.kind,
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield
            }
        ),
        Operation::CreaturePowerDamage {
            source: striker,
            recipient,
            mode,
        } => {
            if !source || (*striker, *recipient) != (0, 1) || instructions.len() != 1 {
                return Err(invalid_artifact(
                    "creature damage requires two distinct authored roles in one spell",
                ));
            }
            matches!(targets, [
                TargetRequirement::Object { predicate: from },
                TargetRequirement::Object { predicate: to },
            ] if battlefield_creature(from)
                && from.controller == ControllerRelation::ContextController
                && to.zones == [Zone::Battlefield] && to.controller == ControllerRelation::Opponent
                && match mode {
                    CreatureDamageMode::OneSided => to.types_any == [CardType::Creature, CardType::Planeswalker],
                    CreatureDamageMode::Fight => battlefield_creature(to),
                })
        }
        _ => return Ok(()),
    };
    if catalog.schema_version() < 4 || !supported {
        return Err(invalid_artifact(
            "effect requires its exact V4 source, target roles, and ordered result body",
        ));
    }
    Ok(())
}

// Check actual admitted family children, preserving legacy operand validation.
fn validate_v4_body(
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    operation: &Operation,
    depth: usize,
) -> Result<(), Error> {
    if depth > MAX_CHILD_DEPTH {
        return Err(invalid_artifact(
            "ordered body exceeds the admitted child path",
        ));
    }
    match operation {
        Operation::Library { instruction }
            if instruction.is_closed()
                && (matches!(ability.kind, AbilityKind::Spell)
                    || stack_activation(&ability.kind)) =>
        {
            if matches!(instruction, LibraryInstruction::SearchBasicLand { .. })
                && !targets.is_empty()
            {
                return Err(invalid_artifact(
                    "basic-land search cannot invent another target or player",
                ));
            }
        }
        Operation::Sequence { body } if !body.is_empty() => {
            for child in body {
                validate_v4_body(ability, targets, child, depth + 1)?;
            }
        }
        Operation::Conditional {
            condition: super::artifacts::instruction_path::EffectCondition::PaidKicker,
            then_body,
            else_body,
        } if matches!(ability.kind, AbilityKind::Spell)
            && ability
                .costs
                .as_ref()
                .is_some_and(|costs| costs.kicker.is_some())
            && matches!(then_body.as_slice(), [Operation::Draw { amount }] if *amount > 0)
            && else_body.is_empty() =>
        {
            validate_v4_body(ability, targets, &then_body[0], depth + 1)?;
        }
        Operation::Draw { amount } if depth > 0 && *amount > 0 => {}
        _ => {
            return Err(invalid_artifact(
                "ordered child, condition, quantity, or library scope is outside the admitted shape",
            ));
        }
    }
    Ok(())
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
    let body = actions::bound_ability_body(ability, entry.paid_cost.as_ref())?.instructions;
    for operation in body {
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
    let requirements = match ability {
        Some(ability) => actions::bound_ability_body(ability, entry.paid_cost.as_ref())?.targets,
        None => &[],
    };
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
    Ok(actions::surviving_targets(
        state,
        catalog,
        bindings::target_context(entry),
        requirements,
        &entry.object.targets,
    )?
    .iter()
    .any(Option::is_some))
}

fn next_operation<'a>(
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<Option<&'a Operation>, Error> {
    let operations = if let Some(ability) = resolution_ability(catalog, entry)? {
        let body = actions::bound_ability_body(ability, entry.paid_cost.as_ref())?;
        if body.targets.len() != entry.object.targets.len() {
            return Err(invalid_state(
                "resolving entry lost its announced target slots",
            ));
        }
        body.instructions
    } else {
        target_bindings(None, entry)?;
        &[]
    };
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
        instruction_path: None,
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
    entry: &StackEntry,
    operation: &Operation,
    target: Option<Target>,
) -> Result<Vec<ZoneProposal>, Error> {
    let destination = match operation {
        Operation::ReturnToHand { .. } => Zone::Hand,
        Operation::Exile { .. } => Zone::Exile,
        _ => {
            return Err(invalid_state(
                "zone continuation does not match the active operation",
            ));
        }
    };
    Ok(vec![
        ZoneProposal::for_object(state, object_operand(target)?, destination, None)
            .map_err(|error| effect_error(entry, error))?,
    ])
}

fn start_zone_change(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    target: Option<Target>,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    let proposals = movement_proposals(state, entry, operation, target)?;
    if proposals.is_empty() {
        return Ok(EffectProgress::Complete(InstructionOutcome::Skipped));
    }
    let progress = events::prepare_zone_change(state, proposals)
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
            events::commit_zone_change_with_demands(state, catalog, draft, demands)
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
    entry: &StackEntry,
    subject: ObjectRef,
    kind: CounterKind,
    count: u32,
) -> Result<(), Error> {
    if count == 0 {
        return Ok(());
    }
    let prepared = events::prepare_resolved_counters(
        state,
        vec![events::ResolvedCounterLeg {
            object: subject,
            counter: kind,
            direction: events::CounterDirection::Place,
            amount: count,
            cause: None,
        }],
    )
    .map_err(|error| effect_error(entry, error))?;
    events::commit_counters(state, prepared).map_err(|error| effect_error(entry, error))?;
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
    if catalog.schema_version() >= 4 {
        let path = InstructionPath::flat(entry.instruction)
            .ok_or_else(|| invalid_state("effect instruction index exceeds its path"))?;
        return execute_v4_path(state, catalog, entry, path);
    }
    let path = InstructionPath::flat(entry.instruction)
        .ok_or_else(|| invalid_state("effect instruction has no stable root path"))?;
    execute_instruction(state, catalog, entry, operation, &path)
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
                if let Some(child) = path::select_branch(catalog, entry, operation, &current)? {
                    current = child;
                    continue;
                }
                completed(false)
            }
            Operation::Library { instruction } => {
                match library::begin(state, catalog, entry, current.clone(), *instruction)? {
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
                decision.continuation.instruction_path = Some(current);
                return Ok(EffectProgress::Pending(decision));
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
    match operation {
        Operation::Damage { .. }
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
        Operation::Draw { amount } => publish_draws(state, catalog, entry, *amount)?,
        Operation::ReturnToHand { .. } | Operation::Exile { .. } => {
            return start_zone_change(state, catalog, entry, operation, target, path);
        }
        Operation::Reanimate { .. } => {
            zone_results::reanimate(state, catalog, entry, object_operand(target)?)?;
        }
        Operation::TapTarget { .. } => {
            let changed = events::commit_ordinary_tap(
                state,
                catalog,
                object_operand(target)?,
                true,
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
        Operation::Library { .. } | Operation::Sequence { .. } | Operation::Conditional { .. } => {
            return Err(invalid_state(
                "ordered operation requires the authenticated V4 path",
            ));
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
        PendingInstruction::Optional { .. } | PendingInstruction::Library { .. } => Ok(()),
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
    let active_path = if let PendingInstruction::Library { request } = &effect.pending {
        if effect.branch.is_some() || effect.instruction_path.is_some() {
            return Err(invalid_state(
                "library continuation carries a duplicate active path",
            ));
        }
        request.path().clone()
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
    let operation = path::operation_at(catalog, entry, &active_path)?;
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
        (PendingInstruction::Zone { continuation }, operation) => {
            let expected = match normalized::prepare(state, catalog, entry, &active_path)? {
                Some(batch::canonical::PreparedCanonicalEffect::Destruction(proposals)) => {
                    proposals
                }
                None => movement_proposals(state, entry, operation, target)?,
                _ => {
                    return Err(invalid_state(
                        "suspended movement names an unrelated effect",
                    ));
                }
            };
            if expected.is_empty() || continuation.proposals() != expected.as_slice() {
                return Err(invalid_state(
                    "zone continuation changed the original proposal",
                ));
            }
        }
        (PendingInstruction::Library { request }, Operation::Library { .. }) => {
            request.validate(state, catalog, entry)?;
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
    let ordered = match &effect.pending {
        PendingInstruction::Library { request } => Some(request.path().clone()),
        _ => effect.instruction_path.clone(),
    };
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
            finish_zone_change(state, catalog, entry, ordered.as_ref(), progress)
        }
        PendingInstruction::Library { request } => {
            request.resume(state, catalog, entry, selection)?;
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
                    return execute_v4_path(state, catalog, entry, child);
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
                decision.continuation.instruction_path = Some(active_path);
                return Ok(EffectProgress::Pending(decision));
            }
            EffectProgress::Complete(outcome) => {
                if let Some(next) = path::after_child_commit(catalog, entry, &active_path)? {
                    return execute_v4_path(state, catalog, entry, next);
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
