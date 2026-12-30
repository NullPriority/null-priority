//! Bind one resolving instruction to exact current or sealed identities.

use super::{effect_error, invalid_state};
use crate::game::actions::{self, TargetContext};
use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetGroupId};
use crate::game::artifacts::{Catalog, RecipientRef};
use crate::game::combat::AttackRecipient;
use crate::game::events::{self, DamageSource, DamageTarget, PaidDepartureKind, TriggerContext};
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
            let receipt = prior_zone_target(state, entry, usize::from(*slot))?;
            let player = state.player(receipt.before.owner).map_err(invalid_state)?;
            Ok(player
                .in_game
                .then_some(receipt.before.owner)
                .into_iter()
                .collect())
        }
        RecipientRef::DeclaredAttack => Ok(match declared_attack_recipient(state, entry)? {
            Some(DamageTarget::Player(seat)) => vec![seat],
            _ => Vec::new(),
        }),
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
        RecipientRef::HandOfTarget { .. }
        | RecipientRef::ContextPlayer
        | RecipientRef::SharedTargetSet { .. }
        | RecipientRef::Battlefield { .. } => Err(invalid_state(
            "recipient binding does not denote a player set",
        )),
    }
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
        | RecipientRef::AnnouncedPlayerSet { .. }
        | RecipientRef::OpponentGroup { .. }
        | RecipientRef::TargetControllers { .. } => Ok(bound_player_set(state, entry, recipient)?
            .into_iter()
            .map(ResolvedRecipient::Player)
            .collect()),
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
        RecipientRef::ContextPlayer => Err(invalid_state(
            "recipient binding context_player is handled by its occurrence receipt owner",
        )),
    }
}

/// The only admitted two-role damage body is a single instruction. Each
/// target can become independently illegal during the opponents' response.
pub(super) fn legal_damage_object(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: usize,
) -> Result<Option<ObjectRef>, Error> {
    let ability = super::resolution_ability(catalog, entry)?
        .ok_or_else(|| invalid_state("creature damage has no declared target domains"))?;
    let requirement = super::target_bindings(Some(ability), entry)?
        .get(slot)
        .copied()
        .ok_or_else(|| invalid_state("creature damage has no declared target slot"))?;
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
    Ok(legal.then_some(object))
}

fn paid_receipt_matches_frame(
    paid: &crate::game::artifacts::cost::PaidCostReceipt,
    entry: &StackEntry,
) -> bool {
    paid.payer == entry.object.controller
        && entry.object.program.ability.as_deref() == Some(paid.ability.as_str())
}

fn sealed_damage_matches_source(
    sealed: DamageSource,
    source: ObjectRef,
    controller: crate::game::state::SeatId,
) -> bool {
    sealed.object == Some(source) && sealed.controller == controller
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
                let receipt = events::paid_departure(
                    state,
                    source,
                    payment.departure_event,
                    paid.payer,
                    &paid.ability,
                    payment.slot,
                    PaidDepartureKind::Sacrifice,
                )
                .map_err(|error| effect_error(entry, error))?;
                receipt.damage_source().or(paid.source_damage)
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
        | TriggerContext::Tap { event }
        | TriggerContext::Library { event } => *event == receipt.cause,
        TriggerContext::None | TriggerContext::Delayed { .. } => false,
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

pub(super) fn declared_attack_recipient(
    state: &State,
    entry: &StackEntry,
) -> Result<Option<DamageTarget>, Error> {
    let recipient = events::attack_recipient_for_trigger(state, &entry.trigger_context)
        .map_err(|error| effect_error(entry, error))?;
    Ok(match recipient {
        Some(AttackRecipient::Player(seat))
            if state.player(seat).is_ok_and(|player| player.in_game) =>
        {
            Some(DamageTarget::Player(seat))
        }
        _ => None,
    })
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
}
