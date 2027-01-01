//! Bind authored zone-result operands without another zone mutation path.

mod graveyard_exile_results;
mod mixed_exile;

pub(super) use graveyard_exile_results::{
    admits_graveyard_exile_copies, clue_after_graveyard_exile, is_graveyard_clue_trigger,
    life_after_graveyard_exile, selected_graveyard_exiles,
};

use super::{effect_error, invalid_state};
use crate::game::artifacts::instruction_path::{
    EffectCondition, InstructionBranch, InstructionPath,
};
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use crate::game::artifacts::{
    CardType, Catalog, ObjectPredicate, Operation, RecipientRef, TargetRequirement,
};
use crate::game::combat::protection::{ProtectionSource, protected_from};
use crate::game::events::{self, DepartureDemand, QuantityDemand, ZoneArrival, ZoneProposal};
use crate::game::layers::{
    MatchContext, current_characteristics, matches as matches_predicate, printed_mana_value,
};
use crate::game::scheduler::StackEntry;
use crate::game::state::{
    AttachmentTarget, ExileDesignationKind, ExileLinkLifetime, LibraryPosition, ObjectRef, SeatId,
    State, Zone,
};
use crate::game::wire::{Error, Target};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

/// The admissible follower of this ordinary zone operation identifies the
/// exact proposal whose pre-move characteristics the event owner must retain.
pub(super) fn departure_demands(
    catalog: &Catalog,
    entry: &StackEntry,
    path: Option<&InstructionPath>,
) -> Result<BTreeMap<ObjectRef, DepartureDemand>, Error> {
    let Some(path) = path else {
        return Ok(BTreeMap::new());
    };
    if let [child] = path.children()
        && child.branch == InstructionBranch::Sequence
        && child.slot == 0
        && let Some(next) = super::next_operation(catalog, entry)?
    {
        if is_creature_exile_body(next) || graveyard_creature_life_or_draw(next)
            || graveyard_creature_exile_token(next).is_some()
        {
            let Some(Target::Object { object }) = entry.object.targets.first() else {
                return Err(invalid_state("graveyard result lost its exact target"));
            };
            return Ok(BTreeMap::from([(*object, DepartureDemand::default())]));
        }
        if is_departed_name_search(next) {
            let Some(Target::Object { object }) = entry.object.targets.first() else {
                return Err(invalid_state("departed-name search lost its announced object"));
            };
            return Ok(BTreeMap::from([(*object, DepartureDemand {
                effective: true, ..DepartureDemand::default()
            })]));
        }
        if let Some((slot, check)) = return_to_hand_draw_condition(next) {
            let Some(Target::Object { object }) = entry.object.targets.get(usize::from(slot)) else {
                return Err(invalid_state("return result lost its announced object"));
            };
            let effective = matches!(check,
                crate::game::artifacts::instruction_path::ReturnToHandCheck::GraveyardCardSubtype { .. });
            return Ok(BTreeMap::from([(*object, DepartureDemand {
                effective,
                ..DepartureDemand::default()
            })]));
        }
        if let Some(slot) = prior_zone_permanent_condition_target(next) {
            let Some(Target::Object { object }) = entry.object.targets.get(usize::from(slot))
            else {
                return Err(invalid_state(
                    "prior-zone permanent result lost its exact target",
                ));
            };
            return Ok(BTreeMap::from([(*object, DepartureDemand::default())]));
        }
    }
    if entry.object.kind == crate::game::scheduler::StackKind::Spell && !entry.is_copy
        && let [child] = path.children()
        && child.branch == InstructionBranch::Else && child.slot == 0
        && path.root() == 0
        && let Some(ability) = super::resolution_ability(catalog, entry)?
        && ability.instructions.first().is_some_and(|op| super::admission::is_named_hand_cast_win(ability, op))
    {
        let source = entry.object.source.ok_or_else(|| invalid_state("named fallback has no stack source"))?;
        return Ok(BTreeMap::from([(source, DepartureDemand::default())]));
    }
    if !path.children().is_empty() {
        if matches!(super::path::operation_at(catalog, entry, path),
            Ok(Operation::ExileGraveyardGroupWithLife {
                outcome: crate::game::artifacts::instruction::GraveyardExileLife::GainTwoIfCreatureOtherwiseBoostSource,
            }))
        {
            let [Target::Object { object }] = entry.object.targets.as_slice() else {
                return Err(invalid_state("optional graveyard exile lost its exact target"));
            };
            return Ok(BTreeMap::from([(*object, DepartureDemand {
                effective: true, ..Default::default()
            })]));
        }
        return Ok(BTreeMap::new());
    }
    let Some(current) = super::current_instruction(catalog, entry)? else {
        return Ok(BTreeMap::new());
    };
    if matches!(current.operation, Operation::ExileGraveyardGroupWithLife { .. }
        | Operation::ExileGraveyardGroupForClue { .. }
        | Operation::ExileGraveyardGroupForCopies { .. }) {
        return entry.object.targets.iter().map(|target| {
            let Target::Object { object } = target else {
                return Err(invalid_state("graveyard exile life clause lost its declared object"));
            };
            Ok((*object, DepartureDemand { effective: true, ..Default::default() }))
        }).collect();
    }
    if entry.object.kind == crate::game::scheduler::StackKind::Spell && !entry.is_copy
        && current.body.get(path.root()..).is_some_and(super::has_terminal_source_move)
    {
        let source = entry.object.source.ok_or_else(|| invalid_state("terminal spell has no source"))?;
        return Ok(BTreeMap::from([(source, DepartureDemand::default())]));
    }
    if let Operation::ReturnElfCardAndGainPowerLife { target }
        | Operation::ExileCreatureAndLoseToughnessLifeWithoutHuman { target } = current.operation
    {
        let Some(Target::Object { object }) = entry.object.targets.get(usize::from(*target)) else {
            return Err(invalid_state("movement life result lacks the original object"));
        };
        return Ok(BTreeMap::from([(*object, DepartureDemand { effective: true, ..Default::default() })]));
    }
    let tail = current.body.get(path.root()..).unwrap_or_default();
    if matches!(tail, [Operation::DestructionBatch { .. },
        Operation::GainLifeFromDestroyTargetSubtype { .. } | Operation::DamageNonbasicDestroyTargetController { .. }]) {
        let Some(Target::Object { object }) = entry.object.targets.first() else {
            return Err(invalid_state("subtype life result lost its original destruction target"));
        };
        return Ok(BTreeMap::from([(*object, DepartureDemand { effective: true, ..Default::default() })]));
    }
    let Some((target, quantities)) = departure_demands_for_body(tail)
    else {
        return Ok(BTreeMap::new());
    };
    let Some(Target::Object { object }) = entry.object.targets.get(usize::from(target)) else {
        return Err(invalid_state("zone result demand has no announced object"));
    };
    Ok(BTreeMap::from([(
        *object,
        DepartureDemand {
            quantities,
            effective: matches!(tail, [_, Operation::ManifestForTargetController { .. }]),
            ..DepartureDemand::default()
        },
    )]))
}

/// Only a matching first movement may authorize the immediately following amount.
pub(super) fn graveyard_target_value_pair(first: &Operation, second: &Operation) -> bool {
    let amount = AmountExpr::Captured(BoundAmountRef::GraveyardTargetManaValue);
    match (first, second) {
        (Operation::ReturnToHand { target: 0 },
            Operation::GainLifeAmount { amount: value, recipient: RecipientRef::Controller }) => *value == amount,
        (Operation::ReanimateTargets { targets, tapped: false, entry_counter: None },
            Operation::GainLifeAmount { amount: value, recipient: RecipientRef::Controller }) =>
                targets.as_slice() == [0] && *value == amount,
        (Operation::Reanimate { target: 0, entry_counter: None }, Operation::LifeBatch { batch }) =>
            batch.amount == amount && batch.losers == RecipientRef::Controller
                && batch.gain == crate::game::artifacts::recipient::CompanionGain::None,
        (Operation::ReanimateTargets { targets, tapped: false, entry_counter: None }, Operation::LifeBatch { batch }) =>
            targets.as_slice() == [0] && batch.amount == amount && batch.losers == RecipientRef::Controller
                && batch.gain == crate::game::artifacts::recipient::CompanionGain::None,
        _ => false,
    }
}

fn departure_demands_for_body(body: &[Operation]) -> Option<(u8, Vec<QuantityDemand>)> {
    let (target, quantities) = match body {
        [first, second, ..] if graveyard_target_value_pair(first, second) =>
            (0, vec![QuantityDemand::GraveyardTargetManaValue]),
        [
            Operation::DestructionBatch { batch },
            Operation::ModifySourceDynamic {
                power: AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                    slot: 0, characteristic: crate::game::artifacts::quantity::PaidObjectCharacteristic::ManaValue,
                }),
                toughness: AmountExpr::Fixed(0), keywords,
            },
        ] if keywords.is_empty() && batch.recipients == (RecipientRef::AnnouncedTarget { slot: 0 }) => {
            (0, vec![QuantityDemand::DestroyedTargetManaValue])
        }
        [Operation::Exile { target: 0 }, Operation::ManifestForTargetController { dread: false }] =>
            (0, Vec::new()),
        [Operation::DestructionBatch { batch }, Operation::ManifestForTargetController { dread: true }]
            if batch.recipients == (RecipientRef::AnnouncedTarget { slot: 0 }) =>
                (0, Vec::new()),
        [Operation::Exile { target: 0 }, Operation::CreateToken {
            recipient: Some(RecipientRef::TargetOwner { slot: 0 }), ..
        }] => (0, Vec::new()),
        [Operation::Exile { target }, Operation::CreateTokenAmount {
            amount: AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                slot, characteristic: crate::game::artifacts::quantity::PaidObjectCharacteristic::ManaValue,
            }), recipient: None | Some(RecipientRef::Controller), ..
        }] if target == slot => (*slot, vec![QuantityDemand::DestroyedTargetManaValue]),
        [Operation::DestructionBatch { batch }, Operation::GainLifeAmount {
            recipient: RecipientRef::TargetController { slot },
            amount: AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                slot: amount_slot, characteristic: crate::game::artifacts::quantity::PaidObjectCharacteristic::ManaValue,
            }),
        }] if slot == amount_slot && batch.recipients == (RecipientRef::AnnouncedTarget { slot: *slot }) =>
            (*slot, vec![QuantityDemand::DestroyedTargetManaValue]),
        [
            Operation::DestructionBatch { batch },
            Operation::CreateTokenAmount {
                amount: AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                    slot, characteristic: crate::game::artifacts::quantity::PaidObjectCharacteristic::ManaValue,
                }),
                recipient: None | Some(RecipientRef::Controller), ..
            },
        ] if batch.recipients == (RecipientRef::AnnouncedTarget { slot: *slot }) => {
            (*slot, vec![QuantityDemand::DestroyedTargetManaValue])
        }
        [
            Operation::Exile { target }
            | Operation::Destroy { target }
            | Operation::MoveToOwnerLibrary { target, .. },
            Operation::GainLifeAmount {
                recipient: RecipientRef::TargetController { slot },
                amount:
                    AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
                        slot: stat_slot,
                        characteristic,
                    }),
            },
            ..,
        ] if target == slot && slot == stat_slot => {
            (*target, vec![QuantityDemand::SourceStat(*characteristic)])
        }
        [
            Operation::Exile { target }
            | Operation::Destroy { target }
            | Operation::MoveToOwnerLibrary { target, .. },
            Operation::GainLifeAmount {
                recipient: RecipientRef::TargetController { slot },
                amount: AmountExpr::Fixed(_),
            },
            ..,
        ] if target == slot => (*target, Vec::new()),
        [
            Operation::Exile { target }
            | Operation::Destroy { target }
            | Operation::ReturnToHand { target },
            Operation::DrawFor {
                recipient: RecipientRef::TargetController { slot },
                ..
            },
            ..,
        ] if target == slot => (*target, Vec::new()),
        [
            Operation::Destroy { target } | Operation::Exile { target },
            Operation::GainLifeAmount {
                recipient: RecipientRef::TargetOwner { slot },
                ..
            },
            ..,
        ] if target == slot => (*target, Vec::new()),
        [
            Operation::ShuffleTargetIntoOwnerLibrary { target },
            Operation::RevealLibraryTopFor {
                recipient: RecipientRef::TargetOwner { slot },
            }
            | Operation::DrawFor {
                amount: 2,
                recipient: RecipientRef::TargetOwner { slot },
            },
            ..,
        ] if target == slot => (*target, Vec::new()),
        [Operation::Exile { target }, Operation::OptionalControlled { optional }, ..]
            if optional.actor == (RecipientRef::TargetController { slot: *target }) =>
            (*target, Vec::new()),
        [
            Operation::Exile { target } | Operation::Destroy { target },
            Operation::CreateToken {
                recipient: Some(RecipientRef::TargetController { slot }),
                ..
            }
            | Operation::CreateTokenAmount {
                recipient: Some(RecipientRef::TargetController { slot }),
                ..
            }
            | Operation::CreateTokenDynamicPT {
                recipient: Some(RecipientRef::TargetController { slot }),
                ..
            },
            ..,
        ] if target == slot => (*target, Vec::new()),
        [
            Operation::DestructionBatch { batch },
            Operation::GainLifeAmount {
                recipient: RecipientRef::TargetOwner { slot },
                ..
            },
            ..,
        ] if batch.recipients == (RecipientRef::AnnouncedTarget { slot: *slot }) => {
            (*slot, Vec::new())
        }
        [
            Operation::DestructionBatch { batch },
            Operation::CreateToken {
                recipient: Some(RecipientRef::TargetController { slot }),
                ..
            }
            | Operation::CreateTokenAmount {
                recipient: Some(RecipientRef::TargetController { slot }),
                ..
            }
            | Operation::CreateTokenDynamicPT {
                recipient: Some(RecipientRef::TargetController { slot }),
                ..
            },
            ..,
        ] if batch.recipients == (RecipientRef::AnnouncedTarget { slot: *slot }) => {
            (*slot, Vec::new())
        }
        [
            Operation::Reanimate { target, .. },
            Operation::MovePublicZoneSet {
                selection:
                    crate::game::artifacts::instruction::PublicZoneSelection::Filtered {
                        scope:
                            crate::game::artifacts::instruction::PublicZoneSeatScope::TargetOwner {
                                slot,
                            },
                        ..
                    },
            }
            | Operation::MovePublicZoneSetWithFollowup {
                selection:
                    crate::game::artifacts::instruction::PublicZoneSelection::Filtered {
                        scope:
                            crate::game::artifacts::instruction::PublicZoneSeatScope::TargetOwner {
                                slot,
                            },
                        ..
                    },
                ..
            },
            ..,
        ] if target == slot => (*target, Vec::new()),
        [Operation::ReturnToHand { target }, Operation::LifeBatch { batch }, ..]
            if batch.losers == (RecipientRef::TargetController { slot: *target }) =>
        {
            (*target, Vec::new())
        }
        [
            Operation::Exile { target }
            | Operation::Destroy { target }
            | Operation::ReturnToHand { target }
            | Operation::ShuffleTargetIntoOwnerLibrary { target },
            Operation::Conditional {
                condition: EffectCondition::PriorZonePermanentCard { slot, .. },
                ..
            },
            ..,
        ] if target == slot => (*target, Vec::new()),
        [Operation::ShuffleTargetIntoOwnerLibrary { target }, rest @ ..]
            if !matches!(
                rest.first(),
                Some(
                    Operation::RevealLibraryTopFor { .. }
                        | Operation::Conditional {
                            condition: EffectCondition::PriorZonePermanentCard { .. },
                            ..
                        }
                )
            ) =>
        {
            (*target, Vec::new())
        }
        _ => return None,
    };
    Some((target, quantities))
}

pub(super) fn is_shuffle_owner_draw_body(
    targets: &[TargetRequirement],
    instructions: &[Operation],
) -> bool {
    matches!(targets, [TargetRequirement::Object { predicate }]
        if predicate.zones == [Zone::Battlefield] && predicate.types_none == [CardType::Land])
        && matches!(instructions, [
            Operation::ShuffleTargetIntoOwnerLibrary { target: 0 },
            Operation::DrawFor { amount: 2, recipient: RecipientRef::TargetOwner { slot: 0 } }
        ])
}

pub(super) fn is_retained_draw_body(
    targets: &[TargetRequirement],
    instructions: &[Operation],
) -> bool {
    matches!(targets, [TargetRequirement::Object { predicate }]
        if predicate.zones == [Zone::Battlefield] && predicate.types_none == [CardType::Land])
        && matches!(
            instructions,
            [
                Operation::Exile { target: 0 },
                Operation::DrawFor {
                    amount: 1,
                    recipient: RecipientRef::TargetController { slot: 0 }
                }
            ]
        )
}

pub(super) fn exile_opponent_top_for_turn(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owner: SeatId,
) -> Result<bool, Error> {
    exile_foreign_top(state, catalog, entry, owner, false)
}

pub(super) fn exile_attacking_opponent_top(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, owner: SeatId,
) -> Result<bool, Error> {
    exile_foreign_top(state, catalog, entry, owner, true)
}

fn exile_foreign_top(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, owner: SeatId, attacking: bool,
) -> Result<bool, Error> {
    let actor = entry.object.controller;
    if owner == actor || !state.player(owner).is_ok_and(|seat| seat.in_game) {
        return Err(invalid_state("exile permission lost its opponent target"));
    }
    let Some(top) = state.top_of_library(owner) else {
        return Ok(false);
    };
    let proposal = ZoneProposal::for_object(state, top, Zone::Exile, None)
        .map_err(|error| effect_error(entry, error))?;
    let events::ZoneProgress::Complete(draft) =
        events::prepare_zone_change(state, catalog, vec![proposal])
            .map_err(|error| effect_error(entry, error))?
    else {
        return Err(invalid_state("opponent top exile requires a destination continuation"));
    };
    let arrivals = events::commit_zone_change_with_demands(
        state, catalog, draft, std::collections::BTreeMap::from([(top, DepartureDemand::default())]),
    ).map_err(|error| effect_error(entry, error))?;
    if !matches!(arrivals.as_slice(), [arrival] if arrival.previous == top) {
        return Err(invalid_state("opponent top departure changed before permission issuance"));
    }
    let proof = if attacking {
        events::publish_attacking_opponent_top(state, actor, owner, &arrivals, super::cause(entry))
    } else {
        events::publish_opponent_top_for_turn(state, actor, owner, &arrivals, super::cause(entry))
    }
        .map_err(|error| effect_error(entry, error))?;
    if !proof.arrivals().is_empty() {
        state.bank_play_permissions(&proof).map_err(|error| effect_error(entry, error))?;
    }
    Ok(true)
}

pub(super) fn exile_opponent_prefix_through_next_own_turn(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owner: SeatId,
) -> Result<bool, Error> {
    let actor = entry.object.controller;
    if owner == actor { return Err(invalid_state("foreign prefix requires an opponent")); }
    let cards = state.scry_candidates(owner, 3).map_err(|error| effect_error(entry, error))?;
    let arrivals = exile_library_cohort(state, catalog, entry, &cards, None)?;
    if arrivals.is_empty() { return Ok(false); }
    let proof = events::publish_opponent_top_prefix_until_next_own_turn(
        state, actor, owner, &arrivals, super::cause(entry),
    ).map_err(|error| effect_error(entry, error))?;
    state.bank_play_permissions(&proof).map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

pub(super) fn exile_opponents_top_while_exiled(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    let actor = entry.object.controller;
    let events::TriggerContext::ActualStep { event, .. } = entry.trigger_context else {
        return Err(invalid_state("opponent library cohort has no end-step occurrence"));
    };
    if !events::is_controller_end_step(state, actor, event) {
        return Err(invalid_state("opponent library cohort belongs to another end step"));
    }
    let owners: Vec<_> = crate::game::scheduler::apnap_order(state).into_iter()
        .filter(|seat| *seat != actor)
        .filter_map(|owner| state.top_of_library(owner).map(|object| (object, owner)))
        .collect();
    let cards: Vec<_> = owners.iter().map(|(object, _)| *object).collect();
    let arrivals = exile_library_cohort(state, catalog, entry, &cards, Some(event))?;
    for (object, owner) in owners {
        let Some(arrival) = arrivals.iter().find(|arrival| arrival.previous == object) else { continue };
        let proof = events::publish_end_step_opponent_top(state, actor, owner, arrival, event)
            .map_err(|error| effect_error(entry, error))?;
        state.bank_play_permissions(&proof).map_err(|error| effect_error(entry, error))?;
    }
    Ok(!arrivals.is_empty())
}

fn exile_library_cohort(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, cards: &[ObjectRef],
    cause: Option<events::EventId>,
) -> Result<Vec<events::ZoneArrival>, Error> {
    if cards.is_empty() { return Ok(vec![]); }
    let proposals = cards.iter().map(|object| {
        ZoneProposal::for_object(state, *object, Zone::Exile, None)
            .map_err(|error| effect_error(entry, error))
    }).collect::<Result<Vec<_>, _>>()?;
    let events::ZoneProgress::Complete(draft) =
        events::prepare_zone_with_options(
            state, catalog, proposals, events::ZoneOptions { cause, ..Default::default() },
        ).map_err(|error| effect_error(entry, error))?
    else {
        return Err(invalid_state("opponent top exile requires a destination continuation"));
    };
    let demands = cards.iter().map(|object| (*object, DepartureDemand::default())).collect();
    Ok(events::commit_zone_change_with_demands(state, catalog, draft, demands)
        .map_err(|error| effect_error(entry, error))?
        .into_iter().filter(|arrival| arrival.destination == Zone::Exile).collect())
}

pub(super) fn exile_top_grant_play_and_modify_source_power(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    let Some(top) = state.top_of_library(entry.object.controller) else {
        return Ok(false);
    };
    let mana_value = crate::game::layers::current_characteristics(state, catalog, top)?
        .and_then(|facts| facts.mana_value).unwrap_or(0);
    let arrivals = exile_top_and_permit(
        state, catalog, entry, 1, false, crate::game::artifacts::library::ImpulseDuration::ThisTurn,
    )?;
    if arrivals.is_empty() {
        return Ok(false);
    }
    if let Some(source) = super::bindings::live_battlefield_source(state, entry) && mana_value > 0 {
        let power = i32::try_from(mana_value)
            .map_err(|_| invalid_state("exiled library mana value exceeds the power range"))?;
        crate::game::layers::add_until_end_of_turn(state, catalog, source,
            crate::game::layers::Modifier { power, ..Default::default() })?;
    }
    Ok(true)
}

pub(super) fn exile_top_and_permit(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    count: usize,
    graveyard_free: bool,
    duration: crate::game::artifacts::library::ImpulseDuration,
) -> Result<Vec<ObjectRef>, Error> {
    let actor = entry.object.controller;
    let cards = state
        .scry_candidates(actor, count)
        .map_err(|error| effect_error(entry, error))?;
    if cards.is_empty() {
        return Ok(Vec::new());
    }
    let price = if graveyard_free {
        let event = entry
            .action_announcement
            .and_then(|event| events::event_at(state, event))
            .ok_or_else(|| {
                invalid_state("graveyard-dependent permission lacks its exact cast event")
            })?;
        let events::EventKind::SpellCast {
            seat,
            source,
            origin,
            ref ability,
            ..
        } = event.kind
        else {
            return Err(invalid_state(
                "play permission names a different announcement",
            ));
        };
        if seat != actor
            || Some(source) != entry.object.source
            || Some(ability) != entry.object.program.ability.as_ref()
        {
            return Err(invalid_state(
                "play permission lost the genuine resolving spell",
            ));
        }
        if origin == Zone::Graveyard {
            crate::game::state::PermittedPlayPrice::PrintedOrWithoutBaseManaCost
        } else {
            crate::game::state::PermittedPlayPrice::Printed
        }
    } else {
        crate::game::state::PermittedPlayPrice::Printed
    };
    exile_top_with_price(state, catalog, entry, actor, cards, price, duration)
}

pub(super) fn exile_controller_top_for_free_play(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    use crate::game::artifacts::library::ImpulseDuration;
    use crate::game::state::PermittedPlayPrice;

    let owner = entry.object.controller;
    let cards = state.scry_candidates(owner, 1)
        .map_err(|error| effect_error(entry, error))?;
    Ok(!exile_top_with_price(
        state, catalog, entry, owner, cards, PermittedPlayPrice::WithoutBaseManaCostOrLand,
        ImpulseDuration::ThisTurn,
    )?.is_empty())
}

pub(super) fn exile_top_for_combat_impulse(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    mode: crate::game::artifacts::library::CombatImpulse,
) -> Result<bool, Error> {
    use crate::game::artifacts::library::CombatImpulse;
    use crate::game::events::{DamageTarget, EventKind, TriggerContext};
    let cause = entry.trigger_occurrence
        .ok_or_else(|| invalid_state("combat impulse requires its committed occurrence"))?.cause;
    let (context, claimed_recipient) = match entry.trigger_context {
        TriggerContext::Damage { event } => (event, None),
        TriggerContext::CombatHits { event, recipient } => (event, Some(recipient)),
        _ => return Err(invalid_state("combat impulse requires a damage context")),
    };
    let Some(EventKind::Damage {
        source, target: DamageTarget::Player(recipient), combat: true, dealt, ..
    }) = events::event_at(state, cause).map(|row| &row.kind) else {
        return Err(invalid_state("combat impulse occurrence is not a player hit"));
    };
    let actor = entry.object.controller;
    if cause != context || claimed_recipient.is_some_and(|seat| seat != *recipient)
        || source.controller != actor || source.object.is_none()
        || source.object != entry.object.source || *dealt == 0
    {
        return Err(invalid_state("combat impulse changed its source or player occurrence"));
    }
    let (owner, count) = match mode {
        CombatImpulse::CastHitPlayerTop { count }
        | CombatImpulse::PlayHitPlayerTopWithoutBaseManaCost { count } => (*recipient, u32::from(count)),
        CombatImpulse::CastOwnTopPerDamage => (actor, *dealt),
    };
    if !state.player(owner)?.in_game {
        return Ok(false);
    }
    let count = usize::try_from(count).map_err(|_| invalid_state("combat impulse count overflow"))?;
    let cards = state.scry_candidates(owner, count).map_err(|error| effect_error(entry, error))?;
    if cards.is_empty() {
        return Ok(false);
    }
    let arrivals = move_impulse_cohort(state, catalog, entry, &cards)?;
    let proof = events::publish_combat_impulse_exile(
        state, actor, owner, &arrivals, cause, mode,
    ).map_err(|error| effect_error(entry, error))?;
    if !proof.arrivals().is_empty() {
        state.bank_play_permissions(&proof).map_err(|error| effect_error(entry, error))?;
    }
    Ok(!proof.arrivals().is_empty())
}

fn exile_top_with_price(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owner: SeatId,
    cards: Vec<ObjectRef>,
    price: crate::game::state::PermittedPlayPrice,
    duration: crate::game::artifacts::library::ImpulseDuration,
) -> Result<Vec<ObjectRef>, Error> {
    let actor = entry.object.controller;
    if owner != actor {
        return Err(invalid_state("ordinary impulse requires its controller's library"));
    }
    if cards.is_empty() {
        return Ok(Vec::new());
    }
    let arrivals = move_impulse_cohort(state, catalog, entry, &cards)?;
    let proof = events::publish_face_up_exile_with_duration(
        state, actor, &arrivals, super::cause(entry), price,
        crate::game::state::PlayPermissionDuration::from_impulse_duration(duration),
    ).map_err(|error| effect_error(entry, error))?;
    if !proof.arrivals().is_empty() {
        state.bank_play_permissions(&proof).map_err(|error| effect_error(entry, error))?;
    }
    Ok(proof.arrivals().to_vec())
}

fn move_impulse_cohort(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    cards: &[ObjectRef],
) -> Result<Vec<ZoneArrival>, Error> {
    let demands = cards
        .iter()
        .map(|&object| (object, DepartureDemand::default()))
        .collect();
    let proposals = cards
        .iter()
        .map(|&object| {
            ZoneProposal::for_object(state, object, Zone::Exile, None)
                .map_err(|error| effect_error(entry, error))
        })
        .collect::<Result<Vec<_>, _>>()?;
    let events::ZoneProgress::Complete(draft) =
        events::prepare_zone_change(state, catalog, proposals)
            .map_err(|error| effect_error(entry, error))?
    else {
        return Err(invalid_state(
            "face-up exile encountered an unrepresented destination choice",
        ));
    };
    events::commit_zone_change_with_demands(state, catalog, draft, demands)
        .map_err(|error| effect_error(entry, error))
}

pub(super) fn is_creature_exile_body(operation: &Operation) -> bool {
    let Operation::Sequence { body } = operation else {
        return false;
    };
    matches!(body.as_slice(), [
        Operation::Exile { target: 0 },
        Operation::Conditional {
            condition: EffectCondition::PriorZoneCardType {slot: 0, origin: Zone::Graveyard, card_type: CardType::Creature},
            then_body, else_body,
        },
    ] if else_body.is_empty() && matches!(then_body.as_slice(), [
        Operation::AddSourceCounters {kind: crate::game::artifacts::CounterKind::PlusOnePlusOne, count:1},
        Operation::GainLife {amount: 1},
    ]))
}

pub(super) fn graveyard_creature_life_or_draw(operation: &Operation) -> bool {
    let Operation::Sequence { body } = operation else { return false };
    matches!(body.as_slice(), [
        Operation::Exile { target: 0 },
        Operation::Conditional {
            condition: EffectCondition::PriorZoneCardType {
                slot: 0, origin: Zone::Graveyard, card_type: CardType::Creature,
            },
            then_body, else_body,
        },
    ] if then_body == &[Operation::GainLife { amount: 3 }]
        && else_body == &[Operation::Draw { amount: 1 }])
}

/// The result must use the type of the exact card exiled by the first child.
pub(in crate::game) fn exact_food_token(definition: &crate::game::artifacts::CardDefinition) -> bool {
    definition.subtypes == ["food"]
        && crate::game::artifacts::token::is_exact_ability_token_for_pack(definition, 6)
}

/// Allowed derivatives of the committed creature-card exile result.
pub(super) fn admitted_graveyard_creature_token(definition: &crate::game::artifacts::CardDefinition) -> bool {
    use crate::game::artifacts::{AbilityKind, CardType, ManaColor, ObjectPredicate};
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};

    if definition.subtypes == ["food"] {
        return exact_food_token(definition);
    }
    if definition.card_types != [CardType::Creature] {
        return false;
    }
    if definition.abilities.is_empty() {
        return true;
    }
    let [ability] = definition.abilities.as_slice() else { return false };
    if definition.subtypes != ["pest"] || definition.colors != [ManaColor::Black, ManaColor::Green]
        || definition.power != Some(1) || definition.toughness != Some(1)
        || definition.legendary || !definition.keywords.is_empty()
        || !ability.targets.is_empty() || !ability.target_groups.is_empty()
        || ability.has_mode_shape() || ability.costs.is_some()
        || ability.instructions != [Operation::GainLife { amount: 1 }]
    {
        return false;
    }
    let AbilityKind::Triggered { event } = &ability.kind else { return false };
    matches!(event.subscriptions(), [subscription] if
        subscription.source == SourceRoster::Battlefield
        && subscription.cardinality == Cardinality::EachMember
        && subscription.limit.is_none() && subscription.intervening.is_none()
        && matches!(&subscription.timing, Timing::Zone {
            transition: ZoneTiming::Dies, subject: SubjectRelation::Source,
            predicate, token: None, mana_value_at_most: None, equipped: None,
        } if *predicate == ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() }))
}

pub(super) fn graveyard_creature_exile_token(operation: &Operation) -> Option<&str> {
    let Operation::Sequence { body } = operation else {
        return None;
    };
    let [
        Operation::Exile { target: 0 },
        Operation::Conditional {
            condition: EffectCondition::PriorZoneCardType {
                slot: 0, origin: Zone::Graveyard, card_type: CardType::Creature,
            },
            then_body, else_body,
        },
    ] = body.as_slice() else {
        return None;
    };
    match then_body.as_slice() {
        [Operation::CreateToken {
            token, count: 1, recipient: None, tapped: false, attacking: false, cleanup: None,
        }] if else_body.is_empty() => Some(token.as_str()),
        _ => None,
    }
}

/// Select the printed public scope once and send every exact proposal through
/// the ordinary replacement batch. There is no per-recipient mutation loop.
pub(super) fn public_moves(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    selection: &crate::game::artifacts::instruction::PublicZoneSelection,
) -> Result<Vec<ZoneProposal>, Error> {
    use crate::game::artifacts::instruction::{
        PublicZoneRelationAxis, PublicZoneSeatScope, PublicZoneSelection,
    };
    use crate::game::artifacts::object_predicate::ControllerRelation;
    let actor = entry.object.controller;
    let (objects, destination, resolved_controller) = match selection {
        PublicZoneSelection::ExileAllHandsAndGraveyards {
            include_artifacts_creatures_and_lands,
        } => return mixed_exile::proposals(state, catalog, entry, *include_artifacts_creatures_and_lands),
        PublicZoneSelection::CurrentTurnGraveyard { scope } => {
            use crate::game::artifacts::instruction::CurrentTurnGraveyardReturn as Return;
            if !events::has_event_time(state) {
                return Err(invalid_state("graveyard arrivals require a timed journal"));
            }
            // Use the exact arrival incarnation. A later move out and back is a new object.
            let mut arrivals = std::collections::BTreeSet::new();
            for row in events::journal(state).iter().rev() {
                let stamp = events::event_time(state, row.id)
                    .ok_or_else(|| invalid_state("graveyard arrival lost its turn stamp"))?;
                if stamp.turn_sequence != state.turn_sequence() {
                    break;
                }
                if let events::EventKind::ZoneChanged {
                    origin: Zone::Battlefield, destination: Zone::Graveyard,
                    from: Some(previous), to: Some(arrival), ..
                } = &row.kind {
                    if previous.id != arrival.id
                        || previous.incarnation.checked_add(1) != Some(arrival.incarnation)
                    {
                        return Err(invalid_state("graveyard arrival changed object identity"));
                    }
                    arrivals.insert(*arrival);
                }
            }
            use crate::game::artifacts::CardType;
            let all_seats = matches!(scope, Return::AllCreaturesToBattlefield
                | Return::AllArtifactsCreaturesEnchantmentsLandsToOwnerBattlefield);
            let mut objects = Vec::new();
            for seat in crate::game::scheduler::apnap_order(state) {
                if !all_seats && seat != actor {
                    continue;
                }
                for &id in state.objects_in(seat, Zone::Graveyard) {
                    let card = state.card(id)
                        .ok_or_else(|| invalid_state("graveyard return lost a card"))?;
                    let object = card.reference();
                    if !card.kind.is_card() || !arrivals.contains(&object) {
                        continue;
                    }
                    let required = match scope {
                        Return::OwnCardsToHand => &[][..],
                        Return::OwnCreaturesToHand | Return::AllCreaturesToBattlefield => &[CardType::Creature],
                        Return::OwnPermanentsToOwnerBattlefield => &[
                            CardType::Artifact, CardType::Battle, CardType::Creature,
                            CardType::Enchantment, CardType::Land, CardType::Planeswalker,
                        ],
                        Return::AllArtifactsCreaturesEnchantmentsLandsToOwnerBattlefield => &[
                            CardType::Artifact, CardType::Creature, CardType::Enchantment, CardType::Land,
                        ],
                    };
                    if required.is_empty() || current_characteristics(state, catalog, object)?
                        .is_some_and(|facts| required.iter().any(|card_type| facts.has_type(*card_type)))
                    {
                        objects.push(object);
                    }
                }
            }
            let destination = selection.destination();
            let controller = match scope {
                Return::AllCreaturesToBattlefield => Some(Some(actor)),
                Return::OwnPermanentsToOwnerBattlefield
                | Return::AllArtifactsCreaturesEnchantmentsLandsToOwnerBattlefield => Some(None),
                Return::OwnCardsToHand | Return::OwnCreaturesToHand => None,
            };
            (objects, destination, controller)
        }
        PublicZoneSelection::OwnGraveyardCreaturesAndPlaneswalkersByAnnouncedX => {
            let maximum = super::bindings::paid_announced_x(state, catalog, entry)?;
            return public_moves(state, catalog, entry, &PublicZoneSelection::Filtered {
                origin: Zone::Graveyard, destination: Zone::Battlefield,
                axis: PublicZoneRelationAxis::Owner, scope: PublicZoneSeatScope::Actor,
                exclude_source: false,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_any: vec![CardType::Creature, CardType::Planeswalker],
                    token: Some(false),
                    mana_value: Some(crate::game::artifacts::object_predicate::ManaValueFilter::AtMost(maximum)),
                    ..Default::default()
                },
                battlefield_controller: None, battlefield_tapped: false,
            });
        }
        PublicZoneSelection::OpponentCreaturesByIslandCountToHand => {
            use crate::game::layers::{CharacteristicRead, select_battlefield};
            let context = super::match_context(entry);
            let land = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Land],
                subtypes_all: vec!["island".to_owned()],
                ..ObjectPredicate::default()
            };
            let island_count = i32::try_from(select_battlefield(state, catalog, &land, context)?.len())
                .map_err(|_| invalid_state("Island count exceeds i32"))?;
            let creatures = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::Opponent,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            };
            let facts = CharacteristicRead::new(state, catalog);
            let mut objects = Vec::new();
            for object in select_battlefield(state, catalog, &creatures, context)? {
                if facts.current(object)?.and_then(|card| card.toughness)
                    .is_some_and(|toughness| toughness <= island_count)
                {
                    objects.push(object);
                }
            }
            (objects, Zone::Hand, None)
        }
        PublicZoneSelection::BattlefieldCreaturePowerAgainstHandSize { greater } => {
            use crate::game::artifacts::object_predicate::PowerBound;
            let count = i32::try_from(state.objects_in(actor, Zone::Hand).len())
                .map_err(|_| invalid_state("hand size exceeds supported power bounds"))?;
            let bound = if *greater {
                PowerBound::AtLeast(count.checked_add(1).ok_or_else(|| invalid_state("hand size exceeds power bounds"))?)
            } else {
                PowerBound::AtMost(count - 1)
            };
            let predicate = ObjectPredicate { zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature], power: Some(bound), ..Default::default() };
            let sources = crate::game::layers::select_battlefield(
                state, catalog, &predicate, super::match_context(entry),
            )?;
            (sources, Zone::Exile, None)
        }
        PublicZoneSelection::BattlefieldCreaturesToHand => {
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            };
            let objects = crate::game::layers::select_battlefield(
                state,
                catalog,
                &predicate,
                MatchContext {
                    controller: actor,
                    source: entry.object.source,
                },
            )?;
            (objects, Zone::Hand, None)
        }
        PublicZoneSelection::AnnouncedPlayerGraveyardsToExile => {
            let mut seats = std::collections::BTreeSet::new();
            for &target in super::bindings::bound_target_group(entry, 0)? {
                let Target::Player { seat } = target else {
                    return Err(invalid_state("announced graveyard group lost a player target"));
                };
                if crate::game::actions::target_is_legal(state,catalog,super::bindings::target_context(entry),
                    &crate::game::artifacts::TargetRequirement::Player,&target)?
                {
                    seats.insert(seat);
                }
            }
            let mut objects = Vec::new();
            for seat in crate::game::scheduler::apnap_order(state) {
                if !seats.contains(&seat) { continue; }
                for id in state.objects_in(seat,Zone::Graveyard) {
                    let card = state.card(*id).ok_or_else(|| invalid_state("announced graveyard member disappeared"))?;
                    objects.push(card.reference());
                }
            }
            (objects,Zone::Exile,None)
        }
        PublicZoneSelection::OpponentsGraveyardsToExile => {
            let objects = crate::game::scheduler::apnap_order(state)
                .into_iter()
                .filter(|seat| *seat != actor)
                .flat_map(|seat| state.objects_in(seat, Zone::Graveyard))
                .map(|id| {
                    state
                        .card(*id)
                        .ok_or_else(|| invalid_state("public graveyard lost its checked object"))
                        .map(|card| card.reference())
                })
                .collect::<Result<Vec<_>, _>>()?;
            (objects, Zone::Exile, None)
        }
        PublicZoneSelection::Filtered {
            origin,
            destination,
            axis,
            scope,
            exclude_source,
            predicate,
            battlefield_controller,
            battlefield_tapped,
        } => {
            let command_allowed = *origin == Zone::Battlefield
                && *destination == Zone::Command
                && predicate.commander == Some(true);
            let battlefield_allowed =
                *origin == Zone::Graveyard && *destination == Zone::Battlefield;
            if !matches!(destination, Zone::Hand | Zone::Exile)
                && !command_allowed
                && !battlefield_allowed
            {
                return Err(invalid_state(
                    "public zone move destination must be hand, exile, command for commanders, or battlefield from graveyard",
                ));
            }
            if *destination != Zone::Battlefield
                && (battlefield_controller.is_some() || *battlefield_tapped)
            {
                return Err(invalid_state(
                    "battlefield entry options require a battlefield destination",
                ));
            }
            let resolved_controller = if *destination == Zone::Battlefield {
                match battlefield_controller {
                    Some(recipient) => {
                        let seats = super::bindings::bound_player_set(state, entry, recipient)?;
                        match seats.as_slice() {
                            [] => return Ok(Vec::new()),
                            [seat] => Some(Some(*seat)),
                            _ => {
                                return Err(invalid_state(
                                    "filtered battlefield move requires a single controller seat",
                                ));
                            }
                        }
                    }
                    None => Some(None),
                }
            } else {
                None
            };
            let target_seat = match *scope {
                PublicZoneSeatScope::TargetPlayer { slot } => {
                    match super::bindings::current_bound_target(state, entry, usize::from(slot))? {
                        Some(Target::Player { seat }) => Some(seat),
                        Some(_) => {
                            return Err(invalid_state(
                                "public zone move target_player slot did not bind a player",
                            ));
                        }
                        None => return Ok(Vec::new()),
                    }
                }
                PublicZoneSeatScope::TargetOwner { slot } => {
                    let owners = super::bindings::bound_player_set(
                        state,
                        entry,
                        &RecipientRef::TargetOwner { slot },
                    )?;
                    match owners.as_slice() {
                        [] => return Ok(Vec::new()),
                        [seat] => Some(*seat),
                        _ => {
                            return Err(invalid_state(
                                "public zone move target_owner slot resolved to multiple seats",
                            ));
                        }
                    }
                }
                _ => None,
            };
            let seat_in_scope = |seat: SeatId| -> bool {
                match *scope {
                    PublicZoneSeatScope::Any => true,
                    PublicZoneSeatScope::Actor => seat == actor,
                    PublicZoneSeatScope::Opponents => seat != actor,
                    PublicZoneSeatScope::TargetPlayer { .. }
                    | PublicZoneSeatScope::TargetOwner { .. } => target_seat == Some(seat),
                }
            };
            match *origin {
                Zone::Battlefield => {
                    let mut effective = predicate.clone();
                    effective.zones = vec![Zone::Battlefield];
                    if *exclude_source {
                        effective.exclude_source = true;
                    }
                    if *axis == PublicZoneRelationAxis::Controller {
                        effective.controller = match *scope {
                            PublicZoneSeatScope::Any
                            | PublicZoneSeatScope::TargetPlayer { .. }
                            | PublicZoneSeatScope::TargetOwner { .. } => {
                                ControllerRelation::Any
                            }
                            PublicZoneSeatScope::Actor => ControllerRelation::ContextController,
                            PublicZoneSeatScope::Opponents => ControllerRelation::Opponent,
                        };
                    }
                    let mut objects = crate::game::layers::select_battlefield(
                        state,
                        catalog,
                        &effective,
                        MatchContext {
                            controller: actor,
                            source: entry.object.source,
                        },
                    )?;
                    if *axis == PublicZoneRelationAxis::Owner
                        || matches!(*scope, PublicZoneSeatScope::TargetPlayer { .. })
                    {
                        objects.retain(|object| {
                            state.object(*object).is_ok_and(|card| {
                                let seat = match *axis {
                                    PublicZoneRelationAxis::Controller => card.controller,
                                    PublicZoneRelationAxis::Owner => card.owner,
                                };
                                seat_in_scope(seat)
                            })
                        });
                    }
                    (objects, *destination, resolved_controller)
                }
                Zone::Graveyard => {
                    if *axis != PublicZoneRelationAxis::Owner {
                        return Err(invalid_state(
                            "public graveyard move requires owner relation axis",
                        ));
                    }
                    if *exclude_source {
                        return Err(invalid_state(
                            "public graveyard move cannot exclude the source permanent",
                        ));
                    }
                    let mut graveyard_predicate = predicate.clone();
                    graveyard_predicate.zones = vec![Zone::Graveyard];
                    let default_graveyard_predicate = ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        ..ObjectPredicate::default()
                    };
                    let match_all = graveyard_predicate == default_graveyard_predicate;
                    let context = MatchContext {
                        controller: actor,
                        source: entry.object.source,
                    };
                    let mut objects = Vec::new();
                    for seat in crate::game::scheduler::apnap_order(state) {
                        if !seat_in_scope(seat) {
                            continue;
                        }
                        for &id in state.objects_in(seat, Zone::Graveyard) {
                            let card = state.card(id).ok_or_else(|| {
                                invalid_state("public graveyard lost its checked object")
                            })?;
                            let reference = card.reference();
                            if match_all {
                                objects.push(reference);
                                continue;
                            }
                            let Some(facts) = current_characteristics(state, catalog, reference)?
                            else {
                                continue;
                            };
                            if matches_predicate(&facts, &graveyard_predicate, context) {
                                objects.push(reference);
                            }
                        }
                    }
                    (objects, *destination, resolved_controller)
                }
                _ => {
                    return Err(invalid_state(
                        "public zone move origin must be battlefield or graveyard",
                    ));
                }
            }
        }
        PublicZoneSelection::SameName {
            origin,
            destination,
            axis,
            scope,
            target,
            predicate,
        } => {
            if !matches!(destination, Zone::Hand | Zone::Exile) {
                return Err(invalid_state(
                    "same-name public zone move destination must be hand or exile",
                ));
            }
            let Some(bound) =
                super::bindings::current_bound_target(state, entry, usize::from(*target))?
            else {
                return Ok(Vec::new());
            };
            let Target::Object { object: anchor } = bound else {
                return Err(invalid_state(
                    "same-name public zone move target slot did not bind an object",
                ));
            };
            let Some(anchor_facts) = current_characteristics(state, catalog, anchor)? else {
                return Ok(Vec::new());
            };
            let anchor_name = anchor_facts.name;
            let seat_in_scope = |seat: SeatId| -> bool {
                match *scope {
                    PublicZoneSeatScope::Any => true,
                    PublicZoneSeatScope::Actor => seat == actor,
                    PublicZoneSeatScope::Opponents => seat != actor,
                    PublicZoneSeatScope::TargetPlayer { .. }
                    | PublicZoneSeatScope::TargetOwner { .. } => false,
                }
            };
            let context = MatchContext {
                controller: actor,
                source: entry.object.source,
            };
            match *origin {
                Zone::Battlefield => {
                    let mut effective = predicate.clone();
                    effective.zones = vec![Zone::Battlefield];
                    if *axis == PublicZoneRelationAxis::Controller {
                        effective.controller = match *scope {
                            PublicZoneSeatScope::Any => ControllerRelation::Any,
                            PublicZoneSeatScope::Actor => ControllerRelation::ContextController,
                            PublicZoneSeatScope::Opponents => ControllerRelation::Opponent,
                            PublicZoneSeatScope::TargetPlayer { .. }
                            | PublicZoneSeatScope::TargetOwner { .. } => {
                                return Err(invalid_state(
                                    "same-name public zone move does not support target seat scope",
                                ));
                            }
                        };
                    }
                    let mut objects = crate::game::layers::select_battlefield(
                        state, catalog, &effective, context,
                    )?;
                    objects.retain(|object| {
                        let Ok(card) = state.object(*object) else {
                            return false;
                        };
                        let seat = match *axis {
                            PublicZoneRelationAxis::Controller => card.controller,
                            PublicZoneRelationAxis::Owner => card.owner,
                        };
                        if !seat_in_scope(seat) {
                            return false;
                        }
                        if *object == anchor {
                            return true;
                        }
                        // CR 201.2a: an object with no name cannot share a name with another object.
                        if anchor_name.is_empty() {
                            return false;
                        }
                        current_characteristics(state, catalog, *object)
                            .ok()
                            .flatten()
                            .is_some_and(|facts| facts.name == anchor_name)
                    });
                    (objects, *destination, None)
                }
                Zone::Graveyard => {
                    if *axis != PublicZoneRelationAxis::Owner {
                        return Err(invalid_state(
                            "same-name graveyard move requires owner relation axis",
                        ));
                    }
                    let mut graveyard_predicate = predicate.clone();
                    graveyard_predicate.zones = vec![Zone::Graveyard];
                    let mut objects = Vec::new();
                    for seat in crate::game::scheduler::apnap_order(state) {
                        if !seat_in_scope(seat) {
                            continue;
                        }
                        for &id in state.objects_in(seat, Zone::Graveyard) {
                            let card = state.card(id).ok_or_else(|| {
                                invalid_state("public graveyard lost its checked object")
                            })?;
                            let reference = card.reference();
                            let Some(facts) = current_characteristics(state, catalog, reference)?
                            else {
                                continue;
                            };
                            if !crate::game::layers::matches_with_state(
                                state,
                                catalog,
                                card,
                                &facts,
                                &graveyard_predicate,
                                context,
                            ) {
                                continue;
                            }
                            if reference == anchor
                                || (!anchor_name.is_empty() && facts.name == anchor_name)
                            {
                                objects.push(reference);
                            }
                        }
                    }
                    (objects, *destination, None)
                }
                _ => {
                    return Err(invalid_state(
                        "same-name public zone move origin must be battlefield or graveyard",
                    ));
                }
            }
        }
    };
    objects
        .into_iter()
        .map(|object| {
            let controller = match resolved_controller {
                None => None,
                Some(Some(seat)) => Some(seat),
                Some(None) => Some(
                    state
                        .object(object)
                        .map_err(|error| effect_error(entry, error))?
                        .owner,
                ),
            };
            zone_proposal_for(state, entry, object, destination, controller)
        })
        .collect()
}

/// Read the surviving target or the effective facts from this spell's exact departure.
pub(super) fn destroy_target_facts(
    state: &State, catalog: &Catalog, entry: &StackEntry,
) -> Result<Option<crate::game::layers::CharacteristicFacts>, Error> {
    let [Target::Object { object }] = entry.object.targets.as_slice() else {
        return Err(invalid_state("destruction result lost its original target"));
    };
    if state.object(*object).is_ok_and(|card| card.zone == Zone::Battlefield) {
        return current_characteristics(state, catalog, *object);
    }
    let receipt = events::departure(state, *object).filter(|receipt| {
        receipt.before.object == *object && receipt.before.origin == Zone::Battlefield
            && receipt.cause == events::DepartureCause::Move
            && super::cause(entry).is_some_and(|cause|
                events::event_at(state, receipt.event).is_some_and(|row| row.cause == Some(cause)))
    });
    Ok(receipt.and_then(events::DepartureReceipt::effective).cloned())
}

pub(super) fn life_from_destroy_target_subtype(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, subtype: &str,
) -> Result<super::EffectProgress, Error> {
    if !state.player(entry.object.controller)?.in_game {
        return Ok(super::completed(false));
    }
    let amount = destroy_target_facts(state, catalog, entry)?.filter(|facts| facts.all_creature_types
        || facts.subtypes.iter().any(|name| name.eq_ignore_ascii_case(subtype)))
        .and_then(|facts| facts.toughness).and_then(|toughness| u32::try_from(toughness).ok())
        .unwrap_or(0);
    if amount == 0 {
        return Ok(super::completed(false));
    }
    let source = super::bindings::source_facts(state, catalog, entry)?;
    events::apply_life_batch(state, catalog, events::LifeBatch {
        losses: Vec::new(),
        gain: events::LifeGainPlan::Fixed { seat: entry.object.controller, amount },
        source, cause: super::cause(entry),
    }).map_err(|error| effect_error(entry, error))?;
    Ok(super::completed(true))
}

/// Resolve one fixed drain after the first qualifying committed exile arrival.
pub(super) fn drain_after_creature_exile(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    arrivals: &[ZoneArrival],
) -> Result<super::EffectProgress, Error> {
    let mut creature_exile = None;
    for arrival in arrivals {
        if arrival.destination == Zone::Exile
            && arrival.departure.origin == Zone::Graveyard
            && current_characteristics(state, catalog, arrival.object)?
                .is_some_and(|facts| facts.has_type(CardType::Creature))
        {
            creature_exile = Some(arrival.event);
            break;
        }
    }
    let Some(cause) = creature_exile else {
        return Ok(super::completed(!arrivals.is_empty()));
    };
    let actor = entry.object.controller;
    let losses = crate::game::scheduler::apnap_order(state).into_iter()
        .filter(|seat| *seat != actor).map(|seat| (seat, 2)).collect();
    events::apply_life_batch(state, catalog, events::LifeBatch {
        losses,
        gain: events::LifeGainPlan::Fixed { seat: actor, amount: 2 },
        source: super::bindings::source_facts(state, catalog, entry)?,
        cause: Some(cause),
    }).map_err(|error| effect_error(entry, error))?;
    Ok(super::completed(true))
}

/// Bind each target to its announced battlefield controller or graveyard owner.
pub(super) fn retained_player_moves(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    group: &crate::game::artifacts::action_targets::TargetGroup,
    destination: Zone,
) -> Result<Vec<ZoneProposal>, Error> {
    let declarations = super::bindings::effective_target_groups(state, entry)?;
    let [declared] = declarations else {
        return Err(invalid_state("per-opponent movement requires one declared group"));
    };
    let targets = crate::game::actions::bound_group(declarations, &entry.object.targets, group.id)?;
    use crate::game::artifacts::action_targets::TargetGroup;
    let all_players = *group == TargetGroup::nonsaga_nonlands_per_controller();
    let graveyard = *group == TargetGroup::opposing_graveyard_creatures_per_owner();
    if targets.len() != declared.controllers.len()
        || !group.validates_controllers(&declared.controllers)
        || (!all_players && declared.controllers.contains(&entry.object.controller))
    {
        return Err(invalid_state("per-controller movement lost its distinct controller roles"));
    }
    let mut proposals = Vec::new();
    for (target, controller) in targets.iter().zip(&declared.controllers) {
        if !crate::game::actions::target_is_legal(
            state, catalog, super::bindings::target_context(entry), &group.requirement, target,
        )? {
            continue;
        }
        let object = super::object_operand(Some(*target))?;
        if !state.object(object).is_ok_and(|card| {
            if graveyard { card.owner == *controller && card.physical.is_some() }
            else { card.controller == *controller }
        }) {
            continue;
        }
        proposals.push(zone_proposal_for(state, entry, object, destination,
            graveyard.then_some(entry.object.controller))?);
    }
    Ok(proposals)
}

/// Return the exact proposed objects that must enter the battlefield tapped
/// for a `PublicZoneSelection::Filtered` reanimation move.
#[allow(dead_code)]
pub(super) fn public_moves_enters_tapped(
    selection: &crate::game::artifacts::instruction::PublicZoneSelection,
    proposals: &[ZoneProposal],
) -> Vec<ObjectRef> {
    use crate::game::artifacts::instruction::PublicZoneSelection;
    match selection {
        PublicZoneSelection::Filtered {
            destination: Zone::Battlefield,
            battlefield_tapped: true,
            ..
        } => proposals.iter().map(|proposal| proposal.object).collect(),
        _ => Vec::new(),
    }
}

/// Execute `Operation::RecycleGraveyardsIntoLibraries` in APNAP seat order
/// through the ordinary replacement-aware zone-change pipeline.
#[allow(dead_code, clippy::too_many_arguments)]
pub(super) fn execute_recycle_graveyards_into_libraries(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    players: &RecipientRef,
    include_hand: bool,
    include_source: bool,
    nonland_only: bool,
    return_owned_commanders: bool,
    placement: crate::game::artifacts::instruction::RecycleLibraryPlacement,
) -> Result<super::EffectProgress, Error> {
    use crate::game::artifacts::instruction::RecycleLibraryPlacement;
    use crate::game::scheduler::StackKind;

    let bound_seats = super::bindings::bound_player_set(state, entry, players)?;
    let seat_set: BTreeSet<SeatId> = bound_seats.into_iter().collect();
    let apnap = crate::game::scheduler::apnap_order(state);
    let ordered_seats: Vec<SeatId> = apnap
        .iter()
        .copied()
        .filter(|seat| seat_set.contains(seat))
        .collect();
    if ordered_seats.is_empty() {
        return Ok(super::completed(false));
    }

    let mut seen = BTreeSet::new();
    let mut commander_hand_cards = Vec::new();
    let mut library_cards_by_owner: BTreeMap<SeatId, Vec<ObjectRef>> = BTreeMap::new();

    for &seat in &ordered_seats {
        if return_owned_commanders {
            for &id in state.objects_in(seat, Zone::Command) {
                let card = state
                    .card(id)
                    .ok_or_else(|| invalid_state("command zone lost its checked object"))?;
                if card.owner == seat && card.commander.is_some() {
                    let reference = card.reference();
                    if seen.insert(reference) {
                        commander_hand_cards.push(reference);
                    }
                }
            }
        }
        let zones = if include_hand {
            [Zone::Graveyard, Zone::Hand].as_slice()
        } else {
            [Zone::Graveyard].as_slice()
        };
        for &zone in zones {
            for &id in state.objects_in(seat, zone) {
                let card = state
                    .card(id)
                    .ok_or_else(|| invalid_state("recycle zone lost its checked object"))?;
                let reference = card.reference();
                let owner = card.owner;
                let definition = &card.definition;
                if nonland_only {
                    let is_land = match current_characteristics(state, catalog, reference)? {
                        Some(facts) => facts.has_type(CardType::Land),
                        None => catalog
                            .card(definition)
                            .ok_or_else(|| {
                                invalid_state("recycle card lacks an admitted definition")
                            })?
                            .has_type(CardType::Land),
                    };
                    if is_land {
                        continue;
                    }
                }
                if seen.insert(reference) {
                    library_cards_by_owner
                        .entry(owner)
                        .or_default()
                        .push(reference);
                }
            }
        }
    }

    if include_source {
        let source = super::bindings::live_battlefield_source(state, entry).or_else(|| {
            if entry.object.kind != StackKind::Spell || entry.is_copy {
                return None;
            }
            entry.object.source.filter(|source| {
                state
                    .object(*source)
                    .is_ok_and(|card| card.zone == Zone::Stack && !card.phased_out)
            })
        });
        if let Some(source) = source {
            let card = state
                .object(source)
                .map_err(|error| effect_error(entry, error))?;
            let owner = card.owner;
            let definition = &card.definition;
            let skip = if nonland_only {
                match current_characteristics(state, catalog, source)? {
                    Some(facts) => facts.has_type(CardType::Land),
                    None => catalog
                        .card(definition)
                        .ok_or_else(|| invalid_state("recycle source lacks an admitted definition"))?
                        .has_type(CardType::Land),
                }
            } else {
                false
            };
            if !skip && seen.insert(source) {
                library_cards_by_owner
                    .entry(owner)
                    .or_default()
                    .push(source);
            }
        }
    }

    let mut proposals = Vec::with_capacity(
        commander_hand_cards.len()
            + library_cards_by_owner
                .values()
                .map(Vec::len)
                .sum::<usize>(),
    );
    for object in commander_hand_cards {
        proposals.push(zone_proposal_for(state, entry, object, Zone::Hand, None)?);
    }
    let library_position = match placement {
        RecycleLibraryPlacement::Shuffle | RecycleLibraryPlacement::ShuffleGainLifePerArrival => LibraryPosition::Shuffle,
        RecycleLibraryPlacement::RandomBottom => LibraryPosition::Bottom,
    };
    let mut library_positions = Vec::new();
    let mut owner_order: Vec<SeatId> = apnap
        .iter()
        .copied()
        .filter(|owner| library_cards_by_owner.contains_key(owner))
        .collect();
    for &owner in library_cards_by_owner.keys() {
        if !owner_order.contains(&owner) {
            owner_order.push(owner);
        }
    }
    for owner in owner_order {
        let Some(mut cards) = library_cards_by_owner.remove(&owner) else {
            continue;
        };
        if placement == RecycleLibraryPlacement::RandomBottom {
            for index in (1..cards.len()).rev() {
                let swap = state
                    .random_below(Some("recycle-random-bottom"), (index + 1) as u64)
                    .map_err(|error| effect_error(entry, error))? as usize;
                cards.swap(index, swap);
            }
        }
        for object in cards {
            proposals.push(zone_proposal_for(
                state,
                entry,
                object,
                Zone::Library,
                None,
            )?);
            library_positions.push(events::LibraryPlacement {
                object,
                position: library_position,
            });
        }
    }

    if proposals.is_empty() {
        if matches!(placement,
        RecycleLibraryPlacement::Shuffle | RecycleLibraryPlacement::ShuffleGainLifePerArrival
    ) {
            let shuffle_cause = super::cause(entry);
            for seat in ordered_seats {
                events::shuffle_library_for_effect(state, seat, shuffle_cause)
                    .map_err(|error| effect_error(entry, error))?;
            }
            return Ok(super::completed(true));
        }
        return Ok(super::completed(false));
    }

    let options = events::ZoneOptions {
        library_positions,
        cause: if catalog.schema_version() >= 5 {
            super::cause(entry)
        } else {
            None
        },
        ..events::ZoneOptions::default()
    };
    let progress = events::prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    match progress {
        events::ZoneProgress::Complete(draft) => {
            let arrivals =
                events::commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())
                    .map_err(|error| effect_error(entry, error))?;
            finish_recycle_graveyards_arrivals(state, catalog, entry, &ordered_seats, placement, &arrivals)
        }
        events::ZoneProgress::Awaiting(continuation) => Ok(super::pending_effect(
            entry,
            super::PendingInstruction::RecycleGraveyards {
                request: RecycleGraveyardsContinuation {
                    ordered_seats,
                    placement,
                    continuation,
                },
            },
        )),
    }
}

/// Resumable state for `Operation::RecycleGraveyardsIntoLibraries` when a
/// CR 903.9b `CommanderDestination` replacement choice pauses its batch.
#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct RecycleGraveyardsContinuation {
    pub(super) ordered_seats: Vec<SeatId>,
    pub(super) placement: crate::game::artifacts::instruction::RecycleLibraryPlacement,
    pub(super) continuation: events::ZoneContinuation,
}

/// Step result from resuming a paused `RecycleGraveyardsContinuation`.
#[allow(dead_code)]
#[derive(Debug)]
pub(super) enum RecycleGraveyardsStep {
    Complete(super::EffectProgress),
    Awaiting(RecycleGraveyardsContinuation),
}

/// Revalidate the selected recipients and the exact library placement before resuming.
pub(super) fn validate_recycle_graveyards_continuation(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: &RecycleGraveyardsContinuation,
) -> Result<(), Error> {
    use crate::game::artifacts::instruction::RecycleLibraryPlacement;
    let Some(current) = super::current_instruction(catalog, entry)? else {
        return Err(invalid_state("recycle continuation lacks its active instruction"));
    };
    let Operation::RecycleGraveyardsIntoLibraries { players, placement, .. } = current.operation else {
        return Err(invalid_state("recycle continuation changed its operation"));
    };
    let seats = super::bindings::bound_player_set(state, entry, players)?;
    let ordered: Vec<_> = crate::game::scheduler::apnap_order(state).into_iter()
        .filter(|seat| seats.contains(seat)).collect();
    if ordered != request.ordered_seats || *placement != request.placement {
        return Err(invalid_state("recycle continuation changed its recipients or placement"));
    }
    if *placement == RecycleLibraryPlacement::ShuffleGainLifePerArrival {
        let owner = entry.object.controller;
        let mut expected = Vec::new();
        for &id in state.objects_in(owner, Zone::Graveyard) {
            let card = state.card(id).ok_or_else(|| invalid_state("unchecked graveyard card"))?;
            let object = card.reference();
            if current_characteristics(state, catalog, object)?.is_some_and(|facts| !facts.has_type(CardType::Land)) {
                expected.push(zone_proposal_for(state, entry, object, Zone::Library, None)?);
            }
        }
        if expected.as_slice() != request.continuation.proposals()
            || request.continuation.options().cause != super::cause(entry)
        {
            return Err(invalid_state("arrival life continuation changed the original nonland graveyard"));
        }
    }
    events::validate_zone_continuation(state, catalog, &request.continuation)
        .map_err(|error| effect_error(entry, error))
}

/// Resume a paused `Operation::RecycleGraveyardsIntoLibraries` zone batch,
/// keeping its seat/placement context across chained replacement choices and
/// running `finish_recycle_graveyards_arrivals` once the batch commits.
#[allow(dead_code)]
pub(super) fn resume_recycle_graveyards_into_libraries(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: RecycleGraveyardsContinuation,
    selected: events::ZoneSelection,
) -> Result<RecycleGraveyardsStep, Error> {
    let progress = events::resume_zone_change(state, catalog, request.continuation, selected)
        .map_err(|error| effect_error(entry, error))?;
    match progress {
        events::ZoneProgress::Complete(draft) => {
            let arrivals =
                events::commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())
                    .map_err(|error| effect_error(entry, error))?;
            let effect = finish_recycle_graveyards_arrivals(
                state,
                catalog,
                entry,
                &request.ordered_seats,
                request.placement,
                &arrivals,
            )?;
            Ok(RecycleGraveyardsStep::Complete(effect))
        }
        events::ZoneProgress::Awaiting(continuation) => {
            Ok(RecycleGraveyardsStep::Awaiting(RecycleGraveyardsContinuation {
                ordered_seats: request.ordered_seats,
                placement: request.placement,
                continuation,
            }))
        }
    }
}

/// Complete the post-commit APNAP library shuffle step for
/// `Operation::RecycleGraveyardsIntoLibraries` once its zone change commits
/// (either synchronously or after resuming a CR 903.9b replacement choice).
#[allow(dead_code)]
pub(super) fn finish_recycle_graveyards_arrivals(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    ordered_seats: &[SeatId],
    placement: crate::game::artifacts::instruction::RecycleLibraryPlacement,
    arrivals: &[ZoneArrival],
) -> Result<super::EffectProgress, Error> {
    use crate::game::artifacts::instruction::RecycleLibraryPlacement;

    if matches!(placement,
        RecycleLibraryPlacement::Shuffle | RecycleLibraryPlacement::ShuffleGainLifePerArrival
    ) {
        let mut shuffle_seats: BTreeSet<SeatId> = ordered_seats.iter().copied().collect();
        let mut first_library_event_by_owner: BTreeMap<SeatId, events::EventId> = BTreeMap::new();
        for arrival in arrivals {
            if arrival.destination == Zone::Library {
                shuffle_seats.insert(arrival.departure.owner);
                first_library_event_by_owner
                    .entry(arrival.departure.owner)
                    .or_insert(arrival.event);
            }
        }
        for seat in crate::game::scheduler::apnap_order(state) {
            if !shuffle_seats.contains(&seat) {
                continue;
            }
            let shuffle_cause = first_library_event_by_owner
                .get(&seat)
                .copied()
                .or_else(|| super::cause(entry));
            events::shuffle_library_for_effect(state, seat, shuffle_cause)
                .map_err(|error| effect_error(entry, error))?;
        }
        if placement == RecycleLibraryPlacement::ShuffleGainLifePerArrival {
            let seat = entry.object.controller;
            let count = arrivals.iter().filter(|arrival| arrival.destination == Zone::Library
                && arrival.departure.origin == Zone::Graveyard && arrival.departure.owner == seat)
                .count();
            let amount = u32::try_from(count).map_err(|_| invalid_state("recycled card count overflow"))?;
            if amount > 0 {
                let source = super::bindings::source_facts(state, catalog, entry)?;
                events::apply_life_batch(state, catalog, events::LifeBatch {
                    losses: Vec::new(), gain: events::LifeGainPlan::Fixed { seat, amount },
                    source,
                    cause: super::cause(entry),
                }).map_err(|error| effect_error(entry, error))?;
            }
        }
        return Ok(super::completed(true));
    }
    Ok(super::completed(!arrivals.is_empty()))
}

pub(super) fn apply_movement_life_result(
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
    operation: &Operation, arrivals: &[ZoneArrival],
) -> Result<bool, Error> {
    let (target, origin) = match operation {
        Operation::ReturnElfCardAndGainPowerLife { target } => (*target, Zone::Graveyard),
        Operation::ExileCreatureAndLoseToughnessLifeWithoutHuman { target } => (*target, Zone::Battlefield),
        _ => return Err(invalid_state("unexpected movement life result")),
    };
    let [arrival] = arrivals else { return Err(invalid_state("movement life result requires one arrival")); };
    let receipt = super::bindings::prior_zone_target_in(state, entry, usize::from(target), origin)?;
    if receipt.event != arrival.event || receipt.before.object != arrival.previous {
        return Err(invalid_state("movement life result changed its original departure"));
    }
    let facts = receipt.effective().ok_or_else(|| invalid_state("movement life result lacks retained characteristics"))?;
    let actor = entry.object.controller;
    let (amount, gain) = if origin == Zone::Graveyard {
        (facts.power.unwrap_or(0), true)
    } else {
        if arrival.destination != Zone::Exile {
            return Ok(true);
        }
        let humans = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: crate::game::artifacts::ControllerRelation::ContextController,
            subtypes_any: vec!["human".into()],
            ..Default::default()
        };
        if !crate::game::layers::select_battlefield(state, catalog, &humans, super::match_context(entry))?.is_empty() {
            return Ok(true);
        }
        (facts.toughness.unwrap_or(0), false)
    };
    let amount = u32::try_from(amount).unwrap_or(0);
    if amount != 0 {
        let source = super::bindings::source_facts(state, catalog, entry)?;
        let life = if gain { events::LifeGainPlan::Fixed { seat: actor, amount } } else { events::LifeGainPlan::None };
        events::apply_life_batch(state, catalog, events::LifeBatch {
            losses: if gain { Vec::new() } else { vec![(actor, amount)] },
            gain: life, source, cause: Some(arrival.event),
        }).map_err(|error| effect_error(entry, error))?;
    }
    Ok(true)
}

pub(super) fn return_to_hand_draw_condition(
    operation: &Operation,
) -> Option<(u8, &crate::game::artifacts::instruction_path::ReturnToHandCheck)> {
    let Operation::Sequence { body } = operation else { return None };
    match body.as_slice() {
        [
            Operation::ReturnToHand { target },
            Operation::Conditional {
                condition: EffectCondition::ReturnToHandResult { slot, check },
                then_body,
                else_body,
            },
        ] if slot == target && *slot == 0
            && matches!(then_body.as_slice(), [Operation::Draw { amount: 1 }])
            && else_body.is_empty() => Some((*slot, check)),
        _ => None,
    }
}

pub(super) fn return_to_hand_result(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: u8,
    check: &crate::game::artifacts::instruction_path::ReturnToHandCheck,
) -> Result<bool, Error> {
    use crate::game::artifacts::instruction_path::ReturnToHandCheck;
    let origin = match check {
        ReturnToHandCheck::ControlledByActor => Zone::Battlefield,
        ReturnToHandCheck::GraveyardCardSubtype { .. } => Zone::Graveyard,
    };
    let Some(Target::Object { object }) = entry.object.targets.get(usize::from(slot)) else {
        return Err(invalid_state("return result has no announced object"));
    };
    if let Some(receipt) = events::departure(state, *object) {
        if receipt.before.origin != origin || receipt.cause != events::DepartureCause::Move
            || !events::event_at(state, receipt.event).is_some_and(|event| event.cause == super::cause(entry))
        {
            return Err(invalid_state("return result does not belong to the resolving zone move"));
        }
        return match check {
            ReturnToHandCheck::ControlledByActor => Ok(receipt.before.controller == entry.object.controller),
            ReturnToHandCheck::GraveyardCardSubtype { subtype } => {
                let facts = receipt.effective()
                    .ok_or_else(|| invalid_state("graveyard return lacks its pre-move subtype facts"))?;
                Ok(facts.all_creature_types || facts.subtypes.iter().any(|item| item == subtype))
            }
        };
    }
    let Ok(card) = state.object(*object) else { return Ok(false) };
    if card.zone != origin {
        return Ok(false);
    }
    match check {
        ReturnToHandCheck::ControlledByActor => Ok(card.controller == entry.object.controller),
        ReturnToHandCheck::GraveyardCardSubtype { subtype } =>
            Ok(current_characteristics(state, catalog, *object)?.is_some_and(|facts|
                facts.all_creature_types || facts.subtypes.iter().any(|item| item == subtype))),
    }
}

pub(super) fn is_departed_name_search(operation: &Operation) -> bool {
    matches!(operation, Operation::Sequence { body } if matches!(body.as_slice(), [
        Operation::Exile { target: 0 }, Operation::SearchDepartedNameAcrossZones { .. },
    ]))
}

pub(super) fn prior_zone_permanent_condition_target(operation: &Operation) -> Option<u8> {
    let Operation::Sequence { body } = operation else {
        return None;
    };
    let [first, second, ..] = body.as_slice() else {
        return None;
    };
    let moved_slot = match first {
        Operation::Exile { target }
        | Operation::Destroy { target }
        | Operation::ReturnToHand { target }
        | Operation::ShuffleTargetIntoOwnerLibrary { target } => *target,
        _ => return None,
    };
    match second {
        Operation::Conditional {
            condition: EffectCondition::PriorZonePermanentCard { slot, .. },
            ..
        } if *slot == moved_slot => Some(moved_slot),
        _ => None,
    }
}

pub(crate) fn is_permanent_card_type(card_type: CardType) -> bool {
    // CR 110.4a: permanent types are artifact, battle, creature, enchantment,
    // land, and planeswalker. Kindred, instant, and sorcery are nonpermanent.
    matches!(
        card_type,
        CardType::Land
            | CardType::Creature
            | CardType::Artifact
            | CardType::Enchantment
            | CardType::Planeswalker
            | CardType::Battle
    )
}

fn prior_zone_matches(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: usize,
    origin: Zone,
    facts_predicate: impl FnOnce(&crate::game::layers::CharacteristicFacts) -> bool,
    definition_predicate: impl FnOnce(&crate::game::artifacts::CardDefinition) -> bool,
) -> Result<bool, Error> {
    let receipt = super::bindings::prior_zone_target_in(state, entry, slot, origin)?;
    let public = matches!(
        receipt.destination,
        Zone::Battlefield | Zone::Graveyard | Zone::Exile | Zone::Command | Zone::Stack
    );
    let current = if public
        && state
            .object(receipt.arrival)
            .is_ok_and(|card| !card.face_down)
    {
        current_characteristics(state, catalog, receipt.arrival)?
    } else {
        None
    };
    Ok(match current {
        Some(facts) => facts_predicate(&facts),
        None => definition_predicate(
            catalog
                .card(&receipt.before.definition)
                .ok_or_else(|| invalid_state("committed target has no actual prior card type"))?,
        ),
    })
}

/// Evaluate `EffectCondition::PriorZoneCardType` against the committed
/// departure receipt (CR 400.7).
pub(crate) fn prior_zone_has_card_type(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: usize,
    origin: Zone,
    card_type: CardType,
) -> Result<bool, Error> {
    prior_zone_matches(
        state,
        catalog,
        entry,
        slot,
        origin,
        |facts| facts.has_type(card_type),
        |definition| definition.has_type(card_type),
    )
}

/// Evaluate `EffectCondition::PriorZonePermanentCard` against the committed
/// departure receipt (CR 110.4a / 400.7).
pub(crate) fn prior_zone_is_permanent_card(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: usize,
    origin: Zone,
) -> Result<bool, Error> {
    prior_zone_matches(
        state,
        catalog,
        entry,
        slot,
        origin,
        |facts| facts.types.iter().copied().any(is_permanent_card_type),
        |definition| definition.card_types.iter().copied().any(is_permanent_card_type),
    )
}

/// Recorded result of a CR 702.35a madness discard redirect to exile.
#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct MadnessRedirectOutcome {
    pub owner: SeatId,
    pub discarded_object: ObjectRef,
    pub exiled_object: ObjectRef,
    pub departure_event: events::EventId,
    pub redirect: events::MadnessRedirect,
}

/// Record `ExileDesignationKind::Madness` for every committed hand-to-exile
/// discard arrival whose card definition carries an authored madness redirect.
/// Fails closed on stale/invalid arrivals, competing madness rules, or missing
/// card definitions.
#[allow(dead_code)]
pub(crate) fn record_madness_redirects(
    state: &mut State,
    catalog: &Catalog,
    arrivals: &[ZoneArrival],
) -> Result<Vec<MadnessRedirectOutcome>, Error> {
    let mut outcomes = Vec::new();
    for arrival in arrivals {
        if arrival.departure.origin != Zone::Hand
            || arrival.destination != Zone::Exile
            || arrival.departure.discard_actor.is_none()
        {
            continue;
        }
        let definition = catalog
            .card(&arrival.departure.definition)
            .ok_or_else(|| invalid_state("madness discard references an unknown card definition"))?;
        let Some(redirect) = events::madness_discard_redirect(definition).map_err(Error::from)?
        else {
            continue;
        };
        if arrival.object.id != arrival.previous.id
            || arrival.previous.incarnation.checked_add(1) != Some(arrival.object.incarnation)
        {
            return Err(invalid_state(
                "madness redirect arrival does not follow its exact discarded incarnation",
            ));
        }
        let owner = arrival.departure.owner;
        let card = state.object(arrival.object)?;
        if card.zone != Zone::Exile || card.face_down || card.owner != owner {
            return Err(invalid_state(
                "madness redirected card must be face-up in its owner's exile",
            ));
        }
        state
            .mark_exile_designation(owner, arrival.object, ExileDesignationKind::Madness)
            .map_err(Error::from)?;
        outcomes.push(MadnessRedirectOutcome {
            owner,
            discarded_object: arrival.previous,
            exiled_object: arrival.object,
            departure_event: arrival.event,
            redirect,
        });
    }
    Ok(outcomes)
}

/// Validate a resolving `Operation::MadnessCastChoice` decision against the
/// exact exiled madness-designated card incarnation and authored madness cost.
/// Returns `Ok(Some(redirect))` when casting via madness, or `Ok(None)` when
/// declining (caller must follow up with `decline_madness_to_graveyard`).
#[allow(dead_code)]
pub(crate) fn validate_madness_cast_choice(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    authored: &InstructionPath,
    exiled_object: ObjectRef,
    cast_instead: bool,
) -> Result<Option<events::MadnessRedirect>, Error> {
    if !entry.targets_checked {
        return Err(invalid_state(
            "madness cast choice has not passed resolution preflight",
        ));
    }
    let Operation::MadnessCastChoice { mana } = super::path::operation_at(catalog, entry, authored)?
    else {
        return Err(invalid_state(
            "madness cast choice has no exact authored operation",
        ));
    };
    let actor = entry.object.controller;
    let card = state.object(exiled_object)?;
    if card.zone != Zone::Exile || card.face_down || card.owner != actor {
        return Err(invalid_state(
            "madness cast choice requires a live face-up card in its owner's exile",
        ));
    }
    if !state.has_live_madness(actor, exiled_object) {
        return Err(invalid_state(
            "madness cast choice lacks an active madness exile designation",
        ));
    }
    let definition = catalog
        .card(&card.definition)
        .ok_or_else(|| invalid_state("madness card lacks an admitted definition"))?;
    let redirect = events::madness_discard_redirect(definition)
        .map_err(|error| effect_error(entry, error))?
        .ok_or_else(|| invalid_state("madness card lacks its authored redirect metadata"))?;
    if redirect.mana != *mana {
        return Err(invalid_state(
            "madness cast choice cost disagrees with the authored redirect cost",
        ));
    }
    Ok(cast_instead.then_some(redirect))
}

/// Clear the active madness exile designation and build the ordinary graveyard
/// proposal when a player declines to cast a madness card from exile (CR 702.35a).
#[allow(dead_code)]
pub(crate) fn decline_madness_to_graveyard(
    state: &mut State,
    entry: &StackEntry,
    exiled_object: ObjectRef,
) -> Result<ZoneProposal, Error> {
    let actor = entry.object.controller;
    let card = state.object(exiled_object)?;
    if card.zone != Zone::Exile || card.face_down || card.owner != actor {
        return Err(invalid_state(
            "declined madness card must be face-up in its owner's exile",
        ));
    }
    if !state.has_live_madness(actor, exiled_object) {
        return Err(invalid_state(
            "declined madness card lacks an active madness exile designation",
        ));
    }
    let cleared = state.clear_exile_designation(exiled_object);
    if cleared.is_none() {
        return Err(invalid_state(
            "declined madness designation disappeared before clearing",
        ));
    }
    zone_proposal_for(state, entry, exiled_object, Zone::Graveyard, None)
}

/// Checks whether a target requirement encodes an owned graveyard permanent
/// card capped by printed mana value (e.g. Sun Titan).
pub(crate) fn is_bounded_own_graveyard_permanent_target(
    requirement: &TargetRequirement,
    maximum_mana_value: u32,
) -> bool {
    let TargetRequirement::OwnGraveyard {
        predicate,
        maximum_mana_value: Some(max),
    } = requirement
    else {
        return false;
    };
    if *max != maximum_mana_value || predicate.zones.as_slice() != [Zone::Graveyard] {
        return false;
    }
    if !predicate.types_any.is_empty() {
        predicate
            .types_any
            .iter()
            .copied()
            .all(is_permanent_card_type)
    } else if !predicate.types_all.is_empty() {
        predicate
            .types_all
            .iter()
            .copied()
            .all(is_permanent_card_type)
    } else {
        predicate.types_none.contains(&CardType::Instant)
            && predicate.types_none.contains(&CardType::Sorcery)
    }
}

/// Revalidate one bounded owned-graveyard permanent candidate before moving it
/// through the ordinary zone-change batch.
pub(crate) fn validate_bounded_own_graveyard_permanent(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    object: ObjectRef,
    maximum_mana_value: u32,
    predicate: &ObjectPredicate,
) -> Result<bool, Error> {
    let Ok(card) = state.object(object) else {
        return Ok(false);
    };
    if card.zone != Zone::Graveyard || card.owner != actor {
        return Ok(false);
    }
    let Some(printed) = catalog.card(&card.definition) else {
        return Err(invalid_state(
            "bounded graveyard return references an unknown card definition",
        ));
    };
    if printed_mana_value(printed) > maximum_mana_value
        || !printed
            .card_types
            .iter()
            .copied()
            .any(is_permanent_card_type)
    {
        return Ok(false);
    }
    let Some(facts) = current_characteristics(state, catalog, object)? else {
        return Ok(false);
    };
    Ok(matches_predicate(
        &facts,
        predicate,
        MatchContext {
            controller: actor,
            source: None,
        },
    ))
}

fn on_battlefield(state: &State, object: ObjectRef) -> bool {
    state
        .object(object)
        .is_ok_and(|card| card.zone == Zone::Battlefield)
}

fn zone_proposal_for(
    state: &State,
    entry: &StackEntry,
    object: ObjectRef,
    destination: Zone,
    controller: Option<SeatId>,
) -> Result<ZoneProposal, Error> {
    ZoneProposal::for_object(state, object, destination, controller)
        .map_err(|error| effect_error(entry, error))
}

/// Build the ordinary battlefield return proposal for a validated bounded
/// owned-graveyard permanent target (e.g. Sun Titan).
pub(crate) fn bounded_own_graveyard_return_proposal(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    object: ObjectRef,
    maximum_mana_value: u32,
    predicate: &ObjectPredicate,
) -> Result<Option<ZoneProposal>, Error> {
    let actor = entry.object.controller;
    if !validate_bounded_own_graveyard_permanent(
        state,
        catalog,
        actor,
        object,
        maximum_mana_value,
        predicate,
    )? {
        return Ok(None);
    }
    zone_proposal_for(state, entry, object, Zone::Battlefield, Some(actor)).map(Some)
}

/// Build exile proposals for a per-opponent distinct-controller target set
/// (e.g. Grasp of Fate). Under `ReturnOnSourceDeparture` (CR 610.3), nothing is
/// exiled if the source permanent has already left the battlefield.
pub(crate) fn linked_exile_proposals_for_opponents(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    targets: &[ObjectRef],
    predicate: &ObjectPredicate,
    lifetime: ExileLinkLifetime,
) -> Result<Vec<ZoneProposal>, Error> {
    if lifetime == ExileLinkLifetime::ReturnOnSourceDeparture {
        let Some(source) = entry.object.source else {
            return Ok(Vec::new());
        };
        if !on_battlefield(state, source) {
            return Ok(Vec::new());
        }
    }
    let actor = entry.object.controller;
    state
        .validate_distinct_opponent_battlefield_targets(actor, targets)
        .map_err(|error| effect_error(entry, error))?;
    let context = MatchContext {
        controller: actor,
        source: entry.object.source,
    };
    let mut proposals = Vec::with_capacity(targets.len());
    for &object in targets {
        let Some(facts) = current_characteristics(state, catalog, object)? else {
            continue;
        };
        if !matches_predicate(&facts, predicate, context) {
            continue;
        }
        proposals.push(zone_proposal_for(state, entry, object, Zone::Exile, None)?);
    }
    Ok(proposals)
}

/// Bind committed exile arrivals to their authorized source occurrence.
pub(crate) fn commit_linked_exile_arrivals(
    state: &mut State,
    entry: &StackEntry,
    source: ObjectRef,
    lifetime: ExileLinkLifetime,
    arrivals: &[ZoneArrival],
) -> Result<(), Error> {
    if arrivals.is_empty() {
        return Ok(());
    }
    state
        .bind_exile_links(source, lifetime, arrivals)
        .map_err(|error| effect_error(entry, error))
}

/// Build return-to-battlefield proposals under each exiled card's owner's
/// control for every live card linked to `(source, lifetime)`.
pub(crate) fn linked_exile_return_proposals(
    state: &State,
    source: ObjectRef,
    lifetime: ExileLinkLifetime,
) -> Result<Vec<ZoneProposal>, Error> {
    state
        .linked_exile_return_targets(source, lifetime)
        .into_iter()
        .map(|(subject, owner)| {
            ZoneProposal::for_object(state, subject, Zone::Battlefield, Some(owner))
                .map_err(Error::from)
        })
        .collect()
}

/// Read-only top-creature selection, in the same graveyard order used by
/// state/library.rs. A failed read must never tunnel to a lower candidate.
pub(super) fn top_graveyard_creature(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
) -> Result<Vec<ZoneProposal>, Error> {
    if catalog.schema_version() < 6 {
        return Err(invalid_state("top graveyard creature requires schema 6"));
    }
    for &id in state.objects_in(controller, Zone::Graveyard).iter().rev() {
        let card = state
            .card(id)
            .ok_or_else(|| invalid_state("unknown graveyard object"))?;
        if card.zone != Zone::Graveyard || card.owner != controller {
            return Err(invalid_state("graveyard object has the wrong owner or zone"));
        }
        if !card.kind.is_card() {
            continue;
        }
        let subject = card.reference();
        let facts = current_characteristics(state, catalog, subject)?
            .ok_or_else(|| invalid_state("missing graveyard card characteristics"))?;
        if facts.has_type(CardType::Creature) {
            let proposal =
                ZoneProposal::for_object(state, subject, Zone::Battlefield, Some(controller))
                    .map_err(Error::from)?;
            return Ok(vec![proposal]);
        }
    }
    Ok(Vec::new())
}

/// Resolve an attached-Aura return proposal after its enchanted permanent died
/// (e.g. Angelic Destiny returning to its owner's hand). Checks pre-departure
/// attachment facts on either the dying host or the departing Aura, then
/// resolves the Aura's exact graveyard incarnation.
pub(crate) fn attached_aura_return_proposal(
    state: &State,
    departed_host: ObjectRef,
    aura_source: ObjectRef,
    destination: Zone,
) -> Result<Option<ZoneProposal>, Error> {
    if !matches!(destination, Zone::Hand | Zone::Battlefield) {
        return Err(invalid_state(
            "attached Aura return requires hand or battlefield destination",
        ));
    }
    let Some(host_departure) = events::departure(state, departed_host) else {
        return Ok(None);
    };
    if !host_departure.left_battlefield_to_graveyard() {
        return Ok(None);
    }
    let Some(aura_departure) = events::departure(state, aura_source) else {
        return Ok(None);
    };
    let was_attached = host_departure.had_attachment(aura_source)
        || aura_departure.was_attached_to(AttachmentTarget::Object(departed_host));
    if !was_attached || aura_departure.destination != Zone::Graveyard {
        return Ok(None);
    }
    let graveyard_aura = aura_departure.arrival;
    let Ok(card) = state.object(graveyard_aura) else {
        return Ok(None);
    };
    if card.zone != Zone::Graveyard || card.owner != aura_departure.before.owner {
        return Ok(None);
    }
    let controller = (destination == Zone::Battlefield).then_some(card.owner);
    ZoneProposal::for_object(state, graveyard_aura, destination, controller)
        .map(Some)
        .map_err(Error::from)
}

/// Check whether a graveyard Aura or Equipment card can legally attach to
/// `host` on entry to the battlefield (e.g. Mantle of the Ancients).
pub(crate) fn graveyard_attachment_can_attach_to(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    candidate: ObjectRef,
    host: ObjectRef,
    allowed_subtypes: &[&str],
) -> Result<bool, Error> {
    let Ok(card) = state.object(candidate) else {
        return Ok(false);
    };
    if card.zone != Zone::Graveyard || card.owner != actor {
        return Ok(false);
    }
    let Some(printed) = catalog.card(&card.definition) else {
        return Err(invalid_state(
            "graveyard attachment candidate references an unknown card definition",
        ));
    };
    let matches_subtype = printed.subtypes.iter().any(|subtype| {
        allowed_subtypes
            .iter()
            .any(|allowed| subtype.eq_ignore_ascii_case(allowed))
    });
    if !matches_subtype {
        return Ok(false);
    }
    let Some(host_facts) = current_characteristics(state, catalog, host)? else {
        return Ok(false);
    };
    if host_facts.zone != Zone::Battlefield {
        return Ok(false);
    }
    let Some(candidate_facts) = current_characteristics(state, catalog, candidate)? else {
        return Ok(false);
    };
    if protected_from(
        &host_facts.protection,
        Some(ProtectionSource::from_facts(&candidate_facts)),
    )? {
        return Ok(false);
    }
    let is_aura = printed
        .subtypes
        .iter()
        .any(|subtype| subtype.eq_ignore_ascii_case("aura"));
    if is_aura {
        let Some(predicate) = printed
            .aura_enchant
            .as_ref()
            .and_then(|enchant| enchant.predicate.as_ref())
        else {
            return Ok(false);
        };
        return Ok(matches_predicate(
            &host_facts,
            predicate,
            MatchContext {
                controller: actor,
                source: Some(candidate),
            },
        ));
    }
    let is_equipment = printed
        .subtypes
        .iter()
        .any(|subtype| subtype.eq_ignore_ascii_case("equipment"));
    Ok(is_equipment && host_facts.has_type(CardType::Creature))
}

/// Enumerate every owned graveyard Aura/Equipment card that can currently
/// return attached to `host`.
pub(crate) fn filter_legal_graveyard_attachments(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    host: ObjectRef,
    allowed_subtypes: &[&str],
) -> Result<Vec<ObjectRef>, Error> {
    let mut eligible = Vec::new();
    for &id in state.objects_in(actor, Zone::Graveyard) {
        let Some(card) = state.card(id) else {
            continue;
        };
        let reference = card.reference();
        if graveyard_attachment_can_attach_to(
            state,
            catalog,
            actor,
            reference,
            host,
            allowed_subtypes,
        )? {
            eligible.push(reference);
        }
    }
    Ok(eligible)
}

/// Build ordinary battlefield return proposals for a distinct set of owned
/// graveyard attachment cards scoped to `host` (e.g. Mantle of the Ancients).
pub(crate) fn graveyard_attachment_return_proposals(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    targets: &[ObjectRef],
    host: ObjectRef,
    allowed_subtypes: &[&str],
) -> Result<Vec<ZoneProposal>, Error> {
    let actor = entry.object.controller;
    if !on_battlefield(state, host) {
        return Ok(Vec::new());
    }
    let mut seen = BTreeSet::new();
    let mut proposals = Vec::with_capacity(targets.len());
    for &candidate in targets {
        if !seen.insert(candidate) {
            return Err(invalid_state(
                "multi-attachment graveyard return repeats a target",
            ));
        }
        if !graveyard_attachment_can_attach_to(
            state,
            catalog,
            actor,
            candidate,
            host,
            allowed_subtypes,
        )? {
            continue;
        }
        proposals.push(zone_proposal_for(
            state,
            entry,
            candidate,
            Zone::Battlefield,
            Some(actor),
        )?);
    }
    Ok(proposals)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::instruction::{
        PublicZoneRelationAxis, PublicZoneSeatScope, PublicZoneSelection,
    };
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationRequirements,
        ActivationResult, ActivationSpec, ActivationTiming, CardDefinition, CardProvenance,
        ManaColor, ManaCost, ManaOutput, fixture_catalog_with_tokens,
    };
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, StackId};

    fn test_card_def(id: &str, name: &str, card_types: Vec<CardType>) -> CardDefinition {
        let pin = "1".repeat(64);
        let is_creature = card_types.contains(&CardType::Creature);
        let is_land = card_types.contains(&CardType::Land);
        let abilities = if is_land {
            vec![AbilityDefinition {
                id: format!("{id}:mana"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }]
        } else {
            vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }]
        };
        let colors = if is_creature {
            vec![ManaColor::Blue]
        } else {
            vec![]
        };
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types,
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            color_identity: colors.clone(),
            colors,
            mana_cost: (!is_land).then_some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn test_entry(
        controller: SeatId,
        source: Option<ObjectRef>,
        targets: Vec<Target>,
    ) -> StackEntry {
        StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            object: StackObject {
                controller,
                kind: StackKind::Spell,
                source,
                program: ProgramRef {
                    card: "30000000-0000-0000-0000-000000000001".into(),
                    ability: Some("30000000-0000-0000-0000-000000000001:spell".into()),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    fn fixture_two_player(cards: Vec<FixtureCard>) -> (Catalog, State) {
        let creature_id = "30000000-0000-0000-0000-000000000001";
        let artifact_id = "30000000-0000-0000-0000-000000000002";
        let land_id = "30000000-0000-0000-0000-000000000003";
        let island_id = "30000000-0000-0000-0000-000000000004";
        let mut island = test_card_def(island_id, "Test Island", vec![CardType::Land]);
        island.subtypes = vec!["island".into()];
        let catalog = fixture_catalog_with_tokens(
            vec![
                test_card_def(creature_id, "Test Creature", vec![CardType::Creature]),
                test_card_def(artifact_id, "Test Artifact", vec![CardType::Artifact]),
                test_card_def(land_id, "Test Land", vec![CardType::Land]),
                island,
            ],
            vec![],
        )
        .unwrap();
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "zone-results-test".into(),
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
                cards,
            },
        )
        .unwrap();
        (catalog, state)
    }

    #[test]
    fn mixed_exile_commits_one_cohort_and_leaves_libraries_and_enchantments() {
        use crate::game::artifacts::fixture_catalog_v6;
        let creature = "30000000-0000-0000-0000-000000000001";
        let enchantment = "30000000-0000-0000-0000-000000000005";
        let actor = SeatId(0);
        let other = SeatId(1);
        let catalog = fixture_catalog_v6(vec![
            test_card_def(creature, "Creature", vec![CardType::Creature]),
            test_card_def(enchantment, "Enchantment", vec![CardType::Enchantment]),
        ]).unwrap();
        let fixture = |definition: &str, owner, zone| FixtureCard {
            definition: definition.into(), owner, controller: owner, zone, tapped:false, commander:false,
        };
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id:"public-mixed-exile".into(), seed:5, first_player:actor,
            config:GameConfig::default(),
            players: ["A","B"].into_iter().map(|label| FixturePlayer { label:label.into(), life:40 }).collect(),
            cards: vec![
                fixture(creature, actor, Zone::Battlefield),
                fixture(enchantment, other, Zone::Battlefield),
                fixture(enchantment, actor, Zone::Hand),
                fixture(creature, other, Zone::Graveyard),
                fixture(creature, actor, Zone::Library),
            ],
        }).unwrap();
        let entry = test_entry(actor, None, Vec::new());
        let only_cards = PublicZoneSelection::ExileAllHandsAndGraveyards {
            include_artifacts_creatures_and_lands: false,
        };
        let combined = PublicZoneSelection::ExileAllHandsAndGraveyards {
            include_artifacts_creatures_and_lands: true,
        };
        let narrow = public_moves(&state, &catalog, &entry, &only_cards).unwrap();
        assert_eq!(narrow.len(), 2);
        assert!(narrow.iter().all(|p| matches!(p.origin, Zone::Hand | Zone::Graveyard)));
        let mut wrong = entry.clone();
        wrong.object.targets = vec![Target::Player { seat: other }];
        assert!(public_moves(&state, &catalog, &wrong, &combined).is_err());

        let proposals = public_moves(&state, &catalog, &entry, &combined).unwrap();
        assert_eq!(proposals.len(), 3);
        let arrivals = events::move_zones(&mut state, &catalog, proposals).unwrap();
        assert_eq!(arrivals.len(), 3);
        assert!(arrivals.iter().all(|arrival| arrival.destination == Zone::Exile));
        assert_eq!(state.objects_in(actor, Zone::Library).len(), 1);
        assert_eq!(state.objects_in(other, Zone::Battlefield).len(), 1);
        assert_eq!(state.objects_in(actor, Zone::Exile).len(), 2);
        assert_eq!(state.objects_in(other, Zone::Exile).len(), 1);
    }

    #[test]
    fn island_count_return_uses_current_opponent_toughness_at_resolution() {
        let actor = SeatId(0);
        let opponent = SeatId(1);
        let creature = "30000000-0000-0000-0000-000000000001";
        let island = "30000000-0000-0000-0000-000000000004";
        let fixture = |id: &str, owner, controller| FixtureCard {
            definition: id.into(), owner, controller, zone: Zone::Battlefield,
            tapped: false, commander: false,
        };
        let (catalog, mut state) = fixture_two_player(vec![
            fixture(creature, actor, actor),
            fixture(creature, opponent, opponent),
            fixture(creature, opponent, opponent),
            fixture(island, actor, actor),
            fixture(island, opponent, actor),
            fixture(island, opponent, opponent),
        ]);
        let mut opponents = state.battlefield().filter(|card|
            card.controller == opponent && card.definition == creature).map(|card| card.reference());
        let weak = opponents.next().unwrap();
        let strong = opponents.next().unwrap();
        drop(opponents);
        state.add_counters(strong, "+1/+1", 1).unwrap();
        let entry = test_entry(actor, None, Vec::new());
        let result = public_moves(
            &state, &catalog, &entry, &PublicZoneSelection::OpponentCreaturesByIslandCountToHand,
        ).unwrap();
        assert_eq!(result.len(), 1);
        assert_eq!(result[0].object, weak);
        assert_eq!(result[0].destination, Zone::Hand);
    }

    #[test]
    fn graveyard_mana_value_demand_names_only_the_matching_slot_zero_move() {
        let loss = Operation::LifeBatch { batch: crate::game::artifacts::recipient::LifeBatch {
            amount: AmountExpr::Captured(BoundAmountRef::GraveyardTargetManaValue),
            gain: crate::game::artifacts::recipient::CompanionGain::None,
            losers: RecipientRef::Controller,
        }};
        let hand = Operation::GainLifeAmount {
            recipient: RecipientRef::Controller,
            amount: AmountExpr::Captured(BoundAmountRef::GraveyardTargetManaValue),
        };
        let reanimate = Operation::ReanimateTargets { targets:vec![0], tapped:false, entry_counter:None };
        let exact = Some((0, vec![QuantityDemand::GraveyardTargetManaValue]));
        assert_eq!(departure_demands_for_body(&[reanimate, loss.clone()]), exact);
        assert_eq!(departure_demands_for_body(&[Operation::ReturnToHand { target:0 }, hand.clone()]), exact);
        assert_eq!(departure_demands_for_body(&[Operation::ReturnToHand { target:1 }, hand]), None);
        assert_eq!(departure_demands_for_body(&[Operation::Exile { target:0 }, loss]), None);
    }

    #[test]
    fn exile_token_quantity_requests_only_its_adjacent_target_mana_value() {
        use crate::game::artifacts::quantity::PaidObjectCharacteristic;
        let body = |target| vec![Operation::Exile { target }, Operation::CreateTokenAmount {
            token: "fixture-token".into(),
            amount: AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                slot: 0, characteristic: PaidObjectCharacteristic::ManaValue,
            }),
            recipient: None, tapped: false, attacking: false, cleanup: None,
        }];
        assert_eq!(departure_demands_for_body(&body(0)),
            Some((0, vec![QuantityDemand::DestroyedTargetManaValue])));
        assert_eq!(departure_demands_for_body(&body(1)), None);
    }

    #[test]
    fn zone_movement_life_reads_the_exact_departure_power_or_toughness() {
        let caster = SeatId(0);
        for (origin, destination, operation, life) in [
            (Zone::Graveyard, Zone::Hand, Operation::ReturnElfCardAndGainPowerLife { target: 0 }, 42),
            (Zone::Battlefield, Zone::Exile, Operation::ExileCreatureAndLoseToughnessLifeWithoutHuman { target: 0 }, 38),
        ] {
            let (catalog, mut state) = fixture_two_player(vec![FixtureCard {
                definition: "30000000-0000-0000-0000-000000000001".into(),
                owner: caster, controller: caster, zone: origin, tapped: false, commander: false,
            }]);
            let object = state.card(state.objects_in(caster, origin)[0]).unwrap().reference();
            let entry = test_entry(caster, None, vec![Target::Object { object }]);
            let proposal = ZoneProposal::for_object(&state, object, destination, None).unwrap();
            let events::ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
                &state, &catalog, vec![proposal], events::ZoneOptions::default(),
            ).unwrap() else { panic!("fixture movement must not suspend"); };
            let arrivals = events::commit_zone_change_with_demands(&mut state, &catalog, draft,
                BTreeMap::from([(object, DepartureDemand { effective: true, ..Default::default() })]),
            ).unwrap();
            let wrong = test_entry(caster, None, vec![Target::Object { object: arrivals[0].object }]);
            assert!(apply_movement_life_result(&mut state, &catalog, &wrong, &operation, &arrivals).is_err());
            apply_movement_life_result(&mut state, &catalog, &entry, &operation, &arrivals).unwrap();
            assert_eq!(state.player(caster).unwrap().life, life);
        }
    }

    #[test]
    fn return_draw_uses_departure_controller_not_the_hand_owner() {
        use crate::game::artifacts::instruction_path::ReturnToHandCheck;
        let actor = SeatId(0);
        let owner = SeatId(1);
        let (catalog, mut state) = fixture_two_player(vec![FixtureCard {
            definition: "30000000-0000-0000-0000-000000000001".into(),
            owner, controller: actor, zone: Zone::Battlefield, tapped: false, commander: false,
        }]);
        let object = state.battlefield().next().unwrap().reference();
        let proposal = ZoneProposal::for_object(&state, object, Zone::Hand, None).unwrap();
        let events::ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
            &state, &catalog, vec![proposal], events::ZoneOptions::default(),
        ).unwrap() else { panic!("expected ordinary return") };
        let arrivals = events::commit_zone_change_with_demands(
            &mut state, &catalog, draft,
            std::collections::BTreeMap::from([(object, events::DepartureDemand::default())]),
        ).unwrap();
        assert_eq!(state.object(arrivals[0].object).unwrap().owner, owner);
        let entry = |controller| test_entry(controller, None, vec![Target::Object { object }]);
        assert!(return_to_hand_result(&state, &catalog, &entry(actor), 0, &ReturnToHandCheck::ControlledByActor).unwrap());
        assert!(!return_to_hand_result(&state, &catalog, &entry(owner), 0, &ReturnToHandCheck::ControlledByActor).unwrap());
    }

    #[test]
    fn opponent_top_permission_is_bound_to_one_actor_and_ends_this_turn() {
        let actor = SeatId(0);
        let opponent = SeatId(1);
        let (catalog, mut state) = fixture_two_player(vec![FixtureCard {
            definition: "30000000-0000-0000-0000-000000000001".into(),
            owner: opponent, controller: opponent, zone: Zone::Library,
            tapped: false, commander: false,
        }]);
        if !events::has_event_time(&state) {
            events::enable_event_time(&mut state).unwrap();
        }
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = actor;
        state.scheduler.turn.step = crate::game::scheduler::Step::PrecombatMain;
        let entry = test_entry(actor, None, vec![Target::Player { seat: opponent }]);
        assert!(exile_opponent_top_for_turn(&mut state, &catalog, &entry, actor).is_err());
        assert!(exile_opponent_top_for_turn(&mut state, &catalog, &entry, opponent).unwrap());
        assert!(!exile_opponent_top_for_turn(&mut state, &catalog, &entry, opponent).unwrap());
        assert_eq!(state.play_permission_sources(actor).count(), 1);
        assert_eq!(state.play_permission_sources(opponent).count(), 0);
        assert_eq!(state.objects_in(opponent, Zone::Exile).len(), 1);
        state.expire_play_permissions_at_cleanup(actor, 0);
        assert_eq!(state.play_permission_sources(actor).count(), 0);
    }

    #[test]
    fn public_moves_filtered_battlefield_controller_and_exclude_source() {
        let creature_id = "30000000-0000-0000-0000-000000000001";
        let land_id = "30000000-0000-0000-0000-000000000003";
        let (catalog, state) = fixture_two_player(vec![
            FixtureCard {
                definition: creature_id.into(),
                owner: SeatId(0),
                controller: SeatId(0),
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            },
            FixtureCard {
                definition: creature_id.into(),
                owner: SeatId(1),
                controller: SeatId(1),
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            },
            FixtureCard {
                definition: land_id.into(),
                owner: SeatId(1),
                controller: SeatId(1),
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            },
        ]);
        let own_creature = state.objects_in(SeatId(0), Zone::Battlefield)[0];
        let own_ref = state.card(own_creature).unwrap().reference();
        let opp_creature = state
            .objects_in(SeatId(1), Zone::Battlefield)
            .iter()
            .copied()
            .find(|id| state.card(*id).unwrap().definition.as_str() == creature_id)
            .unwrap();
        let opp_ref = state.card(opp_creature).unwrap().reference();

        let entry = test_entry(SeatId(0), Some(own_ref), vec![]);
        let opponents_nonland = PublicZoneSelection::Filtered {
            origin: Zone::Battlefield,
            destination: Zone::Hand,
            axis: PublicZoneRelationAxis::Controller,
            scope: PublicZoneSeatScope::Opponents,
            exclude_source: false,
            predicate: ObjectPredicate {
                types_none: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
            battlefield_controller: None,
            battlefield_tapped: false,
        };
        let proposals = public_moves(&state, &catalog, &entry, &opponents_nonland).unwrap();
        assert_eq!(proposals.len(), 1);
        assert_eq!(proposals[0].object, opp_ref);
        assert_eq!(proposals[0].destination, Zone::Hand);

        let all_other_creatures = PublicZoneSelection::Filtered {
            origin: Zone::Battlefield,
            destination: Zone::Hand,
            axis: PublicZoneRelationAxis::Controller,
            scope: PublicZoneSeatScope::Any,
            exclude_source: true,
            predicate: ObjectPredicate {
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            battlefield_controller: None,
            battlefield_tapped: false,
        };
        let proposals = public_moves(&state, &catalog, &entry, &all_other_creatures).unwrap();
        assert_eq!(proposals.len(), 1);
        assert_eq!(proposals[0].object, opp_ref);
    }

    #[test]
    fn public_moves_filtered_battlefield_owner_target_player() {
        let artifact_id = "30000000-0000-0000-0000-000000000002";
        let (catalog, state) = fixture_two_player(vec![
            FixtureCard {
                definition: artifact_id.into(),
                owner: SeatId(1),
                controller: SeatId(0),
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            },
            FixtureCard {
                definition: artifact_id.into(),
                owner: SeatId(0),
                controller: SeatId(0),
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            },
        ]);
        let stolen = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .copied()
            .find(|id| state.card(*id).unwrap().owner == SeatId(1))
            .unwrap();
        let stolen_ref = state.card(stolen).unwrap().reference();
        let entry = test_entry(SeatId(0), None, vec![Target::Player { seat: SeatId(1) }]);
        let selection = PublicZoneSelection::Filtered {
            origin: Zone::Battlefield,
            destination: Zone::Hand,
            axis: PublicZoneRelationAxis::Owner,
            scope: PublicZoneSeatScope::TargetPlayer { slot: 0 },
            exclude_source: false,
            predicate: ObjectPredicate {
                types_all: vec![CardType::Artifact],
                ..ObjectPredicate::default()
            },
            battlefield_controller: None,
            battlefield_tapped: false,
        };
        let proposals = public_moves(&state, &catalog, &entry, &selection).unwrap();
        assert_eq!(proposals.len(), 1);
        assert_eq!(proposals[0].object, stolen_ref);
    }

    #[test]
    fn current_turn_returns_only_the_live_graveyard_incarnation() {
        use crate::game::artifacts::instruction::CurrentTurnGraveyardReturn as Return;
        let creature = "30000000-0000-0000-0000-000000000001";
        let artifact = "30000000-0000-0000-0000-000000000002";
        let fixture = |id: &str, owner| FixtureCard {
            definition: id.into(), owner, controller: owner, zone: Zone::Battlefield,
            tapped: false, commander: false,
        };
        let (catalog, mut state) = fixture_two_player(vec![
            fixture(creature, SeatId(0)), fixture(artifact, SeatId(0)),
            fixture(creature, SeatId(1)), fixture(creature, SeatId(1)),
        ]);
        let entry = test_entry(SeatId(0), None, Vec::new());
        let moves = |state: &State, scope| public_moves(state, &catalog, &entry,
            &PublicZoneSelection::CurrentTurnGraveyard { scope });
        assert!(moves(&state, Return::OwnCardsToHand).is_err());
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.step_occurrence = 1;
        let proposals = state.battlefield().map(|card|
            ZoneProposal::for_object(&state, card.reference(), Zone::Graveyard, None).unwrap()
        ).collect();
        let arrivals = events::move_zones(&mut state, &catalog, proposals).unwrap();
        let stale = arrivals.iter().find(|row| row.departure.owner == SeatId(1)).unwrap().object;
        let out = ZoneProposal::for_object(&state, stale, Zone::Hand, None).unwrap();
        let hand = events::move_zone(&mut state, &catalog, out).unwrap().object;
        let back = ZoneProposal::for_object(&state, hand, Zone::Graveyard, None).unwrap();
        events::move_zone(&mut state, &catalog, back).unwrap();
        assert_eq!(moves(&state, Return::OwnCardsToHand).unwrap().len(), 2);
        assert_eq!(moves(&state, Return::OwnCreaturesToHand).unwrap().len(), 1);
        let all = moves(&state, Return::AllCreaturesToBattlefield).unwrap();
        assert_eq!(all.len(), 2);
        assert!(all.iter().all(|p| p.destination == Zone::Battlefield && p.controller == Some(SeatId(0))));
        let own = moves(&state, Return::OwnPermanentsToOwnerBattlefield).unwrap();
        assert_eq!(own.len(), 2);
        assert!(own.iter().all(|p| p.destination == Zone::Battlefield && p.controller == Some(SeatId(0))));
        let each = moves(&state, Return::AllArtifactsCreaturesEnchantmentsLandsToOwnerBattlefield).unwrap();
        assert_eq!(each.len(), 3);
        assert!(each.iter().all(|p| p.destination == Zone::Battlefield && p.controller == Some(p.owner)));
        assert!(!each.iter().any(|p| p.object.id == stale.id));
        state.scheduler.turn.number = 2;
        assert!(moves(&state, Return::OwnCardsToHand).unwrap().is_empty());
        assert!(moves(&state, Return::OwnPermanentsToOwnerBattlefield).unwrap().is_empty());
    }

    #[test]
    fn public_moves_filtered_graveyard_scopes_and_guards() {
        let creature_id = "30000000-0000-0000-0000-000000000001";
        let artifact_id = "30000000-0000-0000-0000-000000000002";
        let (catalog, state) = fixture_two_player(vec![
            FixtureCard {
                definition: creature_id.into(),
                owner: SeatId(0),
                controller: SeatId(0),
                zone: Zone::Graveyard,
                tapped: false,
                commander: false,
            },
            FixtureCard {
                definition: creature_id.into(),
                owner: SeatId(1),
                controller: SeatId(1),
                zone: Zone::Graveyard,
                tapped: false,
                commander: false,
            },
            FixtureCard {
                definition: artifact_id.into(),
                owner: SeatId(1),
                controller: SeatId(1),
                zone: Zone::Graveyard,
                tapped: false,
                commander: false,
            },
        ]);
        let entry = test_entry(SeatId(0), None, vec![Target::Player { seat: SeatId(1) }]);
        let all_gy = PublicZoneSelection::Filtered {
            origin: Zone::Graveyard,
            destination: Zone::Exile,
            axis: PublicZoneRelationAxis::Owner,
            scope: PublicZoneSeatScope::Any,
            exclude_source: false,
            predicate: ObjectPredicate::default(),
            battlefield_controller: None,
            battlefield_tapped: false,
        };
        assert_eq!(public_moves(&state, &catalog, &entry, &all_gy).unwrap().len(), 3);

        let target_creatures = PublicZoneSelection::Filtered {
            origin: Zone::Graveyard,
            destination: Zone::Exile,
            axis: PublicZoneRelationAxis::Owner,
            scope: PublicZoneSeatScope::TargetPlayer { slot: 0 },
            exclude_source: false,
            predicate: ObjectPredicate {
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            battlefield_controller: None,
            battlefield_tapped: false,
        };
        let proposals = public_moves(&state, &catalog, &entry, &target_creatures).unwrap();
        assert_eq!(proposals.len(), 1);
        assert_eq!(proposals[0].owner, SeatId(1));

        let bad_axis = PublicZoneSelection::Filtered {
            origin: Zone::Graveyard,
            destination: Zone::Exile,
            axis: PublicZoneRelationAxis::Controller,
            scope: PublicZoneSeatScope::Any,
            exclude_source: false,
            predicate: ObjectPredicate::default(),
            battlefield_controller: None,
            battlefield_tapped: false,
        };
        assert!(public_moves(&state, &catalog, &entry, &bad_axis).is_err());

        let bad_exclude = PublicZoneSelection::Filtered {
            origin: Zone::Graveyard,
            destination: Zone::Exile,
            axis: PublicZoneRelationAxis::Owner,
            scope: PublicZoneSeatScope::Any,
            exclude_source: true,
            predicate: ObjectPredicate::default(),
            battlefield_controller: None,
            battlefield_tapped: false,
        };
        assert!(public_moves(&state, &catalog, &entry, &bad_exclude).is_err());
    }

    #[test]
    fn public_moves_filtered_graveyard_to_battlefield_controller_and_tapped() {
        let creature_id = "30000000-0000-0000-0000-000000000001";
        let (catalog, state) = fixture_two_player(vec![
            FixtureCard {
                definition: creature_id.into(),
                owner: SeatId(0),
                controller: SeatId(0),
                zone: Zone::Graveyard,
                tapped: false,
                commander: false,
            },
            FixtureCard {
                definition: creature_id.into(),
                owner: SeatId(1),
                controller: SeatId(1),
                zone: Zone::Graveyard,
                tapped: false,
                commander: false,
            },
        ]);
        let entry = test_entry(SeatId(0), None, vec![Target::Player { seat: SeatId(1) }]);

        let under_owner = PublicZoneSelection::Filtered {
            origin: Zone::Graveyard,
            destination: Zone::Battlefield,
            axis: PublicZoneRelationAxis::Owner,
            scope: PublicZoneSeatScope::Any,
            exclude_source: false,
            predicate: ObjectPredicate {
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            battlefield_controller: None,
            battlefield_tapped: false,
        };
        let proposals = public_moves(&state, &catalog, &entry, &under_owner).unwrap();
        assert_eq!(proposals.len(), 2);
        assert!(proposals.iter().all(|p| p.destination == Zone::Battlefield));
        assert!(proposals.iter().all(|p| p.controller == Some(p.owner)));
        assert!(public_moves_enters_tapped(&under_owner, &proposals).is_empty());

        let under_actor_tapped = PublicZoneSelection::Filtered {
            origin: Zone::Graveyard,
            destination: Zone::Battlefield,
            axis: PublicZoneRelationAxis::Owner,
            scope: PublicZoneSeatScope::Any,
            exclude_source: false,
            predicate: ObjectPredicate {
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            battlefield_controller: Some(RecipientRef::Controller),
            battlefield_tapped: true,
        };
        let proposals = public_moves(&state, &catalog, &entry, &under_actor_tapped).unwrap();
        assert_eq!(proposals.len(), 2);
        assert!(proposals.iter().all(|p| p.controller == Some(SeatId(0))));
        let tapped = public_moves_enters_tapped(&under_actor_tapped, &proposals);
        assert_eq!(tapped.len(), 2);

        let under_target_player = PublicZoneSelection::Filtered {
            origin: Zone::Graveyard,
            destination: Zone::Battlefield,
            axis: PublicZoneRelationAxis::Owner,
            scope: PublicZoneSeatScope::Any,
            exclude_source: false,
            predicate: ObjectPredicate {
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            battlefield_controller: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
            battlefield_tapped: false,
        };
        let proposals = public_moves(&state, &catalog, &entry, &under_target_player).unwrap();
        assert_eq!(proposals.len(), 2);
        assert!(proposals.iter().all(|p| p.controller == Some(SeatId(1))));

        // Adjacent rejects: wrong origin, options on non-battlefield destination, multi-seat controller.
        let wrong_origin = PublicZoneSelection::Filtered {
            origin: Zone::Battlefield,
            destination: Zone::Battlefield,
            axis: PublicZoneRelationAxis::Owner,
            scope: PublicZoneSeatScope::Any,
            exclude_source: false,
            predicate: ObjectPredicate::default(),
            battlefield_controller: None,
            battlefield_tapped: false,
        };
        assert!(public_moves(&state, &catalog, &entry, &wrong_origin).is_err());

        let tapped_on_hand = PublicZoneSelection::Filtered {
            origin: Zone::Graveyard,
            destination: Zone::Hand,
            axis: PublicZoneRelationAxis::Owner,
            scope: PublicZoneSeatScope::Any,
            exclude_source: false,
            predicate: ObjectPredicate::default(),
            battlefield_controller: None,
            battlefield_tapped: true,
        };
        assert!(public_moves(&state, &catalog, &entry, &tapped_on_hand).is_err());

        let multi_controller = PublicZoneSelection::Filtered {
            origin: Zone::Graveyard,
            destination: Zone::Battlefield,
            axis: PublicZoneRelationAxis::Owner,
            scope: PublicZoneSeatScope::Any,
            exclude_source: false,
            predicate: ObjectPredicate::default(),
            battlefield_controller: Some(RecipientRef::AllPlayers),
            battlefield_tapped: false,
        };
        assert!(public_moves(&state, &catalog, &entry, &multi_controller).is_err());
    }

    #[test]
    fn execute_recycle_graveyards_into_libraries_shuffle_and_commanders() {
        use crate::game::artifacts::instruction::RecycleLibraryPlacement;
        use crate::game::effects::{EffectProgress, InstructionOutcome, PendingInstruction};

        let creature_id = "30000000-0000-0000-0000-000000000001";
        let artifact_id = "30000000-0000-0000-0000-000000000002";
        let land_id = "30000000-0000-0000-0000-000000000003";
        let commander_id = "30000000-0000-0000-0000-000000000004";
        let mut commander_def = test_card_def(commander_id, "Test Commander", vec![CardType::Creature]);
        commander_def.legendary = true;
        let catalog = fixture_catalog_with_tokens(
            vec![
                test_card_def(creature_id, "Test Creature", vec![CardType::Creature]),
                test_card_def(artifact_id, "Test Artifact", vec![CardType::Artifact]),
                test_card_def(land_id, "Test Land", vec![CardType::Land]),
                commander_def,
            ],
            vec![],
        )
        .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "zone-results-test".into(),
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
                cards: vec![
                    FixtureCard {
                        definition: commander_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Command,
                        tapped: false,
                        commander: true,
                    },
                    FixtureCard {
                        definition: artifact_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: creature_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Graveyard,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: land_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Graveyard,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: creature_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let source_id = state.objects_in(SeatId(0), Zone::Battlefield)[0];
        let source_ref = state.card(source_id).unwrap().reference();
        let entry = test_entry(SeatId(0), Some(source_ref), vec![]);

        let progress = execute_recycle_graveyards_into_libraries(
            &mut state,
            &catalog,
            &entry,
            &RecipientRef::Controller,
            true,
            true,
            true,
            true,
            RecycleLibraryPlacement::Shuffle,
        )
        .unwrap();
        // Moving the commander from Command to Hand triggers the CR 903.9b
        // CommanderDestination replacement choice before committing the batch.
        let decision = match progress {
            EffectProgress::Pending(decision) => decision,
            other => panic!("expected Pending CommanderDestination choice, got {other:?}"),
        };
        assert_eq!(decision.actor, SeatId(0));
        let continuation = match decision.continuation.pending {
            PendingInstruction::RecycleGraveyards { request } => request.continuation,
            other => panic!("expected PendingInstruction::RecycleGraveyards, got {other:?}"),
        };
        assert_eq!(
            continuation.choice().kind,
            events::ZoneChoiceKind::CommanderDestination
        );
        assert_eq!(continuation.choice().destination, Zone::Hand);
        let draft = match events::resume_zone_change(
            &state,
            &catalog,
            continuation,
            events::ZoneSelection::Normal,
        )
        .unwrap()
        {
            events::ZoneProgress::Complete(draft) => draft,
            events::ZoneProgress::Awaiting(_) => panic!("expected complete zone draft"),
        };
        let arrivals =
            events::commit_zone_change_with_demands(&mut state, &catalog, draft, BTreeMap::new())
                .unwrap();
        assert!(state.objects_in(SeatId(0), Zone::Command).is_empty());
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 1);
        assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 1);
        assert_eq!(state.objects_in(SeatId(0), Zone::Library).len(), 3);
        // NOTE: execute_recycle_graveyards_into_libraries currently returns a
        // generic PendingInstruction::Zone, and effects.rs does not yet route
        // Operation::RecycleGraveyardsIntoLibraries through
        // validate_continuation_binding / finish_zone_change, so committing the
        // resumed draft alone does not run the post-commit shuffle loop yet.
        let shuffles = events::events_after(&state, events::EventId(0))
            .iter()
            .filter(|row| {
                matches!(
                    row.kind,
                    events::EventKind::LibraryShuffled { owner } if owner == SeatId(0)
                )
            })
            .count();
        assert_eq!(shuffles, 0);

        // Re-entering finish_recycle_graveyards_arrivals with the committed
        // arrivals runs the exact post-commit APNAP library shuffle.
        let post_progress = finish_recycle_graveyards_arrivals(
            &mut state,
            &catalog,
            &entry,
            &[SeatId(0)],
            RecycleLibraryPlacement::Shuffle,
            &arrivals,
        )
        .unwrap();
        assert!(matches!(
            post_progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let shuffles_after = events::events_after(&state, events::EventId(0))
            .iter()
            .filter(|row| {
                matches!(
                    row.kind,
                    events::EventKind::LibraryShuffled { owner } if owner == SeatId(0)
                )
            })
            .count();
        assert_eq!(shuffles_after, 1);
    }

    #[test]
    fn execute_recycle_graveyards_into_libraries_commander_redirect_and_shuffle() {
        use crate::game::artifacts::instruction::RecycleLibraryPlacement;
        use crate::game::effects::{EffectProgress, InstructionOutcome, PendingInstruction};

        let creature_id = "30000000-0000-0000-0000-000000000001";
        let spell_id = "30000000-0000-0000-0000-000000000002";
        let land_id = "30000000-0000-0000-0000-000000000003";
        let commander_id = "30000000-0000-0000-0000-000000000004";
        let mut commander_def = test_card_def(commander_id, "Test Commander", vec![CardType::Creature]);
        commander_def.legendary = true;
        let mut source = test_card_def(spell_id, "Recycling Spell", vec![CardType::Sorcery]);
        source.abilities[0].instructions = vec![Operation::RecycleGraveyardsIntoLibraries {
            players: RecipientRef::Controller, include_hand: true, include_source: true,
            nonland_only: true, return_owned_commanders: true,
            placement: RecycleLibraryPlacement::Shuffle,
        }];
        let catalog = crate::game::artifacts::fixture_catalog_v6(
            vec![
                test_card_def(creature_id, "Test Creature", vec![CardType::Creature]),
                source,
                test_card_def(land_id, "Test Land", vec![CardType::Land]),
                commander_def,
            ],
        )
        .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "zone-results-commander-redirect-test".into(),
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
                        definition: commander_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Command,
                        tapped: false,
                        commander: true,
                    },
                    FixtureCard {
                        definition: spell_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: creature_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Graveyard,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: land_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Graveyard,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: creature_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let source = state.cards().find(|card| card.definition == spell_id)
            .unwrap().reference();
        let source = state.move_object(source, Zone::Stack, Some(SeatId(0))).unwrap();
        let mut entry = test_entry(SeatId(0), Some(source), vec![]);
        entry.object.program = ProgramRef {
            card: spell_id.into(),
            ability: Some(format!("{spell_id}:spell")),
        };
        state.scheduler.stack.push(entry.clone());
        let progress = super::super::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        let decision = match progress {
            EffectProgress::Pending(decision) => decision,
            other => panic!("expected Pending CommanderDestination choice, got {other:?}"),
        };
        assert_eq!(decision.actor, SeatId(0));
        let request = match decision.continuation.pending {
            PendingInstruction::RecycleGraveyards { request } => request,
            other => panic!("expected PendingInstruction::RecycleGraveyards, got {other:?}"),
        };
        assert_eq!(
            request.continuation.choice().kind,
            events::ZoneChoiceKind::CommanderDestination
        );
        assert_eq!(request.continuation.choice().destination, Zone::Hand);

        let mut wrong = request.clone();
        wrong.placement = RecycleLibraryPlacement::RandomBottom;
        assert!(validate_recycle_graveyards_continuation(&state, &catalog, &entry, &wrong).is_err());
        let mut inactive = entry.clone();
        inactive.instruction += 1;
        assert!(validate_recycle_graveyards_continuation(&state, &catalog, &inactive, &request).is_err());
        validate_recycle_graveyards_continuation(&state, &catalog, &entry, &request).unwrap();
        let step = resume_recycle_graveyards_into_libraries(
            &mut state,
            &catalog,
            &entry,
            request,
            events::ZoneSelection::Command,
        )
        .unwrap();
        match step {
            RecycleGraveyardsStep::Complete(EffectProgress::Complete(
                InstructionOutcome::Applied,
            )) => {}
            other => panic!("expected Applied completion after commander redirect, got {other:?}"),
        }
        assert_eq!(state.objects_in(SeatId(0), Zone::Command).len(), 1);
        assert!(state.objects_in(SeatId(0), Zone::Hand).is_empty());
        assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 1);
        assert_eq!(state.objects_in(SeatId(0), Zone::Library).len(), 3);
        let shuffles = events::events_after(&state, events::EventId(0))
            .iter()
            .filter(|row| {
                matches!(
                    row.kind,
                    events::EventKind::LibraryShuffled { owner } if owner == SeatId(0)
                )
            })
            .count();
        assert_eq!(shuffles, 1);
    }

    #[test]
    fn execute_recycle_graveyards_into_libraries_random_bottom() {
        use crate::game::artifacts::instruction::RecycleLibraryPlacement;
        use crate::game::effects::{EffectProgress, InstructionOutcome};

        let creature_id = "30000000-0000-0000-0000-000000000001";
        let artifact_id = "30000000-0000-0000-0000-000000000002";
        let (catalog, mut state) = fixture_two_player(vec![
            FixtureCard {
                definition: artifact_id.into(),
                owner: SeatId(1),
                controller: SeatId(1),
                zone: Zone::Library,
                tapped: false,
                commander: false,
            },
            FixtureCard {
                definition: creature_id.into(),
                owner: SeatId(1),
                controller: SeatId(1),
                zone: Zone::Graveyard,
                tapped: false,
                commander: false,
            },
            FixtureCard {
                definition: creature_id.into(),
                owner: SeatId(1),
                controller: SeatId(1),
                zone: Zone::Graveyard,
                tapped: false,
                commander: false,
            },
        ]);
        let original_top = state.top_of_library(SeatId(1)).unwrap();
        let entry = test_entry(SeatId(0), None, vec![Target::Player { seat: SeatId(1) }]);

        let progress = execute_recycle_graveyards_into_libraries(
            &mut state,
            &catalog,
            &entry,
            &RecipientRef::AnnouncedTarget { slot: 0 },
            false,
            false,
            false,
            false,
            RecycleLibraryPlacement::RandomBottom,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(state.objects_in(SeatId(1), Zone::Graveyard).is_empty());
        assert_eq!(state.objects_in(SeatId(1), Zone::Library).len(), 3);
        assert_eq!(state.top_of_library(SeatId(1)), Some(original_top));
        let shuffles = events::events_after(&state, events::EventId(0))
            .iter()
            .filter(|row| matches!(row.kind, events::EventKind::LibraryShuffled { .. }))
            .count();
        assert_eq!(shuffles, 0);
    }

    #[test]
    fn departure_demands_standalone_shuffle_into_owner_library() {
        let standalone = [Operation::ShuffleTargetIntoOwnerLibrary { target: 0 }];
        assert_eq!(departure_demands_for_body(&standalone), Some((0, Vec::new())));

        let with_unrelated_followup = [
            Operation::ShuffleTargetIntoOwnerLibrary { target: 0 },
            Operation::GainLife { amount: 1 },
        ];
        assert_eq!(
            departure_demands_for_body(&with_unrelated_followup),
            Some((0, Vec::new()))
        );

        let matching_reveal = [
            Operation::ShuffleTargetIntoOwnerLibrary { target: 0 },
            Operation::RevealLibraryTopFor {
                recipient: RecipientRef::TargetOwner { slot: 0 },
            },
        ];
        assert_eq!(
            departure_demands_for_body(&matching_reveal),
            Some((0, Vec::new()))
        );

        let matching_prior_permanent = [
            Operation::ShuffleTargetIntoOwnerLibrary { target: 0 },
            Operation::Conditional {
                condition: EffectCondition::PriorZonePermanentCard {
                    slot: 0,
                    origin: Zone::Battlefield,
                },
                then_body: Vec::new(),
                else_body: Vec::new(),
            },
        ];
        assert_eq!(
            departure_demands_for_body(&matching_prior_permanent),
            Some((0, Vec::new()))
        );

        // Adjacent reject: mismatched reveal slot must not fall through to standalone arm.
        let mismatched_reveal = [
            Operation::ShuffleTargetIntoOwnerLibrary { target: 0 },
            Operation::RevealLibraryTopFor {
                recipient: RecipientRef::TargetOwner { slot: 1 },
            },
        ];
        assert_eq!(departure_demands_for_body(&mismatched_reveal), None);

        // Adjacent reject: mismatched prior-zone permanent slot must not fall through.
        let mismatched_prior_permanent = [
            Operation::ShuffleTargetIntoOwnerLibrary { target: 0 },
            Operation::Conditional {
                condition: EffectCondition::PriorZonePermanentCard {
                    slot: 1,
                    origin: Zone::Battlefield,
                },
                then_body: Vec::new(),
                else_body: Vec::new(),
            },
        ];
        assert_eq!(
            departure_demands_for_body(&mismatched_prior_permanent),
            None
        );
    }

    #[test]
    fn departure_demands_destroy_or_exile_then_target_owner_life_gain() {
        let destroy_owner_life = [
            Operation::Destroy { target: 0 },
            Operation::GainLifeAmount {
                amount: AmountExpr::Fixed(4),
                recipient: RecipientRef::TargetOwner { slot: 0 },
            },
        ];
        assert_eq!(
            departure_demands_for_body(&destroy_owner_life),
            Some((0, Vec::new()))
        );

        let exile_owner_life = [
            Operation::Exile { target: 0 },
            Operation::GainLifeAmount {
                amount: AmountExpr::Fixed(4),
                recipient: RecipientRef::TargetOwner { slot: 0 },
            },
        ];
        assert_eq!(
            departure_demands_for_body(&exile_owner_life),
            Some((0, Vec::new()))
        );

        // Adjacent reject: mismatched target slot.
        let mismatched_slot = [
            Operation::Destroy { target: 0 },
            Operation::GainLifeAmount {
                amount: AmountExpr::Fixed(4),
                recipient: RecipientRef::TargetOwner { slot: 1 },
            },
        ];
        assert_eq!(departure_demands_for_body(&mismatched_slot), None);

        // TargetController (fixed amount) records a departure receipt with no extra stat demand.
        let controller_life = [
            Operation::Destroy { target: 0 },
            Operation::GainLifeAmount {
                amount: AmountExpr::Fixed(4),
                recipient: RecipientRef::TargetController { slot: 0 },
            },
        ];
        assert_eq!(
            departure_demands_for_body(&controller_life),
            Some((0, Vec::new()))
        );

        // Adjacent reject: Controller recipient does not request a departure receipt.
        let wrong_recipient = [
            Operation::Destroy { target: 0 },
            Operation::GainLifeAmount {
                amount: AmountExpr::Fixed(4),
                recipient: RecipientRef::Controller,
            },
        ];
        assert_eq!(departure_demands_for_body(&wrong_recipient), None);

        // Adjacent reject: non-destroy/exile move does not match Destroy|Exile arm.
        let wrong_move = [
            Operation::ReturnToHand { target: 0 },
            Operation::GainLifeAmount {
                amount: AmountExpr::Fixed(4),
                recipient: RecipientRef::TargetOwner { slot: 0 },
            },
        ];
        assert_eq!(departure_demands_for_body(&wrong_move), None);
    }

    #[test]
    fn mana_value_token_demand_requires_same_destroyed_slot() {
        use crate::game::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
        use crate::game::artifacts::quantity::PaidObjectCharacteristic;
        let tokens = Operation::CreateTokenAmount {
            token: "token".into(),
            recipient: None, tapped: false, attacking: false, cleanup: None,
            amount: AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                slot: 0, characteristic: PaidObjectCharacteristic::ManaValue,
            }),
        };
        for regeneration in [RegenerationPolicy::Allowed, RegenerationPolicy::Prohibited] {
            let destroy = |slot| Operation::DestructionBatch {
                batch: DestructionBatch { recipients: RecipientRef::AnnouncedTarget { slot }, regeneration }
            };
            let pump = Operation::ModifySourceDynamic {
                power: AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                    slot: 0, characteristic: PaidObjectCharacteristic::ManaValue,
                }),
                toughness: AmountExpr::Fixed(0), keywords: vec![],
            };
            assert_eq!(departure_demands_for_body(&[destroy(0), pump.clone()]),
                Some((0, vec![QuantityDemand::DestroyedTargetManaValue])));
            assert_eq!(departure_demands_for_body(&[destroy(1), pump]), None);
            assert_eq!(departure_demands_for_body(&[destroy(0), tokens.clone()]),
                Some((0, vec![QuantityDemand::DestroyedTargetManaValue])));
            assert_eq!(departure_demands_for_body(&[destroy(1), tokens.clone()]), None);
        }
        assert_eq!(departure_demands_for_body(&[Operation::Exile { target: 0 }, tokens.clone()]),
            Some((0, vec![QuantityDemand::DestroyedTargetManaValue])));
        assert_eq!(departure_demands_for_body(&[Operation::Exile { target: 1 }, tokens.clone()]), None);
        assert_eq!(departure_demands_for_body(&[Operation::ReturnToHand { target: 0 }, tokens]), None);
    }

    #[test]
    fn departure_demands_destruction_batch_then_target_owner_life_gain() {
        use crate::game::artifacts::recipient::{DestructionBatch, RegenerationPolicy};

        let matching = [
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                    regeneration: RegenerationPolicy::Prohibited,
                },
            },
            Operation::GainLifeAmount {
                amount: AmountExpr::Fixed(4),
                recipient: RecipientRef::TargetOwner { slot: 0 },
            },
        ];
        assert_eq!(departure_demands_for_body(&matching), Some((0, Vec::new())));

        // Adjacent reject: mismatched target slot.
        let mismatched_slot = [
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                    regeneration: RegenerationPolicy::Prohibited,
                },
            },
            Operation::GainLifeAmount {
                amount: AmountExpr::Fixed(4),
                recipient: RecipientRef::TargetOwner { slot: 1 },
            },
        ];
        assert_eq!(departure_demands_for_body(&mismatched_slot), None);

        // Adjacent reject: TargetController does not match TargetOwner arm.
        let wrong_recipient = [
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                    regeneration: RegenerationPolicy::Prohibited,
                },
            },
            Operation::GainLifeAmount {
                amount: AmountExpr::Fixed(4),
                recipient: RecipientRef::TargetController { slot: 0 },
            },
        ];
        assert_eq!(departure_demands_for_body(&wrong_recipient), None);

        // Adjacent reject: non-announced destruction batch does not match.
        let non_announced = [
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::AllPlayers,
                    regeneration: RegenerationPolicy::Prohibited,
                },
            },
            Operation::GainLifeAmount {
                amount: AmountExpr::Fixed(4),
                recipient: RecipientRef::TargetOwner { slot: 0 },
            },
        ];
        assert_eq!(departure_demands_for_body(&non_announced), None);
    }

    #[test]
    fn departure_demands_return_to_hand_then_target_controller_life_loss() {
        use crate::game::artifacts::recipient::{CompanionGain, LifeBatch};

        let vapor_snag = [
            Operation::ReturnToHand { target: 0 },
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(1),
                    losers: RecipientRef::TargetController { slot: 0 },
                    gain: CompanionGain::None,
                },
            },
        ];
        assert_eq!(departure_demands_for_body(&vapor_snag), Some((0, Vec::new())));

        // Adjacent reject: mismatched target slot.
        let mismatched_slot = [
            Operation::ReturnToHand { target: 0 },
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(1),
                    losers: RecipientRef::TargetController { slot: 1 },
                    gain: CompanionGain::None,
                },
            },
        ];
        assert_eq!(departure_demands_for_body(&mismatched_slot), None);

        // Adjacent reject: non-TargetController losers do not require departure receipt.
        let wrong_losers = [
            Operation::ReturnToHand { target: 0 },
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(1),
                    losers: RecipientRef::TargetOwner { slot: 0 },
                    gain: CompanionGain::None,
                },
            },
        ];
        assert_eq!(departure_demands_for_body(&wrong_losers), None);
    }

    #[test]
    fn public_moves_same_name_and_target_owner_select_exact_objects() {
        let creature_id = "30000000-0000-0000-0000-000000000001";
        let artifact_id = "30000000-0000-0000-0000-000000000002";
        let (catalog, state) = fixture_two_player(vec![
            FixtureCard {
                definition: creature_id.into(),
                owner: SeatId(0),
                controller: SeatId(0),
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            },
            FixtureCard {
                definition: creature_id.into(),
                owner: SeatId(1),
                controller: SeatId(1),
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            },
            FixtureCard {
                definition: artifact_id.into(),
                owner: SeatId(1),
                controller: SeatId(1),
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            },
            FixtureCard {
                definition: creature_id.into(),
                owner: SeatId(0),
                controller: SeatId(0),
                zone: Zone::Graveyard,
                tapped: false,
                commander: false,
            },
            FixtureCard {
                definition: creature_id.into(),
                owner: SeatId(0),
                controller: SeatId(0),
                zone: Zone::Graveyard,
                tapped: false,
                commander: false,
            },
            FixtureCard {
                definition: artifact_id.into(),
                owner: SeatId(0),
                controller: SeatId(0),
                zone: Zone::Graveyard,
                tapped: false,
                commander: false,
            },
            FixtureCard {
                definition: creature_id.into(),
                owner: SeatId(1),
                controller: SeatId(1),
                zone: Zone::Graveyard,
                tapped: false,
                commander: false,
            },
        ]);
        let bf_creature_0 = state
            .card(state.objects_in(SeatId(0), Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let bf_creature_1 = state
            .objects_in(SeatId(1), Zone::Battlefield)
            .iter()
            .copied()
            .find(|id| state.card(*id).unwrap().definition.as_str() == creature_id)
            .map(|id| state.card(id).unwrap().reference())
            .unwrap();
        let gy_0_creatures: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Graveyard)
            .iter()
            .copied()
            .filter(|id| state.card(*id).unwrap().definition.as_str() == creature_id)
            .map(|id| state.card(id).unwrap().reference())
            .collect();
        let gy_1_creature = state
            .card(state.objects_in(SeatId(1), Zone::Graveyard)[0])
            .unwrap()
            .reference();

        let bf_entry = test_entry(SeatId(0), None, vec![Target::Object { object: bf_creature_0 }]);
        let echoing_truth = PublicZoneSelection::SameName {
            origin: Zone::Battlefield,
            destination: Zone::Hand,
            axis: PublicZoneRelationAxis::Controller,
            scope: PublicZoneSeatScope::Any,
            target: 0,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
        };
        let moved_bf: Vec<ObjectRef> = public_moves(&state, &catalog, &bf_entry, &echoing_truth)
            .unwrap()
            .into_iter()
            .map(|p| p.object)
            .collect();
        assert_eq!(moved_bf.len(), 2);
        assert!(moved_bf.contains(&bf_creature_0));
        assert!(moved_bf.contains(&bf_creature_1));

        let gy_entry = test_entry(
            SeatId(0),
            None,
            vec![Target::Object {
                object: gy_0_creatures[0],
            }],
        );
        let echoing_return = PublicZoneSelection::SameName {
            origin: Zone::Graveyard,
            destination: Zone::Hand,
            axis: PublicZoneRelationAxis::Owner,
            scope: PublicZoneSeatScope::Actor,
            target: 0,
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                token: Some(false),
                ..ObjectPredicate::default()
            },
        };
        let moved_gy: Vec<ObjectRef> = public_moves(&state, &catalog, &gy_entry, &echoing_return)
            .unwrap()
            .into_iter()
            .map(|p| p.object)
            .collect();
        assert_eq!(moved_gy.len(), 2);
        assert!(moved_gy.contains(&gy_0_creatures[0]));
        assert!(moved_gy.contains(&gy_0_creatures[1]));

        // TargetOwner exile scopes strictly to target card's owner's graveyard (Nurgle's Conscription).
        let nurgle_entry = test_entry(
            SeatId(0),
            None,
            vec![Target::Object {
                object: gy_1_creature,
            }],
        );
        let nurgle_sel = PublicZoneSelection::Filtered {
            origin: Zone::Graveyard,
            destination: Zone::Exile,
            axis: PublicZoneRelationAxis::Owner,
            scope: PublicZoneSeatScope::TargetOwner { slot: 0 },
            exclude_source: false,
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
            battlefield_controller: None,
            battlefield_tapped: false,
        };
        let moved_nurgle: Vec<ObjectRef> =
            public_moves(&state, &catalog, &nurgle_entry, &nurgle_sel)
                .unwrap()
                .into_iter()
                .map(|p| p.object)
                .collect();
        assert_eq!(moved_nurgle, vec![gy_1_creature]);
    }
}

/// Read toughness after the committed entry, so entry counters and continuous
/// effects apply. A destination replacement that leaves no entrant yields no life.
pub(super) fn gain_returned_toughness(
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    arrival: &crate::game::events::ZoneArrival,
) -> Result<(), Error> {
    use crate::game::events::{self, LifeBatch, LifeGainPlan};
    if arrival.destination != Zone::Battlefield {
        return Ok(());
    }
    let Some(toughness) = crate::game::layers::current_characteristics(state, catalog, arrival.object)?
        .and_then(|facts| facts.toughness)
        .and_then(|value| u32::try_from(value).ok().filter(|&amount| amount > 0))
    else {
        return Ok(());
    };
    events::apply_life_batch(state, catalog, LifeBatch {
        losses: vec![], gain: LifeGainPlan::Fixed { seat: actor, amount: toughness },
        source: None, cause: Some(arrival.event),
    })?;
    Ok(())
}
