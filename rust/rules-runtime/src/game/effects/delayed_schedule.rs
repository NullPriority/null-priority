//! CR 603.7 delayed triggered ability scheduling for `Operation::ScheduleDelayedTrigger`.
//!
//! Reuses `effects::delayed` (`DelayClock`, `DelayRepetition`, `DelayedRegistration`)
//! and `events::triggers::schedule_registered_trigger` so scheduled triggers participate
//! in the existing event-time journal, save/reopen validation, and APNAP step dispatch.

use super::{cause, effect_error, invalid_state, zone_results};
use crate::game::artifacts::instruction::{
    DelayedFixedObjectAction, DelayedObjectBinding, DelayedScheduleTiming,
};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::{AbilityId, AbilityKind, Catalog};
use crate::game::combat::CombatEvent;
use crate::game::events::{
    self, DamageTarget, DelayClock, DelayRepetition, DelayedRegistration, EventKind,
    TriggerContext, TriggerSpec,
};
use crate::game::layers::PhaseReturn;
use crate::game::scheduler::{self, StackEntry, Step};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};

/// Compute the target `DelayClock` and inclusive expiration turn for a closed
/// `DelayedScheduleTiming`.
///
/// Both timings preserve `expires_turn = created_turn + 1` so missed turns expire
/// cleanly instead of hanging indefinitely:
/// - `NextAnyUpkeep` (`next_turn_after_sequence`): fires on any player's upkeep
///   strictly on `created_turn + 1`, and expires without firing if that turn is missed.
/// - `EndOfCombat`: fires on the current turn's `Step::EndCombat` when scheduled
///   before `Step::EndCombat`, or on `created_turn + 1`'s `Step::EndCombat` when
///   scheduled during `Step::EndCombat` / `Step::PostcombatMain` / `Step::End` /
///   `Step::Cleanup` (preventing immediate re-fire on the current combat's end).
///   With `expires_turn = created_turn + 1`, a skipped combat on turn + 1 expires
///   cleanly.
/// - `NextEndStep`: fires on the current turn's `Step::End` when scheduled before
///   `Step::End`, or on `created_turn + 1`'s `Step::End` when scheduled during
///   `Step::End` / `Step::Cleanup` (preventing immediate re-fire on the current end step).
///   With `expires_turn = created_turn + 1`, a single skipped end step before `Step::End`
///   still fires on turn + 1, while missed turns beyond turn + 1 expire.
fn resolve_clock_and_expiry(
    timing: DelayedScheduleTiming,
    created_turn: u64,
    step: Step,
    controller: SeatId,
) -> Result<(DelayClock, u64), Error> {
    if created_turn == 0 {
        return Err(invalid_state(
            "delayed trigger requires an active turn sequence",
        ));
    }
    let next_turn = created_turn
        .checked_add(1)
        .ok_or_else(|| invalid_state("delayed trigger turn sequence overflow"))?;
    match timing {
        // The registration boundary must be later than creation. An extra
        // upkeep in this same turn is still the next applicable upkeep.
        DelayedScheduleTiming::NextOwnUpkeep => Ok((
            DelayClock::Upkeep { turn: created_turn, active: controller }, created_turn,
        )),
        DelayedScheduleTiming::SameTurnNextAttack => Ok((
            DelayClock::SameTurnAttack { turn: created_turn, attacker: controller }, created_turn,
        )),
        DelayedScheduleTiming::NextAnyUpkeep => {
            Ok((DelayClock::AnyUpkeep { turn: next_turn }, next_turn))
        }
        DelayedScheduleTiming::EndOfCombat => {
            let due_turn = if matches!(
                step,
                Step::EndCombat | Step::PostcombatMain | Step::End | Step::Cleanup
            ) {
                next_turn
            } else {
                created_turn
            };
            Ok((DelayClock::EndOfCombat { turn: due_turn }, next_turn))
        }
        DelayedScheduleTiming::LinkedReturnNextEndStep => Ok((
            DelayClock::EndStep { turn: created_turn }, created_turn,
        )),
        DelayedScheduleTiming::LinkedReturnNextCombat => Ok((
            DelayClock::BeginningCombat { turn: created_turn }, created_turn,
        )),
        DelayedScheduleTiming::NextEndStep => {
            let due_turn = if matches!(step, Step::End | Step::Cleanup) {
                next_turn
            } else {
                created_turn
            };
            Ok((DelayClock::EndStep { turn: due_turn }, next_turn))
        }
        DelayedScheduleTiming::SameTurnCreatureCasts => Ok((
            DelayClock::SameTurnSpellCast {
                turn: created_turn,
                caster: controller,
                scope: crate::game::artifacts::instruction::NextCastSpellScope::Creature,
                maximum_mana_value: None,
            },
            created_turn,
        )),
        DelayedScheduleTiming::SameTurnCreatureOrEnchantmentEntries => Ok((
            DelayClock::SameTurnCreatureOrEnchantmentEntry { turn: created_turn, controller }, created_turn,
        )),
        DelayedScheduleTiming::SagaCastRider { rider } => Ok((
            DelayClock::SameTurnSpellCast {
                turn: created_turn, caster: controller,
                scope: rider.scope(), maximum_mana_value: None,
            }, created_turn,
        )),
        DelayedScheduleTiming::SameTurnNextSpellCast {
            scope,
            maximum_mana_value,
        } => Ok((
            DelayClock::SameTurnSpellCast {
                turn: created_turn,
                caster: controller,
                scope,
                maximum_mana_value,
            },
            created_turn,
        )),
    }
}

fn validate_companion_ability(
    catalog: &Catalog,
    card_id: &str,
    ability_id: &str,
    self_ability: Option<&str>,
) -> Result<(), Error> {
    if ability_id.trim().is_empty() {
        return Err(invalid_state(
            "delayed trigger requires a non-empty companion ability id",
        ));
    }
    if self_ability == Some(ability_id) {
        return Err(invalid_state(
            "delayed trigger cannot reference its own scheduling ability",
        ));
    }
    let Some(definition) = catalog.card(card_id) else {
        return Err(Error::unsupported(
            "resolution.delayed_trigger.missing_card",
            "effects.delayed_schedule",
            "delayed trigger card definition is missing from catalog",
        ));
    };
    let Some(companion) = definition
        .abilities
        .iter()
        .find(|candidate| candidate.id == ability_id)
        .or_else(|| definition.prepared_next_cast_pair().and_then(|(parent, child)|
            (self_ability == Some(parent.id.as_str()) && child.id == ability_id).then_some(child)))
    else {
        return Err(invalid_state(
            "delayed trigger companion ability is missing from card definition",
        ));
    };
    // Once `TriggerEvent::DelayedBoundary` is added in `artifacts/trigger.rs`,
    // `artifacts/validation.rs` should also restrict companion abilities to that
    // inert sentinel event.
    if !matches!(companion.kind, AbilityKind::Triggered { .. }) {
        return Err(invalid_state(
            "delayed trigger companion ability must be a triggered ability",
        ));
    }
    Ok(())
}

fn resolve_delayed_object_binding(
    state: &State,
    entry: &StackEntry,
    binding: DelayedObjectBinding,
) -> Option<ObjectRef> {
    let raw = match binding {
        DelayedObjectBinding::SmallOwnedDeathArrival => {
            let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
                return None;
            };
            if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
                || !entry.object.source.is_some_and(|source|
                    state.object(source).is_ok_and(|card| card.zone == Zone::Battlefield))
            {
                return None;
            }
            let EventKind::ZoneChanged {
                from: Some(prior), to: Some(arrival), origin: Zone::Battlefield,
                destination: Zone::Graveyard, details: Some(details), ..
            } = &events::event_at(state, event)?.kind else { return None; };
            if *prior != subject || arrival.id != subject.id
                || subject.incarnation.checked_add(1) != Some(arrival.incarnation)
                || details.token || state.object(*arrival).ok()?.owner != entry.object.controller
                || !details.before.as_ref().is_some_and(|facts| facts.reference == subject
                    && facts.has_type(crate::game::artifacts::CardType::Creature)
                    && facts.power.is_some_and(|power| power <= 1))
            {
                return None;
            }
            Some(*arrival)
        }
        DelayedObjectBinding::EquippedCreatureDeathArrival => {
            let source = entry.object.source?;
            let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
                return None;
            };
            if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event) {
                return None;
            }
            let receipt = events::departure(state, subject)?;
            if receipt.event != event || !receipt.left_battlefield_to_graveyard()
                || !receipt.had_attachment(source)
                || !receipt.effective().is_some_and(|facts|
                    facts.has_type(crate::game::artifacts::CardType::Creature))
                || receipt.arrival.id != subject.id
                || subject.incarnation.checked_add(1) != Some(receipt.arrival.incarnation)
            {
                return None;
            }
            Some(receipt.arrival)
        }
        DelayedObjectBinding::SourceDeathArrival | DelayedObjectBinding::ObservedCreatureDeathArrival => {
            let TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
                return None;
            };
            if (binding == DelayedObjectBinding::SourceDeathArrival && entry.object.source != Some(subject))
                || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
            {
                return None;
            }
            let EventKind::ZoneChanged {
                from: Some(prior), to: Some(arrival), origin: Zone::Battlefield,
                destination: Zone::Graveyard, ..
            } = &events::event_at(state, event)?.kind else { return None; };
            if *prior != subject || arrival.id != subject.id
                || subject.incarnation.checked_add(1) != Some(arrival.incarnation)
            {
                return None;
            }
            Some(*arrival)
        }
        DelayedObjectBinding::PaidSacrificeArrival => {
            let paid = entry.paid_cost.as_ref()?;
            let [choice] = paid.objects.as_slice() else { return None; };
            if choice.tap_paid || choice.occurrence != 0 || paid.payer != entry.object.controller
                || Some(paid.announced_source) != entry.object.source
                || paid.announced_source.id == choice.object.id
                || entry.object.program.ability.as_deref() != Some(paid.ability.as_str())
                || !matches!(paid.declaration.objects.as_slice(), [item] if item.slot == choice.slot
                    && item.object == choice.object && item.occurrence == 0)
            {
                return None;
            }
            let receipt = events::paid_selected_departure(
                state, choice.object, choice.departure_event, paid.payer, &paid.ability,
                choice.slot, choice.occurrence, events::PaidDepartureKind::Sacrifice,
            ).ok()?;
            receipt.left_battlefield_to_graveyard().then_some(receipt.arrival)
        }
        DelayedObjectBinding::Source => entry.object.source,
        DelayedObjectBinding::EventBlockCounterpart => {
            match (&entry.trigger_context, entry.object.source) {
                (TriggerContext::BlockPair { event, pair }, Some(self_obj)) => {
                    match events::event_at(state, *event).map(|row| &row.kind) {
                        Some(EventKind::Combat(CombatEvent::BlockingPairs { pairs, .. })) => {
                            pairs.get(*pair as usize).and_then(|row| {
                                if row.attacker == self_obj {
                                    Some(row.blocker)
                                } else if row.blocker == self_obj {
                                    Some(row.attacker)
                                } else {
                                    None
                                }
                            })
                        }
                        _ => None,
                    }
                }
                _ => None,
            }
        }
        DelayedObjectBinding::EventDamagedPermanent => match &entry.trigger_context {
            TriggerContext::Damage { event } => {
                match events::event_at(state, *event).map(|row| &row.kind) {
                    Some(EventKind::Damage {
                        target: DamageTarget::Object(obj),
                        ..
                    }) => Some(*obj),
                    _ => None,
                }
            }
            _ => None,
        },
        DelayedObjectBinding::EventPermanentObject => match &entry.trigger_context {
            TriggerContext::Attack { attacker, .. } => Some(*attacker),
            TriggerContext::Entry { permanent } => Some(*permanent),
            TriggerContext::SubscribedZone { subject, .. } => Some(*subject),
            _ => None,
        },
    };
    raw.filter(|&obj| {
        state.object(obj).is_ok_and(|card| !card.face_down && !card.phased_out && match binding {
            DelayedObjectBinding::SourceDeathArrival | DelayedObjectBinding::ObservedCreatureDeathArrival
            | DelayedObjectBinding::PaidSacrificeArrival
            | DelayedObjectBinding::SmallOwnedDeathArrival
            | DelayedObjectBinding::EquippedCreatureDeathArrival =>
                card.zone == Zone::Graveyard && card.physical.is_some(),
            _ => card.zone == Zone::Battlefield,
        })
    })
}

/// Execute `Operation::ScheduleDelayedTrigger` for the currently resolving stack entry.
///
/// Returns `Ok(true)` when a delayed trigger was registered, or `Ok(false)` if the
/// scheduling controller is no longer in the game or a requested `object_binding`
/// does not resolve to a live public battlefield object incarnation.
pub(crate) fn execute_schedule_delayed_trigger(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    timing: DelayedScheduleTiming,
    ability_id: &AbilityId,
    bind_source: bool,
    object_binding: Option<DelayedObjectBinding>,
) -> Result<bool, Error> {
    if !events::has_event_time(state) {
        return Err(effect_error(
            entry,
            Error::unsupported(
                "resolution.delayed_trigger.event_time_required",
                "effects.delayed_schedule",
                "delayed triggers require exact event time",
            ),
        ));
    }
    let receipt = if entry.is_copy && matches!(timing,
        DelayedScheduleTiming::SameTurnCreatureOrEnchantmentEntries
            | DelayedScheduleTiming::LinkedReturnNextEndStep | DelayedScheduleTiming::LinkedReturnNextCombat)
    {
        entry.public_announcement
    } else {
        cause(entry)
    };
    let Some(cause_event) = receipt.filter(|&id| events::event_at(state, id).is_some()) else {
        return Err(effect_error(
            entry,
            invalid_state("delayed trigger requires a committed cause event"),
        ));
    };
    validate_companion_ability(
        catalog,
        &entry.object.program.card,
        ability_id,
        entry.object.program.ability.as_deref(),
    )
    .map_err(|error| effect_error(entry, error))?;
    let source = if bind_source {
        Some(entry.object.source.ok_or_else(|| {
            effect_error(
                entry,
                invalid_state(
                    "delayed trigger requested source binding without a source object",
                ),
            )
        })?)
    } else {
        None
    };
    if !state
        .player(entry.object.controller)
        .map_err(|error| effect_error(entry, error))?
        .in_game
    {
        return Ok(false);
    }
    if matches!(timing, DelayedScheduleTiming::LinkedReturnNextEndStep
        | DelayedScheduleTiming::LinkedReturnNextCombat)
    {
        let parent = entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id));
        let child = catalog.ability(ability_id);
        if !bind_source || object_binding.is_some()
            || !matches!((parent, child), (Some(parent), Some(child))
                if crate::game::artifacts::source_slots::verify_scheduled_linked_return(parent, child, 1))
        {
            return Err(invalid_state("linked return lost its exact scheduling source"));
        }
    }
    if timing == DelayedScheduleTiming::SameTurnNextAttack
        && (bind_source || object_binding.is_some() || scheduler::turn(state).active != entry.object.controller
            || !matches!(scheduler::turn(state).step, Step::PrecombatMain | Step::PostcombatMain))
    {
        return Err(invalid_state("next-attack registration requires controller's main phase and no object"));
    }
    if matches!(timing, DelayedScheduleTiming::SameTurnCreatureCasts
        | DelayedScheduleTiming::SameTurnCreatureOrEnchantmentEntries)
        && (bind_source || object_binding.is_some() || entry.object.kind != scheduler::StackKind::Spell)
    {
        return Err(invalid_state("creature cast delay needs the resolving spell and no referred object"));
    }
    if let DelayedScheduleTiming::SagaCastRider { rider } = timing {
        let parent = entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id));
        let child = catalog.ability(ability_id);
        if bind_source || object_binding.is_some() || entry.object.kind != scheduler::StackKind::TriggeredAbility
            || !matches!((parent, child), (Some(parent), Some(child)) if rider.matches_pair(parent, child))
        {
            return Err(invalid_state("recurring cast rider lost its exact Saga authority"));
        }
    }
    if matches!(timing, DelayedScheduleTiming::SameTurnNextSpellCast { .. })
        && object_binding.is_some()
    {
        return Err(effect_error(
            entry,
            invalid_state("same-turn spell-cast delayed trigger cannot bind a referred object"),
        ));
    }
    let referred = match object_binding {
        Some(binding) => match resolve_delayed_object_binding(state, entry, binding) {
            Some(object) => vec![object],
            None => return Ok(false),
        },
        None => Vec::new(),
    };
    let turn = scheduler::turn(state);
    let (clock, expires_turn) =
        resolve_clock_and_expiry(timing, turn.number, turn.step, entry.object.controller)
            .map_err(|error| effect_error(entry, error))?;
    let spec = TriggerSpec {
        source,
        controller: entry.object.controller,
        card: entry.object.program.card.clone(),
        ability: ability_id.clone(),
    };
    events::schedule_registered_trigger(
        state,
        catalog,
        clock,
        spec,
        cause_event,
        DelayedRegistration {
            repetition: if matches!(timing, DelayedScheduleTiming::SameTurnCreatureCasts
                | DelayedScheduleTiming::SameTurnCreatureOrEnchantmentEntries
                | DelayedScheduleTiming::SagaCastRider { .. }) {
                DelayRepetition::EachBoundary
            } else {
                DelayRepetition::Once
            },
            // Opponents' turns and skipped upkeeps cannot expire this obligation.
            expires_turn: (!matches!(timing, DelayedScheduleTiming::NextOwnUpkeep
                | DelayedScheduleTiming::LinkedReturnNextEndStep
                | DelayedScheduleTiming::LinkedReturnNextCombat)).then_some(expires_turn),
            referred,
        },
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

pub(super) fn register_reanimation_departure(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    arrival: &events::ZoneArrival,
    departure: &crate::game::artifacts::instruction::ReanimateDelayedDeparture,
) -> Result<(), Error> {
    events::register_departure(state, catalog, entry, path, arrival, *departure)
        .map_err(|problem| effect_error(entry, problem))
}

pub(super) fn is_reanimation_departure(catalog: &Catalog, entry: &StackEntry) -> bool {
    entry.object.program.ability.as_deref().is_some_and(|id|
        catalog.reanimation_companion(&entry.object.program.card, id).is_some())
}

pub(super) fn reanimation_departure_proposals(
    state: &State, catalog: &Catalog, entry: &StackEntry, action: DelayedFixedObjectAction,
) -> Result<Vec<events::ZoneProposal>, Error> {
    let object = events::bound_departure(state, catalog, entry, action)
        .map_err(|problem| effect_error(entry, problem))?;
    let Ok(card) = state.object(object) else { return Ok(vec![]); };
    if card.zone != Zone::Battlefield || card.phased_out
        || (action == DelayedFixedObjectAction::Sacrifice && card.controller != entry.object.controller)
    {
        return Ok(vec![]);
    }
    let destination = match action {
        DelayedFixedObjectAction::Exile => Zone::Exile,
        DelayedFixedObjectAction::ReturnToOwnerHand => Zone::Hand,
        DelayedFixedObjectAction::Sacrifice => Zone::Graveyard,
        _ => return Err(invalid_state("reanimation companion has an invalid departure action")),
    };
    let proposal = events::ZoneProposal::for_object(state, object, destination, None)
        .map_err(|problem| effect_error(entry, problem))?;
    Ok(vec![proposal])
}

/// Execute `Operation::ApplyDelayedReferredObject` for a fired `DelayedBoundary`
/// companion ability.
///
/// Validates the exact `(ObjectId, incarnation)` stored in
/// `EventKind::DelayedTriggerFired.referred`. If the incarnation no longer exists
/// on the battlefield (e.g. flickered, left play, or phased out), the action
/// fizzles cleanly and returns `Ok(false)`.
pub(crate) fn execute_delayed_referred_object_action(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    action: DelayedFixedObjectAction,
    path: &InstructionPath,
) -> Result<bool, Error> {
    let TriggerContext::Delayed { event } = entry.trigger_context else {
        return Err(effect_error(
            entry,
            invalid_state("delayed referred-object action requires TriggerContext::Delayed"),
        ));
    };
    let Some(EventKind::DelayedTriggerFired { referred, .. }) =
        events::event_at(state, event).map(|row| &row.kind)
    else {
        return Err(effect_error(
            entry,
            invalid_state("delayed referred-object action lacks a DelayedTriggerFired event"),
        ));
    };
    let [object] = referred.as_slice() else {
        return Err(effect_error(
            entry,
            invalid_state("delayed referred-object action requires exactly one referred ObjectRef"),
        ));
    };
    let object = *object;
    let Ok(card) = state.object(object) else {
        return Ok(false);
    };
    if card.zone != Zone::Battlefield || card.phased_out {
        return Ok(false);
    }
    let controller = card.controller;
    match action {
        DelayedFixedObjectAction::ReturnDeathArrivalToOwnerHand
        | DelayedFixedObjectAction::ReturnDeathArrivalToOwnerBattlefield
        | DelayedFixedObjectAction::ReturnWhileSourcePresent
        | DelayedFixedObjectAction::ReturnSacrificeArrivalToOwnerBattlefield
        | DelayedFixedObjectAction::SacrificeCreatedTokenGroup =>
            Err(invalid_state("graveyard return requires the ordinary zone transaction")),
        DelayedFixedObjectAction::Destroy { regeneration } => {
            let proposal = events::DestructionProposal {
                subject: object,
                cause: events::DestructionCause::Effect {
                    event: cause(entry),
                },
                regeneration,
            };
            let draft = match events::prepare_destruction_progress(
                state,
                catalog,
                vec![proposal],
                Vec::new(),
            )
            .map_err(|error| effect_error(entry, error))?
            {
                events::DestructionProgress::Complete(draft) => draft,
                events::DestructionProgress::Awaiting(_) => {
                    return Err(Error::new(
                        ErrorCode::UnsupportedCapability,
                        "delayed referred-object destroy replacement selection requires continuation support",
                    ));
                }
            };
            let demands = zone_results::departure_demands(catalog, entry, Some(path))?;
            let outcome = draft
                .commit_with_demands(state, catalog, demands)
                .map_err(|error| effect_error(entry, error))?;
            Ok(outcome
                .arrivals
                .iter()
                .any(|arrival| arrival.previous == object))
        }
        DelayedFixedObjectAction::Exile => {
            commit_delayed_zone_move(state, catalog, entry, object, Zone::Exile, path)
        }
        DelayedFixedObjectAction::Sacrifice => {
            if controller != entry.object.controller {
                return Ok(false);
            }
            commit_delayed_zone_move(state, catalog, entry, object, Zone::Graveyard, path)
        }
        DelayedFixedObjectAction::ReturnToOwnerHand => {
            commit_delayed_zone_move(state, catalog, entry, object, Zone::Hand, path)
        }
        DelayedFixedObjectAction::PhaseOut => {
            let event = events::commit_effect_phase_out(
                state,
                catalog,
                entry,
                &[object],
                PhaseReturn::Untap,
            )
            .map_err(|error| effect_error(entry, error))?;
            Ok(event.is_some())
        }
    }
}

fn commit_delayed_zone_move(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    object: ObjectRef,
    destination: Zone,
    path: &InstructionPath,
) -> Result<bool, Error> {
    let proposals = vec![
        events::ZoneProposal::for_object(state, object, destination, None)
            .map_err(|error| effect_error(entry, error))?,
    ];
    let draft = match events::prepare_zone_change(state, catalog, proposals)
        .map_err(|error| effect_error(entry, error))?
    {
        events::ZoneProgress::Complete(draft) => draft,
        events::ZoneProgress::Awaiting(_) => {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "delayed referred-object zone move replacement selection requires continuation support",
            ));
        }
    };
    let demands = zone_results::departure_demands(catalog, entry, Some(path))?;
    let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, demands)
        .map_err(|error| effect_error(entry, error))?;
    Ok(arrivals.iter().any(|arrival| arrival.previous == object))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost,
        Operation, TriggerEvent, fixture_catalog_v6,
    };
    use crate::game::events::EventId;
    use crate::game::scheduler::{ProgramRef, SchedulerEvent, StackKind, StackObject};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, StackId, Zone,
    };

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SPELL: &str = "20000000-0000-0000-0000-000000000001";
    const SPELL_ABILITY: &str = "20000000-0000-0000-0000-000000000001:spell";
    const DELAYED_ABILITY: &str = "20000000-0000-0000-0000-000000000001:delayed:0";

    fn fixture_catalog(_timing: DelayedScheduleTiming, companion_ops: Vec<Operation>) -> Catalog {
        let pin = "1".repeat(64);
        let card = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: SPELL.into(),
            name: "Fixture Delayed Spell".into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                AbilityDefinition {
                    id: SPELL_ABILITY.into(),
                    kind: AbilityKind::Spell,
                    targets: vec![],
                    instructions: vec![],
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
                AbilityDefinition {
                    id: DELAYED_ABILITY.into(),
                    kind: AbilityKind::Triggered {
                        event: TriggerEvent::DelayedBoundary,
                    },
                    targets: vec![],
                    instructions: companion_ops,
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
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        };
        fixture_catalog_v6(vec![card]).unwrap()
    }

    fn setup_state(catalog: &Catalog, start_step: Step) -> (State, StackEntry, EventId) {
        setup_state_with_hand(catalog, start_step, &[])
    }

    fn setup_state_with_hand(
        catalog: &Catalog,
        start_step: Step,
        additional_cards: &[(&str, SeatId)],
    ) -> (State, StackEntry, EventId) {
        let cards = std::iter::once((SPELL, CASTER))
            .chain(additional_cards.iter().copied())
            .map(|(definition, seat)| FixtureCard {
                definition: definition.into(), owner: seat, controller: seat,
                zone: Zone::Hand, tapped: false, commander: false,
            }).collect();
        let mut state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "fixture-delayed-schedule".into(),
                seed: 11,
                first_player: CASTER,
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
                cards,
            },
        )
        .unwrap();
        let hand_id = state.objects_in(CASTER, Zone::Hand)[0];
        let hand_ref = state.card(hand_id).unwrap().reference();
        let stack_source = state
            .move_object(hand_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = CASTER;
        state.scheduler.turn.step = Step::Opening;
        state.scheduler.step_occurrence = 0;
        events::emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::TurnBegan {
                active: CASTER,
                number: 1,
            }),
        )
        .unwrap();
        state.scheduler.turn.step = start_step;
        state.scheduler.step_occurrence = 1;
        let created = events::publish_step(&mut state, catalog, 1, CASTER, start_step).unwrap();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: Some(created),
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
                kind: StackKind::Spell,
                source: Some(stack_source),
                program: ProgramRef {
                    card: SPELL.into(),
                    ability: Some(SPELL_ABILITY.into()),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        (state, entry, created)
    }

    fn advance_step(
        state: &mut State,
        catalog: &Catalog,
        number: u64,
        active: SeatId,
        step: Step,
    ) -> EventId {
        if state.scheduler.turn.number != number {
            state.scheduler.turn.number = number;
            state.scheduler.turn.active = active;
            events::emit(
                state,
                EventKind::Scheduler(SchedulerEvent::TurnBegan { active, number }),
            )
            .unwrap();
        }
        state.scheduler.turn.active = active;
        state.scheduler.turn.step = step;
        state.scheduler.step_occurrence += 1;
        if step == Step::Upkeep
            && catalog.schema_version() >= 5
            && state
                .rules_profile()
                .state_modes()
                .control_history
                .records_acquisition_timestamps()
        {
            let occurrence = state.scheduler.step_occurrence;
            state
                .begin_player_upkeep(active, number, occurrence)
                .unwrap();
        }
        events::publish_step(state, catalog, number, active, step).unwrap()
    }

    #[test]
    fn reanimation_end_step_clock_waits_for_the_actual_controller_boundary() {
        use crate::game::effects::delayed::{DelayBoundary, DelayedTrigger, DelayedTriggerId, prepare_cut};
        // This unit exercises boundary selection without executing the delayed body.
        let catalog = fixture_catalog(DelayedScheduleTiming::NextEndStep, vec![Operation::Draw { amount: 1 }]);
        let (mut state, entry, resolution) = setup_state(&catalog, Step::End);
        let cause = events::emit_caused(&mut state, resolution, EventKind::Scheduler(
            SchedulerEvent::ReanimationDepartureRegistered {
                stack: entry.id,
                resolution,
                path: InstructionPath::flat(0).unwrap(),
                controllers_next: true,
                exile_on_leave: false,
            },
        )).unwrap();
        let delay = DelayedTrigger::registered(&state, DelayedTriggerId(1), DelayClock::EndStep { turn: 1 },
            TriggerSpec { source: entry.object.source, controller: CASTER, card: SPELL.into(), ability: DELAYED_ABILITY.into() },
            cause, DelayedRegistration { repetition: DelayRepetition::Once, expires_turn: None,
                referred: vec![entry.object.source.unwrap()] }, true).unwrap();
        let current_end = DelayBoundary::actual(&state, resolution).unwrap();
        let cut = prepare_cut(&state, &[delay], current_end).unwrap();
        assert!(cut.fired.is_empty());
        let opponent_end = advance_step(&mut state, &catalog, 2, OPPONENT, Step::End);
        let cut = prepare_cut(&state, &cut.rows, DelayBoundary::actual(&state, opponent_end).unwrap()).unwrap();
        assert!(cut.fired.is_empty());
        let own_end = advance_step(&mut state, &catalog, 3, CASTER, Step::End);
        let cut = prepare_cut(&state, &cut.rows, DelayBoundary::actual(&state, own_end).unwrap()).unwrap();
        assert_eq!(cut.fired.len(), 1);
        assert!(cut.fired[0].proves_firing(&state, own_end, DelayClock::EndStep { turn: 3 }));
        let extra_end = advance_step(&mut state, &catalog, 4, CASTER, Step::End);
        let cut = prepare_cut(&state, &cut.rows, DelayBoundary::actual(&state, extra_end).unwrap()).unwrap();
        assert!(cut.fired.is_empty());
    }

    fn fired_events(state: &State) -> Vec<(SeatId, DelayClock, Option<EventId>, Option<EventId>)> {
        events::journal(state)
            .iter()
            .filter_map(|event| match &event.kind {
                EventKind::DelayedTriggerFired {
                    controller,
                    clock,
                    boundary,
                    ..
                } => Some((*controller, *clock, *boundary, event.cause)),
                _ => None,
            })
            .collect()
    }

    fn round_trip(state: &State, catalog: &Catalog) -> State {
        let saved = serde_json::to_vec(state).unwrap();
        let reopened: State = serde_json::from_slice(&saved).unwrap();
        reopened.events.validate().unwrap();
        reopened.events.validate_catalog(catalog).unwrap();
        reopened
    }

    #[test]
    fn own_upkeep_skips_foreign_and_missing_upkeeps_then_fires_once_after_restore() {
        use crate::game::artifacts::RecipientRef;
        let timing = DelayedScheduleTiming::NextOwnUpkeep;
        let catalog = fixture_catalog(timing, vec![Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller,
            price: ManaCost { generic: 2, colored: [0, 0, 1, 0, 0, 0] },
            then_body: vec![],
            else_body: vec![Operation::LoseOnUnpaidUpkeep],
        }]);
        let (mut state, entry, created) = setup_state(&catalog, Step::PrecombatMain);
        assert!(execute_schedule_delayed_trigger(
            &mut state, &catalog, &entry, timing, &DELAYED_ABILITY.into(), false, None,
        ).unwrap());
        advance_step(&mut state, &catalog, 2, OPPONENT, Step::Upkeep);
        advance_step(&mut state, &catalog, 3, CASTER, Step::Cleanup);
        assert!(fired_events(&state).is_empty());
        let mut state = round_trip(&state, &catalog);
        advance_step(&mut state, &catalog, 4, OPPONENT, Step::Upkeep);
        let due = advance_step(&mut state, &catalog, 5, CASTER, Step::Upkeep);
        assert_eq!(fired_events(&state), vec![(
            CASTER, DelayClock::Upkeep { turn: 5, active: CASTER }, Some(due), Some(created)
        )]);
        advance_step(&mut state, &catalog, 6, CASTER, Step::Upkeep);
        assert_eq!(fired_events(&state).len(), 1);
    }

    #[test]
    fn next_turn_upkeep_fires_once_on_turn_plus_one_for_any_active_seat() {
        let catalog = fixture_catalog(
            DelayedScheduleTiming::NextAnyUpkeep,
            vec![Operation::Draw { amount: 1 }],
        );
        let (mut state, entry, created) = setup_state(&catalog, Step::PrecombatMain);
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::NextAnyUpkeep,
                &DELAYED_ABILITY.into(),
                false,
                None,
            )
            .unwrap()
        );
        let mut state = round_trip(&state, &catalog);

        // Turn 1 end step must not fire an upkeep slowtrip.
        advance_step(&mut state, &catalog, 1, CASTER, Step::End);
        assert!(fired_events(&state).is_empty());

        // Turn 2 upkeep belongs to OPPONENT (a different seat) and must fire once.
        let turn2_upkeep = advance_step(&mut state, &catalog, 2, OPPONENT, Step::Upkeep);
        assert_eq!(
            fired_events(&state),
            vec![(
                CASTER,
                DelayClock::Upkeep {
                    turn: 2,
                    active: OPPONENT,
                },
                Some(turn2_upkeep),
                Some(created),
            )]
        );

        // Turn 2 cleanup and turn 3 upkeep must not fire again.
        advance_step(&mut state, &catalog, 2, OPPONENT, Step::Cleanup);
        advance_step(&mut state, &catalog, 3, CASTER, Step::Upkeep);
        assert_eq!(fired_events(&state).len(), 1);
        state.events.validate().unwrap();
        state.events.validate_catalog(&catalog).unwrap();
        events::validate_turn_occurrences(&state).unwrap();
    }

    #[test]
    fn next_turn_upkeep_missed_turn_expires_without_firing() {
        let catalog = fixture_catalog(
            DelayedScheduleTiming::NextAnyUpkeep,
            vec![Operation::Draw { amount: 1 }],
        );
        let (mut state, entry, _created) = setup_state(&catalog, Step::PrecombatMain);
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::NextAnyUpkeep,
                &DELAYED_ABILITY.into(),
                false,
                None,
            )
            .unwrap()
        );
        let mut state = round_trip(&state, &catalog);

        // Skip turn 2's upkeep; cleanup on turn 2 marks `expires_turn = Some(2)` expired.
        advance_step(&mut state, &catalog, 2, OPPONENT, Step::Cleanup);
        advance_step(&mut state, &catalog, 3, CASTER, Step::Upkeep);
        assert!(fired_events(&state).is_empty());
        state.events.validate().unwrap();
        state.events.validate_catalog(&catalog).unwrap();
        events::validate_turn_occurrences(&state).unwrap();
    }

    #[test]
    fn next_end_step_fires_once_and_defers_past_current_end_step() {
        let catalog = fixture_catalog(
            DelayedScheduleTiming::NextEndStep,
            vec![Operation::Draw { amount: 1 }],
        );
        // Case A: scheduled before Step::End fires once on the current turn's end step.
        let (mut state, entry, created) = setup_state(&catalog, Step::PrecombatMain);
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::NextEndStep,
                &DELAYED_ABILITY.into(),
                false,
                None,
            )
            .unwrap()
        );
        let mut state = round_trip(&state, &catalog);
        let end_1 = advance_step(&mut state, &catalog, 1, CASTER, Step::End);
        advance_step(&mut state, &catalog, 2, OPPONENT, Step::End);
        assert_eq!(
            fired_events(&state),
            vec![(
                CASTER,
                DelayClock::EndStep { turn: 1 },
                Some(end_1),
                Some(created),
            )]
        );
        state.events.validate().unwrap();
        state.events.validate_catalog(&catalog).unwrap();
        events::validate_turn_occurrences(&state).unwrap();

        // Case B: scheduled during Step::End defers to turn + 1's end step.
        let (mut state, entry, created) = setup_state(&catalog, Step::End);
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::NextEndStep,
                &DELAYED_ABILITY.into(),
                false,
                None,
            )
            .unwrap()
        );
        let mut state = round_trip(&state, &catalog);
        advance_step(&mut state, &catalog, 1, CASTER, Step::Cleanup);
        assert!(fired_events(&state).is_empty());
        let end_2 = advance_step(&mut state, &catalog, 2, OPPONENT, Step::End);
        advance_step(&mut state, &catalog, 3, CASTER, Step::End);
        assert_eq!(
            fired_events(&state),
            vec![(
                CASTER,
                DelayClock::EndStep { turn: 2 },
                Some(end_2),
                Some(created),
            )]
        );
        state.events.validate().unwrap();
        state.events.validate_catalog(&catalog).unwrap();
        events::validate_turn_occurrences(&state).unwrap();

        // Case C: scheduled during Step::End expires if turn + 1's end step is missed.
        let (mut state, entry, _created) = setup_state(&catalog, Step::End);
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::NextEndStep,
                &DELAYED_ABILITY.into(),
                false,
                None,
            )
            .unwrap()
        );
        let mut state = round_trip(&state, &catalog);
        advance_step(&mut state, &catalog, 2, OPPONENT, Step::Cleanup);
        advance_step(&mut state, &catalog, 3, CASTER, Step::End);
        assert!(fired_events(&state).is_empty());
        state.events.validate().unwrap();
        state.events.validate_catalog(&catalog).unwrap();
        events::validate_turn_occurrences(&state).unwrap();
    }

    #[test]
    fn end_of_combat_fires_once_and_defers_past_current_combat() {
        let catalog = fixture_catalog(
            DelayedScheduleTiming::EndOfCombat,
            vec![Operation::Draw { amount: 1 }],
        );
        // Case A: scheduled before Step::EndCombat fires once on the current turn's end of combat.
        let (mut state, entry, created) = setup_state(&catalog, Step::CombatDamage);
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::EndOfCombat,
                &DELAYED_ABILITY.into(),
                false,
                None,
            )
            .unwrap()
        );
        let mut state = round_trip(&state, &catalog);
        let eoc_1 = advance_step(&mut state, &catalog, 1, CASTER, Step::EndCombat);
        advance_step(&mut state, &catalog, 2, OPPONENT, Step::EndCombat);
        assert_eq!(
            fired_events(&state),
            vec![(
                CASTER,
                DelayClock::EndOfCombat { turn: 1 },
                Some(eoc_1),
                Some(created),
            )]
        );
        state.events.validate().unwrap();
        state.events.validate_catalog(&catalog).unwrap();
        events::validate_turn_occurrences(&state).unwrap();

        // Case B: scheduled during Step::EndCombat defers to turn + 1's end of combat.
        let (mut state, entry, created) = setup_state(&catalog, Step::EndCombat);
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::EndOfCombat,
                &DELAYED_ABILITY.into(),
                false,
                None,
            )
            .unwrap()
        );
        let mut state = round_trip(&state, &catalog);
        advance_step(&mut state, &catalog, 1, CASTER, Step::PostcombatMain);
        assert!(fired_events(&state).is_empty());
        let eoc_2 = advance_step(&mut state, &catalog, 2, OPPONENT, Step::EndCombat);
        advance_step(&mut state, &catalog, 3, CASTER, Step::EndCombat);
        assert_eq!(
            fired_events(&state),
            vec![(
                CASTER,
                DelayClock::EndOfCombat { turn: 2 },
                Some(eoc_2),
                Some(created),
            )]
        );
        state.events.validate().unwrap();
        state.events.validate_catalog(&catalog).unwrap();
        events::validate_turn_occurrences(&state).unwrap();

        // Case C: scheduled during Step::PostcombatMain expires if turn + 1's end of combat is missed.
        let (mut state, entry, _created) = setup_state(&catalog, Step::PostcombatMain);
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::EndOfCombat,
                &DELAYED_ABILITY.into(),
                false,
                None,
            )
            .unwrap()
        );
        let mut state = round_trip(&state, &catalog);
        advance_step(&mut state, &catalog, 2, OPPONENT, Step::End);
        advance_step(&mut state, &catalog, 3, CASTER, Step::EndCombat);
        assert!(fired_events(&state).is_empty());
        state.events.validate().unwrap();
        state.events.validate_catalog(&catalog).unwrap();
        events::validate_turn_occurrences(&state).unwrap();
    }

    #[test]
    fn rejects_invalid_inputs_and_missing_event_time() {
        let catalog = fixture_catalog(
            DelayedScheduleTiming::NextAnyUpkeep,
            vec![Operation::Draw { amount: 1 }],
        );
        let (mut state, mut entry, _created) = setup_state(&catalog, Step::PrecombatMain);
        assert!(resolve_clock_and_expiry(DelayedScheduleTiming::NextAnyUpkeep, 0, Step::Upkeep, CASTER).is_err());
        assert!(
            resolve_clock_and_expiry(DelayedScheduleTiming::NextEndStep, u64::MAX, Step::End, CASTER)
                .is_err()
        );

        // Missing companion ability, empty id, self-reference, and missing source binding.
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::NextAnyUpkeep,
                &"".into(),
                false,
                None,
            )
            .is_err()
        );
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::NextAnyUpkeep,
                &SPELL_ABILITY.into(),
                false,
                None,
            )
            .is_err()
        );
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::NextAnyUpkeep,
                &"missing:delayed".into(),
                false,
                None,
            )
            .is_err()
        );
        entry.object.source = None;
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::NextAnyUpkeep,
                &DELAYED_ABILITY.into(),
                true,
                None,
            )
            .is_err()
        );

        // Missing committed cause event.
        entry.action_announcement = None;
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::NextAnyUpkeep,
                &DELAYED_ABILITY.into(),
                false,
                None,
            )
            .is_err()
        );
    }

    fn setup_battlefield_pair(
        catalog: &Catalog,
        start_step: Step,
        controller_b: SeatId,
    ) -> (State, StackEntry, EventId, ObjectRef, ObjectRef) {
        let mut state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "fixture-delayed-fixed-obj".into(),
                seed: 29,
                first_player: CASTER,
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
                        definition: SPELL.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: SPELL.into(),
                        owner: controller_b,
                        controller: controller_b,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let a_id = state.objects_in(CASTER, Zone::Battlefield)[0];
        let obj_a = state.card(a_id).unwrap().reference();
        let b_id = state
            .objects_in(controller_b, Zone::Battlefield)
            .into_iter()
            .find(|&&id| id != a_id)
            .copied()
            .unwrap();
        let obj_b = state.card(b_id).unwrap().reference();
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = CASTER;
        state.scheduler.turn.step = Step::Opening;
        state.scheduler.step_occurrence = 0;
        events::emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::TurnBegan {
                active: CASTER,
                number: 1,
            }),
        )
        .unwrap();
        state.scheduler.turn.step = start_step;
        state.scheduler.step_occurrence = 1;
        let created = events::publish_step(&mut state, catalog, 1, CASTER, start_step).unwrap();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: Some(created),
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: TriggerContext::None,
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::TriggeredAbility,
                source: Some(obj_a),
                program: ProgramRef {
                    card: SPELL.into(),
                    ability: Some(SPELL_ABILITY.into()),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        (state, entry, created, obj_a, obj_b)
    }

    fn last_fired_event_id(state: &State) -> EventId {
        events::journal(state)
            .iter()
            .rev()
            .find(|row| matches!(row.kind, EventKind::DelayedTriggerFired { .. }))
            .expect("DelayedTriggerFired event")
            .id
    }

    fn delayed_resolution_entry(base: &StackEntry, fired_event: EventId) -> StackEntry {
        let mut resolved = base.clone();
        resolved.id = StackId(2);
        resolved.action_announcement = Some(fired_event);
        resolved.trigger_context = TriggerContext::Delayed { event: fired_event };
        resolved.object.program.ability = Some(DELAYED_ABILITY.into());
        resolved
    }

    #[test]
    fn delayed_source_bound_return_checks_the_original_source_at_end_step() {
        use crate::game::artifacts::recipient::OptionalControlled;
        use crate::game::artifacts::RecipientRef;
        let catalog = fixture_catalog(DelayedScheduleTiming::NextEndStep, vec![
            Operation::OptionalControlled {
                optional: OptionalControlled {
                    actor: RecipientRef::Controller,
                    body: vec![Operation::ApplyDelayedReferredObject {
                        action: DelayedFixedObjectAction::ReturnWhileSourcePresent,
                    }],
                },
            },
        ]);
        for removed in [false, true] {
            let (mut state, _, created, source, other) =
                setup_battlefield_pair(&catalog, Step::PrecombatMain, CASTER);
            let graveyard = state.move_object(other, Zone::Graveyard, None).unwrap();
            events::schedule_registered_trigger(
                &mut state, &catalog, DelayClock::EndStep { turn: 1 },
                TriggerSpec { source: Some(source), controller: CASTER,
                    card: SPELL.into(), ability: DELAYED_ABILITY.into() },
                created, DelayedRegistration {
                    repetition: DelayRepetition::Once, expires_turn: Some(2), referred: vec![graveyard],
                },
            ).unwrap();
            if removed {
                let exiled = state.move_object(source, Zone::Exile, None).unwrap();
                state.move_object(exiled, Zone::Battlefield, Some(CASTER)).unwrap();
            }
            advance_step(&mut state, &catalog, 1, CASTER, Step::End);
            assert_eq!(fired_events(&state).len(), usize::from(!removed));
        }
    }

    #[test]
    fn equipped_death_schedule_keeps_only_original_attached_creature_arrival() {
        let action = DelayedFixedObjectAction::ReturnDeathArrivalToOwnerBattlefield;
        let template = fixture_catalog(DelayedScheduleTiming::NextEndStep,
            vec![Operation::ApplyDelayedReferredObject { action }]);
        let mut equipment = template.card(SPELL).unwrap().clone();
        equipment.card_types = vec![CardType::Artifact];
        equipment.subtypes = vec!["equipment".into()];
        let victim_id = "b89ee410-cf41-4ed9-a16e-cc24f34918e8";
        let mut creature = equipment.clone();
        creature.id = victim_id.into();
        creature.card_types = vec![CardType::Creature];
        creature.subtypes = Vec::new();
        creature.power = Some(2);
        creature.toughness = Some(2);
        creature.abilities.truncate(1);
        creature.abilities[0].id = format!("{victim_id}:spell");
        let catalog = fixture_catalog_v6(vec![equipment, creature]).unwrap();
        let (mut state, mut entry, _, source, other_equipment) =
            setup_battlefield_pair(&catalog, Step::PrecombatMain, OPPONENT);
        let other = state.insert_card(FixtureCard {
            definition: victim_id.into(), owner: OPPONENT, controller: OPPONENT,
            zone: Zone::Battlefield, tapped: false, commander: false,
        }, crate::game::state::ObjectKind::Card).unwrap();
        state.attach_to_object(source, other).unwrap();
        entry.object.source = Some(source);
        let proposal = events::ZoneProposal::for_object(&state, other, Zone::Graveyard, None).unwrap();
        let events::ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
            &state, &catalog, vec![proposal], events::ZoneOptions::default(),
        ).unwrap() else { panic!("ordinary graveyard move must not suspend") };
        let arrival = events::commit_zone_change_with_demands(
            &mut state, &catalog, draft, std::collections::BTreeMap::from([(
                other, events::DepartureDemand { attachments: true, effective: true, ..Default::default() },
            )]),
        ).unwrap().remove(0);
        entry.trigger_context = TriggerContext::SubscribedZone { subject: other, event: arrival.event };
        entry.trigger_occurrence = Some(events::TriggerReceiptId {
            id: events::TriggerId(1), cause: arrival.event, discovery: None,
        });
        let binding = DelayedObjectBinding::EquippedCreatureDeathArrival;
        assert_eq!(resolve_delayed_object_binding(&state, &entry, binding), Some(arrival.object));
        entry.object.source = Some(other_equipment);
        assert_eq!(resolve_delayed_object_binding(&state, &entry, binding), None);
        entry.object.source = Some(source);
        let exiled = state.move_object(arrival.object, Zone::Exile, None).unwrap();
        state.move_object(exiled, Zone::Graveyard, None).unwrap();
        assert_eq!(resolve_delayed_object_binding(&state, &entry, binding), None);
    }

    #[test]
    fn delayed_death_return_seals_graveyard_incarnation_and_stale_reentry() {
        let action = DelayedFixedObjectAction::ReturnDeathArrivalToOwnerHand;
        let catalog = fixture_catalog(
            DelayedScheduleTiming::NextEndStep,
            vec![Operation::ApplyDelayedReferredObject { action }],
        );
        for stale in [false, true] {
            let (mut state, mut entry, _, source, _) =
                setup_battlefield_pair(&catalog, Step::PrecombatMain, OPPONENT);
            let move_to = |state: &mut State, object, zone| {
                let proposal = events::ZoneProposal::for_object(state, object, zone, None).unwrap();
                events::move_zone(state, &catalog, proposal).unwrap()
            };
            let death = move_to(&mut state, source, Zone::Graveyard);
            entry.trigger_context = TriggerContext::SubscribedZone { subject: source, event: death.event };
            entry.trigger_occurrence = Some(events::TriggerReceiptId {
                id: events::TriggerId(1), cause: death.event, discovery: None,
            });
            assert_eq!(resolve_delayed_object_binding(&state, &entry, DelayedObjectBinding::SourceDeathArrival), Some(death.object));
            assert!(execute_schedule_delayed_trigger(
                &mut state, &catalog, &entry, DelayedScheduleTiming::NextEndStep,
                &DELAYED_ABILITY.into(), false, Some(DelayedObjectBinding::SourceDeathArrival),
            ).unwrap());
            if stale {
                let exiled = move_to(&mut state, death.object, Zone::Exile);
                move_to(&mut state, exiled.object, Zone::Graveyard);
            }
            advance_step(&mut state, &catalog, 1, CASTER, Step::End);
            let fired = last_fired_event_id(&state);
            let mut frame = delayed_resolution_entry(&entry, fired);
            frame.trigger_occurrence = Some(events::TriggerReceiptId {
                id: events::TriggerId(2), cause: fired, discovery: None,
            });
            let proposals = super::super::movement_proposals(
                &state, &catalog, &frame, &Operation::ApplyDelayedReferredObject { action }, None,
            ).unwrap();
            if stale {
                assert!(proposals.is_empty());
            } else {
                assert_eq!(proposals.len(), 1);
                assert_eq!(proposals[0].object, death.object);
                assert_eq!(proposals[0].destination, Zone::Hand);
            }
        }
    }

    #[test]
    fn observed_death_returns_other_owned_card_and_ignores_stale_reentry() {
        let action = DelayedFixedObjectAction::ReturnDeathArrivalToOwnerHand;
        let catalog = fixture_catalog(
            DelayedScheduleTiming::NextEndStep,
            vec![Operation::ApplyDelayedReferredObject { action }],
        );
        for stale in [false, true] {
            let (mut state, mut entry, _, source, other) =
                setup_battlefield_pair(&catalog, Step::PrecombatMain, OPPONENT);
            let move_to = |state: &mut State, object, zone| {
                let proposal = events::ZoneProposal::for_object(state, object, zone, None).unwrap();
                events::move_zone(state, &catalog, proposal).unwrap()
            };
            let death = move_to(&mut state, other, Zone::Graveyard);
            entry.trigger_context = TriggerContext::SubscribedZone { subject: other, event: death.event };
            entry.trigger_occurrence = Some(events::TriggerReceiptId {
                id: events::TriggerId(1), cause: death.event, discovery: None,
            });
            assert_ne!(source, other);
            assert_eq!(resolve_delayed_object_binding(&state, &entry, DelayedObjectBinding::ObservedCreatureDeathArrival), Some(death.object));
            assert!(execute_schedule_delayed_trigger(
                &mut state, &catalog, &entry, DelayedScheduleTiming::NextEndStep,
                &DELAYED_ABILITY.into(), false, Some(DelayedObjectBinding::ObservedCreatureDeathArrival),
            ).unwrap());
            if stale {
                let exiled = move_to(&mut state, death.object, Zone::Exile);
                move_to(&mut state, exiled.object, Zone::Graveyard);
            }
            advance_step(&mut state, &catalog, 1, CASTER, Step::End);
            let fired = last_fired_event_id(&state);
            let mut frame = delayed_resolution_entry(&entry, fired);
            frame.trigger_occurrence = Some(events::TriggerReceiptId {
                id: events::TriggerId(2), cause: fired, discovery: None,
            });
            let proposals = super::super::movement_proposals(
                &state, &catalog, &frame, &Operation::ApplyDelayedReferredObject { action }, None,
            ).unwrap();
            if stale {
                assert!(proposals.is_empty());
            } else {
                assert_eq!(proposals.len(), 1);
                assert_eq!(proposals[0].object, death.object);
                assert_eq!(proposals[0].destination, Zone::Hand);
            }
        }
    }

    #[test]
    fn fixed_object_destroy_exile_sacrifice_return_and_phase_out_execute() {
        use crate::game::artifacts::recipient::RegenerationPolicy;
        let path = InstructionPath::flat(0).unwrap();

        // 1. Source destroy at EndOfCombat (Cinder Wall shape)
        let destroy_action = DelayedFixedObjectAction::Destroy {
            regeneration: RegenerationPolicy::Allowed,
        };
        let catalog = fixture_catalog(
            DelayedScheduleTiming::EndOfCombat,
            vec![Operation::ApplyDelayedReferredObject {
                action: destroy_action,
            }],
        );
        let (mut state, entry, _created, obj_a, _obj_b) =
            setup_battlefield_pair(&catalog, Step::CombatDamage, OPPONENT);
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::EndOfCombat,
                &DELAYED_ABILITY.into(),
                true,
                Some(DelayedObjectBinding::Source),
            )
            .unwrap()
        );
        let mut state = round_trip(&state, &catalog);
        advance_step(&mut state, &catalog, 1, CASTER, Step::EndCombat);
        let fired = last_fired_event_id(&state);
        let resolved = delayed_resolution_entry(&entry, fired);
        assert!(
            execute_delayed_referred_object_action(&mut state, &catalog, &resolved, destroy_action, &path)
                .unwrap()
        );
        assert!(state.object(obj_a).is_err());
        assert_eq!(state.objects_in(CASTER, Zone::Graveyard).len(), 1);

        // 2. EventDamagedPermanent destroy at EndOfCombat (Sosuke shape)
        let (mut state, mut entry, _created, obj_a, obj_b) =
            setup_battlefield_pair(&catalog, Step::CombatDamage, OPPONENT);
        let dmg_event = events::emit(
            &mut state,
            EventKind::Damage {
                source: events::DamageSource {
                    object: Some(obj_a),
                    controller: CASTER,
                    keywords: events::DamageKeywords::default(),
                    colors: events::SourceColors::default(),
                    protection_creature: None,
                },
                target: DamageTarget::Object(obj_b),
                attempted: 2,
                dealt: 2,
                combat: true,
                assigned_target: None,
                combat_source: None,
                affected: None,
                equipment: Vec::new(),
            },
        )
        .unwrap();
        entry.trigger_context = TriggerContext::Damage { event: dmg_event };
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::EndOfCombat,
                &DELAYED_ABILITY.into(),
                true,
                Some(DelayedObjectBinding::EventDamagedPermanent),
            )
            .unwrap()
        );
        advance_step(&mut state, &catalog, 1, CASTER, Step::EndCombat);
        let fired = last_fired_event_id(&state);
        let resolved = delayed_resolution_entry(&entry, fired);
        assert!(
            execute_delayed_referred_object_action(&mut state, &catalog, &resolved, destroy_action, &path)
                .unwrap()
        );
        assert!(state.object(obj_b).is_err());
        assert_eq!(state.objects_in(OPPONENT, Zone::Graveyard).len(), 1);

        // 3. EventBlockCounterpart bounce at EndOfCombat (Wall of Tears shape)
        let bounce_action = DelayedFixedObjectAction::ReturnToOwnerHand;
        let bounce_catalog = fixture_catalog(
            DelayedScheduleTiming::EndOfCombat,
            vec![Operation::ApplyDelayedReferredObject {
                action: bounce_action,
            }],
        );
        let (mut state, mut entry, created, obj_a, obj_b) =
            setup_battlefield_pair(&bounce_catalog, Step::DeclareBlockers, OPPONENT);
        let block_event = events::emit(
            &mut state,
            EventKind::Combat(CombatEvent::BlockingPairs {
                declaration: created,
                pairs: vec![crate::game::combat::DeclaredBlockPair {
                    attacker: obj_b,
                    blocker: obj_a,
                    attacker_facts: None,
                    blocker_facts: None,
                    equipment: Vec::new(),
                }],
            }),
        )
        .unwrap();
        entry.trigger_context = TriggerContext::BlockPair {
            event: block_event,
            pair: 0,
        };
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &bounce_catalog,
                &entry,
                DelayedScheduleTiming::EndOfCombat,
                &DELAYED_ABILITY.into(),
                true,
                Some(DelayedObjectBinding::EventBlockCounterpart),
            )
            .unwrap()
        );
        advance_step(&mut state, &bounce_catalog, 1, CASTER, Step::EndCombat);
        let fired = last_fired_event_id(&state);
        let resolved = delayed_resolution_entry(&entry, fired);
        assert!(
            execute_delayed_referred_object_action(
                &mut state,
                &bounce_catalog,
                &resolved,
                bounce_action,
                &path,
            )
            .unwrap()
        );
        assert!(state.object(obj_b).is_err());
        assert_eq!(state.objects_in(OPPONENT, Zone::Hand).len(), 1);

        // 4. Exile at NextEndStep
        let exile_action = DelayedFixedObjectAction::Exile;
        let exile_catalog = fixture_catalog(
            DelayedScheduleTiming::NextEndStep,
            vec![Operation::ApplyDelayedReferredObject {
                action: exile_action,
            }],
        );
        let (mut state, entry, _created, obj_a, _obj_b) =
            setup_battlefield_pair(&exile_catalog, Step::PrecombatMain, OPPONENT);
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &exile_catalog,
                &entry,
                DelayedScheduleTiming::NextEndStep,
                &DELAYED_ABILITY.into(),
                true,
                Some(DelayedObjectBinding::Source),
            )
            .unwrap()
        );
        advance_step(&mut state, &exile_catalog, 1, CASTER, Step::End);
        let fired = last_fired_event_id(&state);
        let resolved = delayed_resolution_entry(&entry, fired);
        assert!(
            execute_delayed_referred_object_action(&mut state, &exile_catalog, &resolved, exile_action, &path)
                .unwrap()
        );
        assert!(state.object(obj_a).is_err());
        assert_eq!(state.objects_in(CASTER, Zone::Exile).len(), 1);

        // 5. Sacrifice at NextEndStep (fizzles if control changed)
        let sac_action = DelayedFixedObjectAction::Sacrifice;
        let sac_catalog = fixture_catalog(
            DelayedScheduleTiming::NextEndStep,
            vec![Operation::ApplyDelayedReferredObject { action: sac_action }],
        );
        let (mut state, entry, _created, obj_a, _obj_b) =
            setup_battlefield_pair(&sac_catalog, Step::PrecombatMain, OPPONENT);
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &sac_catalog,
                &entry,
                DelayedScheduleTiming::NextEndStep,
                &DELAYED_ABILITY.into(),
                true,
                Some(DelayedObjectBinding::Source),
            )
            .unwrap()
        );
        advance_step(&mut state, &sac_catalog, 1, CASTER, Step::End);
        let fired = last_fired_event_id(&state);
        let resolved = delayed_resolution_entry(&entry, fired);
        assert!(
            execute_delayed_referred_object_action(&mut state, &sac_catalog, &resolved, sac_action, &path)
                .unwrap()
        );
        assert!(state.object(obj_a).is_err());
        assert_eq!(state.objects_in(CASTER, Zone::Graveyard).len(), 1);

        // 6. EventPermanentObject phase_out at EndOfCombat (Teferi's Veil shape)
        let phase_action = DelayedFixedObjectAction::PhaseOut;
        let phase_catalog = fixture_catalog(
            DelayedScheduleTiming::EndOfCombat,
            vec![Operation::ApplyDelayedReferredObject {
                action: phase_action,
            }],
        );
        let (mut state, mut entry, created, _obj_a, obj_b) =
            setup_battlefield_pair(&phase_catalog, Step::DeclareAttackers, CASTER);
        entry.trigger_context = TriggerContext::Attack {
            declaration: created,
            member: 0,
            attacker: obj_b,
            recipient: crate::game::combat::AttackRecipient::Player(OPPONENT),
        };
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &phase_catalog,
                &entry,
                DelayedScheduleTiming::EndOfCombat,
                &DELAYED_ABILITY.into(),
                false,
                Some(DelayedObjectBinding::EventPermanentObject),
            )
            .unwrap()
        );
        advance_step(&mut state, &phase_catalog, 1, CASTER, Step::EndCombat);
        let fired = last_fired_event_id(&state);
        let resolved = delayed_resolution_entry(&entry, fired);
        state.scheduler.stack.push(resolved.clone());
        assert!(
            execute_delayed_referred_object_action(&mut state, &phase_catalog, &resolved, phase_action, &path)
                .unwrap()
        );
        assert!(state.object(obj_b).unwrap().phased_out);
    }

    #[test]
    fn fixed_object_incarnation_mismatch_fizzles_and_malformed_inputs_reject() {
        use crate::game::artifacts::recipient::RegenerationPolicy;
        let path = InstructionPath::flat(0).unwrap();
        let destroy_action = DelayedFixedObjectAction::Destroy {
            regeneration: RegenerationPolicy::Allowed,
        };
        let catalog = fixture_catalog(
            DelayedScheduleTiming::EndOfCombat,
            vec![Operation::ApplyDelayedReferredObject {
                action: destroy_action,
            }],
        );
        let (mut state, mut entry, _created, obj_a, _obj_b) =
            setup_battlefield_pair(&catalog, Step::CombatDamage, OPPONENT);
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::EndOfCombat,
                &DELAYED_ABILITY.into(),
                true,
                Some(DelayedObjectBinding::Source),
            )
            .unwrap()
        );
        // Flicker the permanent: incarnation changes, so old ObjectRef is stale.
        let exiled = state.move_object(obj_a, Zone::Exile, None).unwrap();
        let blinked = state
            .move_object(exiled, Zone::Battlefield, Some(CASTER))
            .unwrap();
        assert_ne!(blinked, obj_a);

        advance_step(&mut state, &catalog, 1, CASTER, Step::EndCombat);
        let fired = last_fired_event_id(&state);
        let resolved = delayed_resolution_entry(&entry, fired);
        assert!(
            !execute_delayed_referred_object_action(&mut state, &catalog, &resolved, destroy_action, &path)
                .unwrap()
        );
        // New incarnation remains untouched on the battlefield.
        assert_eq!(state.object(blinked).unwrap().zone, Zone::Battlefield);

        // Non-delayed trigger context rejected.
        assert!(
            execute_delayed_referred_object_action(&mut state, &catalog, &entry, destroy_action, &path)
                .is_err()
        );

        // Empty referred list rejected.
        let empty_fired = events::emit(
            &mut state,
            EventKind::DelayedTriggerFired {
                trigger: crate::game::effects::delayed::DelayedTriggerId(99),
                controller: CASTER,
                clock: DelayClock::EndOfCombat { turn: 1 },
                boundary: None,
                referred: Vec::new(),
            },
        )
        .unwrap();
        let empty_resolved = delayed_resolution_entry(&entry, empty_fired);
        assert!(
            execute_delayed_referred_object_action(
                &mut state,
                &catalog,
                &empty_resolved,
                destroy_action,
                &path,
            )
            .is_err()
        );

        // Damage targeting a player does not schedule a phantom permanent binding.
        let player_dmg = events::emit(
            &mut state,
            EventKind::Damage {
                source: events::DamageSource {
                    object: Some(blinked),
                    controller: CASTER,
                    keywords: events::DamageKeywords::default(),
                    colors: events::SourceColors::default(),
                    protection_creature: None,
                },
                target: DamageTarget::Player(OPPONENT),
                attempted: 1,
                dealt: 1,
                combat: true,
                assigned_target: None,
                combat_source: None,
                affected: None,
                equipment: Vec::new(),
            },
        )
        .unwrap();
        entry.object.source = Some(blinked);
        entry.trigger_context = TriggerContext::Damage { event: player_dmg };
        assert!(
            !execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                DelayedScheduleTiming::EndOfCombat,
                &DELAYED_ABILITY.into(),
                true,
                Some(DelayedObjectBinding::EventDamagedPermanent),
            )
            .unwrap()
        );
    }

    fn make_cast_watcher_catalog(
        timing: DelayedScheduleTiming,
        copies: usize,
    ) -> Catalog {
        use crate::game::artifacts::instruction::{
            StackCopySource, StackCopyTargetMode,
        };
        use crate::game::artifacts::{RecipientRef, TargetRequirement};
        let pin = "1".repeat(64);
        let watcher = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: SPELL.into(),
            name: "Fixture Cast Watcher".into(),
            card_types: vec![CardType::Sorcery],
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
                generic: 0,
                colored: [0, 0, 0, 1, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                AbilityDefinition {
                    id: SPELL_ABILITY.into(),
                    kind: AbilityKind::Spell,
                    targets: vec![],
                    instructions: vec![Operation::ScheduleDelayedTrigger {
                        timing,
                        ability_id: DELAYED_ABILITY.into(),
                        bind_source: false,
                        object_binding: None,
                    }],
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
                AbilityDefinition {
                    id: DELAYED_ABILITY.into(),
                    kind: AbilityKind::Triggered {
                        event: TriggerEvent::DelayedBoundary,
                    },
                    targets: vec![],
                    instructions: if timing == DelayedScheduleTiming::SameTurnCreatureCasts {
                        vec![Operation::Draw { amount: 1 }]
                    } else {
                        vec![Operation::CopyStackItem {
                            source: StackCopySource::EventSpellCopySource,
                            target_mode: StackCopyTargetMode::Retarget,
                        }; copies]
                    },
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
        };
        let bolt = |id: &str, name: &str, types: Vec<CardType>, subtypes: Vec<String>, generic: u32| {
            let is_creature = types.contains(&CardType::Creature);
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                snow: false,
                world: false,
                id: id.into(),
                name: name.into(),
                card_types: types,
                legendary: false,
                basic: false,
                token: false,
                subtypes,
                power: is_creature.then_some(2),
                toughness: is_creature.then_some(2),
                keywords: vec![],
                colors: vec![ManaColor::Red],
                color_identity: vec![ManaColor::Red],
                mana_cost: Some(ManaCost {
                    generic: generic.try_into().unwrap(),
                    colored: [0, 0, 0, 1, 0, 0],
                }),
                aura_enchant: None,
                abilities: vec![AbilityDefinition {
                    id: format!("{id}:spell"),
                    kind: AbilityKind::Spell,
                    targets: if is_creature {
                        vec![]
                    } else {
                        vec![TargetRequirement::Player]
                    },
                    instructions: if is_creature {
                        vec![]
                    } else {
                        vec![Operation::DrawFor {
                            amount: 1,
                            recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                        }]
                    },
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
                    card_program_fingerprint: pin.clone(),
                    commander_legal: true,
                },
                saga_final_chapter: None,
            }
        };
        fixture_catalog_v6(vec![
            watcher,
            bolt(
                "20000000-0000-0000-0000-000000000002",
                "Fixture Bolt MV4",
                vec![CardType::Instant],
                vec![],
                3,
            ),
            bolt(
                "20000000-0000-0000-0000-000000000003",
                "Fixture Blast MV5",
                vec![CardType::Sorcery],
                vec![],
                4,
            ),
            bolt(
                "20000000-0000-0000-0000-000000000004",
                "Fixture Lesson",
                vec![CardType::Sorcery],
                vec!["Lesson".into()],
                1,
            ),
            bolt(
                "20000000-0000-0000-0000-000000000005",
                "Fixture Creature Spell",
                vec![CardType::Creature],
                vec![],
                1,
            ),
        ])
        .unwrap()
    }

    fn cast_fixture_spell(
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        card_id: &str,
        targets: Vec<crate::game::wire::Target>,
    ) -> (ObjectRef, EventId) {
        let hand_id = *state
            .objects_in(seat, Zone::Hand)
            .iter()
            .find(|&&id| state.card(id).is_some_and(|c| c.definition == card_id))
            .expect("fixture card in hand");
        let hand_ref = state.card(hand_id).unwrap().reference();
        let stack_ref = state.move_object(hand_ref, Zone::Stack, Some(seat)).unwrap();
        let event = events::publish_action_event(
            state,
            catalog,
            EventKind::SpellCast {
                seat,
                source: stack_ref,
                origin: Zone::Hand,
                ability: format!("{card_id}:spell"),
                targets: targets.clone(),
                spent: [0; 6],
                spent_sources: Vec::new(),
                kicker_paid: false,
                warped: false,
                evoked: false,
                offering: None,
                announced_x: None,
                addons: Vec::new(),
                default_destination: None,
                facts: None,
            },
        )
        .unwrap();
        let stack_id = StackId(state.scheduler.stack.len() as u64 + 10);
        state.scheduler.stack.push(StackEntry {
            id: stack_id,
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: Some(event),
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: TriggerContext::None,
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: seat,
                kind: StackKind::Spell,
                source: Some(stack_ref),
                program: ProgramRef {
                    card: card_id.into(),
                    ability: Some(format!("{card_id}:spell")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        });
        (stack_ref, event)
    }

    #[test]
    fn repeating_creature_cast_trigger_keeps_exact_occurrences_through_restore_and_cleanup() {
        const BOLT: &str = "20000000-0000-0000-0000-000000000002";
        const CREATURE: &str = "20000000-0000-0000-0000-000000000005";
        let timing = DelayedScheduleTiming::SameTurnCreatureCasts;
        let catalog = make_cast_watcher_catalog(timing, 0);
        let (mut state, entry, _) = setup_state_with_hand(&catalog, Step::PrecombatMain, &[
            (CREATURE, CASTER), (CREATURE, CASTER), (CREATURE, CASTER),
            (CREATURE, OPPONENT), (BOLT, CASTER),
        ]);
        assert!(execute_schedule_delayed_trigger(&mut state, &catalog, &entry, timing,
            &DELAYED_ABILITY.into(), false, None).unwrap());
        cast_fixture_spell(&mut state, &catalog, OPPONENT, CREATURE, vec![]);
        cast_fixture_spell(&mut state, &catalog, CASTER, BOLT,
            vec![crate::game::wire::Target::Player { seat: OPPONENT }]);
        assert!(fired_events(&state).is_empty());
        let (first, first_event) = cast_fixture_spell(&mut state, &catalog, CASTER, CREATURE, vec![]);
        let mut state = round_trip(&state, &catalog);
        advance_step(&mut state, &catalog, 1, CASTER, Step::Cleanup);
        let (second, second_event) = cast_fixture_spell(&mut state, &catalog, CASTER, CREATURE, vec![]);
        advance_step(&mut state, &catalog, 2, OPPONENT, Step::PrecombatMain);
        cast_fixture_spell(&mut state, &catalog, CASTER, CREATURE, vec![]);
        let fired = events::journal(&state).iter().filter_map(|row| match &row.kind {
            EventKind::DelayedTriggerFired { controller, boundary: Some(boundary), referred, .. }
                if *controller == CASTER => Some((*boundary, referred.clone())),
            _ => None,
        }).collect::<Vec<_>>();
        assert_eq!(fired, [(first_event, vec![first]), (second_event, vec![second])]);
        let state = round_trip(&state, &catalog);
        events::validate_turn_occurrences(&state).unwrap();
    }

    #[test]
    fn prepared_inset_schedules_its_same_face_companion_after_paid_cast_and_restore() {
        use crate::game::Game;
        use crate::game::artifacts::{CardFaceDefinition, CardLayout, EntryRule, fixture_ability};
        use crate::game::artifacts::instruction::NextCastSpellScope;
        use crate::game::wire::{Action, ChoiceInput, ChoiceValue, Command, Selection, Target, Viewer};
        use std::sync::Arc;

        const BOLT: &str = "20000000-0000-0000-0000-000000000002";
        let timing = DelayedScheduleTiming::SameTurnNextSpellCast {
            scope: NextCastSpellScope::InstantOrSorcery, maximum_mana_value: None,
        };
        let templates = make_cast_watcher_catalog(timing, 1);
        let mut carrier = templates.card(SPELL).unwrap().clone();
        let mut inset_programs = std::mem::take(&mut carrier.abilities);
        let inset = format!("{SPELL}:spell:Inset");
        let delayed = format!("{inset}:delayed:0");
        inset_programs[0].id = inset.clone();
        inset_programs[1].id = delayed.clone();
        let Operation::ScheduleDelayedTrigger { ability_id, .. } = &mut inset_programs[0].instructions[0]
            else { unreachable!() };
        ability_id.clone_from(&delayed);
        carrier.layout = CardLayout::Prepare;
        carrier.card_types = vec![CardType::Creature];
        carrier.power = Some(2);
        carrier.toughness = Some(2);
        carrier.abilities = vec![
            fixture_ability(format!("{SPELL}:spell:front"), AbilityKind::Spell, vec![], vec![]),
            fixture_ability(format!("{SPELL}:entry:prepared"),
                AbilityKind::Entry { rule: EntryRule::EntersPrepared }, vec![], vec![]),
        ];
        carrier.secondary_face = Some(CardFaceDefinition {
            face_id: "Inset".into(), name: "Fixture inset".into(), card_types: vec![CardType::Sorcery],
            legendary: false, basic: false, snow: false, world: false, subtypes: vec![], power: None,
            toughness: None, loyalty: None, defense: None, keywords: vec![], colors: vec![ManaColor::Red],
            mana_cost: carrier.mana_cost, aura_enchant: None, saga_final_chapter: None, abilities: inset_programs,
        });
        let mut wrong = carrier.clone();
        wrong.secondary_face.as_mut().unwrap().abilities[1].instructions.clear();
        assert!(wrong.paid_prepared_inset().is_none());
        let bolt = templates.card(BOLT).unwrap().clone();
        let bolt_mana = u32::from(bolt.mana_cost.unwrap().generic) + 1;
        let catalog = Arc::new(fixture_catalog_v6(vec![carrier, bolt]).unwrap());
        let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
            game_id: "prepared-delayed-copy".into(), seed: 7, first_player: CASTER, config: GameConfig::default(),
            players: ["A", "B"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![
                FixtureCard { definition: SPELL.into(), owner: CASTER, controller: CASTER,
                    zone: Zone::Battlefield, tapped: false, commander: false },
                FixtureCard { definition: BOLT.into(), owner: CASTER, controller: CASTER,
                    zone: Zone::Hand, tapped: false, commander: false },
            ],
        }).unwrap();
        let carrier = game.trusted_state().battlefield().next().unwrap().reference();
        game.state.commit_prepared(&catalog, carrier).unwrap();
        game.state.add_mana(CASTER, [0, 0, 0, bolt_mana + 1, 0, 0]).unwrap();
        let command = |game: &Game, actor, accept: &dyn Fn(&Action) -> bool, choices| {
            let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
            let offer = decision.offers.iter().find(|offer| accept(&offer.action)).unwrap();
            Command { pilot: actor, decision_id: decision.id, expected_revision: decision.revision,
                offer_id: offer.id, selection: Selection { choices } }
        };
        let cast = command(&game, CASTER, &|action| matches!(action, Action::Cast { source, ability }
            if *source == carrier && ability == &inset), vec![]);
        game.submit(&cast).unwrap();
        for seat in [CASTER, OPPONENT] {
            let pass = command(&game, seat, &|action| *action == Action::Pass, vec![]);
            game.submit(&pass).unwrap();
        }
        let mut restored = Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
        let original = restored.trusted_state().object(carrier).unwrap();
        assert_eq!(original.zone, Zone::Battlefield);
        assert!(!original.is_prepared());
        let next = command(&restored, CASTER, &|action| matches!(action, Action::Cast { ability, .. }
            if ability == &format!("{BOLT}:spell")), vec![ChoiceInput {
                slot: "target_0".into(), values: vec![ChoiceValue::Target { target: Target::Player { seat: OPPONENT } }],
            }]);
        let fired = restored.submit(&next).unwrap().events;
        assert_eq!(fired.iter().filter(|row| matches!(row.kind,
            EventKind::DelayedTriggerFired { controller: CASTER, .. })).count(), 1);
        let replay = Game::restore(catalog, restored.snapshot()).unwrap();
        assert!(crate::game::scheduler::stack(replay.trusted_state()).iter()
            .any(|entry| entry.object.program.ability.as_deref() == Some(delayed.as_str())));
    }

    #[test]
    fn same_turn_cast_watcher_filters_scope_mv_expires_and_round_trips() {
        use crate::game::artifacts::instruction::NextCastSpellScope;
        use crate::game::wire::Target;

        const BOLT_MV4: &str = "20000000-0000-0000-0000-000000000002";
        const BLAST_MV5: &str = "20000000-0000-0000-0000-000000000003";
        const CREATURE: &str = "20000000-0000-0000-0000-000000000005";

        let timing = DelayedScheduleTiming::SameTurnNextSpellCast {
            scope: NextCastSpellScope::InstantOrSorcery,
            maximum_mana_value: Some(4),
        };
        let catalog = make_cast_watcher_catalog(timing, 1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-cast-watcher".into(),
                seed: 7,
                first_player: CASTER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                ],
                cards: vec![
                    FixtureCard { definition: SPELL.into(), owner: CASTER, controller: CASTER, zone: Zone::Hand, tapped: false, commander: false },
                    FixtureCard { definition: CREATURE.into(), owner: CASTER, controller: CASTER, zone: Zone::Hand, tapped: false, commander: false },
                    FixtureCard { definition: BLAST_MV5.into(), owner: CASTER, controller: CASTER, zone: Zone::Hand, tapped: false, commander: false },
                    FixtureCard { definition: BOLT_MV4.into(), owner: CASTER, controller: CASTER, zone: Zone::Hand, tapped: false, commander: false },
                    FixtureCard { definition: BOLT_MV4.into(), owner: OPPONENT, controller: OPPONENT, zone: Zone::Hand, tapped: false, commander: false },
                ],
            },
        )
        .unwrap();
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = CASTER;
        state.scheduler.turn.step = Step::Opening;
        state.scheduler.step_occurrence = 0;
        events::emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::TurnBegan { active: CASTER, number: 1 }),
        )
        .unwrap();
        state.scheduler.turn.step = Step::PrecombatMain;
        state.scheduler.step_occurrence = 1;
        let created = events::publish_step(&mut state, &catalog, 1, CASTER, Step::PrecombatMain).unwrap();
        let (_, entry_src) = (
            state.objects_in(CASTER, Zone::Hand)[0],
            state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference(),
        );
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: Some(created),
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: TriggerContext::None,
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(entry_src),
                program: ProgramRef { card: SPELL.into(), ability: Some(SPELL_ABILITY.into()) },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        assert!(
            execute_schedule_delayed_trigger(
                &mut state,
                &catalog,
                &entry,
                timing,
                &DELAYED_ABILITY.into(),
                false,
                None,
            )
            .unwrap()
        );
        let mut state = round_trip(&state, &catalog);

        // Creature, opponent instant, and MV5 sorcery do not fire the watcher.
        cast_fixture_spell(&mut state, &catalog, CASTER, CREATURE, vec![]);
        cast_fixture_spell(&mut state, &catalog, OPPONENT, BOLT_MV4, vec![Target::Player { seat: CASTER }]);
        cast_fixture_spell(&mut state, &catalog, CASTER, BLAST_MV5, vec![Target::Player { seat: OPPONENT }]);
        assert!(fired_events(&state).is_empty());

        // Matching MV4 instant fires exactly once and references the cast spell.
        let (bolt_ref, bolt_event) = cast_fixture_spell(
            &mut state,
            &catalog,
            CASTER,
            BOLT_MV4,
            vec![Target::Player { seat: OPPONENT }],
        );
        let fired = events::journal(&state)
            .iter()
            .filter_map(|row| match &row.kind {
                EventKind::DelayedTriggerFired { controller, boundary, referred, clock, .. } => {
                    Some((*controller, *boundary, referred.clone(), *clock))
                }
                _ => None,
            })
            .collect::<Vec<_>>();
        assert_eq!(fired.len(), 1);
        assert_eq!(fired[0].0, CASTER);
        assert_eq!(fired[0].1, Some(bolt_event));
        assert_eq!(fired[0].2, vec![bolt_ref]);
        let state = round_trip(&state, &catalog);
        state.events.validate().unwrap();
        state.events.validate_catalog(&catalog).unwrap();
        events::validate_turn_occurrences(&state).unwrap();

        // Watcher expires cleanly at cleanup if no matching spell was cast.
        let mut exp_state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-cast-watcher-expire".into(),
                seed: 9,
                first_player: CASTER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                ],
                cards: vec![
                    FixtureCard { definition: SPELL.into(), owner: CASTER, controller: CASTER, zone: Zone::Hand, tapped: false, commander: false },
                    FixtureCard { definition: BOLT_MV4.into(), owner: CASTER, controller: CASTER, zone: Zone::Hand, tapped: false, commander: false },
                ],
            },
        )
        .unwrap();
        events::enable_event_time(&mut exp_state).unwrap();
        exp_state.scheduler.turn.number = 1;
        exp_state.scheduler.turn.active = CASTER;
        exp_state.scheduler.turn.step = Step::Opening;
        exp_state.scheduler.step_occurrence = 0;
        events::emit(
            &mut exp_state,
            EventKind::Scheduler(SchedulerEvent::TurnBegan { active: CASTER, number: 1 }),
        )
        .unwrap();
        exp_state.scheduler.turn.step = Step::PrecombatMain;
        exp_state.scheduler.step_occurrence = 1;
        let created2 = events::publish_step(&mut exp_state, &catalog, 1, CASTER, Step::PrecombatMain).unwrap();
        let mut exp_entry = entry.clone();
        exp_entry.action_announcement = Some(created2);
        exp_entry.object.source = Some(exp_state.card(exp_state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference());
        execute_schedule_delayed_trigger(
            &mut exp_state,
            &catalog,
            &exp_entry,
            timing,
            &DELAYED_ABILITY.into(),
            false,
            None,
        )
        .unwrap();
        advance_step(&mut exp_state, &catalog, 1, CASTER, Step::Cleanup);
        advance_step(&mut exp_state, &catalog, 2, OPPONENT, Step::PrecombatMain);
        cast_fixture_spell(&mut exp_state, &catalog, CASTER, BOLT_MV4, vec![Target::Player { seat: OPPONENT }]);
        assert!(fired_events(&exp_state).is_empty());
        let _ = round_trip(&exp_state, &catalog);
    }

    #[test]
    fn lesson_and_any_scopes_and_copy_retarget_choice_api() {
        use crate::game::artifacts::instruction::NextCastSpellScope;
        use crate::game::effects::copy_retarget::CopyRetargetRequest;
        use crate::game::scheduler::types::AfterChecks;
        use crate::game::scheduler::{DriveOutcome, PendingKind, Work, drive_budgeted};
        use crate::game::wire::{ChoiceInput, ChoiceValue, Selection, Target};

        const LESSON: &str = "20000000-0000-0000-0000-000000000004";
        const BOLT_MV4: &str = "20000000-0000-0000-0000-000000000002";

        let timing = DelayedScheduleTiming::SameTurnNextSpellCast {
            scope: NextCastSpellScope::Lesson,
            maximum_mana_value: None,
        };
        let catalog = make_cast_watcher_catalog(timing, 2);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-lesson-retarget".into(),
                seed: 13,
                first_player: CASTER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                ],
                cards: vec![
                    FixtureCard { definition: SPELL.into(), owner: CASTER, controller: CASTER, zone: Zone::Hand, tapped: false, commander: false },
                    FixtureCard { definition: BOLT_MV4.into(), owner: CASTER, controller: CASTER, zone: Zone::Hand, tapped: false, commander: false },
                    FixtureCard { definition: LESSON.into(), owner: CASTER, controller: CASTER, zone: Zone::Hand, tapped: false, commander: false },
                ],
            },
        )
        .unwrap();
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = CASTER;
        state.scheduler.turn.step = Step::Opening;
        state.scheduler.step_occurrence = 0;
        events::emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::TurnBegan { active: CASTER, number: 1 }),
        )
        .unwrap();
        state.scheduler.turn.step = Step::PrecombatMain;
        state.scheduler.step_occurrence = 1;
        let created = events::publish_step(&mut state, &catalog, 1, CASTER, Step::PrecombatMain).unwrap();
        let watcher_src = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: Some(created),
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: TriggerContext::None,
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(watcher_src),
                program: ProgramRef { card: SPELL.into(), ability: Some(SPELL_ABILITY.into()) },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        execute_schedule_delayed_trigger(
            &mut state,
            &catalog,
            &entry,
            timing,
            &DELAYED_ABILITY.into(),
            false,
            None,
        )
        .unwrap();

        // Non-Lesson instant does not match Lesson scope.
        cast_fixture_spell(&mut state, &catalog, CASTER, BOLT_MV4, vec![Target::Player { seat: OPPONENT }]);
        assert!(fired_events(&state).is_empty());

        // Lesson sorcery matches Lesson scope.
        cast_fixture_spell(&mut state, &catalog, CASTER, LESSON, vec![Target::Player { seat: OPPONENT }]);
        assert_eq!(fired_events(&state).len(), 1);
        let original_id = state.scheduler.stack.last().unwrap().id;
        let fired = last_fired_event_id(&state);
        let mut missing_parent = state.clone();
        // The cast fixture installed the two spells directly. Continue allocating
        // after their IDs when the scheduler places the actual fired trigger.
        state.scheduler.next_stack = original_id.0;
        let mut guard = 0;
        let (placement, _) = drive_budgeted(
            &catalog, &mut state,
            Work::PlaceWaiting { resume: AfterChecks::Priority { anchor: CASTER }, recheck: false },
            2, &mut guard,
        ).unwrap();
        assert!(matches!(placement, DriveOutcome::Suspended(Work::PlaceWaiting { .. })));
        let (prompt, _) = drive_budgeted(&catalog, &mut state, Work::Resolve, 1, &mut guard).unwrap();
        assert!(matches!(prompt, DriveOutcome::Suspended(Work::Issue(CASTER, PendingKind::Effect(_)))));
        let resolving = scheduler::stack(&state).last().unwrap().clone();
        assert_eq!(resolving.object.kind, StackKind::TriggeredAbility);
        assert_eq!(resolving.trigger_context, TriggerContext::Delayed { event: fired });
        assert!(resolving.targets_checked);

        // Prepare the optional retarget prompt, verify round-trip, and reject an unknown slot.
        let req = CopyRetargetRequest::prepare(&state, &catalog, &resolving, original_id)
            .unwrap()
            .expect("targeted Lesson should open retarget prompt");
        let slots = req.slots(&state, &catalog, &resolving).unwrap();
        assert_eq!(slots.len(), 1);
        assert_eq!(slots[0].id, "copy_target_0");
        assert_eq!(slots[0].min, 0);
        assert_eq!(slots[0].max, 1);
        assert!(slots[0].options.contains(&ChoiceValue::Target { target: Target::Player { seat: CASTER } }));
        assert!(slots[0].options.contains(&ChoiceValue::Target { target: Target::Player { seat: OPPONENT } }));

        let req_json = serde_json::to_string(&req).unwrap();
        let req_reopened: CopyRetargetRequest = serde_json::from_str(&req_json).unwrap();
        assert_eq!(req_reopened, req);

        assert!(
            req.clone()
                .resume(&mut state, &catalog, &resolving, &Selection {
                    choices: vec![ChoiceInput { slot: "unknown_copy_slot".into(), values: vec![] }],
                }, CASTER)
                .is_err()
        );

        let retargeted = Selection {
            choices: vec![ChoiceInput {
                slot: "copy_target_0".into(),
                values: vec![ChoiceValue::Target { target: Target::Player { seat: CASTER } }],
            }],
        };
        let before = missing_parent.clone();
        assert!(req.clone().resume(&mut missing_parent, &catalog, &resolving, &retargeted, CASTER).is_err());
        assert_eq!(missing_parent, before);

        assert!(req_reopened.resume(&mut state, &catalog, &resolving, &retargeted, CASTER).unwrap());
        let [_, orig_entry, copy_entry, live_parent] = scheduler::stack(&state) else {
            panic!("the copy must wait immediately beneath the resolving parent");
        };
        assert_eq!(live_parent, &resolving);
        assert!(copy_entry.is_copy);
        assert_eq!(copy_entry.object.targets, vec![Target::Player { seat: CASTER }]);
        assert_eq!(orig_entry.id, original_id);
        assert_eq!(orig_entry.object.targets, vec![Target::Player { seat: OPPONENT }]);
    }

    #[test]
    fn any_scope_matches_creature_spell() {
        use crate::game::artifacts::instruction::NextCastSpellScope;

        const CREATURE: &str = "20000000-0000-0000-0000-000000000005";

        let timing = DelayedScheduleTiming::SameTurnNextSpellCast {
            scope: NextCastSpellScope::Any,
            maximum_mana_value: None,
        };
        let catalog = make_cast_watcher_catalog(timing, 1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-any-scope".into(),
                seed: 17,
                first_player: CASTER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                ],
                cards: vec![
                    FixtureCard { definition: SPELL.into(), owner: CASTER, controller: CASTER, zone: Zone::Hand, tapped: false, commander: false },
                    FixtureCard { definition: CREATURE.into(), owner: CASTER, controller: CASTER, zone: Zone::Hand, tapped: false, commander: false },
                ],
            },
        )
        .unwrap();
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = CASTER;
        state.scheduler.turn.step = Step::Opening;
        state.scheduler.step_occurrence = 0;
        events::emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::TurnBegan { active: CASTER, number: 1 }),
        )
        .unwrap();
        state.scheduler.turn.step = Step::PrecombatMain;
        state.scheduler.step_occurrence = 1;
        let created = events::publish_step(&mut state, &catalog, 1, CASTER, Step::PrecombatMain).unwrap();
        let watcher_src = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: Some(created),
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: TriggerContext::None,
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(watcher_src),
                program: ProgramRef { card: SPELL.into(), ability: Some(SPELL_ABILITY.into()) },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        execute_schedule_delayed_trigger(
            &mut state,
            &catalog,
            &entry,
            timing,
            &DELAYED_ABILITY.into(),
            false,
            None,
        )
        .unwrap();
        let (creature_ref, creature_event) =
            cast_fixture_spell(&mut state, &catalog, CASTER, CREATURE, vec![]);
        let fired = events::journal(&state)
            .iter()
            .filter_map(|row| match &row.kind {
                EventKind::DelayedTriggerFired { boundary, referred, .. } => {
                    Some((*boundary, referred.clone()))
                }
                _ => None,
            })
            .collect::<Vec<_>>();
        assert_eq!(fired, vec![(Some(creature_event), vec![creature_ref])]);
        let _ = round_trip(&state, &catalog);
    }
}
