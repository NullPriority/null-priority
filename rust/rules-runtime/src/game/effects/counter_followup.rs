//! Execute `Operation::CounterStackFollowup { target, body }` with pre-counter
//! LKI snapshots, CR 701.5a uncounterable handling, and optional destination
//! replacements that always route physical cards to their owner's zone.

use crate::game::effects::cast_permissions::StaticCastRuleSpecRuntime;
use super::{EffectProgress, InstructionOutcome, bindings, completed, invalid_state};
use crate::game::actions;
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::{Catalog, Operation};
use crate::game::events::{
    self, EventKind, LibraryPlacement, ZoneArrival, ZoneOptions, ZoneProgress, ZoneProposal,
};
use crate::game::layers;
use crate::game::scheduler::types::CounterTargetSnapshot;
use crate::game::scheduler::{
    self, SchedulerEvent, StackConclusion, StackEntry, StackKind, stack,
};
use crate::game::state::{LibraryPosition, SeatId, StackId, State, Zone};
use crate::game::wire::{Error, ErrorCode, Target};

/// Replacement destination for a countered physical spell card (CR 701.5a).
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(super) enum CounterDestination {
    /// Standard CR 701.5a destination: owner's graveyard.
    #[default]
    Graveyard,
    /// Exile instead of graveyard (e.g. Dissipate / Void Shatter).
    Exile,
    /// Return to owner's hand instead of graveyard (e.g. Remand).
    OwnerHand,
    /// Put on top of owner's library (e.g. Hinder top).
    OwnerLibraryTop,
    /// Put on bottom of owner's library (e.g. Hinder bottom).
    OwnerLibraryBottom,
}

impl CounterDestination {
    fn zone(self) -> Zone {
        match self {
            Self::Graveyard => Zone::Graveyard,
            Self::Exile => Zone::Exile,
            Self::OwnerHand => Zone::Hand,
            Self::OwnerLibraryTop | Self::OwnerLibraryBottom => Zone::Library,
        }
    }

    fn library_position(self) -> Option<LibraryPosition> {
        match self {
            Self::OwnerLibraryTop => Some(LibraryPosition::Top),
            Self::OwnerLibraryBottom => Some(LibraryPosition::Bottom),
            Self::Graveyard | Self::Exile | Self::OwnerHand => None,
        }
    }
}

/// Controls whether follow-up instructions run when the target cannot be countered.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(super) enum CounterFollowupPolicy {
    /// Run follow-ups only when the target was actually countered
    /// ("if it is countered this way" / replacement-only clauses).
    #[default]
    OnlyIfCountered,
    /// Run follow-ups whenever the target was legally present on the stack,
    /// even if a counter prohibition prevented countering (CR 608.2h; e.g.
    /// An Offer You Can't Refuse, Ionize, Dream Fracture, Mana Drain).
    AlwaysIfTargeted,
}

/// Structured outcome of attempting to counter a bound stack object.
#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq)]
pub(super) enum CounterOutcome {
    /// The target was no longer on the stack (fizzle — no counter, no follow-up).
    Missing,
    /// The target was present on the stack, but a sealed counter prohibition
    /// prevented it from being countered (CR 701.5a). It remains on the stack.
    Uncounterable { snapshot: CounterTargetSnapshot },
    /// The target was actually countered and removed from the stack.
    Countered {
        snapshot: CounterTargetSnapshot,
        destination: CounterDestination,
        owner: Option<SeatId>,
        arrival: Option<ZoneArrival>,
    },
}

/// Shared authorization guard for explicit announced stack-target counters.
/// Reused by `scheduler::counter_stack` so both entry points enforce the exact
/// same top-of-stack, checked-target, and announced-binding invariants.
pub(crate) fn authorize_stack_counter_target(
    state: &State,
    resolving: &StackEntry,
    target: StackId,
) -> Result<(), Error> {
    if !resolving.targets_checked || stack(state).last() != Some(resolving) {
        return Err(invalid_state(
            "Counter followup instruction is outside its resolving stack item",
        ));
    }
    if target == resolving.id
        || !resolving
            .object
            .targets
            .contains(&Target::Stack { stack: target })
    {
        return Err(Error::new(
            ErrorCode::IllegalAction,
            "Counter target is outside the announced binding",
        ));
    }
    Ok(())
}

pub(super) fn counter_ability_and_destroy_source(
    state: &mut State,
    catalog: &Catalog,
    resolving: &StackEntry,
    target: StackId,
) -> Result<EffectProgress, Error> {
    authorize_stack_counter_target(state, resolving, target)?;
    let Some(item) = stack(state).iter().find(|item| item.id == target) else {
        return Ok(completed(false));
    };
    if !matches!(item.object.kind, StackKind::ActivatedAbility | StackKind::TriggeredAbility) {
        return Err(invalid_state("countered-source destruction requires an ability"));
    }
    // Bind the original incarnation before removal. A copied ability does
    // not carry this rider back to its original permanent.
    let source = item.object.source.filter(|_| !item.is_copy);
    let outcome = counter_target_with_destination(
        catalog, state, resolving, target, CounterDestination::Graveyard,
    )?;
    let snapshot = match outcome {
        CounterOutcome::Missing => return Ok(completed(false)),
        CounterOutcome::Uncounterable { snapshot } => {
            record_snapshot(state, resolving.id, snapshot)?;
            return Ok(completed(false));
        }
        CounterOutcome::Countered { snapshot, .. } => snapshot,
    };
    record_snapshot(state, resolving.id, snapshot)?;
    if let Some(subject) = source.filter(|object| super::is_live_battlefield_object(state, *object)) {
        let proposal = events::DestructionProposal {
            subject,
            cause: events::DestructionCause::Effect { event: super::cause(resolving) },
            regeneration: crate::game::artifacts::recipient::RegenerationPolicy::Allowed,
        };
        super::batch::canonical::commit_destruction_batch(
            state, catalog, resolving, vec![proposal], Vec::new(),
        )?;
    }
    Ok(completed(true))
}

pub(super) fn target_spell_has_color(
    state: &State,
    catalog: &Catalog,
    resolving: &StackEntry,
    target: StackId,
    color: crate::game::artifacts::ManaColor,
) -> Result<bool, Error> {
    authorize_stack_counter_target(state, resolving, target)?;
    let Some(source) = stack(state).iter()
        .find(|entry| entry.id == target && entry.object.kind == StackKind::Spell)
        .and_then(|entry| entry.object.source)
    else {
        return Ok(false);
    };
    Ok(layers::current_characteristics(state, catalog, source)?
        .is_some_and(|facts| facts.colors.contains(&color)))
}

/// Read the already revalidated stack and battlefield without changing target legality.
pub(super) fn spell_condition_met(
    state: &State,
    catalog: &Catalog,
    resolving: &StackEntry,
    target: StackId,
    condition: crate::game::artifacts::instruction::CounterSpellCondition,
) -> Result<bool, Error> {
    use crate::game::artifacts::{CardType, instruction::CounterSpellCondition};
    authorize_stack_counter_target(state, resolving, target)?;
    let Some(spell) = stack(state).iter()
        .find(|entry| entry.id == target && entry.object.kind == StackKind::Spell)
    else {
        return Ok(false);
    };
    let controller = resolving.object.controller;
    match condition {
        CounterSpellCondition::AtMostGreatestControlledPermanentManaValue => {
            let read = layers::CharacteristicRead::new(state, catalog);
            let Some(target_value) = actions::stack_spell_mana_value(&read, spell)? else {
                return Err(invalid_state("resolution mana-value check lost the announced spell"));
            };
            for permanent in state.battlefield().filter(|card| card.controller == controller && !card.phased_out) {
                if read.current(permanent.reference())?.and_then(|facts| facts.mana_value)
                    .is_some_and(|value| target_value <= value)
                {
                    return Ok(true);
                }
            }
            Ok(false)
        }
        CounterSpellCondition::ControllerPoisoned => {
            Ok(state.player_poison(spell.object.controller)
                .map_err(invalid_state)? > 0)
        }
        CounterSpellCondition::NoManaSpent => {
            // A spell copy placed on the stack was not paid for. For a cast
            // spell, require the committed spend instead of inferring a zero
            // price from a missing payment receipt.
            Ok(spell.is_copy || actions::spell_mana_spent(spell)
                .is_some_and(|(_, spent)| spent.iter().all(|pip| *pip == 0)))
        }
        CounterSpellCondition::ControlMoreCreatures => {
            let mut controlled = 0usize;
            let mut opposing = 0usize;
            for card in state.battlefield().filter(|card| !card.phased_out) {
                let Some(facts) = layers::current_characteristics(state, catalog, card.reference())?
                else { continue };
                if facts.types.contains(&CardType::Creature) {
                    controlled += usize::from(facts.controller == controller);
                    opposing += usize::from(facts.controller == spell.object.controller);
                }
            }
            Ok(controlled > opposing)
        }
        CounterSpellCondition::SharesColorWithControlledCreature => {
            let Some(source) = spell.object.source else { return Ok(false) };
            let Some(spell_facts) = layers::current_characteristics(state, catalog, source)?
            else { return Ok(false) };
            for card in state.battlefield().filter(|card| !card.phased_out) {
                let Some(facts) = layers::current_characteristics(state, catalog, card.reference())?
                else { continue };
                if facts.controller == controller && facts.types.contains(&CardType::Creature)
                    && facts.colors.iter().any(|color| {
                        *color != crate::game::artifacts::ManaColor::Colorless
                            && spell_facts.colors.contains(color)
                    })
                {
                    return Ok(true);
                }
            }
            Ok(false)
        }
    }
}

/// Validate the resolving stack context and capture the target's controller and
/// mana value *before* it is removed from the stack.
pub(super) fn snapshot_stack_target(
    state: &State,
    catalog: &Catalog,
    resolving: &StackEntry,
    target: StackId,
) -> Result<Option<CounterTargetSnapshot>, Error> {
    authorize_stack_counter_target(state, resolving, target)?;
    snapshot_authorized_stack_target(state, catalog, target)
}

/// Validate a non-targeted `CounterContextStack` resolution against the
/// resolving entry's authenticated trigger provenance.
pub(crate) fn authorize_context_stack_counter_target(
    state: &State,
    resolving: &StackEntry,
    target: StackId,
) -> Result<(), Error> {
    if !resolving.targets_checked || stack(state).last() != Some(resolving) {
        return Err(invalid_state(
            "Counter context instruction is outside its resolving stack item",
        ));
    }
    if target == resolving.id {
        return Err(Error::new(
            ErrorCode::IllegalAction,
            "Counter context target cannot be the resolving stack item",
        ));
    }
    match resolving.trigger_context {
        crate::game::events::TriggerContext::Cast { spell, caster } => {
            let cast = resolving.trigger_occurrence
                .map(|receipt| receipt.cause)
                .filter(|&event| matches!(events::event_at(state, event).map(|row| &row.kind),
                    Some(EventKind::SpellCast { source, seat, .. })
                        if *source == spell && *seat == caster))
                .ok_or_else(|| invalid_state("Counter context lost its committed cast occurrence"))?;
            if let Some(item) = stack(state).iter().find(|item| item.id == target) {
                if item.object.kind != StackKind::Spell
                    || item.object.source != Some(spell)
                    || item.object.controller != caster
                    || item.action_announcement != Some(cast)
                {
                    return Err(Error::new(
                        ErrorCode::IllegalAction,
                        "Counter context target does not match its Cast provenance",
                    ));
                }
            }
            Ok(())
        }
        _ => Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "counter_context_stack requires TriggerContext::Cast or BecameTarget provenance",
        )),
    }
}

fn snapshot_authorized_stack_target(
    state: &State,
    catalog: &Catalog,
    target: StackId,
) -> Result<Option<CounterTargetSnapshot>, Error> {
    let Some(target_entry) = stack(state).iter().find(|item| item.id == target) else {
        return Ok(None);
    };
    let (mana_value, types, subtypes, legendary, paid_mana) =
        match (target_entry.object.kind, target_entry.object.source) {
            (StackKind::Spell, Some(source)) => {
                let (mv, types, subtypes, legendary) =
                    match layers::current_characteristics(state, catalog, source)? {
                        Some(facts) => (
                            facts.mana_value.unwrap_or(0),
                            facts.types,
                            facts.subtypes,
                            facts.legendary,
                        ),
                        None => (0, Vec::new(), Vec::new(), false),
                    };
                let paid = target_entry
                    .paid_cost
                    .as_ref()
                    .map(|c| {
                        c.mana_spent
                            .iter()
                            .copied()
                            .try_fold(0u32, u32::checked_add)
                            .ok_or_else(|| {
                                invalid_state("counter target paid mana exceeds u32 range")
                            })
                    })
                    .transpose()?;
                // Current characteristics use printed X = 0. On the stack
                // each X mana symbol contributes its announced value, regardless
                // of cost reductions or the amount of mana actually spent.
                let x_units = target_entry.object.program.ability.as_deref()
                    .and_then(|id| catalog.ability(id)).and_then(|ab| ab.costs.as_ref())
                    .map_or(0, |cost| u32::from(cost.x_units));
                let x = target_entry.paid_cost.as_ref().and_then(|p| p.declaration.announced_x)
                    .unwrap_or(0);
                let mana_value = x_units.checked_mul(x).and_then(|v| v.checked_add(mv))
                    .ok_or_else(|| invalid_state("counter target mana value overflow"))?;
                (mana_value, types, subtypes, legendary, paid)
            }
            _ => (0, Vec::new(), Vec::new(), false, None),
        };
    Ok(Some(CounterTargetSnapshot {
        stack: target,
        controller: target_entry.object.controller,
        mana_value,
        countered: false,
        types,
        subtypes,
        legendary,
        paid_mana,
    }))
}

/// Persist `snapshot` on the live resolving `StackEntry` so follow-up
/// operations using `RecipientRef::TargetController` resolve cleanly.
pub(super) fn record_snapshot(
    state: &mut State,
    resolving_id: StackId,
    snapshot: CounterTargetSnapshot,
) -> Result<(), Error> {
    let entry = state
        .scheduler
        .stack
        .iter_mut()
        .find(|item| item.id == resolving_id)
        .ok_or_else(|| invalid_state("resolving stack item disappeared before snapshot write"))?;
    entry.counter_target_snapshot = Some(snapshot);
    Ok(())
}

/// Attempt to counter `target` using `destination` for physical spell cards.
///
/// Always routes moved physical spell cards to their **owner's** zone
/// (`controller: None` on `ZoneProposal`), matching CR 701.5a and replacement
/// effects such as Dissipate, Remand, and Hinder.
pub(super) fn counter_target_with_destination(
    catalog: &Catalog,
    state: &mut State,
    resolving: &StackEntry,
    target: StackId,
    destination: CounterDestination,
) -> Result<CounterOutcome, Error> {
    let Some(snapshot) = snapshot_stack_target(state, catalog, resolving, target)? else {
        return Ok(CounterOutcome::Missing);
    };
    counter_authorized_target_with_destination(
        catalog,
        state,
        resolving,
        target,
        destination,
        snapshot,
        CounterBinding::AnnouncedTarget,
    )
}

/// Attempt to counter a non-targeted context-bound stack item (used by
/// `Operation::CounterContextStack`) after validating provenance.
#[allow(dead_code)]
pub(super) fn counter_context_target_with_destination(
    catalog: &Catalog,
    state: &mut State,
    resolving: &StackEntry,
    target: StackId,
    destination: CounterDestination,
) -> Result<CounterOutcome, Error> {
    authorize_context_stack_counter_target(state, resolving, target)?;
    let Some(snapshot) = snapshot_authorized_stack_target(state, catalog, target)? else {
        return Ok(CounterOutcome::Missing);
    };
    counter_authorized_target_with_destination(
        catalog,
        state,
        resolving,
        target,
        destination,
        snapshot,
        CounterBinding::CastOccurrence,
    )
}

enum CounterBinding {
    AnnouncedTarget,
    CastOccurrence,
}

fn counter_authorized_target_with_destination(
    catalog: &Catalog,
    state: &mut State,
    resolving: &StackEntry,
    target: StackId,
    destination: CounterDestination,
    mut snapshot: CounterTargetSnapshot,
    binding: CounterBinding,
) -> Result<CounterOutcome, Error> {
    let Some((index, target_entry)) = stack(state)
        .iter()
        .enumerate()
        .find(|(_, item)| item.id == target)
        .map(|(index, item)| (index, item.clone()))
    else {
        return Ok(CounterOutcome::Missing);
    };

    if (target_entry.object.kind == StackKind::Spell
        && actions::sealed_counter_prohibition(&target_entry))
        || actions::paid_mana_counter_prohibition(state, &target_entry)
        || state.next_cast_is_uncounterable(&target_entry)
        || static_uncounterable(state, catalog, &target_entry)?
    {
        return Ok(CounterOutcome::Uncounterable { snapshot });
    }

    let owner = match target_entry.object.source {
        Some(source) if target_entry.object.kind == StackKind::Spell => {
            Some(state.object(source).map_err(invalid_state)?.owner)
        }
        _ => None,
    };

    if destination == CounterDestination::Graveyard {
        let countered = match binding {
            CounterBinding::AnnouncedTarget => scheduler::counter_stack(catalog, state, resolving, target)?,
            CounterBinding::CastOccurrence => scheduler::counter_context_stack(catalog, state, resolving, target)?,
        };
        if !countered {
            return Ok(CounterOutcome::Uncounterable { snapshot });
        }
        snapshot.countered = true;
        return Ok(CounterOutcome::Countered {
            snapshot,
            destination,
            owner,
            arrival: None,
        });
    }

    // Replacement destination (Exile / OwnerHand / OwnerLibraryTop / OwnerLibraryBottom).
    let arrival = match target_entry.object.kind {
        StackKind::Spell => {
            let source = target_entry
                .object
                .source
                .ok_or_else(|| invalid_state("Spell has no source card"))?;
            let exiles = target_entry.paid_cost.as_ref().is_some_and(|paid|
                paid.declaration.cast_method.exiles_on_stack_departure());
            let zone = if exiles { Zone::Exile } else { destination.zone() };
            let proposal = ZoneProposal::for_object(state, source, zone, None)?;
            if proposal.origin != Zone::Stack {
                return Err(invalid_state("Spell source is no longer on the stack"));
            }
            let library_positions = match destination.library_position().filter(|_| !exiles) {
                Some(position) => vec![LibraryPlacement {
                    object: source,
                    position,
                }],
                None => Vec::new(),
            };
            let cause = if catalog.schema_version() >= 5 {
                target_entry.action_announcement
            } else {
                None
            };
            let ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
                state,
                catalog,
                vec![proposal],
                ZoneOptions {
                    cause,
                    library_positions,
                    ..ZoneOptions::default()
                },
            )?
            else {
                return Err(Error::unsupported(
                    "resolution.counter_followup.zone_choice",
                    "counter_followup",
                    "counter replacement destination still requires a zone choice",
                ));
            };
            let arrival = events::commit_stack_spell_zone(state, catalog, &target_entry, draft)?
                .pop()
                .ok_or_else(|| invalid_state("counter replacement move produced no arrival"))?;
            Some(arrival)
        }
        StackKind::ActivatedAbility | StackKind::TriggeredAbility => None,
    };

    state.scheduler.stack.remove(index);
    let terminal = events::emit(
        state,
        EventKind::Scheduler(SchedulerEvent::StackCountered {
            stack: target,
            by: resolving.id,
        }),
    )?;
    if catalog.schema_version() >= 5 {
        let conclusion = StackConclusion {
            stack: target_entry.id,
            controller: target_entry.object.controller,
            kind: target_entry.object.kind,
            announcement: target_entry.public_announcement,
            source: target_entry.object.source,
            arrival: arrival.as_ref().map(|a| a.event),
            effect_cause: super::cause(&target_entry),
        };
        events::emit_caused(
            state,
            terminal,
            EventKind::Scheduler(SchedulerEvent::StackConcluded { conclusion }),
        )?;
    }

    snapshot.countered = true;
    Ok(CounterOutcome::Countered {
        snapshot,
        destination,
        owner,
        arrival,
    })
}

/// Default entry point for `Operation::CounterStackFollowup { target, body }`:
/// counters to owner's graveyard and executes `body` only when actually countered.
///
/// Use [`execute_with_options`] when a card specifies a replacement destination
/// (e.g. Exile / OwnerHand / OwnerLibraryTop / OwnerLibraryBottom) or
/// [`CounterFollowupPolicy::AlwaysIfTargeted`].
#[allow(dead_code)]
pub(super) fn execute(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target_slot: usize,
    body: &[Operation],
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    execute_with_options(
        state,
        catalog,
        entry,
        target_slot,
        body,
        path,
        CounterDestination::Graveyard,
        None,
        CounterFollowupPolicy::OnlyIfCountered,
    )
}

fn snapshot_matches(
    snapshot: &CounterTargetSnapshot,
    guard: crate::game::artifacts::instruction::CounterSpellGuard,
) -> bool {
    use crate::game::artifacts::{CardType, instruction::CounterSpellGuard};
    match guard {
        CounterSpellGuard::JacePlaneswalker => snapshot.types.contains(&CardType::Planeswalker)
            && snapshot.subtypes.iter().any(|s| s.eq_ignore_ascii_case("jace")),
        CounterSpellGuard::LegendaryCreature => snapshot.legendary
            && snapshot.types.contains(&CardType::Creature),
        CounterSpellGuard::ManaValueAtMostThree => snapshot.mana_value <= 3,
    }
}

/// Execute `Operation::CounterStackFollowup` with an explicit destination
/// replacement and uncounterable follow-up policy.
#[allow(clippy::too_many_arguments)]
pub(super) fn execute_with_options(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target_slot: usize,
    body: &[Operation],
    path: &InstructionPath,
    destination: CounterDestination,
    guard: Option<crate::game::artifacts::instruction::CounterSpellGuard>,
    policy: CounterFollowupPolicy,
) -> Result<EffectProgress, Error> {
    let Some(target) = bindings::current_bound_target(state, entry, target_slot)? else {
        return Ok(completed(false));
    };
    let Target::Stack { stack: target_id } = target else {
        return Err(invalid_state(
            "counter followup operation requires a stack target",
        ));
    };

    let outcome = counter_target_with_destination(catalog, state, entry, target_id, destination)?;
    let (snapshot, run_followup) = match outcome {
        CounterOutcome::Missing => return Ok(completed(false)),
        CounterOutcome::Uncounterable { snapshot } => {
            (snapshot, policy == CounterFollowupPolicy::AlwaysIfTargeted)
        }
        CounterOutcome::Countered { snapshot, .. } => (snapshot, true),
    };

    let matches_guard = guard.is_none_or(|guard| snapshot_matches(&snapshot, guard));
    record_snapshot(state, entry.id, snapshot)?;
    if !run_followup || !matches_guard {
        return Ok(completed(false));
    }

    let updated_entry = state
        .scheduler
        .stack
        .iter()
        .find(|item| item.id == entry.id)
        .cloned()
        .ok_or_else(|| invalid_state("resolving stack item disappeared during followup"))?;

    let mut applied = false;
    for (slot, operation) in body.iter().enumerate() {
        let child_path = path
            .child(crate::game::artifacts::instruction_path::InstructionBranch::Then, slot)
            .ok_or_else(|| invalid_state("counter followup instruction exceeds authored depth"))?;
        if policy == CounterFollowupPolicy::AlwaysIfTargeted && body.len() == 1
            && (guard.is_some() || !matches!(operation, Operation::DrawFor { .. }))
        {
            // The path drives both normalization and pending-choice restore.
            return super::execute_v4_path(state, catalog, &updated_entry, child_path);
        }
        match super::execute_instruction(state, catalog, &updated_entry, operation, &child_path)? {
            EffectProgress::Complete(InstructionOutcome::ControllerLoses | InstructionOutcome::TargetLoses(_)) => {
                return Err(invalid_state("player loss cannot be a counter followup"));
            }
            EffectProgress::Complete(InstructionOutcome::Applied) => {
                applied = true;
            }
            EffectProgress::Complete(
                InstructionOutcome::Skipped | InstructionOutcome::Exhausted,
            ) => {}
            EffectProgress::CompleteWithReceipt { outcome, .. } => {
                if outcome == InstructionOutcome::Applied {
                    applied = true;
                }
            }
            pending @ EffectProgress::Pending(_) => return Ok(pending),
        }
    }
    Ok(completed(applied))
}

/// A suspended controller draw must still refer to the exact counter attempt.
pub(super) fn optional_draw_receipt_matches(state: &State, entry: &StackEntry) -> bool {
    let [Target::Stack { stack: target }] = entry.object.targets.as_slice() else {
        return false;
    };
    let Some(snapshot) = entry.counter_target_snapshot.as_ref()
        .filter(|snapshot| snapshot.stack == *target)
    else {
        return false;
    };
    let live = stack(state).iter().find(|candidate| candidate.id == *target);
    if !snapshot.countered {
        return live.is_some_and(|candidate| candidate.object.controller == snapshot.controller);
    }
    live.is_none() && events::journal(state).iter().any(|event| {
        let EventKind::Scheduler(SchedulerEvent::StackConcluded { conclusion }) = &event.kind
        else {
            return false;
        };
        conclusion.stack == *target && conclusion.controller == snapshot.controller
            && event.cause.and_then(|cause| events::event_at(state, cause)).is_some_and(|row| {
                matches!(row.kind, EventKind::Scheduler(SchedulerEvent::StackCountered {
                    stack: removed, by,
                }) if removed == *target && by == entry.id)
            })
    })
}

/// Evaluate static battlefield `cast.static.rule` uncounterable grants
/// against `target_entry`. Returns immediately with zero heap allocations
/// when no phased-in battlefield permanent carries an `Uncounterable` rule.
pub(super) fn static_uncounterable(
    state: &State,
    catalog: &Catalog,
    target_entry: &StackEntry,
) -> Result<bool, Error> {
    use super::cast_permissions::{
        CastRuleWorld, SpellQueryView, StackItemKind, StackItemView, StaticCastRuleKind,
        stack_uncounterable_query,
    };
    use std::collections::BTreeSet;

    let mut rules = Vec::new();
    for card in state.battlefield() {
        if card.phased_out
            || card.face_down
            || state.synthetic_token_form(card.reference()).is_some()
        {
            continue;
        }
        let Some(definition) = catalog.card(&card.definition) else {
            continue;
        };
        for spec in definition.cast_static_rules() {
            if spec.kind != StaticCastRuleKind::Uncounterable {
                continue;
            }
            rules.push(spec.bind(
                card.reference(),
                card.controller,
                card.tapped,
                String::new(),
                None,
                false,
                BTreeSet::new(),
            ));
        }
    }
    if rules.is_empty() {
        return Ok(false);
    }

    let kind = match target_entry.object.kind {
        StackKind::Spell => StackItemKind::Spell,
        StackKind::ActivatedAbility | StackKind::TriggeredAbility => StackItemKind::Ability,
    };
    let spell = match (target_entry.object.kind, target_entry.object.source) {
        (StackKind::Spell, Some(source)) => {
            let Some(facts) = layers::current_characteristics(state, catalog, source)? else {
                return Ok(false);
            };
            Some(SpellQueryView {
                printed_name: facts.name,
                types: facts.types.into_iter().collect(),
                subtypes: facts.subtypes.into_iter().collect(),
                colors: facts.colors.into_iter().collect(),
                legendary: facts.legendary,
                base_mana_value: facts.mana_value.unwrap_or(0),
                effective_power: facts.power,
                ..SpellQueryView::default()
            })
        }
        _ => None,
    };
    let active_seats = state
        .players()
        .iter()
        .filter(|player| player.in_game)
        .map(|player| player.id)
        .collect();
    let world = CastRuleWorld {
        rules,
        active_seats,
        active_player: state.scheduler.turn.active,
        step: state.scheduler.turn.step,
        ..CastRuleWorld::default()
    };
    let item = StackItemView {
        kind,
        controller: target_entry.object.controller,
        object: target_entry.object.source,
        spell,
    };
    Ok(stack_uncounterable_query(&world, &item))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::cost::{CostDeclaration, PaidCostReceipt};
    use crate::game::artifacts::quantity::AmountExpr;
    use crate::game::artifacts::recipient::{CompanionGain, LifeBatch};
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationCost, ActivationResult, ActivationSpec,
        ActivationTiming, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost,
        ObjectPredicate, Operation, RecipientRef, StackAbilityKind, TargetRequirement, TriggerEvent,
        fixture_catalog_v6_with_tokens,
    };
    use crate::game::scheduler::{ProgramRef, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const COUNTER_CARD: &str = "20000000-0000-0000-0000-000000000001";
    const TARGET_SPELL: &str = "20000000-0000-0000-0000-000000000002";

    fn spell_def(
        id: &str,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
    ) -> CardDefinition {
        let pin = "2".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: format!("Spell {id}"),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets,
                instructions,
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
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

    fn setup_stack(
        followup_body: Vec<Operation>,
        target_owner: SeatId,
        target_controller: SeatId,
        uncounterable: bool,
    ) -> (Catalog, State, StackEntry, StackId) {
        setup_stack_with_type(followup_body, target_owner, target_controller, uncounterable, CardType::Instant)
    }

    fn setup_stack_with_type(
        followup_body: Vec<Operation>,
        target_owner: SeatId,
        target_controller: SeatId,
        uncounterable: bool,
        target_type: CardType,
    ) -> (Catalog, State, StackEntry, StackId) {
        let operation = Operation::CounterStackFollowup {
            guard: None,
            follow_if_uncounterable: matches!(followup_body.as_slice(), [
                Operation::DamageTo { recipient: crate::game::artifacts::RecipientRef::TargetController { slot: 0 }, .. }
            ]),
            target: 0,
            body: followup_body,
            destination: crate::game::artifacts::instruction::CounterTargetDestination::Graveyard,
        };
        setup_stack_with_operation(operation, target_owner, target_controller, uncounterable, target_type)
    }

    fn setup_stack_with_operation(
        operation: Operation,
        target_owner: SeatId,
        target_controller: SeatId,
        uncounterable: bool,
        target_type: CardType,
    ) -> (Catalog, State, StackEntry, StackId) {
        let mut counter_def = spell_def(
            COUNTER_CARD,
            vec![TargetRequirement::StackSpell {
                exclude_self: true,
                predicate: None,
            }],
            vec![operation],
        );
        let mut target_def = spell_def(TARGET_SPELL, vec![], vec![Operation::Draw { amount: 1 }]);
        let (initial_zone, target_kind, counter_kind) = if target_type == CardType::Artifact {
            // Green Slime's entry trigger targets an artifact or enchantment ability.
            counter_def.card_types = vec![CardType::Creature];
            counter_def.power = Some(2);
            counter_def.toughness = Some(2);
            counter_def.abilities[0].targets.clear();
            counter_def.abilities[0].instructions.clear();
            let mut trigger = counter_def.abilities[0].clone();
            trigger.id = format!("{COUNTER_CARD}:ab1");
            trigger.kind = AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            };
            trigger.targets = vec![TargetRequirement::StackAbility {
                kind: StackAbilityKind::Any,
                source_predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Stack],
                    types_any: vec![CardType::Artifact, CardType::Enchantment],
                    exclude_source: true,
                    ..ObjectPredicate::default()
                }),
            }];
            trigger.instructions = vec![Operation::CounterAbilityAndDestroySource];
            counter_def.abilities.push(trigger);

            target_def.card_types = vec![CardType::Artifact];
            let mut activation = target_def.abilities[0].clone();
            target_def.abilities[0].instructions.clear();
            activation.id = format!("{TARGET_SPELL}:ab1");
            activation.kind = AbilityKind::Activated {
                activation: ActivationSpec {
                    access: Default::default(),
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost { generic: 1, colored: [0; 6] },
                        tap_source: true,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        energy_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: Default::default(),
                },
            };
            target_def.abilities.push(activation);
            (Zone::Battlefield, StackKind::ActivatedAbility, StackKind::TriggeredAbility)
        } else {
            if target_type == CardType::Creature {
                target_def.card_types = vec![CardType::Creature];
                target_def.power = Some(2);
                target_def.toughness = Some(2);
                target_def.abilities[0].instructions.clear();
            }
            (Zone::Hand, StackKind::Spell, StackKind::Spell)
        };
        let target_ability = target_def.abilities.last().unwrap().id.clone();
        let counter_ability = counter_def.abilities.last().unwrap().id.clone();
        let catalog =
            fixture_catalog_v6_with_tokens(vec![counter_def, target_def], vec![]).unwrap();
        let fixture = Fixture {
            game_id: "counter-followup-test".into(),
            seed: 11,
            first_player: CASTER,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer {
                    label: "Caster".into(),
                    life: 40,
                },
                FixturePlayer {
                    label: "Opponent".into(),
                    life: 40,
                },
            ],
            cards: vec![
                FixtureCard {
                    definition: TARGET_SPELL.into(),
                    owner: target_owner,
                    controller: target_owner,
                    zone: initial_zone,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: COUNTER_CARD.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: initial_zone,
                    tapped: false,
                    commander: false,
                },
            ],
        };
        let mut state = State::from_fixture(&catalog, fixture).unwrap();
        let target_source_id = state.objects_in(target_owner, initial_zone)[0];
        let counter_source_id = state
            .objects_in(CASTER, initial_zone)
            .iter()
            .copied()
            .find(|&id| id != target_source_id)
            .unwrap();
        let target_source = state.card(target_source_id).unwrap().reference();
        let counter_source = state.card(counter_source_id).unwrap().reference();
        let (target_source, counter_source) = if initial_zone == Zone::Hand {
            (
                state.move_object(target_source, Zone::Stack, Some(target_owner)).unwrap(),
                state.move_object(counter_source, Zone::Stack, Some(CASTER)).unwrap(),
            )
        } else {
            (target_source, counter_source)
        };

        let target_id = StackId(1);
        let paid_cost = uncounterable.then(|| PaidCostReceipt {
            payer: target_controller,
            announced_source: target_source,
            ability: target_ability.clone(),
            declaration: CostDeclaration::default(),
            mana_spent: [0; 6],
            spent_sources: Vec::new(),
            default_destination: None,
            intrinsic_counter_prohibition: true,
            objects: Vec::new(),
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        });
        let target_entry = StackEntry {
            id: target_id,
            note: None,
            public_announcement: None,
            paid_cost,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: target_controller,
                kind: target_kind,
                source: Some(target_source),
                program: ProgramRef {
                    card: TARGET_SPELL.into(),
                    ability: Some(target_ability),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        let counter_entry = StackEntry {
            id: StackId(2),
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
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: CASTER,
                kind: counter_kind,
                source: Some(counter_source),
                program: ProgramRef {
                    card: COUNTER_CARD.into(),
                    ability: Some(counter_ability),
                },
                targets: vec![Target::Stack { stack: target_id }],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        state.scheduler.stack.push(target_entry);
        state.scheduler.stack.push(counter_entry.clone());
        (catalog, state, counter_entry, target_id)
    }

    fn lose_life_followup(amount: i32) -> Vec<Operation> {
        vec![Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(amount),
                losers: RecipientRef::TargetController { slot: 0 },
                gain: CompanionGain::None,
            },
        }]
    }

    #[test]
    fn counter_ability_destroys_only_the_original_live_source() {
        for (copied, returned) in [(false, false), (true, false), (false, true)] {
            let (catalog, mut state, entry, target) = setup_stack_with_type(
                vec![], OPPONENT, OPPONENT, false, CardType::Artifact,
            );
            let source = state.scheduler.stack[0].object.source.unwrap();
            state.scheduler.stack[0].is_copy = copied;
            if returned {
                let exiled = state.move_object(source, Zone::Exile, None).unwrap();
                state.move_object(exiled, Zone::Battlefield, Some(OPPONENT)).unwrap();
            }
            counter_ability_and_destroy_source(&mut state, &catalog, &entry, target).unwrap();
            assert!(!state.scheduler.stack.iter().any(|item| item.id == target));
            assert_eq!(state.card(source.id).unwrap().zone,
                if copied || returned { Zone::Battlefield } else { Zone::Graveyard });
        }
    }

    #[test]
    fn poisoned_counter_reads_actual_controller_and_respects_prohibition() {
        use crate::game::artifacts::instruction::CounterSpellCondition;
        use crate::game::state::PlayerCounterName;
        for (poisoned, prohibited, countered) in [
            (CASTER, false, true),
            (OPPONENT, false, false),
            (CASTER, true, false),
        ] {
            let operation = Operation::CounterSpellIf {
                target: 0, condition: CounterSpellCondition::ControllerPoisoned,
            };
            let (catalog, mut state, entry, target) =
                setup_stack_with_operation(operation, OPPONENT, CASTER, prohibited, CardType::Instant);
            state.add_player_counters(poisoned, &PlayerCounterName::poison(), 1).unwrap();
            let path = InstructionPath::flat(0).unwrap();
            super::super::execute_v4_path(&mut state, &catalog, &entry, path).unwrap();
            assert_eq!(stack(&state).iter().any(|item| item.id == target), !countered);
            assert_eq!(state.objects_in(OPPONENT, Zone::Graveyard).len(), usize::from(countered));
            assert_eq!(crate::game::events::journal(&state).iter().any(|event| matches!(
                &event.kind, EventKind::Scheduler(SchedulerEvent::StackCountered { stack, by })
                    if *stack == target && *by == entry.id
            )), countered);
        }
    }

    #[test]
    fn no_mana_counter_distinguishes_paid_casts_copies_and_missing_receipts() {
        use crate::game::artifacts::instruction::CounterSpellCondition;
        for (copy, has_payment, spent, expected) in [
            (false, false, 0, false),
            (false, true, 0, true),
            (false, true, 1, false),
            (true, false, 0, true),
        ] {
            let (catalog, mut state, entry, target) = setup_stack(
                vec![Operation::Draw { amount: 1 }], OPPONENT, OPPONENT, has_payment,
            );
            let spell = &mut state.scheduler.stack[0];
            spell.is_copy = copy;
            if let Some(payment) = &mut spell.paid_cost {
                payment.announced_source.incarnation = spell.object.source.unwrap().incarnation - 1;
                payment.mana_spent[5] = spent;
            }
            assert_eq!(spell_condition_met(
                &state, &catalog, &entry, target, CounterSpellCondition::NoManaSpent,
            ).unwrap(), expected);
        }
    }

    #[test]
    fn targeted_spell_controller_choice_revalidates_actor_and_executes_only_one_branch() {
        use crate::game::artifacts::{RecipientRef, instruction::CounterTargetDestination};
        use crate::game::wire::{ChoiceInput, ChoiceValue, Selection};
        use super::super::choose_option::ChooseOptionRequest;
        for answer in ["0", "1"] {
            let operation = Operation::ChooseOption {
                player: RecipientRef::TargetController { slot: 0 },
                target: Some(0),
                options: vec![
                    vec![Operation::DamageTo { amount: 4, recipient: RecipientRef::TargetController { slot: 0 } }],
                    vec![Operation::CounterStackTarget { target: 0, destination: CounterTargetDestination::Graveyard }],
                ],
            };
            let (catalog, mut state, entry, target) =
                setup_stack_with_operation(operation, OPPONENT, CASTER, false, CardType::Instant);
            let req = ChooseOptionRequest::prepare(&state, &catalog, &entry, InstructionPath::flat(0).unwrap())
                .unwrap().unwrap();
            assert_eq!(req.actor(), CASTER);
            let saved = serde_json::to_string(&req).unwrap();
            let req: ChooseOptionRequest = serde_json::from_str(&saved).unwrap();
            let selection = |id: &str| Selection { choices: vec![ChoiceInput {
                slot: "choose_option".into(), values: vec![ChoiceValue::Option { id: id.into() }],
            }] };
            assert!(req.clone().resume(&mut state, &catalog, &entry, &selection(answer), OPPONENT).is_err());
            assert!(req.clone().resume(&mut state, &catalog, &entry, &selection("2"), CASTER).is_err());
            assert_eq!(state.player(CASTER).unwrap().life, 40);
            assert!(stack(&state).iter().any(|item| item.id == target));
            req.resume(&mut state, &catalog, &entry, &selection(answer), CASTER).unwrap();
            assert_eq!(state.player(CASTER).unwrap().life, if answer == "0" { 36 } else { 40 });
            assert_eq!(state.player(OPPONENT).unwrap().life, 40);
            assert_eq!(stack(&state).iter().any(|item| item.id == target), answer == "0");
            assert_eq!(state.objects_in(OPPONENT, Zone::Graveyard).len(), usize::from(answer == "1"));
        }
    }

    #[test]
    fn spell_color_reads_live_stack_target_without_countering_a_mismatch() {
        let (catalog, state, entry, target) =
            setup_stack(lose_life_followup(1), OPPONENT, OPPONENT, false);
        assert!(target_spell_has_color(&state, &catalog, &entry, target, ManaColor::Blue).unwrap());
        assert!(!target_spell_has_color(&state, &catalog, &entry, target, ManaColor::Red).unwrap());
        assert!(target_spell_has_color(&state, &catalog, &entry, entry.id, ManaColor::Blue).is_err());
    }

    #[test]
    fn returning_an_uncounterable_spell_moves_to_owner_without_a_counter_event() {
        let (catalog, mut state, entry, target) =
            setup_stack(lose_life_followup(2), OPPONENT, OPPONENT, true);
        use crate::game::artifacts::ObjectPredicate;
        let mixed = TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Stack, Zone::Battlefield],
            exclude_source: true,
            any_of: vec![
                ObjectPredicate { zones: vec![Zone::Stack], ..Default::default() },
                ObjectPredicate { zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                    ..Default::default() },
            ], ..Default::default()
        }};
        let choices = actions::legal_target_candidates(
            &state, &catalog, bindings::target_context(&entry), &mixed,
        ).unwrap();
        assert_eq!(choices, vec![Target::Stack { stack: target }]);
        assert!(scheduler::return_spell_to_hand(&catalog, &mut state, &entry, entry.id).is_err());
        assert_eq!(state.scheduler.stack.len(), 2);
        assert!(scheduler::return_spell_to_hand(&catalog, &mut state, &entry, target).unwrap());
        assert_eq!(state.objects_in(OPPONENT, Zone::Hand).len(), 1);
        assert_eq!(state.scheduler.stack.len(), 1);
        assert!(events::journal(&state).iter().any(|row| matches!(row.kind,
            EventKind::Scheduler(SchedulerEvent::StackRemovedByEffect { stack, by })
                if stack == target && by == entry.id)));
        assert!(!events::journal(&state).iter().any(|row| matches!(row.kind,
            EventKind::Scheduler(SchedulerEvent::StackCountered { .. }))));
        assert!(!scheduler::return_spell_to_hand(&catalog, &mut state, &entry, target).unwrap());
    }

    #[test]
    fn countered_spell_triggers_followup() {
        let body = lose_life_followup(3);
        let (catalog, mut state, entry, target_id) =
            setup_stack(body.clone(), OPPONENT, OPPONENT, false);
        let path = InstructionPath::flat(0).unwrap();

        let progress = execute(&mut state, &catalog, &entry, 0, &body, &path).unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(!state.scheduler.stack.iter().any(|item| item.id == target_id));
        assert_eq!(state.objects_in(OPPONENT, Zone::Graveyard).len(), 1);
        assert_eq!(state.player(OPPONENT).unwrap().life, 37);
        assert_eq!(
            state.scheduler.stack.last().unwrap().counter_target_snapshot,
            Some(CounterTargetSnapshot {
                stack: target_id,
                controller: OPPONENT,
                mana_value: 2,
                countered: true,
                types: vec![CardType::Instant],
                subtypes: Vec::new(),
                legendary: false,
                paid_mana: None,
            })
        );
    }

    #[test]
    fn next_spell_uncounterable_locks_first_matching_cast_and_expires() {
        use crate::game::artifacts::instruction::NextUncounterableScope;
        use crate::game::events::{emit, EventKind};
        let body = lose_life_followup(3);
        let (catalog, mut state, entry, target_id) = setup_stack(body.clone(), OPPONENT, OPPONENT, false);
        state.scheduler.turn.number = 1;
        let target = state.scheduler.stack.iter().find(|item| item.id == target_id).unwrap().clone();
        let source = target.object.source.unwrap();
        let mut copy = target.clone();
        copy.is_copy = true;
        let facts = crate::game::layers::current_characteristics(&state,&catalog,source).unwrap().unwrap();
        state.grant_next_uncounterable(OPPONENT, NextUncounterableScope::Creature).unwrap();
        state.grant_next_uncounterable(OPPONENT, NextUncounterableScope::InstantOrSorcery).unwrap();
        assert!(!state.next_cast_is_uncounterable(&target));
        emit(&mut state, EventKind::SpellCast {
            seat: OPPONENT, source, origin: Zone::Hand, ability:format!("{TARGET_SPELL}:spell"),
            targets:vec![], spent:[0;6], spent_sources:vec![], kicker_paid:false, warped:false, evoked:false, offering:None,
            announced_x:None, addons:vec![], default_destination:None, facts:Some(facts),
        }).unwrap();
        assert!(state.next_cast_is_uncounterable(&target));
        assert!(!state.next_cast_is_uncounterable(&copy));
        assert!(!state.next_cast_is_uncounterable(&entry));
        let path = InstructionPath::flat(0).unwrap();
        let progress = execute(&mut state,&catalog,&entry,0,&body,&path).unwrap();
        assert!(matches!(progress, EffectProgress::Complete(InstructionOutcome::Skipped)));
        assert!(state.scheduler.stack.iter().any(|item| item.id==target_id));
        state.expire_play_permissions_at_cleanup(CASTER,1);
        assert!(!state.next_cast_is_uncounterable(&target));
    }

    #[test]
    fn spend_protection_uses_the_authenticated_final_cast_and_keeps_the_spell_legal() {
        use crate::game::artifacts::ManaSpendRestriction;
        use crate::game::events::{self, EventKind};
        use crate::game::state::SpentManaPortion;
        let body = lose_life_followup(3);
        let (catalog, mut state, entry, target_id) =
            setup_stack(body.clone(), OPPONENT, OPPONENT, false);
        if !events::has_event_time(&state) {
            events::enable_event_time(&mut state).unwrap();
        }
        let pos = state.scheduler.stack.iter().position(|item| item.id == target_id).unwrap();
        let mut target = state.scheduler.stack[pos].clone();
        let source = target.object.source.unwrap();
        let provider = entry.object.source.unwrap();
        let ability = target.object.program.ability.clone().unwrap();
        let facts = crate::game::layers::current_characteristics(&state, &catalog, source).unwrap().unwrap();
        let mana = [0,0,0,0,0,1];
        let produced = events::emit(&mut state, EventKind::ManaProduced {
            seat: OPPONENT, source: provider, ability: "fixture:mana".into(), bundle: mana,
            input_spent: None, restriction: Some(ManaSpendRestriction::InstantOrSorceryUncounterable),
            snow: false, treasure: false,
        }).unwrap();
        let portion = SpentManaPortion { source: provider, production_event: Some(produced), amounts: mana };
        let cast = events::emit(&mut state, EventKind::SpellCast {
            seat: OPPONENT, source, origin: Zone::Hand, ability: ability.clone(),
            targets: vec![], spent: mana, spent_sources: vec![portion.clone()],
            facts: Some(facts), kicker_paid: false, warped: false, evoked: false, offering: None,
            announced_x: None, addons: vec![], default_destination: None,
        }).unwrap();
        target.paid_cost = Some(PaidCostReceipt {
            payer: OPPONENT, ability, announced_source: crate::game::state::ObjectRef { incarnation: source.incarnation - 1, ..source },
            declaration: CostDeclaration::default(), mana_spent: mana, spent_sources: vec![portion],
            default_destination: None, intrinsic_counter_prohibition: false, objects: vec![],
            source_damage: None, source_payment: None, counter: None, activation_price: None, granted_play: None,
        });
        assert!(!actions::paid_mana_counter_prohibition(&state, &target));
        target.action_announcement = Some(cast);
        assert!(actions::paid_mana_counter_prohibition(&state, &target));
        let mut copy = target.clone();
        copy.is_copy = true;
        assert!(!actions::paid_mana_counter_prohibition(&state, &copy));
        let mut wrong = target.clone();
        wrong.paid_cost.as_mut().unwrap().spent_sources[0].source = source;
        assert!(!actions::paid_mana_counter_prohibition(&state, &wrong));
        state.scheduler.stack[pos] = target;
        let path = InstructionPath::flat(0).unwrap();
        let result = execute(&mut state, &catalog, &entry, 0, &body, &path).unwrap();
        assert!(matches!(result, EffectProgress::Complete(InstructionOutcome::Skipped)));
        assert!(state.scheduler.stack.iter().any(|item| item.id == target_id));
    }

    #[test]
    fn uncounterable_spell_skips_followup() {
        let body = lose_life_followup(3);
        let (catalog, mut state, entry, target_id) =
            setup_stack(body.clone(), OPPONENT, OPPONENT, true);
        let path = InstructionPath::flat(0).unwrap();

        let progress = execute(&mut state, &catalog, &entry, 0, &body, &path).unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(state.scheduler.stack.iter().any(|item| item.id == target_id));
        assert!(state.objects_in(OPPONENT, Zone::Graveyard).is_empty());
        assert_eq!(state.player(OPPONENT).unwrap().life, 40);
        assert_eq!(
            state.scheduler.stack.last().unwrap().counter_target_snapshot,
            Some(CounterTargetSnapshot {
                stack: target_id,
                controller: OPPONENT,
                mana_value: 2,
                countered: false,
                types: vec![CardType::Instant],
                subtypes: Vec::new(),
                legendary: false,
                paid_mana: Some(0),
            })
        );
    }

    #[test]
    fn counter_damage_uses_target_controller_before_and_after_removal() {
        for uncounterable in [false, true] {
            let body = vec![Operation::DamageTo {
                amount: 2, recipient: crate::game::artifacts::RecipientRef::TargetController { slot: 0 },
            }];
            let (catalog, mut state, entry, target) =
                setup_stack(body, CASTER, OPPONENT, uncounterable);
            crate::game::effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
            assert_eq!(state.player(OPPONENT).unwrap().life, 38);
            assert_eq!(state.player(CASTER).unwrap().life, 40);
            assert_eq!(state.scheduler.stack.iter().any(|frame| frame.id == target), uncounterable);
        }
    }

    #[test]
    fn uncounterable_spell_runs_followup_under_always_policy() {
        let body = lose_life_followup(2);
        let (catalog, mut state, entry, target_id) =
            setup_stack(body.clone(), OPPONENT, OPPONENT, true);
        let path = InstructionPath::flat(0).unwrap();

        let progress = execute_with_options(
            &mut state,
            &catalog,
            &entry,
            0,
            &body,
            &path,
            CounterDestination::Graveyard,
            None,
            CounterFollowupPolicy::AlwaysIfTargeted,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(state.scheduler.stack.iter().any(|item| item.id == target_id));
        assert!(state.objects_in(OPPONENT, Zone::Graveyard).is_empty());
        assert_eq!(state.player(OPPONENT).unwrap().life, 38);
    }

    #[test]
    fn conditional_counter_exile_respects_payment_prohibition_and_owner() {
        use super::super::conditional_counter;
        use crate::game::artifacts::instruction::CounterPaymentResult;
        use crate::game::wire::{ChoiceInput, ChoiceValue, Selection};
        let price = ManaCost { generic: 3, colored: [0; 6] };
        for (answer, prohibited, moved) in [
            ("decline", false, true), ("decline", true, false), ("pay", false, false),
        ] {
            let (catalog, mut state, entry, target) =
                setup_stack(vec![Operation::Draw { amount: 1 }], OPPONENT, CASTER, prohibited);
            state.set_mana(CASTER, [0, 0, 0, 0, 0, 3]).unwrap();
            let request = super::super::optional::prepare_optional_mana(
                &entry, CASTER, &price, Some(target),
            ).unwrap();
            conditional_counter::validate(&state, &entry, &request, 0, &price).unwrap();
            let mut forged = request.clone();
            forged.payer = OPPONENT;
            assert!(conditional_counter::validate(&state, &entry, &forged, 0, &price).is_err());
            forged = request.clone();
            forged.price.generic = 2;
            assert!(conditional_counter::validate(&state, &entry, &forged, 0, &price).is_err());
            let selection = Selection { choices: vec![ChoiceInput {
                slot: "resolution_payment".into(),
                values: vec![ChoiceValue::Option { id: answer.into() }],
            }] };
            conditional_counter::resume_result(
                &mut state, &catalog, &entry, request, &selection, &CounterPaymentResult::Exile,
            ).unwrap();
            assert_eq!(state.objects_in(OPPONENT, Zone::Exile).len(), usize::from(moved));
            assert!(state.objects_in(CASTER, Zone::Exile).is_empty());
            assert!(state.objects_in(OPPONENT, Zone::Graveyard).is_empty());
            assert_eq!(stack(&state).iter().any(|item| item.id == target), !moved);
            assert_eq!(state.player(CASTER).unwrap().mana[5], if answer == "pay" { 0 } else { 3 });
            assert_eq!(conditional_counter::result_due(&state, &entry, 3, true), answer == "pay");
        }
    }

    #[test]
    fn mana_value_counter_quotes_the_live_spell_and_rejects_a_changed_price() {
        use crate::game::artifacts::quantity::BoundAmountRef;
        let amount = AmountExpr::Captured(BoundAmountRef::CounterTargetManaValue);
        let operation = Operation::CounterUnlessPaidAmount { target: 0, amount, result: None };
        let (catalog, mut state, entry, target) =
            setup_stack_with_operation(operation, OPPONENT, OPPONENT, false, CardType::Instant);
        let EffectProgress::Pending(pending) = super::super::resolve_next_instruction(
            &mut state, &catalog, &entry,
        ).unwrap() else { panic!("the targeted spell must offer a mana-value payment"); };
        let super::super::PendingInstruction::CounterPayment { request } = pending.continuation.pending
            else { panic!("the mana-value price belongs to the counter window"); };
        assert_eq!(request.payer, OPPONENT);
        assert_eq!(request.price.generic, 2);
        assert!(stack(&state).iter().any(|entry| entry.id == target));
        let mut wrong = request.clone();
        wrong.price.generic = 1;
        assert!(super::super::conditional_counter::validate_dynamic(&state,&entry,&wrong,0,2).is_err());
        let answer = crate::game::wire::Selection { choices: vec![crate::game::wire::ChoiceInput {
            slot: "resolution_payment".into(),
            values: vec![crate::game::wire::ChoiceValue::Option { id: "decline".into() }],
        }]};
        super::super::conditional_counter::resume(&mut state,&catalog,&entry,request,&answer).unwrap();
        assert!(!stack(&state).iter().any(|entry| entry.id == target));
        assert_eq!(state.objects_in(OPPONENT, Zone::Graveyard).len(),1);
    }

    #[test]
    fn zero_announced_counter_price_preserves_both_payment_answers() {
        use super::super::conditional_counter;
        use crate::game::artifacts::instruction::CounterPaymentResult;
        use crate::game::wire::{ChoiceInput, ChoiceValue, Selection};
        for answer in ["pay", "decline"] {
            let (catalog, mut state, entry, target) =
                setup_stack(vec![Operation::Draw { amount: 1 }], OPPONENT, OPPONENT, false);
            let EffectProgress::Pending(pending) = conditional_counter::begin_dynamic(&state, &entry, 0, 0).unwrap()
                else { panic!("zero mana still requires the player's acknowledgement"); };
            let super::super::PendingInstruction::CounterPayment { request } = pending.continuation.pending
                else { panic!("expected private counter payment"); };
            conditional_counter::validate_dynamic(&state, &entry, &request, 0, 0).unwrap();
            let selection = Selection { choices: vec![ChoiceInput {
                slot: "resolution_payment".into(),
                values: vec![ChoiceValue::Option { id: answer.into() }],
            }] };
            conditional_counter::resume_result(
                &mut state, &catalog, &entry, request, &selection, &CounterPaymentResult::Exile,
            ).unwrap();
            assert_eq!(state.objects_in(OPPONENT, Zone::Exile).len(), usize::from(answer == "decline"));
            assert_eq!(stack(&state).iter().any(|item| item.id == target), answer == "pay");
            assert_eq!(conditional_counter::result_due(&state, &entry, 0, true), answer == "pay");
        }
    }

    #[test]
    fn counter_payment_result_validates_policy_and_roundtrips_legacy_wire() {
        use crate::game::artifacts::instruction::CounterPaymentResult;
        let amount = AmountExpr::Fixed(2);
        let old = Operation::CounterUnlessPaidAmount { target: 0, amount: amount.clone(), result: None };
        let raw = serde_json::to_value(&old).unwrap();
        assert!(raw.get("result").is_none());
        assert_eq!(serde_json::from_value::<Operation>(raw).unwrap(), old);
        let child = Box::new(Operation::Library {
            instruction: crate::game::artifacts::LibraryInstruction::Surveil { count: 2 },
        });
        for (result, valid) in [
            (CounterPaymentResult::Paid { effect: child.clone() }, true),
            (CounterPaymentResult::Always { effect: child }, false),
        ] {
            let op = Operation::CounterUnlessPaidAmount {
                target: 0, amount: amount.clone(), result: Some(result),
            };
            assert_eq!(op.validate().is_ok(), valid);
            let candidate = spell_def(COUNTER_CARD, vec![TargetRequirement::StackSpell {
                exclude_self: true, predicate: None,
            }], vec![op]);
            assert_eq!(fixture_catalog_v6_with_tokens(vec![candidate], vec![]).is_ok(), valid);
        }
    }

    #[test]
    fn exiled_replacement_moves_spell_to_exile_instead_of_graveyard() {
        let (catalog, mut state, entry, target_id) =
            setup_stack(vec![Operation::Draw { amount: 1 }], OPPONENT, OPPONENT, false);

        let outcome = counter_target_with_destination(
            &catalog,
            &mut state,
            &entry,
            target_id,
            CounterDestination::Exile,
        )
        .unwrap();
        assert!(matches!(
            outcome,
            CounterOutcome::Countered {
                destination: CounterDestination::Exile,
                owner: Some(OPPONENT),
                snapshot: CounterTargetSnapshot {
                    countered: true,
                    ..
                },
                ..
            }
        ));
        assert!(!state.scheduler.stack.iter().any(|item| item.id == target_id));
        assert!(state.objects_in(OPPONENT, Zone::Graveyard).is_empty());
        assert_eq!(state.objects_in(OPPONENT, Zone::Exile).len(), 1);
    }

    #[test]
    fn owner_not_equal_controller_routes_to_owners_zone() {
        for (destination, expected_zone) in [
            (CounterDestination::Graveyard, Zone::Graveyard),
            (CounterDestination::Exile, Zone::Exile),
            (CounterDestination::OwnerHand, Zone::Hand),
            (CounterDestination::OwnerLibraryTop, Zone::Library),
            (CounterDestination::OwnerLibraryBottom, Zone::Library),
        ] {
            // Opponent owns the spell, but CASTER controls it.
            let (catalog, mut state, entry, target_id) =
                setup_stack(vec![Operation::Draw { amount: 1 }], OPPONENT, CASTER, false);
            let outcome = counter_target_with_destination(
                &catalog,
                &mut state,
                &entry,
                target_id,
                destination,
            )
            .unwrap();
            assert!(matches!(
                outcome,
                CounterOutcome::Countered {
                    owner: Some(OPPONENT),
                    ..
                }
            ));
            assert_eq!(
                state.objects_in(OPPONENT, expected_zone).len(),
                1,
                "expected {destination:?} to route spell to owner's {expected_zone:?}"
            );
            assert!(
                state.objects_in(CASTER, expected_zone).is_empty(),
                "expected {destination:?} NOT to route spell to controller's {expected_zone:?}"
            );
        }
    }

    #[test]
    fn missing_target_fizzles_without_followup() {
        let body = lose_life_followup(3);
        let (catalog, mut state, entry, target_id) =
            setup_stack(body.clone(), OPPONENT, OPPONENT, false);
        state.scheduler.stack.retain(|item| item.id != target_id);
        let path = InstructionPath::flat(0).unwrap();

        let progress = execute(&mut state, &catalog, &entry, 0, &body, &path).unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(state.player(OPPONENT).unwrap().life, 40);
    }

    #[test]
    fn authorize_stack_counter_target_rejects_self_and_unannounced_targets() {
        let (_catalog, mut state, entry, _target_id) =
            setup_stack(vec![Operation::Draw { amount: 1 }], OPPONENT, OPPONENT, false);

        let self_err = authorize_stack_counter_target(&state, &entry, entry.id).unwrap_err();
        assert_eq!(self_err.code, ErrorCode::IllegalAction);

        let wrong_err = authorize_stack_counter_target(&state, &entry, StackId(99)).unwrap_err();
        assert_eq!(wrong_err.code, ErrorCode::IllegalAction);

        let mut unchecked = entry.clone();
        unchecked.targets_checked = false;
        assert!(authorize_stack_counter_target(&state, &unchecked, StackId(1)).is_err());

        state.scheduler.stack.pop();
        assert!(authorize_stack_counter_target(&state, &entry, StackId(1)).is_err());
    }

    #[test]
    fn context_counter_requires_matching_provenance_and_handles_missing_item() {
        let (catalog, mut state, mut entry, target_id) =
            setup_stack(vec![Operation::Draw { amount: 1 }], OPPONENT, OPPONENT, false);
        use crate::game::events::{TriggerContext, TriggerId, TriggerReceiptId};

        let spell = state.scheduler.stack[0].object.source.unwrap();
        let ability = state.scheduler.stack[0].object.program.ability.clone().unwrap();
        let facts = crate::game::layers::current_characteristics(&state, &catalog, spell).unwrap();
        let cast = events::emit(&mut state, EventKind::SpellCast {
            seat: OPPONENT, source: spell, origin: Zone::Hand, ability,
            targets: vec![], spent: [0; 6], spent_sources: vec![], facts,
            kicker_paid: false, warped: false, evoked: false, offering: None,
            announced_x: None, addons: vec![], default_destination: None,
        }).unwrap();
        entry.object.targets.clear();
        entry.trigger_context = TriggerContext::Cast { spell, caster: OPPONENT };
        state.scheduler.stack[1] = entry.clone();
        assert_eq!(authorize_context_stack_counter_target(&state, &entry, target_id).unwrap_err().code,
            ErrorCode::InvalidState);

        entry.trigger_occurrence = Some(TriggerReceiptId { id: TriggerId(1), cause: cast, discovery: None });
        state.scheduler.stack[1] = entry.clone();
        let mismatch = counter_context_target_with_destination(
            &catalog,
            &mut state,
            &entry,
            target_id,
            CounterDestination::Graveyard,
        )
        .unwrap_err();
        assert_eq!(mismatch.code, ErrorCode::IllegalAction);

        state.scheduler.stack[0].action_announcement = Some(cast);
        authorize_context_stack_counter_target(&state, &entry, target_id).unwrap();
        state.scheduler.stack.retain(|item| item.id != target_id);
        let outcome = counter_context_target_with_destination(
            &catalog,
            &mut state,
            &entry,
            target_id,
            CounterDestination::Graveyard,
        )
        .unwrap();
        assert_eq!(outcome, CounterOutcome::Missing);
    }

    #[test]
    fn greatest_permanent_counter_reads_current_control_and_inclusive_price() {
        use crate::game::artifacts::instruction::CounterSpellCondition;
        let operation = Operation::CounterSpellIf {
            target: 0, condition: CounterSpellCondition::AtMostGreatestControlledPermanentManaValue,
        };
        let (catalog, mut state, entry, target) =
            setup_stack_with_operation(operation, OPPONENT, OPPONENT, false, CardType::Creature);
        let condition = CounterSpellCondition::AtMostGreatestControlledPermanentManaValue;
        assert!(!spell_condition_met(&state,&catalog,&entry,target,condition).unwrap());
        let permanent = state.insert_card(FixtureCard {
            definition: TARGET_SPELL.into(), owner: CASTER, controller: CASTER,
            zone: Zone::Battlefield, tapped: false, commander: false,
        }, crate::game::state::ObjectKind::Card).unwrap();
        assert!(spell_condition_met(&state,&catalog,&entry,target,condition).unwrap());
        state.change_control(permanent, OPPONENT).unwrap();
        assert!(!spell_condition_met(&state,&catalog,&entry,target,condition).unwrap());
    }

    #[test]
    fn counter_guards_use_pre_counter_types_and_inclusive_mana_value() {
        use crate::game::artifacts::instruction::CounterSpellGuard::*;
        let mut snapshot = CounterTargetSnapshot {
            stack: StackId(10), controller: CASTER, mana_value: 3, countered: false,
            types: vec![CardType::Planeswalker], subtypes: vec!["Jace".into()],
            legendary: true, paid_mana: Some(7),
        };
        assert!(snapshot_matches(&snapshot, JacePlaneswalker));
        assert!(!snapshot_matches(&snapshot, LegendaryCreature));
        assert!(snapshot_matches(&snapshot, ManaValueAtMostThree));
        snapshot.mana_value = 4;
        snapshot.types = vec![CardType::Creature];
        assert!(!snapshot_matches(&snapshot, ManaValueAtMostThree));
        assert!(!snapshot_matches(&snapshot, JacePlaneswalker));
        assert!(snapshot_matches(&snapshot, LegendaryCreature));
        snapshot.legendary = false;
        assert!(!snapshot_matches(&snapshot, LegendaryCreature));
    }

    #[test]
    fn snapshot_captures_types_subtypes_legendary_and_paid_mana() {
        let counter_def = spell_def(
            COUNTER_CARD,
            vec![TargetRequirement::StackSpell {
                exclude_self: true,
                predicate: None,
            }],
            vec![Operation::CounterStackFollowup {
                guard: None,
                follow_if_uncounterable: false,
                target: 0,
                body: lose_life_followup(1),
                destination:
                    crate::game::artifacts::instruction::CounterTargetDestination::Graveyard,
            }],
        );
        let mut target_def = spell_def(TARGET_SPELL, vec![], vec![]);
        target_def.card_types = vec![CardType::Creature];
        target_def.subtypes = vec!["Wizard".into()];
        target_def.legendary = true;
        target_def.power = Some(2);
        target_def.toughness = Some(2);
        target_def.mana_cost = Some(ManaCost {
            generic: 2,
            colored: [0, 1, 0, 0, 0, 0],
        });
        let catalog =
            fixture_catalog_v6_with_tokens(vec![counter_def, target_def], vec![]).unwrap();
        let fixture = Fixture {
            game_id: "counter-snapshot-facts-test".into(),
            seed: 12,
            first_player: CASTER,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer {
                    label: "Caster".into(),
                    life: 40,
                },
                FixturePlayer {
                    label: "Opponent".into(),
                    life: 40,
                },
            ],
            cards: vec![FixtureCard {
                definition: TARGET_SPELL.into(),
                owner: OPPONENT,
                controller: OPPONENT,
                zone: Zone::Hand,
                tapped: false,
                commander: false,
            }],
        };
        let mut state = State::from_fixture(&catalog, fixture).unwrap();
        let target_hand_id = state.objects_in(OPPONENT, Zone::Hand)[0];
        let target_hand_ref = state.card(target_hand_id).unwrap().reference();
        let target_source = state
            .move_object(target_hand_ref, Zone::Stack, Some(OPPONENT))
            .unwrap();
        let target_id = StackId(1);
        state.scheduler.stack.push(StackEntry {
            id: target_id,
            note: None,
            public_announcement: None,
            paid_cost: Some(PaidCostReceipt {
                payer: OPPONENT,
                announced_source: target_source,
                ability: format!("{TARGET_SPELL}:spell"),
                declaration: CostDeclaration::default(),
                mana_spent: [1, 2, 0, 0, 0, 0],
                spent_sources: Vec::new(),
                default_destination: None,
                intrinsic_counter_prohibition: false,
                objects: Vec::new(),
                source_damage: None,
                source_payment: None,
                counter: None,
                activation_price: None,
                granted_play: None,
            }),
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: OPPONENT,
                kind: StackKind::Spell,
                source: Some(target_source),
                program: ProgramRef {
                    card: TARGET_SPELL.into(),
                    ability: Some(format!("{TARGET_SPELL}:spell")),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        });

        let snapshot = snapshot_authorized_stack_target(&state, &catalog, target_id)
            .unwrap()
            .expect("stack spell snapshot");
        assert_eq!(
            snapshot,
            CounterTargetSnapshot {
                stack: target_id,
                controller: OPPONENT,
                mana_value: 3,
                countered: false,
                types: vec![CardType::Creature],
                subtypes: vec!["Wizard".into()],
                legendary: true,
                paid_mana: Some(3),
            }
        );
    }
}
