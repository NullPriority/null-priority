//! A round of independent whole-hand decisions followed by one discard batch.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::discard_hands::optional::{Choices, Request};

use super::*;
use np_card_program::artifacts::instruction::OptionalHandRedrawPlan;
use np_card_program::artifacts::quantity::TurnMetric;
use np_card_program::artifacts::TargetRequirement;
use np_rules_state_data::events::{DamageProposal, EventError, EventId};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, ErrorCode, Selection};

use crate::host::DamageProgress;

const SLOT: &str = "optional_hand_redraw";

fn anchor(host: &dyn EffectsLibraryHost, state: &State, entry: &StackEntry) -> Result<EventId, Error> {
    host.journal(state)
        .iter()
        .find(|row| {
            matches!(
                row.kind,
                EventKind::Scheduler(SchedulerEvent::StackAdded { stack, .. }) if stack == entry.id
            )
        })
        .map(|event| event.id)
        .ok_or_else(|| invalid_state("Optional redraw has no original stack occurrence"))
}

fn roster(
    host: &dyn EffectsLibraryHost,
    state: &State,
    entry: &StackEntry,
    plan: OptionalHandRedrawPlan,
) -> Vec<SeatId> {
    match plan {
        OptionalHandRedrawPlan::Table { .. } => host.apnap_order(state),
        OptionalHandRedrawPlan::ControllerForTargetDamage { .. } => vec![entry.object.controller],
    }
}

fn choices(
    host: &dyn EffectsLibraryHost,
    state: &State,
    entry: &StackEntry,
    authored: &InstructionPath,
    plan: OptionalHandRedrawPlan,
) -> Result<Choices, Error> {
    let cause = anchor(host, state, entry)?;
    let order = roster(host, state, entry, plan);
    let mut answered = 0;
    let mut accepted = Vec::new();
    let mut last = None;
    for row in host.events_after(state, cause) {
        let EventKind::OptionalHandRedrawDecision {
            stack,
            path,
            seat,
            accepted: yes,
        } = &row.kind
        else {
            continue;
        };
        if *stack != entry.id || path != authored {
            continue;
        }
        if order.get(answered) != Some(seat) || row.cause != Some(cause) {
            return Err(invalid_state(
                "Optional redraw choices changed seat, order, or source",
            ));
        }
        answered += 1;
        last = Some(row.id);
        if *yes {
            accepted.push(*seat);
        }
    }
    Ok(Choices {
        order,
        accepted,
        answered,
        last,
    })
}

pub fn committed(
    host: &dyn EffectsLibraryHost,
    state: &State,
    entry: &StackEntry,
    authored: &InstructionPath,
) -> Option<EventId> {
    host.journal(state)
        .iter()
        .find(|row| {
            matches!(
                &row.kind,
                EventKind::OptionalHandRedrawCommitted { stack, path }
                    if *stack == entry.id && path == authored
            )
        })
        .map(|row| row.id)
}

fn sealed_choices(
    host: &dyn EffectsLibraryHost,
    state: &State,
    entry: &StackEntry,
    path: &InstructionPath,
    plan: OptionalHandRedrawPlan,
    needs_commit: bool,
) -> Result<Choices, Error> {
    let choices = choices(host, state, entry, path, plan)?;
    if choices.answered != choices.order.len() || choices.last.is_none() {
        return Err(invalid_state("Optional redraw still has unanswered players"));
    }
    let mut commits = host.journal(state).iter().filter(|row| {
        matches!(
            &row.kind,
            EventKind::OptionalHandRedrawCommitted { stack, path: saved }
                if *stack == entry.id && saved == path
        )
    });
    match (commits.next(), needs_commit) {
        (Some(row), true) if row.cause == choices.last && commits.next().is_none() => Ok(choices),
        (None, false) => Ok(choices),
        _ => Err(invalid_state(
            "Optional redraw discard batch committed at a different stage",
        )),
    }
}

pub trait RequestExt5: Sized {
    fn actor(&self) -> SeatId;
    fn path(&self) -> &InstructionPath;
    fn slot(&self) -> ChoiceSlot;
    fn validate(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn resume(
        self,
        host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<EffectProgress, Error>;
}

impl RequestExt5 for Request {
    fn actor(&self) -> SeatId {
        self.actor
    }
    fn path(&self) -> &InstructionPath {
        &self.path
    }
    fn slot(&self) -> ChoiceSlot {
        ChoiceSlot {
            id: SLOT.into(),
            min: 1,
            max: 1,
            options: ["redraw", "decline"]
                .into_iter()
                .map(|id| ChoiceValue::Option { id: id.into() })
                .collect(),
        }
    }
    fn validate(
        &self,
        host: &dyn EffectsLibraryHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        let Operation::OptionalWholeHandRedraw { plan } =
            host.operation_at(catalog, entry, &self.path)?
        else {
            return Err(invalid_state(
                "Optional redraw lost its authored operation",
            ));
        };
        let current = choices(host, state, entry, &self.path, *plan)?;
        if let OptionalHandRedrawPlan::ControllerForTargetDamage { target } = plan
            && host
                .bindings_legal_player_target(
                    state,
                    catalog,
                    entry,
                    usize::from(*target),
                    TargetRequirement::OpponentPlayer,
                )?
                .is_none()
        {
            return Err(invalid_state("optional redraw lost its legal opponent"));
        }
        if self.stack != entry.id
            || !entry.targets_checked
            || current.order.get(current.answered) != Some(&self.actor)
            || committed(host, state, entry, &self.path).is_some()
        {
            return Err(invalid_state(
                "Optional redraw reply belongs to a different seat or frame",
            ));
        }
        Ok(())
    }
    fn resume(
        self,
        host: &dyn EffectsLibraryHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<EffectProgress, Error> {
        self.validate(host, state, catalog, entry)?;
        let invalid = || {
            Error::new(
                ErrorCode::InvalidSelection,
                "Choose to redraw or decline for the current seat",
            )
        };
        let [input] = selection.choices.as_slice() else {
            return Err(invalid());
        };
        let [ChoiceValue::Option { id }] = input.values.as_slice() else {
            return Err(invalid());
        };
        if actor != self.actor || input.slot != SLOT || !matches!(id.as_str(), "redraw" | "decline")
        {
            return Err(invalid());
        }
        let Operation::OptionalWholeHandRedraw { plan } =
            host.operation_at(catalog, entry, &self.path)?
        else {
            return Err(invalid_state("Optional redraw lost its authored choice"));
        };
        let plan = *plan;
        let cause = anchor(host, state, entry)?;
        host.emit_caused(
            state,
            cause,
            EventKind::OptionalHandRedrawDecision {
                stack: entry.id,
                path: self.path.clone(),
                seat: actor,
                accepted: id == "redraw",
            },
        )
        .map_err(|error| effect_error(entry, error))?;
        advance(host, state, catalog, entry, &self.path, plan)
    }
}

pub fn begin(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    plan: OptionalHandRedrawPlan,
) -> Result<EffectProgress, Error> {
    if !entry.targets_checked
        || !path.children().is_empty()
        || choices(host, state, entry, path, plan)?.answered != 0
    {
        return Err(invalid_state(
            "Optional redraw must start once on its checked root",
        ));
    }
    if let OptionalHandRedrawPlan::ControllerForTargetDamage { target } = plan
        && host
            .bindings_legal_player_target(
                state,
                catalog,
                entry,
                usize::from(target),
                TargetRequirement::OpponentPlayer,
            )?
            .is_none()
    {
        return Ok(completed(false));
    }
    advance(host, state, catalog, entry, path, plan)
}

fn advance(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    plan: OptionalHandRedrawPlan,
) -> Result<EffectProgress, Error> {
    let transcript = choices(host, state, entry, path, plan)?;
    if let Some(&actor) = transcript.order.get(transcript.answered) {
        return Ok(pending_effect(
            entry,
            PendingInstruction::OptionalHandRedraw {
                request: Request {
                    stack: entry.id,
                    path: path.clone(),
                    actor,
                },
            },
        ));
    }
    let (_owners, objects) = snapshot_hands(state, entry, &transcript.accepted)?;
    if objects.is_empty() {
        return start_draws(host, state, catalog, entry, path, plan, transcript.last);
    }
    let (proposals, options, _) = proposal_batch(host, state, entry, &objects, transcript.last)?;
    let progress = host
        .prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    finish_move(host, state, catalog, entry, path, plan, progress)
}

fn snapshot_hands(
    state: &State,
    entry: &StackEntry,
    order: &[SeatId],
) -> Result<(Vec<SeatId>, Vec<ObjectRef>), Error> {
    let mut owners = Vec::new();
    let mut objects = Vec::new();
    for &seat in order {
        let hand = state
            .hand_objects(seat)
            .map_err(|error| effect_error(entry, error))?;
        owners.extend(std::iter::repeat_n(seat, hand.len()));
        objects.extend(hand);
    }
    Ok((owners, objects))
}

fn proposal_batch(
    host: &dyn EffectsLibraryHost,
    state: &State,
    entry: &StackEntry,
    objects: &[ObjectRef],
    cause: Option<EventId>,
) -> Result<
    (
        Vec<ZoneProposal>,
        ZoneOptions,
        BTreeMap<ObjectRef, DepartureDemand>,
    ),
    Error,
> {
    let (proposals, mut options, demands) =
        build_batch(host, state, entry, entry.object.controller, objects)?;
    options.cause = cause;
    Ok((proposals, options, demands))
}

pub fn validate_move(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: &DiscardHandsMove,
    plan: OptionalHandRedrawPlan,
) -> Result<(), Error> {
    let transcript = sealed_choices(host, state, entry, &request.path, plan, false)?;
    let (owners, objects) = snapshot_hands(state, entry, &transcript.accepted)?;
    let (proposals, options, _) = proposal_batch(host, state, entry, &objects, transcript.last)?;
    if request.order != transcript.accepted
        || request.owners != owners
        || request.objects != objects
        || objects.is_empty()
        || proposals != request.continuation.proposals()
        || &options != request.continuation.options()
    {
        return Err(invalid_state(
            "Optional redraw lost the exact accepted hands or discard batch",
        ));
    }
    host.validate_zone_continuation(state, catalog, &request.continuation)
        .map_err(|error| effect_error(entry, error))
}

pub fn finish_move(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    plan: OptionalHandRedrawPlan,
    progress: ZoneProgress,
) -> Result<EffectProgress, Error> {
    let transcript = sealed_choices(host, state, entry, path, plan, false)?;
    let (owners, objects) = snapshot_hands(state, entry, &transcript.accepted)?;
    match progress {
        ZoneProgress::Complete(draft) => {
            commit_discard_batch(
                host,
                state,
                catalog,
                entry,
                entry.object.controller,
                &transcript.accepted,
                &owners,
                &objects,
                draft,
                transcript.last,
            )?;
            start_draws(host, state, catalog, entry, path, plan, transcript.last)
        }
        ZoneProgress::Awaiting(continuation) => Ok(pending_effect(
            entry,
            PendingInstruction::DiscardHandsMove {
                request: DiscardHandsMove {
                    stack: entry.id,
                    path: path.clone(),
                    actor: entry.object.controller,
                    order: transcript.accepted,
                    owners,
                    objects,
                    draw_offset: None,
                    continuation,
                },
            },
        )),
    }
}

fn start_draws(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    plan: OptionalHandRedrawPlan,
    last: Option<EventId>,
) -> Result<EffectProgress, Error> {
    let last = last.ok_or_else(|| invalid_state("Optional redraw lacks its final player decision"))?;
    host.emit_caused(
        state,
        last,
        EventKind::OptionalHandRedrawCommitted {
            stack: entry.id,
            path: path.clone(),
        },
    )
    .map_err(|error| effect_error(entry, error))?;
    let draws = draw_plan(host, state, catalog, entry, path, plan)?;
    if draws.is_empty() {
        return finish_draws(host, state, catalog, entry, path, plan);
    }
    crate::draws::start_many(host, state, catalog, entry, draws)
}

pub fn draw_plan(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    plan: OptionalHandRedrawPlan,
) -> Result<Vec<(SeatId, u32)>, Error> {
    let transcript = sealed_choices(host, state, entry, path, plan, true)?;
    let count = match plan {
        OptionalHandRedrawPlan::Table { draw, .. } => u32::from(draw),
        OptionalHandRedrawPlan::ControllerForTargetDamage { target } => {
            let Some(seat) = host.bindings_legal_player_target(
                state,
                catalog,
                entry,
                usize::from(target),
                TargetRequirement::OpponentPlayer,
            )?
            else {
                return Ok(Vec::new());
            };
            let count = host
                .amounts_read_turn_history(state, seat, &TurnMetric::ControllerDamageReceived)?
                .ok_or_else(|| invalid_state("Redraw could not read current-turn damage"))?;
            u32::try_from(count)
                .map_err(|_| invalid_state("Redraw damage count exceeds supported range"))?
        }
    };
    Ok(transcript
        .accepted
        .into_iter()
        .filter(|_| count != 0)
        .map(|seat| (seat, count))
        .collect())
}

pub fn damage_proposals(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    plan: OptionalHandRedrawPlan,
) -> Result<Vec<DamageProposal>, Error> {
    let OptionalHandRedrawPlan::Table {
        damage_to_discarding_opponents: Some(amount),
        ..
    } = plan
    else {
        return Ok(Vec::new());
    };
    let transcript = sealed_choices(host, state, entry, path, plan, true)?;
    let mut paid = BTreeSet::new();
    for row in host
        .journal(state)
        .iter()
        .filter(|row| row.cause == transcript.last)
    {
        if let EventKind::EffectDiscarded {
            actor,
            owner,
            members,
        } = &row.kind
            && (*actor != entry.object.controller
                || !transcript.accepted.contains(owner)
                || members.is_empty()
                || !paid.insert(*owner))
        {
            return Err(invalid_state(
                "Optional redraw damage found an unauthenticated discard",
            ));
        }
    }
    let opponents: Vec<_> = transcript
        .accepted
        .into_iter()
        .filter(|&seat| seat != entry.object.controller)
        .collect();
    if opponents.is_empty() {
        return Ok(Vec::new());
    }
    let source = host.batch_damage_source_or(
        state,
        catalog,
        entry,
        "Optional redraw damage lost its original spell source",
    )?;
    Ok(opponents
        .into_iter()
        .map(|seat| DamageProposal {
            source,
            target: DamageTarget::Player(seat),
            amount: u32::from(amount),
            combat: false,
        })
        .collect())
}

pub fn finish_draws(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    plan: OptionalHandRedrawPlan,
) -> Result<EffectProgress, Error> {
    let proposals = damage_proposals(host, state, catalog, entry, path, plan)?;
    if proposals.is_empty() {
        return Ok(completed(true));
    }
    let progress = host
        .prepare_damage_with_catalog(state, catalog, proposals)
        .map_err(|error| effect_error(entry, error))?;
    finish_damage(host, state, catalog, entry, path, progress)
}

pub fn finish_damage(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    progress: DamageProgress,
) -> Result<EffectProgress, Error> {
    match progress {
        DamageProgress::Complete(draft) => {
            let cause = committed(host, state, entry, path).ok_or_else(|| {
                invalid_state("Optional redraw damage has no committed discard batch")
            })?;
            host.commit_damage_with_catalog_cause(state, catalog, draft, Some(cause))
                .map_err(|error| effect_error(entry, error))?;
            Ok(completed(true))
        }
        DamageProgress::Awaiting(continuation) => Ok(pending_effect(
            entry,
            PendingInstruction::Damage { continuation },
        )),
    }
}

pub fn validate_history(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
) -> Result<(), EventError> {
    let bad = || {
        EventError::Invalid("Optional hand redraw journal lacks its original source or decisions")
    };
    let mut roots = BTreeMap::new();
    let mut terminal = BTreeSet::new();
    for row in host.journal(state) {
        match &row.kind {
            EventKind::Scheduler(
                SchedulerEvent::StackResolved { stack } | SchedulerEvent::StackFizzled { stack },
            ) => {
                terminal.insert(*stack);
            }
            EventKind::OptionalHandRedrawDecision {
                stack, path, seat, ..
            } => {
                state.player(*seat)?;
                let anchor = row
                    .cause
                    .and_then(|id| host.event_at(state, id))
                    .ok_or_else(bad)?;
                let EventKind::Scheduler(SchedulerEvent::StackAdded {
                    stack: source,
                    disclosure,
                    ..
                }) = &anchor.kind
                else {
                    return Err(bad());
                };
                if stack != source || terminal.contains(stack) || !path.children().is_empty() {
                    return Err(bad());
                }
                let ability = disclosure
                    .as_ref()
                    .and_then(|public| public.program.ability.as_deref())
                    .or_else(|| {
                        let trigger = anchor.cause.and_then(|id| host.event_at(state, id))?;
                        if let EventKind::TriggerDiscovered { occurrence } = &trigger.kind {
                            Some(occurrence.ability.as_str())
                        } else {
                            None
                        }
                    })
                    .and_then(|id| catalog.ability(id))
                    .ok_or_else(bad)?;
                let matching =
                    |operation: &Operation| matches!(operation, Operation::OptionalWholeHandRedraw { .. });
                let relevant = if ability.has_mode_shape() {
                    disclosure.as_ref().is_some_and(|public| {
                        ability.modes.iter().any(|mode| {
                            public.declared_modes.contains(&mode.id)
                                && mode.instructions.iter().any(matching)
                        })
                    })
                } else {
                    ability.instructions.get(path.root()).is_some_and(matching)
                };
                if !relevant {
                    return Err(bad());
                }
                let (seen, last, committed) = roots
                    .entry((*stack, path.root()))
                    .or_insert_with(|| (BTreeSet::new(), row.id, false));
                if *committed || !seen.insert(*seat) {
                    return Err(bad());
                }
                *last = row.id;
            }
            EventKind::OptionalHandRedrawCommitted { stack, path } => {
                let (_, last, committed) = roots.get_mut(&(*stack, path.root())).ok_or_else(bad)?;
                if terminal.contains(stack)
                    || *committed
                    || row.cause != Some(*last)
                    || !path.children().is_empty()
                {
                    return Err(bad());
                }
                *committed = true;
            }
            _ => {}
        }
    }
    if roots
        .iter()
        .any(|((stack, _), (_, _, committed))| terminal.contains(stack) && !committed)
    {
        return Err(bad());
    }
    Ok(())
}
