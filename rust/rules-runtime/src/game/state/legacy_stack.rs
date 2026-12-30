//! One-use conversion of an admitted ordinary legacy spell stack and priority window.

use std::collections::{BTreeMap, BTreeSet};

use super::{Catalog, ManaPool, ObjectRef, SeatId, StackId, State, StateError, Zone};
use crate::game::{
    artifacts::{AbilityDefinition, AbilityKind, Operation, TargetRequirement},
    events::TriggerContext,
    scheduler::{
        PendingDecision, PendingKind, ProgramRef, StackEntry, StackKind, StackObject, Step,
    },
    wire::{DecisionId, Target},
};

/// Address declared or captured by the verified historical record. Resolving
/// it must use the recorded generation, never just the current physical card.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct HistoricalObjectOccurrence {
    pub id: String,
    pub incarnation: u32,
}

/// Legacy serialized stack ID and ref. The numeric ordinal is the native
/// stack ID for this restored window. The legacy opaque ID remains wire data.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct LegacyStackIdentity {
    pub ordinal: StackId,
    pub opaque_id: String,
}

impl LegacyStackIdentity {
    pub fn reference(&self) -> String {
        format!("S{}", self.ordinal.0)
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum LegacyStackTarget {
    Player(SeatId),
    Object(HistoricalObjectOccurrence),
    Stack(StackId),
}

/// Historical paid facts from an admitted committed ordinary cast. These
/// are never passed to the payment solver as permission or paid results.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct LegacySettledCast {
    pub origin: Zone,
    pub disposition: Zone,
    pub mana: ManaPool,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct LegacyOrdinaryStackSpell {
    pub identity: LegacyStackIdentity,
    pub physical_source: HistoricalObjectOccurrence,
    pub controller: SeatId,
    pub program: ProgramRef,
    pub targets: Vec<LegacyStackTarget>,
    pub paid: LegacySettledCast,
}

/// Closed ordinary priority state. An unconsumed multi-actor response,
/// payment proposal, active hold, or resolving continuation never enters
/// this struct; the stock reader must reject those unowned wire shapes.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct LegacyPriorityAuthority {
    pub decision: DecisionId,
    pub revision: u64,
    pub actor: SeatId,
    pub active: SeatId,
    pub turn: u64,
    pub step: Step,
    pub step_occurrence: u64,
    pub priority_epoch: u64,
    pub passes: Vec<SeatId>,
}

pub struct LegacyStackRegion {
    pub next_stack: u64,
    /// Bottom first, top last.
    pub spells: Vec<LegacyOrdinaryStackSpell>,
}

/// Kept by the checked record writer only as wire identity/paid attribution
/// for the input rows across this one submission. It cannot resolve effects,
/// issue grants, or debit mana. New casts have a native committed receipt.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct LegacyStackWireRow {
    pub identity: LegacyStackIdentity,
    pub paid: LegacySettledCast,
}

struct PreparedStackRegion {
    entries: Vec<StackEntry>,
    wire: Vec<LegacyStackWireRow>,
    next_stack: u64,
}

impl LegacyStackRegion {
    /// Call once on the typed, still-unpublished import state after cards
    /// are installed, then continue through normal Game::restore validation.
    /// This performs no game command and emits no historical cast or trigger.
    pub(super) fn install(
        self,
        state: &mut State,
        catalog: &Catalog,
        authority: LegacyPriorityAuthority,
    ) -> Result<Vec<LegacyStackWireRow>, StateError> {
        authority.validate_for(state)?;
        let prepared = self.prepare(state, catalog)?;
        state.scheduler.next_stack = prepared.next_stack;
        state.scheduler.step_occurrence = authority.step_occurrence;
        state.scheduler.priority_epoch = authority.priority_epoch;
        state.scheduler.stack = prepared.entries;
        state.scheduler.passes = authority.passes;
        state.scheduler.next_decision = authority.decision.0;
        state.scheduler.pending = Some(PendingDecision {
            id: authority.decision,
            issued_revision: Some(authority.revision),
            actor: authority.actor,
            kind: PendingKind::Priority,
            priority_grant: None,
        });
        Ok(prepared.wire)
    }

    fn prepare(self, state: &State, catalog: &Catalog) -> Result<PreparedStackRegion, StateError> {
        if !state.scheduler.stack.is_empty() {
            return Err(StateError::InvalidSnapshot(
                "legacy stack already installed",
            ));
        }
        let by_historical_id = historical_objects(state)?;
        let mut previous = 0;
        let mut ids = BTreeSet::new();
        let mut physical_stack = BTreeSet::new();
        let mut entries = Vec::with_capacity(self.spells.len());
        let mut wire = Vec::with_capacity(self.spells.len());
        let mut earlier_stack = BTreeSet::new();
        for spell in self.spells {
            let identity = &spell.identity;
            if identity.ordinal.0 <= previous
                || identity.ordinal.0 > self.next_stack
                || !ids.insert(identity.opaque_id.clone())
                || !valid_wire_id(&identity.opaque_id)
            {
                return Err(StateError::InvalidSnapshot(
                    "invalid historical stack identity/order",
                ));
            }
            state.player(spell.controller)?;
            let card = exact_historical_object(state, &by_historical_id, &spell.physical_source)?;
            if card.zone != Zone::Stack
                || card.owner != spell.controller
                || card.controller != spell.controller
                || card.definition != spell.program.card
                || !physical_stack.insert(card.id)
            {
                return Err(StateError::InvalidSnapshot(
                    "historical spell has no unique exact stack card",
                ));
            }
            validate_program(catalog, &spell)?;
            let targets = spell
                .targets
                .iter()
                .map(|target| bind_target(state, &by_historical_id, &earlier_stack, target))
                .collect::<Result<Vec<_>, _>>()?;
            entries.push(StackEntry {
                id: identity.ordinal,
                object: StackObject {
                    controller: spell.controller,
                    kind: StackKind::Spell,
                    source: Some(card.reference()),
                    program: spell.program,
                    targets,
                },
                instruction: 0,
                targets_checked: false,
                trigger_context: TriggerContext::None,
                trigger_source_damage: None,
                trigger_occurrence: None,
                public_announcement: None,
                paid_cost: None,
                action_announcement: None,
            });
            previous = identity.ordinal.0;
            earlier_stack.insert(identity.ordinal);
            wire.push(LegacyStackWireRow {
                identity: spell.identity,
                paid: spell.paid,
            });
        }
        if state
            .cards()
            .any(|card| card.zone == Zone::Stack && !physical_stack.contains(&card.id))
        {
            return Err(StateError::InvalidSnapshot(
                "historical stack card has no spell membership",
            ));
        }
        Ok(PreparedStackRegion {
            entries,
            wire,
            next_stack: self.next_stack,
        })
    }
}

impl LegacyPriorityAuthority {
    fn validate_for(&self, state: &State) -> Result<(), StateError> {
        let turn = &state.scheduler.turn;
        if self.revision != state.revision()
            || self.decision.0 == 0
            || turn.active != self.active
            || turn.priority != Some(self.actor)
            || turn.number != self.turn
            || turn.step != self.step
            || !state.player(self.actor)?.in_game
        {
            return Err(StateError::InvalidSnapshot(
                "legacy priority authority differs from the historical anchor",
            ));
        }
        // The shared scheduler is authoritative for the passed-seat orbit,
        // current decision and admitted continuation on final restore.
        Ok(())
    }
}

fn valid_wire_id(id: &str) -> bool {
    id.len() == 32
        && id
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

fn historical_objects(state: &State) -> Result<BTreeMap<&str, super::ObjectId>, StateError> {
    let mut by_id = BTreeMap::new();
    for card in state.cards() {
        let Some(legacy) = card.legacy_identity() else {
            continue;
        };
        if by_id.insert(legacy.object_id.as_str(), card.id).is_some() {
            return Err(StateError::InvalidSnapshot(
                "duplicate historical physical object",
            ));
        }
    }
    Ok(by_id)
}

fn exact_historical_object<'a>(
    state: &'a State,
    by_id: &BTreeMap<&str, super::ObjectId>,
    occurrence: &HistoricalObjectOccurrence,
) -> Result<&'a super::Card, StateError> {
    let id = by_id
        .get(occurrence.id.as_str())
        .copied()
        .ok_or(StateError::InvalidSnapshot(
            "historical object reference is absent",
        ))?;
    state.object(ObjectRef {
        id,
        incarnation: occurrence.incarnation,
    })
}

fn bind_target(
    state: &State,
    by_id: &BTreeMap<&str, super::ObjectId>,
    earlier: &BTreeSet<StackId>,
    target: &LegacyStackTarget,
) -> Result<Target, StateError> {
    match target {
        LegacyStackTarget::Player(seat) => {
            if !state.player(*seat)?.in_game {
                return Err(StateError::Unsupported(
                    "legacy stack target refers to a departed player",
                ));
            }
            Ok(Target::Player { seat: *seat })
        }
        LegacyStackTarget::Object(occurrence) => Ok(Target::Object {
            object: exact_historical_object(state, by_id, occurrence)?.reference(),
        }),
        LegacyStackTarget::Stack(stack) if earlier.contains(stack) => {
            Ok(Target::Stack { stack: *stack })
        }
        LegacyStackTarget::Stack(_) => Err(StateError::Unsupported(
            "legacy stack target is absent or not below its spell",
        )),
    }
}

fn validate_program(catalog: &Catalog, spell: &LegacyOrdinaryStackSpell) -> Result<(), StateError> {
    let definition = catalog
        .card(&spell.program.card)
        .ok_or_else(|| StateError::UnknownCard(spell.program.card.clone()))?;
    let Some(ability) = definition.spell_ability() else {
        return Err(StateError::Unsupported(
            "legacy stack has no admitted spell program",
        ));
    };
    if definition.token
        || !matches!(ability.kind, AbilityKind::Spell)
        || spell.program.ability.as_ref() != Some(&ability.id)
        || spell.targets.len() != ability.targets.len()
        || !ability
            .targets
            .iter()
            .zip(&spell.targets)
            .all(|(requirement, target)| {
                matches!(
                    (requirement, target),
                    (
                        TargetRequirement::AnyTarget,
                        LegacyStackTarget::Player(_) | LegacyStackTarget::Object(_)
                    ) | (TargetRequirement::Player, LegacyStackTarget::Player(_))
                        | (
                            TargetRequirement::Creature | TargetRequirement::Object { .. },
                            LegacyStackTarget::Object(_)
                        )
                        | (
                            TargetRequirement::StackSpell { .. },
                            LegacyStackTarget::Stack(_)
                        )
                )
            })
        || spell.paid.origin != Zone::Hand
        || spell.paid.disposition != Zone::Graveyard
        || !resumes_without_historical_payment_dependencies(ability)
    {
        return Err(StateError::Unsupported(
            "legacy ordinary cast requires an unconverted spell or cost context",
        ));
    }
    Ok(())
}

// This scope is a legacy compatibility gate. It never selects a runtime
// operation. Only checked artifact operations whose ordinary continuation
// has no paid-unit, source departure or historical fact dependencies enter.
fn resumes_without_historical_payment_dependencies(ability: &AbilityDefinition) -> bool {
    !ability.instructions.is_empty()
        && ability.instructions.iter().all(|operation| {
            matches!(
                operation,
                Operation::Damage { .. }
                    | Operation::Draw { .. }
                    | Operation::GainLife { .. }
                    | Operation::ReturnToHand { .. }
                    | Operation::Destroy { .. }
                    | Operation::Exile { .. }
                    | Operation::CounterStackTarget { .. }
            )
        })
}
