//! Executes one closed card instruction within the scheduler's transaction.

use super::actions;
use super::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, CardId, Catalog, CounterKind, Keyword, Operation,
    TargetRequirement,
};
use super::events::{
    self, DamageContinuation, DamageKeywords, DamageProgress, DamageProposal, DamageSource,
    DamageTarget, EventKind, ZoneContinuation, ZoneProgress, ZoneProposal,
};
use super::layers::{self, Modifier};
use super::scheduler::{self, StackEntry, StackKind};
use super::state::{ObjectRef, SeatId, StackId, State, Zone};
use super::wire::{ChoiceSlot, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};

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

fn target_slot(operation: &Operation) -> Option<usize> {
    match operation {
        Operation::Damage { target, .. }
        | Operation::ReturnToHand { target }
        | Operation::Destroy { target }
        | Operation::Exile { target }
        | Operation::AddCounters { target, .. }
        | Operation::TargetedTemporaryModifier { target, .. } => Some(usize::from(*target)),
        Operation::Draw { .. } | Operation::GainLife { .. } | Operation::CreateToken { .. } => None,
    }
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
    ) && (!ability.instructions.is_empty() || !ability.targets.is_empty())
    {
        return Err(invalid_artifact(format!(
            "ability {} has instructions on a nonresolving ability",
            ability.id
        )));
    }
    let mut uses_target = false;
    for operation in &ability.instructions {
        if let Some(slot) = target_slot(operation) {
            let requirement = ability.targets.get(slot).ok_or_else(|| {
                invalid_artifact(format!(
                    "ability {} refers to missing target slot {slot}",
                    ability.id
                ))
            })?;
            uses_target = true;
            if !matches!(operation, Operation::Damage { .. })
                && !matches!(requirement, TargetRequirement::Creature)
            {
                return Err(invalid_artifact(format!(
                    "ability {} requires a creature target for {operation:?}",
                    ability.id
                )));
            }
        }
        match operation {
            Operation::Damage { .. } if !matches!(ability.kind, AbilityKind::Spell) => {
                return Err(Error::unsupported(
                    "damage.nonspell_source",
                    ability.id.as_str(),
                    "damage requires a supported spell source frame",
                ));
            }
            Operation::GainLife { amount } if i32::try_from(*amount).is_err() => {
                return Err(invalid_artifact(format!(
                    "ability {} has a life gain outside the signed life range",
                    ability.id
                )));
            }
            Operation::CreateToken { token, .. } => {
                if !catalog
                    .card(token)
                    .is_some_and(|definition| definition.token)
                {
                    return Err(invalid_artifact(format!(
                        "ability {} has no token definition for {token}",
                        ability.id
                    )));
                }
            }
            Operation::TargetedTemporaryModifier {
                power,
                toughness,
                keywords,
                ..
            } => {
                let modifier = Modifier {
                    power: *power,
                    toughness: *toughness,
                    keywords: keywords.clone(),
                };
                if !modifier.is_valid() {
                    return Err(invalid_artifact(format!(
                        "ability {} has an invalid temporary modifier",
                        ability.id
                    )));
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
    ) {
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
        if actions::is_legal_target(state, catalog, entry.object.controller, requirement, target)? {
            return Ok(true);
        }
    }
    Ok(false)
}

fn next_operation<'a>(
    catalog: &'a Catalog,
    entry: &StackEntry,
) -> Result<(Option<&'a Operation>, &'a [TargetRequirement]), Error> {
    let ability = resolution_ability(catalog, entry)?;
    let requirements = target_bindings(ability, entry)?;
    let operations = ability.map_or(&[][..], |ability| ability.instructions.as_slice());
    if entry.instruction > operations.len() {
        return Err(invalid_state(
            "resolving instruction cursor is out of bounds",
        ));
    }
    Ok((operations.get(entry.instruction), requirements))
}

fn bound_target(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    requirements: &[TargetRequirement],
    slot: usize,
) -> Result<Option<Target>, Error> {
    let requirement = requirements
        .get(slot)
        .ok_or_else(|| invalid_state("missing operation target requirement"))?;
    let target = &entry.object.targets[slot];
    if actions::is_legal_target(state, catalog, entry.object.controller, requirement, target)? {
        return Ok(Some(*target));
    }
    Ok(None)
}

fn creature_operand(target: Option<Target>) -> Result<ObjectRef, Error> {
    match target {
        Some(Target::Object { object }) => Ok(object),
        _ => Err(invalid_state(
            "operation needs an announced creature incarnation",
        )),
    }
}

fn damage_proposal(
    entry: &StackEntry,
    target: Target,
    amount: u32,
) -> Result<DamageProposal, Error> {
    if !matches!(entry.object.kind, StackKind::Spell) {
        return Err(invalid_state(
            "resolved damage requires an admitted spell source",
        ));
    }
    let target = match target {
        Target::Player { seat } => DamageTarget::Player(seat),
        Target::Object { object } => DamageTarget::Object(object),
        Target::Stack { .. } => return Err(invalid_state("damage cannot target a stack entry")),
    };
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("spell damage lost its source object"))?;
    Ok(DamageProposal {
        source: DamageSource {
            object: Some(source),
            controller: entry.object.controller,
            keywords: DamageKeywords::default(),
        },
        target,
        amount,
        combat: false,
    })
}

fn finish_damage(
    state: &mut State,
    entry: &StackEntry,
    progress: DamageProgress,
) -> Result<EffectProgress, Error> {
    match progress {
        DamageProgress::Complete(draft) => {
            events::commit_damage(state, draft)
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

fn publish_draws(state: &mut State, actor: SeatId, amount: u32) -> Result<(), Error> {
    let count = usize::try_from(amount).map_err(invalid_state)?;
    for _ in state.draw(actor, count).map_err(invalid_state)? {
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
        && layers::effective_creature(state, catalog, target)?
            .is_some_and(|creature| creature.has_keyword(Keyword::Indestructible))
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

fn create_tokens(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    definition: &CardId,
    count: u32,
) -> Result<(), Error> {
    let mut created = Vec::new();
    for _ in 0..count {
        created.push(
            state
                .create_token(definition.clone(), actor)
                .map_err(invalid_state)?,
        );
    }
    // Present the committed group to entry observers in creation order.
    for token in created {
        events::publish_token_entry(state, catalog, token).map_err(invalid_state)?;
    }
    Ok(())
}

/// Execute an instruction with no outstanding decision. A suspended instruction
/// remains on the same scheduler cursor until resumed through `resume_instruction`.
pub fn resolve_next_instruction(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    if !entry.targets_checked {
        return Err(invalid_state("resolution target preflight is required"));
    }
    let (operation, requirements) = next_operation(catalog, entry)?;
    let Some(operation) = operation else {
        return Ok(EffectProgress::Complete(InstructionOutcome::Exhausted));
    };
    let target = if let Some(slot) = target_slot(operation) {
        let Some(target) = bound_target(state, catalog, entry, requirements, slot)? else {
            return Ok(EffectProgress::Complete(InstructionOutcome::Skipped));
        };
        Some(target)
    } else {
        None
    };
    let actor = entry.object.controller;
    match operation {
        Operation::Damage { amount, .. } => {
            let target = target.ok_or_else(|| invalid_state("damage needs an announced target"))?;
            if *amount == 0 {
                return Ok(EffectProgress::Complete(InstructionOutcome::Skipped));
            }
            let proposal = damage_proposal(entry, target, *amount)?;
            let progress = events::prepare_damage(state, vec![proposal])
                .map_err(|error| event_error(entry, "damage.event", error))?;
            return finish_damage(state, entry, progress);
        }
        Operation::Draw { amount } => publish_draws(state, actor, *amount)?,
        Operation::GainLife { amount } => {
            let delta = i32::try_from(*amount).map_err(invalid_state)?;
            if delta != 0 {
                state.add_life(actor, delta).map_err(invalid_state)?;
                events::emit(state, EventKind::LifeChanged { seat: actor, delta })
                    .map_err(invalid_state)?;
            }
        }
        Operation::ReturnToHand { .. } | Operation::Destroy { .. } | Operation::Exile { .. } => {
            return start_zone_change(state, catalog, entry, operation, creature_operand(target)?);
        }
        Operation::AddCounters {
            kind: CounterKind::PlusOnePlusOne,
            count,
            ..
        } => {
            if *count != 0 {
                let subject = creature_operand(target)?;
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
            create_tokens(state, catalog, actor, token, *count)?
        }
        Operation::TargetedTemporaryModifier {
            power,
            toughness,
            keywords,
            ..
        } => {
            let modifier = Modifier {
                power: *power,
                toughness: *toughness,
                keywords: keywords.clone(),
            };
            layers::add_until_end_of_turn(state, catalog, creature_operand(target)?, modifier)?;
        }
    }
    Ok(EffectProgress::Complete(InstructionOutcome::Applied))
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
            events::validate_damage_continuation(state, continuation)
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
    let (operation, requirements) = next_operation(catalog, entry)?;
    let operation = operation.ok_or_else(|| invalid_state("suspended operation is missing"))?;
    let slot = target_slot(operation)
        .ok_or_else(|| invalid_state("suspended operation lost its target slot"))?;
    let target = bound_target(state, catalog, entry, requirements, slot)?
        .ok_or_else(|| invalid_state("suspended operation lost its announced target"))?;
    match (&effect.pending, operation) {
        (PendingInstruction::Damage { continuation }, Operation::Damage { amount, .. }) => {
            let expected = damage_proposal(entry, target, *amount)?;
            if continuation.proposals() != std::slice::from_ref(&expected) {
                return Err(invalid_state(
                    "damage continuation changed the original proposal",
                ));
            }
        }
        (PendingInstruction::Zone { continuation }, operation) => {
            let expected = zone_proposal(state, operation, creature_operand(Some(target))?)?;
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
    validate_continuation_binding(state, catalog, entry, &effect)?;
    match effect.pending {
        PendingInstruction::Damage { continuation } => {
            let selected = scheduler::decode_damage_replacement(continuation.choice(), selection)?;
            let progress = events::resume_damage(state, continuation, selected)
                .map_err(|error| event_error(entry, "damage.event", error))?;
            finish_damage(state, entry, progress)
        }
        PendingInstruction::Zone { continuation } => {
            let selected = scheduler::decode_zone_replacement(selection)?;
            let progress = events::resume_zone_change(state, continuation, selected)
                .map_err(|error| event_error(entry, "zone.change", error))?;
            finish_zone_change(state, catalog, entry, progress)
        }
    }
}
