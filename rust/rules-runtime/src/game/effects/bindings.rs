//! Bind one resolving instruction to exact current or sealed identities.

use super::{effect_error, invalid_state};
use crate::game::actions::{self, TargetContext};
use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetGroupId};
use crate::game::artifacts::instruction::EventCounterBinding;
use crate::game::artifacts::{Catalog, RecipientRef, TargetRequirement};
use crate::game::combat::AttackRecipient;
use crate::game::events::{
    self, DamageSource, DamageTarget, EventKind, PaidDepartureKind, TriggerContext,
};
use crate::game::layers;
use crate::game::scheduler::{self, StackEntry, StackKind, stack};
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{Error, Target};

/// Exact resolved subject of a `RecipientRef`. Keeps hand inspections and stack
/// entries distinct from players and permanents so callers cannot conflate them.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum ResolvedRecipient {
    Player(SeatId),
    Object(ObjectRef),
    Stack(StackId),
    HandOfPlayer(SeatId),
}

pub(super) fn target_context(entry: &StackEntry) -> TargetContext {
    TargetContext {
        actor: entry.object.controller,
        source: entry.object.source,
        source_stack: Some(entry.id),
    }
}

pub(super) fn target_exists(state: &State, target: Target) -> bool {
    match target {
        Target::Object { object } => state
            .object(object)
            .is_ok_and(|card| !card.phased_out && card.zone != Zone::Outside),
        Target::Player { seat } => state.player(seat).is_ok_and(|player| player.in_game),
        Target::Stack { stack: id } => stack(state).iter().any(|candidate| candidate.id == id),
    }
}

/// The scheduler ran target legality at resolution start. Later instructions
/// retain the same target even if an earlier instruction granted it hexproof.
/// A target that ceases to exist can still make an individual instruction skip.
pub(super) fn current_bound_target(
    state: &State,
    entry: &StackEntry,
    slot: usize,
) -> Result<Option<Target>, Error> {
    let target = *entry
        .object
        .targets
        .get(slot)
        .ok_or_else(|| invalid_state("missing announced instruction target"))?;
    Ok(target_exists(state, target).then_some(target))
}

/// Bind a player slot to its admitted declaration and the original announced player.
pub(super) fn declared_player_target(
    catalog: &Catalog,
    entry: &StackEntry,
    slot: usize,
    expected: TargetRequirement,
) -> Result<SeatId, Error> {
    let ability = super::resolution_ability(catalog, entry)?
        .ok_or_else(|| invalid_state("player target has no admitted declaration"))?;
    let requirements = super::instruction_target_bindings(catalog, Some(ability), entry)?;
    if requirements.get(slot).copied() != Some(&expected) {
        return Err(invalid_state("player target changed its admitted declaration"));
    }
    let Some(Target::Player { seat }) = entry.object.targets.get(slot) else {
        return Err(invalid_state("player target lost its announced seat"));
    };
    Ok(*seat)
}

/// Recheck the exact player against the current protection rules before using it.
pub(super) fn legal_player_target(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: usize,
    expected: TargetRequirement,
) -> Result<Option<SeatId>, Error> {
    let seat = declared_player_target(catalog, entry, slot, expected.clone())?;
    let target = Target::Player { seat };
    Ok(actions::target_is_legal(state, catalog, target_context(entry), &expected, &target)?
        .then_some(seat))
}

/// Return the committed target group declarations for `entry`, failing closed if
/// the frame carries conflicting triggered and paid target group lists.
#[allow(dead_code)]
pub(super) fn declared_target_groups(entry: &StackEntry) -> Result<&[DeclaredTargetGroup], Error> {
    if !entry.triggered_target_groups.is_empty()
        && entry
            .paid_cost
            .as_ref()
            .is_some_and(|paid| !paid.declaration.target_groups.is_empty())
    {
        return Err(invalid_state(
            "stack carries both triggered and paid target groups",
        ));
    }
    Ok(entry
        .paid_cost
        .as_ref()
        .map_or(entry.triggered_target_groups.as_slice(), |paid| {
            paid.declaration.target_groups.as_slice()
        }))
}

/// Use the original declaration's cardinalities and the most recent committed
/// replacement witnesses. A target change never edits the payment receipt.
pub(super) fn effective_target_groups<'a>(
    state: &'a State, entry: &'a StackEntry,
) -> Result<&'a [DeclaredTargetGroup], Error> {
    let original = declared_target_groups(entry)?;
    Ok(scheduler::latest_retarget_groups(state, entry.id).unwrap_or(original))
}

/// Return the immutable slice of announced targets belonging to `group`.
#[allow(dead_code)]
pub(super) fn bound_target_group(entry: &StackEntry, group: u16) -> Result<&[Target], Error> {
    let declared = declared_target_groups(entry)?;
    actions::bound_group(declared, &entry.object.targets, TargetGroupId(group))
}

/// Resolve the live battlefield controller of `object`, falling back only to an
/// authenticated committed battlefield departure receipt.
#[allow(dead_code)]
pub(super) fn bound_object_controller(
    state: &State,
    entry: &StackEntry,
    object: ObjectRef,
) -> Result<Option<SeatId>, Error> {
    let controller = match state.object(object) {
        Ok(card) if card.zone == Zone::Battlefield && !card.phased_out => card.controller,
        _ => {
            let receipt = events::departure(state, object).ok_or_else(|| {
                effect_error(
                    entry,
                    Error::unsupported(
                        "resolution.target_controller_information",
                        entry
                            .object
                            .program
                            .ability
                            .as_deref()
                            .unwrap_or(&entry.object.program.card),
                        "current or committed target departure is unavailable",
                    ),
                )
            })?;
            if receipt.before.object != object || receipt.before.origin != Zone::Battlefield {
                return Err(invalid_state(
                    "target controller receipt names another prior object",
                ));
            }
            receipt.before.controller
        }
    };
    let player = state.player(controller).map_err(invalid_state)?;
    Ok(player.in_game.then_some(controller))
}

/// Resolve the live player whose hand is targeted by `RecipientRef::HandOfTarget`.
#[allow(dead_code)]
pub(super) fn hand_of_target(
    state: &State,
    entry: &StackEntry,
    slot: u8,
) -> Result<Option<SeatId>, Error> {
    let Some(target) = current_bound_target(state, entry, usize::from(slot))? else {
        return Ok(None);
    };
    let Target::Player { seat } = target else {
        return Err(invalid_state(
            "hand inspection requires an announced player target",
        ));
    };
    let player = state.player(seat).map_err(invalid_state)?;
    Ok(player.in_game.then_some(seat))
}

/// Resolve the still-existing targets of a shared target group in announced order.
#[allow(dead_code)]
pub(super) fn shared_target_set(
    state: &State,
    entry: &StackEntry,
    group: u16,
) -> Result<Vec<Target>, Error> {
    let targets = bound_target_group(entry, group)?;
    Ok(targets
        .iter()
        .copied()
        .filter(|&target| target_exists(state, target))
        .collect())
}

/// Resolve the live controllers of each object target in `group`, validating any
/// sealed controller-role metadata recorded at announcement time.
#[allow(dead_code)]
pub(super) fn target_group_controllers(
    state: &State,
    entry: &StackEntry,
    group: u16,
) -> Result<Vec<SeatId>, Error> {
    let declared = declared_target_groups(entry)?;
    let targets = actions::bound_group(declared, &entry.object.targets, TargetGroupId(group))?;
    let meta = declared
        .iter()
        .find(|row| row.group == TargetGroupId(group))
        .ok_or_else(|| invalid_state("missing committed target group"))?;
    if !meta.controllers.is_empty() && meta.controllers.len() != targets.len() {
        return Err(invalid_state(
            "target group controller roles do not match committed targets",
        ));
    }
    let mut seats = Vec::with_capacity(targets.len());
    for target in targets {
        let Target::Object { object } = *target else {
            return Err(invalid_state(
                "target controllers group requires announced object targets",
            ));
        };
        if let Some(seat) = bound_object_controller(state, entry, object)? {
            seats.push(seat);
        }
    }
    Ok(seats)
}

fn announced_player_group(
    state: &State,
    entry: &StackEntry,
    group: u16,
    opponents_only: bool,
) -> Result<Vec<SeatId>, Error> {
    let actor = entry.object.controller;
    state.player(actor).map_err(invalid_state)?;
    let targets = bound_target_group(entry, group)?;
    let mut seats = Vec::with_capacity(targets.len());
    for target in targets {
        let Target::Player { seat } = *target else {
            return Err(invalid_state(
                "player group recipient requires announced player targets",
            ));
        };
        if opponents_only && seat == actor {
            return Err(invalid_state(
                "opponent group recipient cannot include its controller",
            ));
        }
        let player = state.player(seat).map_err(invalid_state)?;
        if player.in_game {
            seats.push(seat);
        }
    }
    Ok(seats)
}

/// Entry-trigger subject and the controller recorded at its battlefield arrival.
/// Revalidate both references so a later incarnation cannot replace the entrant.
pub(super) fn bound_entry_controller(state: &State, entry: &StackEntry) -> Result<(ObjectRef, SeatId), Error> {
    let event = entry.trigger_occurrence
        .ok_or_else(|| invalid_state("entry controller requires its trigger receipt"))?.cause;
    let subject = match entry.trigger_context {
        TriggerContext::Entry { permanent } => permanent,
        TriggerContext::SubscribedZone { subject, event: bound } if bound == event => subject,
        _ => return Err(invalid_state("entry controller requires the committed arrival context")),
    };
    match events::event_at(state, event).map(|row| &row.kind) {
        Some(EventKind::ZoneChanged {
            destination: Zone::Battlefield, to: Some(to), entry: Some(facts), ..
        }) if *to == subject && facts.reference == subject && facts.zone == Zone::Battlefield =>
            Ok((subject, facts.controller)),
        _ => Err(invalid_state("entry controller lost its exact battlefield arrival")),
    }
}

/// Resolve the triggering occurrence's context player seat without requiring
/// that player to remain in the game (CR 113.7a / 800.4a). Fails closed when
/// missing or playerless.
fn context_player_seat(state: &State, entry: &StackEntry) -> Result<SeatId, Error> {
    let seat = match &entry.trigger_context {
        TriggerContext::Cast { caster, .. } => Some(*caster),
        TriggerContext::Attack { recipient, .. } => Some(recipient.defending_player()),
        TriggerContext::CombatHits { recipient, .. } => Some(*recipient),
        TriggerContext::Life { event }
        | TriggerContext::Draw { event }
        | TriggerContext::Discard { event }
        | TriggerContext::Damage { event }
        | TriggerContext::Tap { event }
        | TriggerContext::PermanentActivation { event }
        | TriggerContext::Library { event }
        | TriggerContext::ActualStep { event, .. }
        | TriggerContext::AttachmentChanged { event, .. }
        | TriggerContext::TurnedFaceUp { event, .. }
        | TriggerContext::ClassLevelChanged { event, .. }
        | TriggerContext::Delayed { event } => {
            let ev = events::event_at(state, *event).ok_or_else(|| {
                invalid_state("context_player occurrence event is missing from journal")
            })?;
            event_context_player(&ev.kind)
        }
        TriggerContext::SubscribedZone { subject, event } => {
            let ev = events::event_at(state, *event)
                .ok_or_else(|| invalid_state("context player zone event is missing"))?;
            match &ev.kind {
                EventKind::ZoneChanged { destination: Zone::Battlefield, to, entry: Some(facts), .. } => {
                    if *to != Some(*subject) || facts.reference != *subject
                        || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == *event)
                    {
                        return Err(invalid_state("context player entry differs from its bound occurrence"));
                    }
                    Some(facts.controller)
                }
                _ => event_context_player(&ev.kind),
            }
        }
        TriggerContext::Entry { .. }
        | TriggerContext::Cascade { .. } | TriggerContext::Cipher { .. }
        | TriggerContext::DayNightChanged { .. }
        | TriggerContext::Initiative { .. }
        | TriggerContext::Ward { .. }
        | TriggerContext::BlockPair { .. }
        | TriggerContext::CounterPlaced { .. }
        | TriggerContext::CounterRemoved { .. }
        | TriggerContext::Mutated { .. } => None,
        TriggerContext::None => {
            let receipt = entry.trigger_occurrence.ok_or_else(|| {
                invalid_state("context_player requires a triggering occurrence or context")
            })?;
            let ev = events::event_at(state, receipt.cause).ok_or_else(|| {
                invalid_state("context_player occurrence event is missing from journal")
            })?;
            event_context_player(&ev.kind)
        }
    }
    .ok_or_else(|| invalid_state("context_player triggering occurrence carries no player"))?;
    state.player(seat).map_err(invalid_state)?;
    Ok(seat)
}

/// Resolve `RecipientRef::ContextPlayer` from the triggering occurrence context
/// or committed journal event. Fails closed with `invalid_state` when missing,
/// playerless, or departed (zero silent defaults).
pub(super) fn context_player(state: &State, entry: &StackEntry) -> Result<SeatId, Error> {
    let seat = context_player_seat(state, entry)?;
    let player = state.player(seat).map_err(invalid_state)?;
    if !player.in_game {
        return Err(invalid_state("context_player has departed from the game"));
    }
    Ok(seat)
}

/// Resolve distinct live controllers of battlefield permanents matching
/// `predicate` in APNAP order (CR 608.2h / Layer 2).
pub(super) fn battlefield_controllers(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &crate::game::artifacts::ObjectPredicate,
) -> Result<Vec<SeatId>, Error> {
    if predicate.zones != [Zone::Battlefield] {
        return Err(invalid_state(
            "battlefield controllers recipient crosses the declared battlefield domain",
        ));
    }
    let context = super::match_context(entry);
    let mut controllers = std::collections::BTreeSet::new();
    for object in layers::select_battlefield(state, catalog, predicate, context)? {
        let Some(facts) = layers::current_characteristics(state, catalog, object)? else {
            continue;
        };
        controllers.insert(facts.controller);
    }
    Ok(scheduler::apnap_order(state)
        .into_iter()
        .filter(|seat| controllers.contains(seat))
        .collect())
}

fn event_context_player(kind: &EventKind) -> Option<SeatId> {
    match kind {
        EventKind::Scheduler(scheduler::SchedulerEvent::TurnBegan { active, .. })
        | EventKind::Scheduler(scheduler::SchedulerEvent::StepBegan { active, .. }) => {
            Some(*active)
        }
        EventKind::Combat(crate::game::combat::CombatEvent::AttackersDeclared {
            player, ..
        }) => Some(*player),
        EventKind::SpellCast { seat, .. }
        | EventKind::AbilityActivated { seat, .. }
        | EventKind::ManaProduced { seat, .. }
        | EventKind::TriggeredManaProduced { seat, .. }
        | EventKind::LandPlayed { seat, .. }
        | EventKind::CardDrawn { seat, .. }
        | EventKind::LifeChanged { seat, .. }
        | EventKind::LifeGained { seat, .. }
        | EventKind::LifeLost { seat, .. }
        | EventKind::Cycled { seat, .. }
        | EventKind::Exploited { controller: seat, .. }
        | EventKind::BecameMonstrous { controller: seat, .. }
        | EventKind::TurnedFaceUp { controller: seat, .. }
        | EventKind::ClassLevelChanged { controller: seat, .. }
        | EventKind::PermanentExerted { controller: seat, .. } => Some(*seat),
        EventKind::ControlChanged { previous, .. } => Some(*previous),
        EventKind::TapChanged { before, .. } => Some(before.controller),
        EventKind::EffectDiscarded { actor, .. } => Some(*actor),
        EventKind::LibraryAction { actor, .. } => Some(*actor),
        EventKind::LibraryShuffled { owner, .. } => Some(*owner),
        EventKind::PlayerAttachmentChanged { target, .. } => Some(*target),
        EventKind::Damage {
            target, affected, ..
        } => match (target, affected) {
            (DamageTarget::Player(seat), _) => Some(*seat),
            (_, Some(seat)) => Some(*seat),
            _ => None,
        },
        EventKind::ZoneChanged { details, .. } => details
            .as_ref()
            .and_then(|d| d.before.as_ref().map(|before| before.controller)),
        _ => None,
    }
}

/// Authenticate the exact damaged creature through the cause and the provider's
/// attachment receipt. Current attachment and control cannot change its identity.
pub(super) fn attached_damage_recipient(
    state: &State,
    entry: &StackEntry,
    event: events::EventId,
) -> Result<ObjectRef, Error> {
    let provider = entry.object.source.ok_or_else(|| invalid_state("attachment trigger lacks its source"))?;
    if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event) {
        return Err(invalid_state("attachment trigger lost its damage cause"));
    }
    let Some(EventKind::Damage { target: DamageTarget::Object(subject), dealt: 1.., .. }) =
        events::event_at(state, event).map(|row| &row.kind)
    else {
        return Err(invalid_state("attachment trigger lost its damaged creature"));
    };
    if !matches!(events::events_after(state, event).first(),
        Some(events::Event {
            cause: Some(cause),
            kind: EventKind::DamageRecipientAttachments { creature, providers },
            ..
        }) if *cause == event && creature == subject && providers.contains(&provider))
    {
        return Err(invalid_state("attachment trigger lost its committed link"));
    }
    Ok(*subject)
}

/// The original attacker from the trigger's declaration pair or effect-block event.
pub(super) fn blocked_attacker(state: &State, entry: &StackEntry) -> Result<ObjectRef, Error> {
    let receipt = entry.trigger_occurrence
        .ok_or_else(|| invalid_state("blocked result requires its original occurrence"))?;
    match (entry.trigger_context, events::event_at(state, receipt.cause).map(|row| &row.kind)) {
        (TriggerContext::BlockPair { event, pair },
            Some(EventKind::Combat(crate::game::combat::CombatEvent::BlockingPairs { pairs, .. })))
            if event == receipt.cause =>
        {
            pairs.get(pair as usize).map(|row| row.attacker)
                .ok_or_else(|| invalid_state("blocked result pair index is out of bounds"))
        }
        (TriggerContext::None, Some(EventKind::AttackerBecameBlocked { attacker, .. })) => Ok(*attacker),
        _ => Err(invalid_state("blocked result does not bind its declared or effect-blocked attacker")),
    }
}

/// Resolve the controller of the triggering occurrence object
/// (`RecipientRef::OccurrenceController`, CR 608.2h):
/// - `TriggerContext::Attack`: attacking creature (`attacker`), falling back to
///   its committed battlefield departure or sealed `AttackersDeclared` facts.
/// - `TriggerContext::BlockPair`: blocking creature (`row.blocker`), falling back
///   to its committed battlefield departure or sealed `blocker_facts`.
/// - `TriggerContext::Tap`: tapped permanent (`before.reference`), falling back
///   to its committed battlefield departure or sealed `before.controller`.
/// - `TriggerContext::Damage`: exact damaged creature for a committed attachment
///   trigger, otherwise the exact dealer of combat damage to a player.
///
/// Returns `Ok(None)` when the resolved player has departed from the game;
/// fails closed with `invalid_state` on unsupported trigger contexts or missing
/// journal rows.
pub(super) fn occurrence_controller(
    state: &State,
    entry: &StackEntry,
) -> Result<Option<SeatId>, Error> {
    let (object, fallback_controller) = match &entry.trigger_context {
        TriggerContext::Entry { .. } | TriggerContext::SubscribedZone { .. } => {
            let (object, _) = bound_entry_controller(state, entry)?;
            (object, None)
        }
        TriggerContext::Attack {
            declaration,
            member,
            attacker,
            ..
        } => {
            let sealed = events::event_at(state, *declaration).and_then(|ev| match &ev.kind {
                EventKind::Combat(crate::game::combat::CombatEvent::AttackersDeclared {
                    declaration: Some(decl),
                    ..
                }) => decl
                    .members
                    .get(*member as usize)
                    .filter(|row| row.facts.reference == *attacker)
                    .map(|row| row.facts.controller),
                _ => None,
            });
            (*attacker, sealed)
        }
        TriggerContext::BlockPair { event, pair } => {
            let ev = events::event_at(state, *event).ok_or_else(|| {
                invalid_state("occurrence_controller block-pair event is missing from journal")
            })?;
            let EventKind::Combat(crate::game::combat::CombatEvent::BlockingPairs {
                pairs, ..
            }) = &ev.kind
            else {
                return Err(invalid_state(
                    "occurrence_controller block-pair event is not BlockingPairs",
                ));
            };
            let row = pairs.get(*pair as usize).ok_or_else(|| {
                invalid_state("occurrence_controller block-pair index is out of bounds")
            })?;
            (
                row.blocker,
                row.blocker_facts.as_ref().map(|facts| facts.controller),
            )
        }
        TriggerContext::Tap { event } => {
            let ev = events::event_at(state, *event).ok_or_else(|| {
                invalid_state("occurrence_controller tap event is missing from journal")
            })?;
            let EventKind::TapChanged { before, .. } = &ev.kind else {
                return Err(invalid_state(
                    "occurrence_controller tap event is not TapChanged",
                ));
            };
            (before.reference, Some(before.controller))
        }
        TriggerContext::Damage { event }
            if matches!(events::event_at(state, *event).map(|row| &row.kind),
                Some(EventKind::Damage { target: DamageTarget::Object(_), .. })) => {
            let object = attached_damage_recipient(state, entry, *event)?;
            let phased_controller = state.object(object).ok()
                .and_then(|card| card.phasing_record.map(|record| record.return_seat));
            (object, phased_controller)
        }
        TriggerContext::Damage { event } => {
            if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == *event) {
                return Err(invalid_state("damage dealer controller requires its occurrence receipt"));
            }
            let Some(EventKind::Damage {
                source: DamageSource { object: Some(object), controller, .. },
                target: DamageTarget::Player(_),
                dealt: 1..,
                combat: true,
                combat_source: Some(_),
                ..
            }) = events::event_at(state, *event).map(|row| &row.kind)
            else {
                return Err(invalid_state("damage dealer controller requires committed combat damage to a player"));
            };
            if let Ok(card) = state.object(*object)
                && card.zone == Zone::Battlefield && card.phased_out
            {
                let status = card.phasing_record.ok_or_else(|| {
                    invalid_state("phased-out damage dealer lacks its last-known controller")
                })?;
                let player = state.player(status.return_seat).map_err(invalid_state)?;
                return Ok(player.in_game.then_some(status.return_seat));
            }
            (*object, Some(*controller))
        }
        _ => {
            return Err(invalid_state(
                "occurrence_controller requires an entry, attack, block-pair, tap, or combat damage trigger context",
            ));
        }
    };

    let controller = match state.object(object) {
        Ok(card) if card.zone == Zone::Battlefield && !card.phased_out => card.controller,
        _ => {
            if let Some(receipt) = events::departure(state, object).filter(|receipt| {
                receipt.before.object == object && receipt.before.origin == Zone::Battlefield
            }) {
                receipt.before.controller
            } else if let Some(sealed) = fallback_controller {
                sealed
            } else {
                return Err(invalid_state(
                    "occurrence_controller lacks live state, departure receipt, or sealed facts",
                ));
            }
        }
    };

    let player = state.player(controller).map_err(invalid_state)?;
    Ok(player.in_game.then_some(controller))
}

/// Bind any player-scoped `RecipientRef` (including `AllPlayers`,
/// `AnnouncedPlayerSet`, `OpponentGroup`, and `TargetControllers`) to live seats.
#[allow(dead_code)]
pub(super) fn bound_player_set(
    state: &State,
    entry: &StackEntry,
    recipient: &RecipientRef,
) -> Result<Vec<SeatId>, Error> {
    let actor = entry.object.controller;
    match recipient {
        RecipientRef::Controller => {
            let player = state.player(actor).map_err(invalid_state)?;
            Ok(player.in_game.then_some(actor).into_iter().collect())
        }
        RecipientRef::AnnouncedTarget { slot } => {
            let Some(target) = current_bound_target(state, entry, usize::from(*slot))? else {
                return Ok(Vec::new());
            };
            let Target::Player { seat } = target else {
                return Err(invalid_state(
                    "player recipient requires an announced player target",
                ));
            };
            let player = state.player(seat).map_err(invalid_state)?;
            Ok(player.in_game.then_some(seat).into_iter().collect())
        }
        RecipientRef::TargetController { slot } => {
            let target = entry
                .object
                .targets
                .get(usize::from(*slot))
                .ok_or_else(|| invalid_state("missing announced instruction target"))?;
            let controller = match *target {
                Target::Object { object } => {
                    return Ok(bound_object_controller(state, entry, object)?
                        .into_iter()
                        .collect());
                }
                Target::Stack { stack: id } => {
                    if let Some(snapshot) = entry
                        .counter_target_snapshot
                        .as_ref()
                        .filter(|snap| snap.stack == id && snap.countered)
                    {
                        snapshot.controller
                    } else if let Some(live) =
                        stack(state).iter().find(|candidate| candidate.id == id)
                    {
                        live.object.controller
                    } else {
                        return Err(invalid_state(
                            "target controller requires a live or countered stack snapshot",
                        ));
                    }
                }
                Target::Player { .. } => {
                    return Err(invalid_state(
                        "target controller requires its exact announced object or stack entry",
                    ));
                }
            };
            let player = state.player(controller).map_err(invalid_state)?;
            Ok(player.in_game.then_some(controller).into_iter().collect())
        }
        RecipientRef::TargetOwner { slot } => {
            let owner = match prior_zone_target(state, entry, usize::from(*slot)) {
                Ok(receipt) => receipt.before.owner,
                Err(prior_err) => {
                    match current_bound_target(state, entry, usize::from(*slot))? {
                        Some(Target::Object { object }) => {
                            state.object(object).map_err(invalid_state)?.owner
                        }
                        Some(Target::Player { .. } | Target::Stack { .. }) | None => {
                            return Err(prior_err);
                        }
                    }
                }
            };
            let player = state.player(owner).map_err(invalid_state)?;
            Ok(player.in_game.then_some(owner).into_iter().collect())
        }
        RecipientRef::DeclaredAttack => Ok(defending_player_for_trigger(state, entry)?
            .into_iter()
            .collect()),
        RecipientRef::Opponents => {
            state.player(actor).map_err(invalid_state)?;
            Ok(scheduler::apnap_order(state)
                .into_iter()
                .filter(|seat| *seat != actor)
                .collect())
        }
        RecipientRef::AllPlayers => {
            state.player(actor).map_err(invalid_state)?;
            Ok(scheduler::apnap_order(state))
        }
        RecipientRef::AnnouncedPlayerSet { group } => {
            announced_player_group(state, entry, *group, false)
        }
        RecipientRef::OpponentGroup { group } => announced_player_group(state, entry, *group, true),
        RecipientRef::TargetControllers { group } => target_group_controllers(state, entry, *group),
        RecipientRef::ContextPlayer => Ok(vec![context_player(state, entry)?]),
        RecipientRef::AttackingPlayer => {
            let (declaration, attacker, _) = events::occurrences::direct_attack_seats(state, entry.trigger_context)
                .map_err(invalid_state)?;
            if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == declaration) {
                return Err(invalid_state("attacking player lost the committed declaration"));
            }
            Ok(state.player(attacker)?.in_game.then_some(attacker).into_iter().collect())
        }
        RecipientRef::OccurrenceOwner => {
            let TriggerContext::SubscribedZone { event, subject } = entry.trigger_context else {
                return Err(invalid_state("owner loss requires the original departure"));
            };
            if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
            {
                return Err(invalid_state("owner loss lacks the exact zone occurrence receipt"));
            }
            // Immutable ownership survives control changes, zone moves and token cessation.
            let seat = state.retained_object_owner(subject.id)
                .ok_or_else(|| invalid_state("zone occurrence lost its object owner"))?;
            let bound = match events::event_at(state, event).map(|row| &row.kind) {
                Some(EventKind::ZoneChanged {
                    origin: Zone::Battlefield, destination: Zone::Graveyard,
                    from: Some(prior), ..
                }) => *prior == subject,
                Some(EventKind::ZoneChanged {
                    origin: Zone::Library, destination: Zone::Graveyard,
                    from: Some(previous), to: Some(arrival), details: Some(details), ..
                }) => *arrival == subject && entry.object.source == Some(subject)
                    && previous.id == arrival.id
                    && previous.incarnation.checked_add(1) == Some(arrival.incarnation)
                    && !details.token && seat == actor,
                Some(EventKind::ZoneChanged {
                    destination: Zone::Battlefield, to: Some(arrival), entry: Some(facts), ..
                }) => *arrival == subject && facts.reference == subject
                    && facts.controller == actor && seat != actor
                    && !facts.has_type(crate::game::artifacts::CardType::Land),
                _ => false,
            };
            if !bound {
                return Err(invalid_state("owner loss names another zone occurrence"));
            }
            Ok(state.player(seat).map_err(invalid_state)?.in_game.then_some(seat).into_iter().collect())
        }
        RecipientRef::OccurrenceController => Ok(occurrence_controller(state, entry)?
            .into_iter()
            .collect()),
        RecipientRef::ContextPlayerOpponents => {
            let context_seat = context_player_seat(state, entry)?;
            Ok(scheduler::apnap_order(state)
                .into_iter()
                .filter(|seat| *seat != context_seat)
                .collect())
        }
        RecipientRef::UniquePlayerMaximum { .. } => Err(invalid_state(
            "unique player maximum needs a catalog and a control transfer",
        )),
        RecipientRef::BattlefieldControllers { .. } => Err(invalid_state(
            "battlefield controllers recipient requires catalog resolution",
        )),
        RecipientRef::AllPlayersExceptTarget { slot } => {
            let Some(target) = current_bound_target(state, entry, usize::from(*slot))? else {
                return Ok(Vec::new());
            };
            let Target::Player { seat } = target else {
                return Err(invalid_state("token recipient exclusion requires an announced player"));
            };
            state.player(seat).map_err(invalid_state)?;
            Ok(scheduler::apnap_order(state).into_iter().filter(|player| *player != seat).collect())
        }
        RecipientRef::HandOfTarget { .. }
        | RecipientRef::SharedTargetSet { .. }
        | RecipientRef::Battlefield { .. }
        | RecipientRef::CursesAttachedToController
        | RecipientRef::BattlefieldSameName { .. }
        | RecipientRef::BattlefieldControlledByTarget { .. }
        | RecipientRef::BattlefieldExpandIfKicked { .. }
        | RecipientRef::BattlefieldRelativePower { .. } => Err(invalid_state(
            "recipient binding does not denote a player set",
        )),
    }
}

/// Use current subtypes and the actual player attachment, regardless of
/// who controls the Curse. Battlefield selection excludes phased-out cards.
pub(super) fn curses_on_controller(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Vec<ObjectRef>, Error> {
    use crate::game::artifacts::ObjectPredicate;
    use crate::game::state::AttachmentTarget;
    let actor = entry.object.controller;
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        subtypes_all: vec!["curse".into()],
        ..ObjectPredicate::default()
    };
    let mut objects = layers::select_battlefield(state, catalog, &predicate, super::match_context(entry))?;
    objects.retain(|object| state.object(*object)
        .is_ok_and(|card| card.attached_to == Some(AttachmentTarget::Player(actor))));
    Ok(objects)
}

/// Unified exhaustive binding for all 13 `RecipientRef` variants.
#[allow(dead_code)]
pub(super) fn resolve_recipient(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    recipient: &RecipientRef,
) -> Result<Vec<ResolvedRecipient>, Error> {
    match recipient {
        RecipientRef::Controller
        | RecipientRef::TargetController { .. }
        | RecipientRef::TargetOwner { .. }
        | RecipientRef::DeclaredAttack
        | RecipientRef::Opponents
        | RecipientRef::AllPlayers
        | RecipientRef::AllPlayersExceptTarget { .. }
        | RecipientRef::AnnouncedPlayerSet { .. }
        | RecipientRef::OpponentGroup { .. }
        | RecipientRef::TargetControllers { .. }
        | RecipientRef::ContextPlayer
        | RecipientRef::AttackingPlayer
        | RecipientRef::OccurrenceOwner
        | RecipientRef::OccurrenceController
        | RecipientRef::ContextPlayerOpponents => Ok(bound_player_set(state, entry, recipient)?
            .into_iter()
            .map(ResolvedRecipient::Player)
            .collect()),
        RecipientRef::UniquePlayerMaximum { metric } => Ok(
            crate::game::layers::unique_player_maximum(state, catalog, metric)?
                .into_iter().map(ResolvedRecipient::Player).collect()
        ),
        RecipientRef::BattlefieldControllers { predicate } => {
            Ok(battlefield_controllers(state, catalog, entry, predicate)?
                .into_iter()
                .map(ResolvedRecipient::Player)
                .collect())
        }
        RecipientRef::AnnouncedTarget { slot } => {
            let Some(target) = current_bound_target(state, entry, usize::from(*slot))? else {
                return Ok(Vec::new());
            };
            Ok(vec![match target {
                Target::Player { seat } => ResolvedRecipient::Player(seat),
                Target::Object { object } => ResolvedRecipient::Object(object),
                Target::Stack { stack: id } => ResolvedRecipient::Stack(id),
            }])
        }
        RecipientRef::HandOfTarget { slot } => Ok(hand_of_target(state, entry, *slot)?
            .into_iter()
            .map(ResolvedRecipient::HandOfPlayer)
            .collect()),
        RecipientRef::SharedTargetSet { group } => Ok(shared_target_set(state, entry, *group)?
            .into_iter()
            .map(|target| match target {
                Target::Player { seat } => ResolvedRecipient::Player(seat),
                Target::Object { object } => ResolvedRecipient::Object(object),
                Target::Stack { stack: id } => ResolvedRecipient::Stack(id),
            })
            .collect()),
        RecipientRef::Battlefield { predicate } => {
            if predicate.zones != [Zone::Battlefield] {
                return Err(invalid_state(
                    "effect recipient query crosses the declared battlefield domain",
                ));
            }
            let context = super::match_context(entry);
            Ok(layers::select_battlefield(state, catalog, predicate, context)?
                .into_iter()
                .map(ResolvedRecipient::Object)
                .collect())
        }
        RecipientRef::CursesAttachedToController => Ok(curses_on_controller(state, catalog, entry)?
            .into_iter().map(ResolvedRecipient::Object).collect()),
        RecipientRef::BattlefieldSameName { .. }
        | RecipientRef::BattlefieldControlledByTarget { .. }
        | RecipientRef::BattlefieldExpandIfKicked { .. }
        | RecipientRef::BattlefieldRelativePower { .. } => Err(invalid_state(
            "battlefield relative-power recipient binding is not supported in resolve_recipient",
        )),
    }
}

// Equipment attachment and damage use the same per-slot legality check.
pub(super) use self::legal_target_object as legal_bound_object;

/// For a single instruction, each role can become independently illegal
/// during the response window even when another target is still legal.
pub(super) fn legal_target_object(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: usize,
) -> Result<Option<ObjectRef>, Error> {
    let ability = super::resolution_ability(catalog, entry)?
        .ok_or_else(|| invalid_state("operation has no declared target domains"))?;
    let requirement = super::instruction_target_bindings(catalog, Some(ability), entry)?
        .get(slot)
        .copied()
        .ok_or_else(|| invalid_state("operation has no declared target slot"))?;
    let Some(target @ Target::Object { object }) = current_bound_target(state, entry, slot)? else {
        return Ok(None);
    };
    let legal = crate::game::actions::target_is_legal(
        state,
        catalog,
        target_context(entry),
        requirement,
        &target,
    )?;
    // "That player controls" is a live target restriction. The opponent's
    // life/hand/graveyard comparison, in contrast, was activation-only.
    if legal && !ability.target_groups.is_empty() {
        let declared = declared_target_groups(entry)?;
        let mut start = 0usize;
        for group in &ability.target_groups {
            let count = actions::bound_group(declared, &entry.object.targets, group.id)?.len();
            if (start..start + count).contains(&slot) {
                if let Some(prior) = group.same_player_group {
                    let related = actions::bound_group(declared, &entry.object.targets, prior)?;
                    if let [Target::Player { seat }] = related
                        && state.object(object).is_ok_and(|card| {
                            card.zone == Zone::Battlefield && card.controller != *seat
                        })
                    {
                        return Ok(None);
                    }
                }
                break;
            }
            start += count;
        }
    }
    Ok(legal.then_some(object))
}

fn paid_receipt_matches_frame(
    paid: &crate::game::artifacts::cost::PaidCostReceipt,
    entry: &StackEntry,
) -> bool {
    paid.payer == entry.object.controller
        && entry.object.program.ability.as_deref() == Some(paid.ability.as_str())
}

/// The battlefield source incarnation which paid this now-resolving activation.
pub(super) fn paid_tapped_activation_source(entry: &StackEntry) -> Result<ObjectRef, Error> {
    let source = entry.object.source.ok_or_else(|| invalid_state("activation has no source"))?;
    if entry.object.kind != StackKind::ActivatedAbility
        || !entry.paid_cost.as_ref().is_some_and(|paid| {
            paid.announced_source == source && paid_receipt_matches_frame(paid, entry)
                && paid.default_destination.is_none() && paid.granted_play.is_none()
                && paid.source_payment.is_none()
        })
    {
        return Err(invalid_state("activation lacks its exact paid source receipt"));
    }
    Ok(source)
}

fn sealed_damage_matches_source(
    sealed: DamageSource,
    source: ObjectRef,
    controller: crate::game::state::SeatId,
) -> bool {
    sealed.object == Some(source) && sealed.controller == controller
}

fn paid_activation_source_departure<'a>(
    state: &'a State,
    ability: &crate::game::artifacts::AbilityDefinition,
    paid: &crate::game::artifacts::cost::PaidCostReceipt,
    payment: &crate::game::artifacts::cost::PaidObjectCost,
) -> Result<Option<&'a events::DepartureReceipt>, Error> {
    use crate::game::artifacts::cost::ObjectCost;
    use crate::game::artifacts::selected_cost::SelectedOperation;

    if paid.source_payment.as_ref() == Some(payment) {
        let (origin, operation) = scheduler::expected_source_cost(ability)?
            .ok_or_else(|| invalid_state("Activation has no authored source departure cost"))?;
        let receipt = events::paid_departure(
            state, payment.object, payment.departure_event, paid.payer, &paid.ability,
            payment.slot, operation,
        )?;
        if receipt.before.origin != origin {
            return Err(invalid_state("Paid activation source departed its wrong zone"));
        }
        return Ok(Some(receipt));
    }
    let cost = ability.costs.as_ref()
        .and_then(|cost| cost.object_with_kicker(payment.slot, paid.declaration.kicker_paid));
    if let Some(term) = cost.and_then(ObjectCost::to_selected_cost) {
        let operation = match term.operation {
            SelectedOperation::Sacrifice => PaidDepartureKind::Sacrifice,
            SelectedOperation::Discard => PaidDepartureKind::Discard,
            SelectedOperation::Exile => PaidDepartureKind::Exile,
            SelectedOperation::ReturnToOwnerHand => PaidDepartureKind::ReturnToOwnerHand,
            SelectedOperation::Tap => return Ok(None),
        };
        let receipt = events::paid_selected_departure(
            state, payment.object, payment.departure_event, paid.payer, &paid.ability,
            payment.slot, payment.occurrence, operation,
        )?;
        return Ok(Some(receipt));
    }
    let operation = match cost {
        Some(ObjectCost::Sacrifice { .. }) => PaidDepartureKind::Sacrifice,
        Some(ObjectCost::Discard) => PaidDepartureKind::Discard,
        _ => return Ok(None),
    };
    Ok(Some(events::paid_departure(
        state, payment.object, payment.departure_event, paid.payer, &paid.ability,
        payment.slot, operation,
    )?))
}

pub(super) fn source_facts(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Option<DamageSource>, Error> {
    let Some(source) = entry.object.source else {
        return Ok(None);
    };
    let sealed = if entry.object.kind == StackKind::ActivatedAbility {
        if let Some(paid) = &entry.paid_cost {
            if paid.announced_source != source || !paid_receipt_matches_frame(paid, entry) {
                return Err(invalid_state(
                    "activation damage seal belongs to another source or payment",
                ));
            }
            if let Some(payment) = paid.departure_for_source() {
                if payment.object != source {
                    return Err(invalid_state(
                        "activation source sacrifice names a different object",
                    ));
                }
                let ability = super::resolution_ability(catalog, entry)?
                    .ok_or_else(|| invalid_state("Paid activation source lost its ability"))?;
                paid_activation_source_departure(state, ability, paid, payment)?
                    .and_then(events::DepartureReceipt::damage_source)
                    .or(paid.source_damage)
            } else {
                paid.source_damage
            }
        } else {
            None
        }
    } else {
        entry.trigger_source_damage
    };
    events::damage_source_for_resolution(state, catalog, source, sealed)
        .map_err(|error| effect_error(entry, error))
}

/// A retained stat belongs to the old announced object and the real movement.
pub(super) fn prior_zone_target<'a>(
    state: &'a State,
    entry: &StackEntry,
    slot: usize,
) -> Result<&'a events::DepartureReceipt, Error> {
    prior_zone_target_in(state, entry, slot, Zone::Battlefield)
}

pub(super) fn prior_zone_target_in<'a>(
    state: &'a State,
    entry: &StackEntry,
    slot: usize,
    origin: Zone,
) -> Result<&'a events::DepartureReceipt, Error> {
    let Some(Target::Object { object }) = entry.object.targets.get(slot) else {
        return Err(invalid_state(
            "prior zone result has no matching announced object",
        ));
    };
    events::departure(state, *object)
        .filter(|receipt| {
            receipt.before.object == *object
                && receipt.before.origin == origin
                && receipt.cause == events::DepartureCause::Move
        })
        .ok_or_else(|| invalid_state("prior zone result has no matching committed departure"))
}

pub(super) fn live_battlefield_source(state: &State, entry: &StackEntry) -> Option<ObjectRef> {
    entry.object.source.filter(|source| {
        state
            .object(*source)
            .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
    })
}

pub(super) fn event_plus_one_counter_amount(
    state: &State, catalog: &Catalog, entry: &StackEntry,
    amount: crate::game::artifacts::instruction::EventPlusOneCounterAmount,
) -> Result<Option<(ObjectRef, u32)>, Error> {
    use crate::game::artifacts::instruction::EventPlusOneCounterAmount;
    let receipt = entry.trigger_occurrence.ok_or_else(|| invalid_state("event counters require a trigger receipt"))?;
    let (object, count) = match (amount, entry.trigger_context) {
        (EventPlusOneCounterAmount::CombatDamage, TriggerContext::Damage { event }) if event == receipt.cause => {
            let Some(EventKind::Damage { source, target: DamageTarget::Player(_), combat: true, dealt, .. }) =
                events::event_at(state, event).map(|row| &row.kind)
            else { return Err(invalid_state("event counters require a committed combat damage occurrence")); };
            let Some(object) = source.object else { return Ok(None); };
            (object, *dealt)
        }
        (EventPlusOneCounterAmount::DamagedPlayerLands,
            TriggerContext::Damage { event } | TriggerContext::CombatHits { event, .. })
            if event == receipt.cause =>
        {
            use crate::game::artifacts::{CardType, ControllerRelation, ObjectPredicate};
            let Some(EventKind::Damage { source, target: DamageTarget::Player(seat),
                combat: true, dealt: 1.., .. }) = events::event_at(state, event).map(|row| &row.kind)
            else { return Err(invalid_state("land count lacks positive combat damage to a player")); };
            let Some(object) = entry.object.source.filter(|object| Some(*object) == source.object) else {
                return Err(invalid_state("land count names a different combat damage source"));
            };
            if !state.player(*seat).is_ok_and(|player| player.in_game) {
                return Ok(None);
            }
            let lands = layers::select_battlefield(state, catalog, &ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Land],
                controller: ControllerRelation::ContextController, ..Default::default()
            }, layers::MatchContext { controller: *seat, source: Some(object) })?;
            (object, u32::try_from(lands.len()).map_err(|_| invalid_state("land counter count overflow"))?)
        }
        (EventPlusOneCounterAmount::CastSpellColors, TriggerContext::Cast { spell, caster }) => {
            use crate::game::artifacts::ManaColor;
            if caster != entry.object.controller
                || !matches!(events::event_at(state, receipt.cause).map(|row| &row.kind),
                    Some(EventKind::SpellCast { source, seat, .. }) if *source == spell && *seat == caster)
            {
                return Err(invalid_state("spell colors lack the committed cast"));
            }
            let Some(object) = live_battlefield_source(state, entry) else { return Ok(None) };
            let facts = layers::current_characteristics(state, catalog, spell)?
                .or_else(|| events::departure(state, spell).and_then(|receipt| receipt.effective()).cloned())
                .filter(|facts| facts.reference == spell && facts.zone == Zone::Stack)
                .ok_or_else(|| invalid_state("spell lost its live or departed colors"))?;
            let colors = facts.colors.into_iter().filter(|color| *color != ManaColor::Colorless)
                .fold(0u8, |mask, color| mask | (1 << color.index()));
            (object, colors.count_ones())
        }
        (EventPlusOneCounterAmount::ExistingOnAttachedAttacker, TriggerContext::Attack { attacker, declaration, .. })
            if declaration == receipt.cause =>
        {
            let Some(EventKind::Combat(crate::game::combat::CombatEvent::AttackersDeclared { attackers, .. })) =
                events::event_at(state, declaration).map(|row| &row.kind)
            else { return Err(invalid_state("event counters require the original attack declaration")); };
            if !attackers.iter().any(|assignment| assignment.attacker == attacker) {
                return Err(invalid_state("event counters name a different attacker"));
            }
            let count = state.object(attacker).ok()
                .and_then(|card| card.counters.get("+1/+1").copied()).unwrap_or(0);
            (attacker, count)
        }
        _ => return Err(invalid_state("event counter amount does not match its receipt")),
    };
    Ok((count > 0 && state.object(object).is_ok_and(|card|
        card.zone == Zone::Battlefield && !card.phased_out)).then_some((object, count)))
}

pub(super) fn event_counter_object(
    state: &State,
    entry: &StackEntry,
    binding: EventCounterBinding,
) -> Option<ObjectRef> {
    let raw = match binding {
        EventCounterBinding::EntryObject => match &entry.trigger_context {
            TriggerContext::Entry { permanent } => Some(*permanent),
            TriggerContext::SubscribedZone { subject, .. } => Some(*subject),
            _ => None,
        },
        EventCounterBinding::CounterObject => match &entry.trigger_context {
            TriggerContext::Attack { attacker, .. } => Some(*attacker),
            TriggerContext::Damage { event } => match &events::event_at(state, *event)?.kind {
                EventKind::Damage { source, .. } => source.object,
                _ => None,
            },
            TriggerContext::Tap { event } => match &events::event_at(state, *event)?.kind {
                EventKind::TapChanged { before, .. } => Some(before.reference),
                _ => None,
            },
            TriggerContext::CounterPlaced { subject, .. }
            | TriggerContext::CounterRemoved { subject, .. } => Some(*subject),
            TriggerContext::AttachmentChanged { attachment, .. } => Some(*attachment),
            TriggerContext::Mutated { permanent, .. }
            | TriggerContext::TurnedFaceUp { permanent, .. }
            | TriggerContext::ClassLevelChanged { permanent, .. } => Some(*permanent),
            _ => None,
        },
        EventCounterBinding::TransformedObject => {
            let receipt = entry.trigger_occurrence?;
            let discovery = events::event_at(state, receipt.discovery?)?;
            let EventKind::TriggerDiscovered { occurrence } = &discovery.kind else { return None };
            if discovery.cause != Some(receipt.cause)
                || occurrence.id != receipt.id
                || occurrence.cause != receipt.cause
                || occurrence.source != entry.object.source
                || occurrence.controller != entry.object.controller
                || occurrence.card != entry.object.program.card
                || Some(&occurrence.ability) != entry.object.program.ability.as_ref()
            {
                return None;
            }
            let EventKind::PermanentTransformed { after, .. } =
                &events::event_at(state, receipt.cause)?.kind else { return None };
            Some(after.reference)
        }
        EventCounterBinding::AttachedTappedObject => {
            let TriggerContext::Tap { event } = entry.trigger_context else { return None; };
            if entry.trigger_occurrence?.cause != event {
                return None;
            }
            let EventKind::TapChanged { before, tapped: true, .. } = &events::event_at(state, event)?.kind
                else { return None; };
            Some(before.reference)
        }
        EventCounterBinding::DamageRecipientObject => match &entry.trigger_context {
            TriggerContext::Damage { event } if entry.trigger_occurrence?.cause == *event =>
                match &events::event_at(state, *event)?.kind {
                EventKind::Damage {
                    target: DamageTarget::Object(obj), dealt: 1.., ..
                } => Some(*obj),
                _ => None,
            },
            _ => None,
        },
    }?;
    state
        .object(raw)
        .is_ok_and(|c| c.zone == Zone::Battlefield && !c.phased_out)
        .then_some(raw)
}

pub(super) fn validate_tapped_controller_source(entry: &StackEntry) -> Result<(), Error> {
    let authenticated = match (
        &entry.trigger_context,
        entry.object.source,
        entry.trigger_source_damage,
    ) {
        (TriggerContext::Tap { event }, Some(source), Some(sealed)) => {
            entry
                .trigger_occurrence
                .is_some_and(|receipt| receipt.cause == *event)
                && sealed_damage_matches_source(sealed, source, entry.object.controller)
        }
        _ => false,
    };
    if !authenticated || entry.object.kind != StackKind::TriggeredAbility {
        return Err(invalid_state(
            "controller damage has no matching committed tap occurrence",
        ));
    }
    Ok(())
}

pub(super) fn committed_exact_damage_target(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Option<DamageTarget>, Error> {
    use crate::game::artifacts::CardType;
    let TriggerContext::Damage { event } = entry.trigger_context else {
        return Err(invalid_state("missing committed damage"));
    };
    if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event) {
        return Err(invalid_state("damage target lost its cause"));
    }
    let Some(EventKind::Damage { source, target, dealt: 1, .. }) =
        events::event_at(state, event).map(|row| &row.kind)
    else {
        return Err(invalid_state("damage target requires a positive exact damage occurrence"));
    };
    if source.controller != entry.object.controller
        || source.object.is_none() || source.object == entry.object.source
    {
        return Err(invalid_state("damage target requires another controlled source"));
    }
    Ok(match *target {
        DamageTarget::Player(seat) => state.player(seat)?.in_game.then_some(*target),
        DamageTarget::Object(object) => crate::game::layers::current_characteristics(state, catalog, object)?
            .filter(|facts| facts.zone == Zone::Battlefield
                && [CardType::Creature, CardType::Planeswalker, CardType::Battle]
                    .into_iter().any(|card_type| facts.has_type(card_type)))
            .map(|_| *target),
    })
}

pub(super) fn validate_targeted_damage_source(entry: &StackEntry) -> Result<(), Error> {
    if entry.object.kind == StackKind::Spell {
        return Ok(());
    }
    if entry.object.kind == StackKind::ActivatedAbility {
        if !entry.paid_cost.as_ref().is_some_and(|receipt| {
            paid_receipt_matches_frame(receipt, entry)
                && receipt.source_damage.is_some_and(|seal| {
                    entry.object.source.is_some_and(|source| {
                        receipt.announced_source == source
                            && sealed_damage_matches_source(seal, source, entry.object.controller)
                    })
                })
        }) {
            return Err(invalid_state(
                "activated damage lacks its exact pre-cost source",
            ));
        }
        return Ok(());
    }
    if entry.object.kind != StackKind::TriggeredAbility {
        return Err(invalid_state(
            "targeted damage lost its sealed occurrence source",
        ));
    }
    let (Some(source), Some(sealed), Some(receipt)) = (
        entry.object.source,
        entry.trigger_source_damage,
        entry.trigger_occurrence,
    ) else {
        return Err(invalid_state(
            "targeted damage lost its sealed occurrence source",
        ));
    };
    let context_matches = match &entry.trigger_context {
        TriggerContext::Entry { .. } | TriggerContext::Cast { .. } => true,
        TriggerContext::Attack {
            declaration: event, ..
        }
        | TriggerContext::Damage { event }
        | TriggerContext::BlockPair { event, .. }
        | TriggerContext::CombatHits { event, .. }
        | TriggerContext::Life { event }
        | TriggerContext::SubscribedZone { event, .. }
        | TriggerContext::ActualStep { event, .. }
        | TriggerContext::Draw { event }
        | TriggerContext::Discard { event }
        | TriggerContext::CounterPlaced { event, .. }
        | TriggerContext::CounterRemoved { event, .. }
        | TriggerContext::AttachmentChanged { event, .. }
        | TriggerContext::Mutated { event, .. }
        | TriggerContext::TurnedFaceUp { event, .. }
        | TriggerContext::ClassLevelChanged { event, .. }
        | TriggerContext::Tap { event }
        | TriggerContext::PermanentActivation { event }
        | TriggerContext::Library { event } => *event == receipt.cause,
        TriggerContext::None | TriggerContext::Delayed { .. } | TriggerContext::Ward { .. }
        | TriggerContext::Cascade { .. } | TriggerContext::Cipher { .. }
        | TriggerContext::DayNightChanged { .. }
        | TriggerContext::Initiative { .. } => false,
    };
    if receipt.discovery.is_none()
        || !context_matches
        || !sealed_damage_matches_source(sealed, source, entry.object.controller)
    {
        return Err(invalid_state(
            "targeted damage lost its sealed occurrence source",
        ));
    }
    Ok(())
}

fn resolve_declared_attack_defending_player(
    state: &State,
    recipient: Option<AttackRecipient>,
) -> Option<SeatId> {
    recipient
        .map(AttackRecipient::defending_player)
        .filter(|seat| state.player(*seat).is_ok_and(|player| player.in_game))
}

fn resolve_declared_attack_recipient(
    state: &State,
    recipient: Option<AttackRecipient>,
) -> Option<DamageTarget> {
    match recipient {
        Some(AttackRecipient::Player(seat))
            if state.player(seat).is_ok_and(|player| player.in_game) =>
        {
            Some(DamageTarget::Player(seat))
        }
        Some(AttackRecipient::Object(object))
            if state
                .player(object.defending_player)
                .is_ok_and(|player| player.in_game)
                && state
                    .object(object.permanent.object)
                    .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out) =>
        {
            Some(DamageTarget::Object(object.permanent.object))
        }
        _ => None,
    }
}

/// Read the public creature cohort controlled by the defender named by one
/// sealed declaration. Keep observing the same defender when the attacked
/// permanent has since left combat.
pub(super) fn defending_creature_selection(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &crate::game::artifacts::ObjectPredicate,
) -> Result<Vec<ObjectRef>, Error> {
    use crate::game::artifacts::ControllerRelation;
    use crate::game::layers::{self, MatchContext};

    let TriggerContext::Attack { recipient, .. } = entry.trigger_context else {
        return Err(invalid_state("defender creature selection requires a declared attacker"));
    };
    let actual = events::attack_recipient_for_trigger(state, &entry.trigger_context)
        .map_err(|error| effect_error(entry, error))?;
    let controller = actual.unwrap_or(recipient).defending_player();
    if !state.player(controller).map_err(invalid_state)?.in_game {
        return Ok(vec![]);
    }
    let mut bound = predicate.clone();
    bound.controller_seat = None;
    bound.controller = ControllerRelation::ContextController;
    layers::select_battlefield(state, catalog, &bound, MatchContext {
        controller, source: entry.object.source,
    })
}

/// The live defending player for an attack trigger's original declaration
/// (CR 508.5: when attacking a planeswalker or battle, this is its
/// controller/protector).
pub(super) fn declared_attack_defending_player(
    state: &State,
    entry: &StackEntry,
) -> Result<Option<SeatId>, Error> {
    let recipient = events::attack_recipient_for_trigger(state, &entry.trigger_context)
        .map_err(|error| effect_error(entry, error))?;
    Ok(resolve_declared_attack_defending_player(state, recipient))
}

/// The live defending player for an attack or becomes-blocked trigger's
/// original declaration (CR 508.5: when attacking a planeswalker or battle,
/// this is its controller/protector).
pub(super) fn defending_player_for_trigger(
    state: &State,
    entry: &StackEntry,
) -> Result<Option<SeatId>, Error> {
    match &entry.trigger_context {
        TriggerContext::BlockPair { .. } => {
            events::defending_player_for_block_pair_trigger(state, &entry.trigger_context)
                .map_err(|error| effect_error(entry, error))
        }
        _ => declared_attack_defending_player(state, entry),
    }
}

pub(super) fn declared_attack_recipient(
    state: &State,
    entry: &StackEntry,
) -> Result<Option<DamageTarget>, Error> {
    let recipient = events::attack_recipient_for_trigger(state, &entry.trigger_context)
        .map_err(|error| effect_error(entry, error))?;
    Ok(resolve_declared_attack_recipient(state, recipient))
}

/// Read only X from the payment belonging to this frame. Activated abilities
/// keep the announced source identity, whereas a cast changes incarnation.
pub(super) fn paid_announced_x(state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<u32, Error> {
    if entry.is_copy && entry.object.kind == StackKind::Spell {
        return scheduler::copied_choices::announced_x(catalog, state, entry)
            .ok_or_else(|| invalid_state("spell copy lacks its sealed announced X"));
    }
    use crate::game::artifacts::AbilityKind;
    use crate::game::artifacts::activation::ActivationResult;

    let (costs, declaration) = if entry.object.kind == StackKind::ActivatedAbility {
        let paid = entry.paid_cost.as_ref()
            .ok_or_else(|| invalid_state("activated X lacks a payment receipt"))?;
        if catalog.schema_version() < 6
            || entry.object.source != Some(paid.announced_source)
            || !paid_receipt_matches_frame(paid, entry)
            || paid.default_destination.is_some()
            || paid.granted_play.is_some()
        {
            return Err(invalid_state("activated X names a different payment or source"));
        }
        let ability = catalog.card(&entry.object.program.card)
            .and_then(|card| card.abilities.iter().find(|a| a.id == paid.ability))
            .ok_or_else(|| invalid_state("activated X lacks its authored ability"))?;
        if !matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.result == ActivationResult::Stack)
        {
            return Err(invalid_state("activated X requires a stack activation"));
        }
        // Each operation's admission rule checks its supported X multiplier.
        // The reader authenticates the exact variable price for this frame.
        let costs = ability.costs.as_ref().filter(|cost| cost.x_units > 0 || cost.loyalty_x)
            .ok_or_else(|| invalid_state("activated X requires variable mana or loyalty"))?;
        paid.validate_for(Some(costs))?;
        if costs.loyalty_x {
            match (paid.declaration.announced_x, paid.counter) {
                (Some(0), None) => {}
                (Some(x), Some(receipt)) if x > 0 && receipt.amount == x
                    && receipt.object == paid.announced_source
                    && receipt.counter == crate::game::artifacts::CounterKind::Loyalty => {}
                _ => return Err(invalid_state("Loyalty X differs from its paid removal")),
            }
        }
        (costs, &paid.declaration)
    } else {
        paid_spell_declaration(catalog, entry)?
    };
    if costs.x_units == 0 && !costs.loyalty_x
        && !costs.has_announced_x_life() && !costs.announced_x_objects
    {
        return Err(invalid_state("X amount lacks its authored variable cost"));
    }
    declaration.announced_x.ok_or_else(|| invalid_state("X quantity is missing its announced value"))
}

pub(super) fn paid_spell_receipt(
    entry: &StackEntry,
) -> Result<&crate::game::artifacts::cost::PaidCostReceipt, Error> {
    let paid = entry
        .paid_cost
        .as_ref()
        .ok_or_else(|| invalid_state("paid operand has no authenticated declaration"))?;
    let exact_source = entry.object.source.is_some_and(|source| {
        paid.announced_source.id == source.id
            && paid.announced_source.incarnation.checked_add(1) == Some(source.incarnation)
    });
    if entry.object.kind != StackKind::Spell
        || !exact_source
        || !paid_receipt_matches_frame(paid, entry)
    {
        return Err(invalid_state("paid operand names another resolving spell"));
    }
    Ok(paid)
}

/// The mechanic reads an explicit operand after matching the committed cast.
pub(super) fn paid_spell_declaration<'catalog, 'frame>(
    catalog: &'catalog Catalog,
    entry: &'frame StackEntry,
) -> Result<
    (
        &'catalog crate::game::artifacts::cost::CostSpec,
        &'frame crate::game::artifacts::cost::CostDeclaration,
    ),
    Error,
> {
    let paid = paid_spell_receipt(entry)?;
    let costs = catalog
        .ability(&paid.ability)
        .and_then(|ability| ability.costs.as_ref())
        .ok_or_else(|| invalid_state("paid operand has no corresponding authored cost"))?;
    Ok((costs, &paid.declaration))
}

#[cfg(test)]
mod tests {
    use super::validate_targeted_damage_source;
    use crate::game::combat::AttackRecipient;
    use crate::game::events::{
        DamageKeywords, DamageSource, EventId, SourceColors, TriggerContext, TriggerId,
        TriggerReceiptId,
    };
    use crate::game::scheduler::{ProgramRef, StackEntry, StackKind, StackObject};
    use crate::game::state::{ObjectId, ObjectRef, SeatId, StackId};

    fn obj(id: u64, incarnation: u32) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation,
        }
    }

    fn seal(source: ObjectRef, controller: SeatId) -> DamageSource {
        DamageSource {
            object: Some(source),
            controller,
            keywords: DamageKeywords::default(),
            colors: SourceColors::default(),
            protection_creature: None,
        }
    }

    fn triggered_entry(
        source: Option<ObjectRef>,
        controller: SeatId,
        context: TriggerContext,
        source_damage: Option<DamageSource>,
        occurrence: Option<TriggerReceiptId>,
    ) -> StackEntry {
        StackEntry {
            id: StackId(1),
            trigger_context: context,
            trigger_source_damage: source_damage,
            trigger_occurrence: occurrence,
            public_announcement: None,
            paid_cost: None,
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            ward_payment: None,
            counter_target_snapshot: None,
            is_copy: false,
            object: StackObject {
                controller,
                kind: StackKind::TriggeredAbility,
                source,
                program: ProgramRef {
                    card: "test-card".into(),
                    ability: Some("test-card:trigger".into()),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    #[test]
    fn validate_targeted_damage_source_accepts_observer_triggers_with_sealed_occurrence() {
        let controller = SeatId(0);
        let source = obj(1, 2);
        let other = obj(2, 1);
        let receipt = TriggerReceiptId {
            id: TriggerId(7),
            cause: EventId(10),
            discovery: Some(EventId(11)),
        };
        let sealed = Some(seal(source, controller));

        let contexts = [
            TriggerContext::ActualStep {
                event: EventId(10),
                turn: 3,
                source_owner: controller,
            },
            TriggerContext::Cast {
                spell: other,
                caster: SeatId(1),
            },
            TriggerContext::Entry { permanent: other },
            TriggerContext::SubscribedZone {
                subject: other,
                event: EventId(10),
            },
            TriggerContext::Attack {
                declaration: EventId(10),
                member: 0,
                attacker: other,
                recipient: AttackRecipient::Player(SeatId(1)),
            },
        ];

        for context in contexts {
            let entry = triggered_entry(Some(source), controller, context, sealed, Some(receipt));
            assert!(validate_targeted_damage_source(&entry).is_ok());
        }
    }

    #[test]
    fn validate_targeted_damage_source_fails_closed_on_invalid_or_unsealed_triggers() {
        let controller = SeatId(0);
        let source = obj(1, 2);
        let stale = obj(1, 1);
        let other = obj(2, 1);
        let receipt = TriggerReceiptId {
            id: TriggerId(7),
            cause: EventId(10),
            discovery: Some(EventId(11)),
        };
        let step = TriggerContext::ActualStep {
            event: EventId(10),
            turn: 3,
            source_owner: controller,
        };
        let sealed = Some(seal(source, controller));

        let bad_cases = [
            triggered_entry(
                Some(source),
                controller,
                TriggerContext::None,
                sealed,
                Some(receipt),
            ),
            triggered_entry(
                Some(source),
                controller,
                TriggerContext::Delayed { event: EventId(10) },
                sealed,
                Some(receipt),
            ),
            triggered_entry(
                Some(source),
                controller,
                step,
                sealed,
                Some(TriggerReceiptId {
                    id: TriggerId(7),
                    cause: EventId(10),
                    discovery: None,
                }),
            ),
            triggered_entry(
                Some(source),
                controller,
                TriggerContext::SubscribedZone {
                    subject: other,
                    event: EventId(99),
                },
                sealed,
                Some(receipt),
            ),
            triggered_entry(
                Some(source),
                controller,
                step,
                Some(seal(stale, controller)),
                Some(receipt),
            ),
            triggered_entry(
                Some(source),
                controller,
                step,
                Some(seal(source, SeatId(1))),
                Some(receipt),
            ),
            triggered_entry(Some(source), controller, step, None, Some(receipt)),
        ];

        for entry in bad_cases {
            assert!(validate_targeted_damage_source(&entry).is_err());
        }
    }

    fn context_player_test_state() -> (crate::game::artifacts::Catalog, crate::game::state::State)
    {
        use crate::game::artifacts::fixture_catalog_v6_with_tokens;
        use crate::game::state::{Fixture, FixturePlayer, GameConfig, State};

        let catalog = fixture_catalog_v6_with_tokens(vec![], vec![])
            .expect("empty fixture catalog for context_player tests");
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "bindings-context-player".into(),
                seed: 1,
                first_player: SeatId(0),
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
                cards: vec![],
            },
        )
        .expect("fixture state for context_player tests");
        (catalog, state)
    }

    #[test]
    fn context_player_resolves_defending_event_and_previous_controller() {
        use super::{ResolvedRecipient, bound_player_set, context_player, resolve_recipient};
        use crate::game::artifacts::RecipientRef;
        use crate::game::events::{self, EventKind};

        let (catalog, mut state) = context_player_test_state();
        let controller = SeatId(0);
        let other = SeatId(1);
        let source = obj(1, 1);

        // Cast trigger binds the casting event player.
        let cast_entry = triggered_entry(
            Some(source),
            controller,
            TriggerContext::Cast {
                spell: obj(2, 1),
                caster: other,
            },
            None,
            None,
        );
        assert_eq!(context_player(&state, &cast_entry).unwrap(), other);
        assert_eq!(
            bound_player_set(&state, &cast_entry, &RecipientRef::ContextPlayer).unwrap(),
            vec![other]
        );
        assert_eq!(
            resolve_recipient(&state, &catalog, &cast_entry, &RecipientRef::ContextPlayer).unwrap(),
            vec![ResolvedRecipient::Player(other)]
        );

        // Attack trigger binds the defending player.
        let attack_entry = triggered_entry(
            Some(source),
            controller,
            TriggerContext::Attack {
                declaration: EventId(1),
                member: 0,
                attacker: obj(3, 1),
                recipient: AttackRecipient::Player(other),
            },
            None,
            None,
        );
        assert_eq!(context_player(&state, &attack_entry).unwrap(), other);

        // CombatHits trigger binds the hit player.
        let combat_hits_entry = triggered_entry(
            Some(source),
            controller,
            TriggerContext::CombatHits {
                event: EventId(2),
                recipient: other,
            },
            None,
            None,
        );
        assert_eq!(context_player(&state, &combat_hits_entry).unwrap(), other);

        // ControlChanged event binds the previous controller.
        let control_event = events::emit(
            &mut state,
            EventKind::ControlChanged {
                permanent: obj(4, 1),
                owner: other,
                previous: other,
                controller,
            },
        )
        .expect("emit ControlChanged");
        let control_entry = triggered_entry(
            Some(source),
            controller,
            TriggerContext::SubscribedZone {
                subject: obj(4, 1),
                event: control_event,
            },
            None,
            None,
        );
        assert_eq!(context_player(&state, &control_entry).unwrap(), other);

        // TriggerContext::None falls back to trigger_occurrence.cause.
        let life_event = events::emit(
            &mut state,
            EventKind::LifeGained {
                seat: other,
                amount: 3,
                source: None,
            },
        )
        .expect("emit LifeGained");
        let life_entry = triggered_entry(
            Some(source),
            controller,
            TriggerContext::None,
            None,
            Some(TriggerReceiptId {
                id: TriggerId(9),
                cause: life_event,
                discovery: None,
            }),
        );
        assert_eq!(context_player(&state, &life_entry).unwrap(), other);
    }

    #[test]
    fn context_player_fails_closed_when_missing_playerless_or_departed() {
        use super::{bound_player_set, context_player};
        use crate::game::artifacts::RecipientRef;

        let (_catalog, mut state) = context_player_test_state();
        let controller = SeatId(0);
        let other = SeatId(1);
        let source = obj(1, 1);

        // Missing trigger context and occurrence receipt.
        let empty_entry = triggered_entry(Some(source), controller, TriggerContext::None, None, None);
        assert!(context_player(&state, &empty_entry).is_err());
        assert!(bound_player_set(&state, &empty_entry, &RecipientRef::ContextPlayer).is_err());

        // Trigger context with no single unambiguous player.
        let entry_ctx = triggered_entry(
            Some(source),
            controller,
            TriggerContext::Entry {
                permanent: obj(2, 1),
            },
            None,
            None,
        );
        assert!(context_player(&state, &entry_ctx).is_err());

        // Event missing from journal.
        let missing_event = triggered_entry(
            Some(source),
            controller,
            TriggerContext::Draw { event: EventId(999) },
            None,
            None,
        );
        assert!(context_player(&state, &missing_event).is_err());

        // Departed context player must fail closed rather than silently returning empty/controller.
        state.player_mut(other).unwrap().in_game = false;
        let departed_entry = triggered_entry(
            Some(source),
            controller,
            TriggerContext::Cast {
                spell: obj(2, 1),
                caster: other,
            },
            None,
            None,
        );
        assert!(context_player(&state, &departed_entry).is_err());
    }

    #[test]
    fn declared_attack_recipient_preserves_object_aim_and_defending_player() {
        use super::{resolve_declared_attack_defending_player, resolve_declared_attack_recipient};
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, CounterKind,
            EntryRule, ManaColor, ManaCost, entry::IntrinsicCounterType,
            fixture_catalog_v6_with_tokens,
        };
        use crate::game::combat::{AttackedObject, AttackedPermanent, AttackedPermanentKind};
        use crate::game::events::DamageTarget;
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, State, Zone};

        let pin = "2".repeat(64);
        let pw_def_id = "92000000-0000-0000-0000-000000000001";
        let battle_def_id = "92000000-0000-0000-0000-000000000002";
        let make_def = |id: &str, name: &str, card_type: CardType| CardDefinition {
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::Red],
            color_identity: vec![ManaColor::Red],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                AbilityDefinition {
                    id: format!("{id}:spell:front"),
                    kind: AbilityKind::Spell,
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
                AbilityDefinition {
                    id: format!("{id}:entry:intrinsic"),
                    kind: AbilityKind::Entry {
                        rule: EntryRule::IntrinsicCounter {
                            counter: if matches!(card_type, CardType::Battle) {
                                CounterKind::Defense
                            } else {
                                CounterKind::Loyalty
                            },
                            amount: 3,
                            required_type: Some(if matches!(card_type, CardType::Battle) {
                                IntrinsicCounterType::Battle
                            } else {
                                IntrinsicCounterType::Planeswalker
                            }),
                        },
                    },
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
            ],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin.clone(),
                commander_legal: true,
            },
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
        };
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                make_def(pw_def_id, "Test Planeswalker", CardType::Planeswalker),
                make_def(battle_def_id, "Test Battle", CardType::Battle),
            ],
            vec![],
        )
        .expect("fixture catalog for declared_attack_recipient tests");
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "bindings-declared-attack-recipient".into(),
                seed: 2,
                first_player: SeatId(0),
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
                        definition: pw_def_id.into(),
                        owner: SeatId(1),
                        controller: SeatId(1),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: battle_def_id.into(),
                        owner: SeatId(1),
                        controller: SeatId(1),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .expect("fixture state for declared_attack_recipient tests");

        let defender = SeatId(1);
        let battlefield = state.objects_in(defender, Zone::Battlefield);
        let pw_ref = state.card(battlefield[0]).unwrap().reference();
        let battle_ref = state.card(battlefield[1]).unwrap().reference();

        let player_aim = AttackRecipient::Player(defender);
        let pw_aim = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: pw_ref,
                kind: AttackedPermanentKind::Planeswalker,
            },
            defending_player: defender,
        });
        let battle_aim = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: battle_ref,
                kind: AttackedPermanentKind::Battle,
            },
            defending_player: defender,
        });

        // None recipient yields None for both projections.
        assert_eq!(resolve_declared_attack_recipient(&state, None), None);
        assert_eq!(resolve_declared_attack_defending_player(&state, None), None);

        // Live player aim maps to Player for both damage and defending-player projections.
        assert_eq!(
            resolve_declared_attack_recipient(&state, Some(player_aim)),
            Some(DamageTarget::Player(defender))
        );
        assert_eq!(
            resolve_declared_attack_defending_player(&state, Some(player_aim)),
            Some(defender)
        );

        // Live Planeswalker aim preserves the permanent for damage (Hellrider)
        // while still exposing the defending player (CR 508.5 / Campaign of Vengeance).
        assert_eq!(
            resolve_declared_attack_recipient(&state, Some(pw_aim)),
            Some(DamageTarget::Object(pw_ref))
        );
        assert_eq!(
            resolve_declared_attack_defending_player(&state, Some(pw_aim)),
            Some(defender)
        );

        // Live Battle aim preserves the battle for damage while exposing the defending player.
        assert_eq!(
            resolve_declared_attack_recipient(&state, Some(battle_aim)),
            Some(DamageTarget::Object(battle_ref))
        );
        assert_eq!(
            resolve_declared_attack_defending_player(&state, Some(battle_aim)),
            Some(defender)
        );

        // Phased-out Planeswalker stops receiving damage instead of redirecting to the player.
        state.object_mut(pw_ref).unwrap().phased_out = true;
        assert_eq!(
            resolve_declared_attack_recipient(&state, Some(pw_aim)),
            None
        );
        assert_eq!(
            resolve_declared_attack_defending_player(&state, Some(pw_aim)),
            Some(defender)
        );
        state.object_mut(pw_ref).unwrap().phased_out = false;

        // Departed (non-battlefield) Battle stops receiving damage instead of redirecting to the player.
        state
            .move_object(battle_ref, Zone::Graveyard, Some(defender))
            .unwrap();
        assert_eq!(
            resolve_declared_attack_recipient(&state, Some(battle_aim)),
            None
        );
        assert_eq!(
            resolve_declared_attack_defending_player(&state, Some(battle_aim)),
            Some(defender)
        );

        // Departed defending player yields None for both projections.
        state.player_mut(defender).unwrap().in_game = false;
        assert_eq!(
            resolve_declared_attack_recipient(&state, Some(player_aim)),
            None
        );
        assert_eq!(
            resolve_declared_attack_defending_player(&state, Some(player_aim)),
            None
        );
        assert_eq!(
            resolve_declared_attack_recipient(&state, Some(pw_aim)),
            None
        );
        assert_eq!(
            resolve_declared_attack_defending_player(&state, Some(pw_aim)),
            None
        );
    }

    #[test]
    fn target_owner_falls_back_to_live_object_owner_and_fails_closed_on_player_or_stale() {
        use super::bound_player_set;
        use crate::game::artifacts::recipient::RecipientRef;
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor,
            ManaCost, fixture_catalog_v6_with_tokens,
        };
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, State, Zone};
        use crate::game::wire::Target;

        let owner = SeatId(1);
        let controller = SeatId(0);
        let creature_id = "92000000-0000-0000-0000-000000000001";
        let pin = "2".repeat(64);
        let def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: creature_id.into(),
            name: "Borrowed Creature".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{creature_id}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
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
        };
        let catalog = fixture_catalog_v6_with_tokens(vec![def], vec![]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "bindings-target-owner-live".into(),
                seed: 3,
                first_player: controller,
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
                cards: vec![FixtureCard {
                    definition: creature_id.into(),
                    owner,
                    controller,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let creature = state
            .card(state.objects_in(controller, Zone::Battlefield)[0])
            .unwrap()
            .reference();

        let mut entry = triggered_entry(
            None,
            controller,
            TriggerContext::default(),
            None,
            None,
        );
        entry.object.targets = vec![Target::Object { object: creature }];

        assert_eq!(
            bound_player_set(&state, &entry, &RecipientRef::TargetOwner { slot: 0 }).unwrap(),
            vec![owner]
        );

        // Player target fails closed when no prior zone receipt exists.
        entry.object.targets = vec![Target::Player { seat: owner }];
        assert!(bound_player_set(&state, &entry, &RecipientRef::TargetOwner { slot: 0 }).is_err());

        // Stale / phased-out object fails closed when no prior zone receipt exists.
        entry.object.targets = vec![Target::Object { object: creature }];
        state.object_mut(creature).unwrap().phased_out = true;
        assert!(bound_player_set(&state, &entry, &RecipientRef::TargetOwner { slot: 0 }).is_err());
    }

    #[test]
    fn attached_damage_result_rejects_dealer_and_stale_provider_bindings() {
        use crate::game::events::{self, EventKind};
        let (_, mut state) = context_player_test_state();
        let provider = obj(11, 7);
        let dealer = obj(12, 3);
        let creature = obj(13, 1);
        let actor = SeatId(0);
        let event = events::emit(&mut state, EventKind::Damage {
            source: seal(dealer, SeatId(1)),
            target: events::DamageTarget::Object(creature),
            attempted: 3, dealt: 1, combat: false, assigned_target: None,
            affected: Some(actor), combat_source: None, equipment: vec![],
        }).unwrap();
        let receipt = TriggerReceiptId { id: TriggerId(1), cause: event, discovery: None };
        let mut entry = triggered_entry(Some(provider), actor,
            TriggerContext::Damage { event }, None, Some(receipt));
        assert!(super::attached_damage_recipient(&state, &entry, event).is_err());
        events::emit_caused(&mut state, event, EventKind::DamageRecipientAttachments {
            creature, providers: vec![provider],
        }).unwrap();
        assert_eq!(super::attached_damage_recipient(&state, &entry, event).unwrap(), creature);
        entry.object.source = Some(obj(11, 8));
        assert!(super::attached_damage_recipient(&state, &entry, event).is_err());
        entry.object.source = Some(provider);
        entry.trigger_occurrence.as_mut().unwrap().cause = EventId(event.0 + 1);
        assert!(super::attached_damage_recipient(&state, &entry, event).is_err());
    }

    #[test]
    fn exact_damage_result_replays_the_original_recipient_and_checks_the_actual_dealt_amount() {
        use crate::game::events::{self, EventKind};
        let (catalog, mut state) = context_player_test_state();
        let observer = obj(12, 1);
        let actor = SeatId(0);
        let hit = SeatId(1);
        for (damage_source, dealt, expected) in [(obj(13, 1), 1, true), (observer, 1, false), (obj(13,1), 2, false)] {
            let event = events::emit(&mut state, EventKind::Damage {
                source: seal(damage_source, actor), target: events::DamageTarget::Player(hit),
                attempted:3, dealt, combat:false, assigned_target:None, combat_source:None,
                affected:Some(hit), equipment:vec![],
            }).unwrap();
            let entry = triggered_entry(Some(observer), actor, TriggerContext::Damage { event },
                Some(seal(observer,actor)), Some(TriggerReceiptId {
                    id:TriggerId(1), cause:event, discovery:None,
                }));
            let restored: StackEntry = serde_json::from_slice(&serde_json::to_vec(&entry).unwrap()).unwrap();
            let target = super::committed_exact_damage_target(&state, &catalog, &restored);
            if expected {
                assert_eq!(target.unwrap(), Some(events::DamageTarget::Player(hit)));
            } else {
                assert!(target.is_err());
            }
        }
    }

    #[test]
    fn combat_damage_dealer_controller_uses_receipt_and_survives_frame_round_trip() {
        use super::{occurrence_controller, EventKind};
        use crate::game::events::{self, CombatDamageSourceFacts, DamageTarget};

        let (_, mut state) = context_player_test_state();
        let observer = SeatId(0);
        let dealer = SeatId(1);
        let event = events::emit(
            &mut state,
            EventKind::Damage {
                source: seal(obj(40, 1), dealer),
                target: DamageTarget::Player(observer),
                attempted: 4,
                dealt: 2,
                combat: true,
                assigned_target: None,
                combat_source: Some(CombatDamageSourceFacts {
                    creature: true,
                    goaded: false,
                    trample: false,
                    subtypes: vec!["sliver".into()],
                    all_creature_types: false,
                }),
                affected: Some(observer),
                equipment: vec![],
            },
        ).unwrap();
        let receipt = TriggerReceiptId {
            id: TriggerId(1),
            cause: event,
            discovery: None,
        };
        let entry = triggered_entry(
            Some(obj(2, 1)), observer, TriggerContext::Damage { event }, None, Some(receipt),
        );
        assert_eq!(occurrence_controller(&state, &entry).unwrap(), Some(dealer));

        let mut restored: StackEntry = serde_json::from_slice(&serde_json::to_vec(&entry).unwrap()).unwrap();
        assert_eq!(occurrence_controller(&state, &restored).unwrap(), Some(dealer));
        restored.trigger_occurrence.as_mut().unwrap().cause = EventId(event.0 + 1);
        assert!(occurrence_controller(&state, &restored).is_err());
        restored.trigger_occurrence = None;
        assert!(occurrence_controller(&state, &restored).is_err());
    }

    #[test]
    fn attack_win_uses_the_departed_attackers_twenty_counters() {
        use super::super::{attack_milestone, resolve_next_instruction};
        use crate::game::artifacts::{AbilityKind, CardDefinition, CardType, ManaCost, Operation, TriggerEvent,
            fixture_ability, fixture_card_provenance, fixture_catalog_v6};
        use crate::game::combat::{AttackDeclaration, CombatEvent, DeclaredAttack};
        use crate::game::events::{self, EventKind};
        use crate::game::scheduler::ProgramRef;
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, GameResult};

        let id = "90000000-0000-0000-0000-000000000074";
        let ability = format!("{id}:attack");
        let controller = SeatId(0);
        let other = SeatId(1);
        let catalog = fixture_catalog_v6(vec![CardDefinition {
            id: id.into(), name:"Attack threshold fixture".into(),
            layout: Default::default(), secondary_face:None, card_types:vec![CardType::Creature],
            legendary:false, basic:false, snow:false, world:false, token:false,
            subtypes:vec![], power:Some(2), toughness:Some(2), keywords:vec![], colors:vec![],
            color_identity:vec![], mana_cost:Some(ManaCost {generic:1,colored:[0;6]}),
            aura_enchant:None, saga_final_chapter:None, source:fixture_card_provenance(),
            abilities:vec![
                fixture_ability(format!("{id}:spell:front"), AbilityKind::Spell, vec![],vec![]),
                fixture_ability(ability.clone(), AbilityKind::Triggered {event:TriggerEvent::SelfAttacked},
                    vec![],vec![Operation::WinOnAttackTotals]),
            ],
        }]).unwrap();
        use crate::game::state::{State, Zone};
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id:"attack-win-lki".into(), seed:1, first_player:controller, config:GameConfig::default(),
            players:vec![FixturePlayer {label:"A".into(),life:40}, FixturePlayer {label:"B".into(),life:40}],
            cards:vec![FixtureCard {
                definition:id.into(), owner:controller, controller, zone:Zone::Battlefield,
                tapped:false, commander:false,
            }],
        }).unwrap();
        let attacker = state.battlefield().next().unwrap().reference();
        let recipient = AttackRecipient::Player(other);
        let facts = crate::game::layers::CharacteristicRead::new(&state, &catalog)
            .current(attacker).unwrap().unwrap();
        let declaration = events::emit(&mut state, EventKind::Combat(CombatEvent::AttackersDeclared {
            player:controller, attackers:vec![],
            declaration:Some(AttackDeclaration{
                active:controller,
                members:vec![DeclaredAttack { facts, recipient, commander:None, token:None,
                    equipment:vec![], attached_attack_sources:vec![], had_counter:false, saddled:false }],
            }),
        })).unwrap();
        let mut entry = triggered_entry(
            Some(attacker), controller, TriggerContext::Attack {declaration, member:0, attacker, recipient},
            None, Some(TriggerReceiptId {id:TriggerId(1),cause:declaration,discovery:None}),
        );
        entry.object.program = ProgramRef { card:id.into(), ability:Some(ability) };
        entry.targets_checked = true;
        state.add_counters(attacker, "+1/+1", 19).unwrap();
        assert!(!attack_milestone::threshold_met(&state, &entry).unwrap());
        state.add_counters(attacker, "charge", 1).unwrap();
        state.scheduler.stack.push(entry.clone());
        let departure = events::ZoneProposal::for_object(&state, attacker, Zone::Graveyard, None)
            .unwrap();
        events::move_zone(&mut state, &catalog, departure).unwrap();
        let counters = events::departure(&state, attacker)
            .and_then(|receipt| receipt.counters_before())
            .unwrap();
        assert_eq!(counters.get("+1/+1"), Some(&19));
        assert_eq!(counters.get("charge"), Some(&1));
        assert!(attack_milestone::threshold_met(&state, &entry).unwrap());
        let mut forged = entry.clone();
        forged.trigger_occurrence = None;
        assert!(attack_milestone::threshold_met(&state, &forged).is_err());
        resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        assert_eq!(state.result(), Some(GameResult::Winner(controller)));
    }

    #[test]
    fn occurrence_controller_resolves_attack_block_pair_and_tap() {
        use super::{ResolvedRecipient, bound_player_set, occurrence_controller, resolve_recipient};
        use crate::game::artifacts::{CardType, RecipientRef};
        use crate::game::combat::{
            AttackDeclaration, CombatEvent, DeclaredAttack, DeclaredBlockPair,
        };
        use crate::game::events::{self, CommittedTapCause, EventKind};
        use crate::game::layers::CharacteristicFacts;

        let make_facts = |id: u64, controller: SeatId| CharacteristicFacts {
            reference: obj(id, 1),
            zone: crate::game::state::Zone::Battlefield,
            controller,
            name: format!("Obj {id}"),
            types: vec![CardType::Creature],
            subtypes: vec![],
            all_creature_types: false,
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            colors: vec![],
            mana_value: Some(2),
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            protection: vec![],
            hexproof_from: vec![],
            hexproof_from_qualities: vec![],
            toxic_value: 0,
            declaration_rules: vec![],
            band_qualities: vec![],
        };

        let (catalog, mut state) = context_player_test_state();
        let controller = SeatId(0);
        let other = SeatId(1);
        let source = obj(1, 1);
        let attacker = obj(10, 1);
        let blocker = obj(11, 1);
        let land = obj(12, 1);

        // Attack: resolves attacking creature's controller (other), not defending player (controller).
        let atk_event = events::emit(
            &mut state,
            EventKind::Combat(CombatEvent::AttackersDeclared {
                player: other,
                attackers: vec![],
                declaration: Some(AttackDeclaration {
                    active: other,
                    members: vec![DeclaredAttack {
                        attached_attack_sources: Vec::new(),
                        facts: make_facts(10, other),
                        recipient: AttackRecipient::Player(controller),
                        commander: None,
                        token: None,
                        equipment: vec![],
                        had_counter: false,
                        saddled: false,
                    }],
                }),
            }),
        )
        .expect("emit AttackersDeclared");
        let atk_entry = triggered_entry(
            Some(source),
            controller,
            TriggerContext::Attack {
                declaration: atk_event,
                member: 0,
                attacker,
                recipient: AttackRecipient::Player(controller),
            },
            None,
            None,
        );
        assert_eq!(occurrence_controller(&state, &atk_entry).unwrap(), Some(other));
        assert_eq!(
            bound_player_set(&state, &atk_entry, &RecipientRef::OccurrenceController).unwrap(),
            vec![other]
        );
        assert_eq!(
            resolve_recipient(&state, &catalog, &atk_entry, &RecipientRef::OccurrenceController)
                .unwrap(),
            vec![ResolvedRecipient::Player(other)]
        );

        // BlockPair: resolves blocker's controller (other), not attacker's controller (controller).
        let blk_event = events::emit(
            &mut state,
            EventKind::Combat(CombatEvent::BlockingPairs {
                declaration: atk_event,
                pairs: vec![DeclaredBlockPair {
                    attacker,
                    blocker,
                    attacker_facts: Some(make_facts(10, controller)),
                    blocker_facts: Some(make_facts(11, other)),
                    equipment: vec![],
                }],
            }),
        )
        .expect("emit BlockingPairs");
        let blk_entry = triggered_entry(
            Some(source),
            controller,
            TriggerContext::BlockPair {
                event: blk_event,
                pair: 0,
            },
            None,
            None,
        );
        assert_eq!(occurrence_controller(&state, &blk_entry).unwrap(), Some(other));

        // Tap: resolves tapped permanent's controller from sealed TapChanged facts.
        let mut land_facts = make_facts(12, other);
        land_facts.types = vec![CardType::Land];
        let tap_event = events::emit(
            &mut state,
            EventKind::TapChanged {
                before: land_facts,
                tapped: true,
                cause: CommittedTapCause::Effect,
                payment: None,
            },
        )
        .expect("emit TapChanged");
        let tap_entry = triggered_entry(
            Some(source),
            controller,
            TriggerContext::Tap { event: tap_event },
            None,
            None,
        );
        assert_eq!(occurrence_controller(&state, &tap_entry).unwrap(), Some(other));
        assert_eq!(
            bound_player_set(&state, &tap_entry, &RecipientRef::OccurrenceController).unwrap(),
            vec![other]
        );
        assert_eq!(land, obj(12, 1));

        // Unsupported trigger context fails closed.
        let entry_ctx = triggered_entry(
            Some(source),
            controller,
            TriggerContext::Entry { permanent: obj(2, 1) },
            None,
            None,
        );
        assert!(occurrence_controller(&state, &entry_ctx).is_err());

        // Departed player yields Ok(None) and empty player set.
        state.player_mut(other).unwrap().in_game = false;
        assert_eq!(occurrence_controller(&state, &atk_entry).unwrap(), None);
        assert!(
            bound_player_set(&state, &atk_entry, &RecipientRef::OccurrenceController)
                .unwrap()
                .is_empty()
        );
    }
}
