//! Bind authored zone-result operands without another zone mutation path.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::zone_results::{RecycleGraveyardsContinuation};

pub mod graveyard_exile_results;
pub mod mixed_exile;

pub(super) use graveyard_exile_results::{
    admits_graveyard_exile_copies, clue_after_graveyard_exile, is_graveyard_clue_trigger,
    life_after_graveyard_exile, selected_graveyard_exiles,
};

use crate::compat::{cause, completed, effect_error, invalid_state, pending_effect, EffectProgress, MatchContext};
use crate::host::{DepartureDemand, EffectsZonesHost, LifeBatch, LifeGainPlan, ZoneProgress};
use np_card_program::artifacts::instruction_path::{
    EffectCondition, InstructionBranch, InstructionPath,
};
use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
use np_rules_state_data::artifacts::Catalog;
use np_card_program::artifacts::{
    CardType, ObjectPredicate, Operation, RecipientRef, TargetRequirement,
};
use crate::host::ProtectionSource;
use np_rules_state_data::events::departures::QuantityDemand;
use np_rules_state_data::events::zone::{ZoneContinuation, ZoneOptions};
use np_rules_state_data::effects::PendingInstruction;
use np_rules_state_data::events::zone::{ZoneArrival, ZoneProposal};

use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{
    AttachmentTarget, ExileDesignationKind, ExileLinkLifetime, LibraryPosition, ObjectRef, SeatId,
    State, Zone,
};
use np_rules_state_data::wire::{Error, Target};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

/// The admissible follower of this ordinary zone operation identifies the
/// exact proposal whose pre-move characteristics the event owner must retain.
pub fn departure_demands(
    host: &dyn EffectsZonesHost,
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
        && let Some(next) = host.next_operation(catalog, entry)?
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
                np_card_program::artifacts::instruction_path::ReturnToHandCheck::GraveyardCardSubtype { .. });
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
    if entry.object.kind == np_rules_state_data::scheduler::StackKind::Spell && !entry.is_copy
        && let [child] = path.children()
        && child.branch == InstructionBranch::Else && child.slot == 0
        && path.root() == 0
        && let Some(ability) = host.resolution_ability(catalog, entry)?
        && ability.instructions.first().is_some_and(|op| host.admission_is_named_hand_cast_win(ability, op))
    {
        let source = entry.object.source.ok_or_else(|| invalid_state("named fallback has no stack source"))?;
        return Ok(BTreeMap::from([(source, DepartureDemand::default())]));
    }
    if !path.children().is_empty() {
        if matches!(host.path_operation_at(catalog, entry, path),
            Ok(Operation::ExileGraveyardGroupWithLife {
                outcome: np_card_program::artifacts::instruction::GraveyardExileLife::GainTwoIfCreatureOtherwiseBoostSource,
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
    let Some(current) = host.current_instruction(catalog, entry)? else {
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
    if entry.object.kind == np_rules_state_data::scheduler::StackKind::Spell && !entry.is_copy
        && current.body.get(path.root()..).is_some_and(|tail| crate::compat::has_terminal_source_move(host, tail))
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
pub(super) use np_card_program::vocabulary::zone_results::graveyard_target_value_pair;

fn departure_demands_for_body(body: &[Operation]) -> Option<(u8, Vec<QuantityDemand>)> {
    let (target, quantities) = match body {
        [first, second, ..] if graveyard_target_value_pair(first, second) =>
            (0, vec![QuantityDemand::GraveyardTargetManaValue]),
        [
            Operation::DestructionBatch { batch },
            Operation::ModifySourceDynamic {
                power: AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                    slot: 0, characteristic: np_card_program::artifacts::quantity::PaidObjectCharacteristic::ManaValue,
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
                slot, characteristic: np_card_program::artifacts::quantity::PaidObjectCharacteristic::ManaValue,
            }), recipient: None | Some(RecipientRef::Controller), ..
        }] if target == slot => (*slot, vec![QuantityDemand::DestroyedTargetManaValue]),
        [Operation::DestructionBatch { batch }, Operation::GainLifeAmount {
            recipient: RecipientRef::TargetController { slot },
            amount: AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                slot: amount_slot, characteristic: np_card_program::artifacts::quantity::PaidObjectCharacteristic::ManaValue,
            }),
        }] if slot == amount_slot && batch.recipients == (RecipientRef::AnnouncedTarget { slot: *slot }) =>
            (*slot, vec![QuantityDemand::DestroyedTargetManaValue]),
        [
            Operation::DestructionBatch { batch },
            Operation::CreateTokenAmount {
                amount: AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                    slot, characteristic: np_card_program::artifacts::quantity::PaidObjectCharacteristic::ManaValue,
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
                    np_card_program::artifacts::instruction::PublicZoneSelection::Filtered {
                        scope:
                            np_card_program::artifacts::instruction::PublicZoneSeatScope::TargetOwner {
                                slot,
                            },
                        ..
                    },
            }
            | Operation::MovePublicZoneSetWithFollowup {
                selection:
                    np_card_program::artifacts::instruction::PublicZoneSelection::Filtered {
                        scope:
                            np_card_program::artifacts::instruction::PublicZoneSeatScope::TargetOwner {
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

pub(super) use np_card_program::vocabulary::zone_results::is_shuffle_owner_draw_body;

pub(super) use np_card_program::vocabulary::zone_results::is_retained_draw_body;

pub fn exile_opponent_top_for_turn(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owner: SeatId,
) -> Result<bool, Error> {
    exile_foreign_top(host, state, catalog, entry, owner, false)
}

pub fn exile_attacking_opponent_top(
    host: &dyn EffectsZonesHost,
    state: &mut State, catalog: &Catalog, entry: &StackEntry, owner: SeatId,
) -> Result<bool, Error> {
    exile_foreign_top(host, state, catalog, entry, owner, true)
}

fn exile_foreign_top(
    host: &dyn EffectsZonesHost,
    state: &mut State, catalog: &Catalog, entry: &StackEntry, owner: SeatId, attacking: bool,
) -> Result<bool, Error> {
    let actor = entry.object.controller;
    if owner == actor || !state.player(owner).is_ok_and(|seat| seat.in_game) {
        return Err(invalid_state("exile permission lost its opponent target"));
    }
    let Some(top) = host.top_of_library(state, owner) else {
        return Ok(false);
    };
    let proposal = ZoneProposal::for_object(state, top, Zone::Exile, None)
        .map_err(|error| effect_error(entry, error))?;
    let ZoneProgress::Complete(draft) =
        host.prepare_zone_change(state, catalog, vec![proposal])
            .map_err(|error| effect_error(entry, error))?
    else {
        return Err(invalid_state("opponent top exile requires a destination continuation"));
    };
    let arrivals = host.commit_zone_change_with_demands(
        state, catalog, draft, std::collections::BTreeMap::from([(top, DepartureDemand::default())]),
    ).map_err(|error| effect_error(entry, error))?;
    if !matches!(arrivals.as_slice(), [arrival] if arrival.previous == top) {
        return Err(invalid_state("opponent top departure changed before permission issuance"));
    }
    let proof = if attacking {
        host.publish_attacking_opponent_top(state, actor, owner, &arrivals, crate::compat::cause(entry))
    } else {
        host.publish_opponent_top_for_turn(state, actor, owner, &arrivals, crate::compat::cause(entry))
    }
        .map_err(|error| effect_error(entry, error))?;
    if !host.exile_proof_arrivals(&proof).is_empty() {
        host.bank_play_permissions(state, &proof).map_err(|error| effect_error(entry, error))?;
    }
    Ok(true)
}

pub fn exile_opponent_prefix_through_next_own_turn(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owner: SeatId,
) -> Result<bool, Error> {
    let actor = entry.object.controller;
    if owner == actor { return Err(invalid_state("foreign prefix requires an opponent")); }
    let cards = host.scry_candidates(state, owner, 3).map_err(|error| effect_error(entry, error))?;
    let arrivals = exile_library_cohort(host, state, catalog, entry, &cards, None)?;
    if arrivals.is_empty() { return Ok(false); }
    let proof = host.publish_opponent_top_prefix_until_next_own_turn(
        state, actor, owner, &arrivals, crate::compat::cause(entry),
    ).map_err(|error| effect_error(entry, error))?;
    host.bank_play_permissions(state, &proof).map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

pub fn exile_opponents_top_while_exiled(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    let actor = entry.object.controller;
    let np_rules_state_data::events::TriggerContext::ActualStep { event, .. } = entry.trigger_context else {
        return Err(invalid_state("opponent library cohort has no end-step occurrence"));
    };
    if !host.is_controller_end_step(state, actor, event) {
        return Err(invalid_state("opponent library cohort belongs to another end step"));
    }
    let owners: Vec<_> = host.apnap_order(state).into_iter()
        .filter(|seat| *seat != actor)
        .filter_map(|owner| host.top_of_library(state, owner).map(|object| (object, owner)))
        .collect();
    let cards: Vec<_> = owners.iter().map(|(object, _)| *object).collect();
    let arrivals = exile_library_cohort(host, state, catalog, entry, &cards, Some(event))?;
    for (object, owner) in owners {
        let Some(arrival) = arrivals.iter().find(|arrival| arrival.previous == object) else { continue };
        let proof = host.publish_end_step_opponent_top(state, actor, owner, arrival, event)
            .map_err(|error| effect_error(entry, error))?;
        host.bank_play_permissions(state, &proof).map_err(|error| effect_error(entry, error))?;
    }
    Ok(!arrivals.is_empty())
}

fn exile_library_cohort(
    host: &dyn EffectsZonesHost,
    state: &mut State, catalog: &Catalog, entry: &StackEntry, cards: &[ObjectRef],
    cause: Option<np_rules_state_data::events::EventId>,
) -> Result<Vec<ZoneArrival>, Error> {
    if cards.is_empty() { return Ok(vec![]); }
    let proposals = cards.iter().map(|object| {
        ZoneProposal::for_object(state, *object, Zone::Exile, None)
            .map_err(|error| effect_error(entry, error))
    }).collect::<Result<Vec<_>, _>>()?;
    let ZoneProgress::Complete(draft) =
        host.prepare_zone_with_options(
            state, catalog, proposals, ZoneOptions { cause, ..Default::default() },
        ).map_err(|error| effect_error(entry, error))?
    else {
        return Err(invalid_state("opponent top exile requires a destination continuation"));
    };
    let demands = cards.iter().map(|object| (*object, DepartureDemand::default())).collect();
    Ok(host.commit_zone_change_with_demands(state, catalog, draft, demands)
        .map_err(|error| effect_error(entry, error))?
        .into_iter().filter(|arrival| arrival.destination == Zone::Exile).collect())
}

pub fn exile_top_grant_play_and_modify_source_power(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    let Some(top) = host.top_of_library(state, entry.object.controller) else {
        return Ok(false);
    };
    let mana_value = host.current_characteristics(state, catalog, top)?
        .and_then(|facts| facts.mana_value).unwrap_or(0);
    let arrivals = exile_top_and_permit(host, state, catalog, entry, 1, false, np_card_program::artifacts::library::ImpulseDuration::ThisTurn,
    )?;
    if arrivals.is_empty() {
        return Ok(false);
    }
    if let Some(source) = host.bindings_live_battlefield_source(state, entry) && mana_value > 0 {
        let power = i32::try_from(mana_value)
            .map_err(|_| invalid_state("exiled library mana value exceeds the power range"))?;
        host.layers_add_until_end_of_turn(state, catalog, source,
            np_card_program::layer_spec::Modifier { power, ..Default::default() })?;
    }
    Ok(true)
}

pub fn exile_top_and_permit(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    count: usize,
    graveyard_free: bool,
    duration: np_card_program::artifacts::library::ImpulseDuration,
) -> Result<Vec<ObjectRef>, Error> {
    let actor = entry.object.controller;
    let cards = host
        .scry_candidates(state, actor, count)
        .map_err(|error| effect_error(entry, error))?;
    if cards.is_empty() {
        return Ok(Vec::new());
    }
    let price = if graveyard_free {
        let event = entry
            .action_announcement
            .and_then(|event| host.event_at(state, event))
            .ok_or_else(|| {
                invalid_state("graveyard-dependent permission lacks its exact cast event")
            })?;
        let np_rules_state_data::events::EventKind::SpellCast {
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
            np_rules_state_data::state::PermittedPlayPrice::PrintedOrWithoutBaseManaCost
        } else {
            np_rules_state_data::state::PermittedPlayPrice::Printed
        }
    } else {
        np_rules_state_data::state::PermittedPlayPrice::Printed
    };
    exile_top_with_price(host, state, catalog, entry, actor, cards, price, duration)
}

pub fn exile_controller_top_for_free_play(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    use np_card_program::artifacts::library::ImpulseDuration;
    use np_rules_state_data::state::PermittedPlayPrice;

    let owner = entry.object.controller;
    let cards = host.scry_candidates(state, owner, 1)
        .map_err(|error| effect_error(entry, error))?;
    Ok(!exile_top_with_price(host, state, catalog, entry, owner, cards, PermittedPlayPrice::WithoutBaseManaCostOrLand,
        ImpulseDuration::ThisTurn,
    )?.is_empty())
}

pub fn exile_top_for_combat_impulse(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    mode: np_card_program::artifacts::library::CombatImpulse,
) -> Result<bool, Error> {
    use np_card_program::artifacts::library::CombatImpulse;
    use np_rules_state_data::events::{DamageTarget, EventKind, TriggerContext};
    let cause = entry.trigger_occurrence
        .ok_or_else(|| invalid_state("combat impulse requires its committed occurrence"))?.cause;
    let (context, claimed_recipient) = match entry.trigger_context {
        TriggerContext::Damage { event } => (event, None),
        TriggerContext::CombatHits { event, recipient } => (event, Some(recipient)),
        _ => return Err(invalid_state("combat impulse requires a damage context")),
    };
    let Some(EventKind::Damage {
        source, target: DamageTarget::Player(recipient), combat: true, dealt, ..
    }) = host.event_at(state, cause).map(|row| &row.kind) else {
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
    let cards = host.scry_candidates(state, owner, count).map_err(|error| effect_error(entry, error))?;
    if cards.is_empty() {
        return Ok(false);
    }
    let arrivals = move_impulse_cohort(host, state, catalog, entry, &cards)?;
    let proof = host.publish_combat_impulse_exile(
        state, actor, owner, &arrivals, cause, mode,
    ).map_err(|error| effect_error(entry, error))?;
    if !host.exile_proof_arrivals(&proof).is_empty() {
        host.bank_play_permissions(state, &proof).map_err(|error| effect_error(entry, error))?;
    }
    Ok(!host.exile_proof_arrivals(&proof).is_empty())
}

fn exile_top_with_price(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owner: SeatId,
    cards: Vec<ObjectRef>,
    price: np_rules_state_data::state::PermittedPlayPrice,
    duration: np_card_program::artifacts::library::ImpulseDuration,
) -> Result<Vec<ObjectRef>, Error> {
    let actor = entry.object.controller;
    if owner != actor {
        return Err(invalid_state("ordinary impulse requires its controller's library"));
    }
    if cards.is_empty() {
        return Ok(Vec::new());
    }
    let arrivals = move_impulse_cohort(host, state, catalog, entry, &cards)?;
    let proof = host.publish_face_up_exile_with_duration(
        state, actor, &arrivals, crate::compat::cause(entry), price,
        np_rules_state_data::state::PlayPermissionDuration::from_impulse_duration(duration),
    ).map_err(|error| effect_error(entry, error))?;
    if !host.exile_proof_arrivals(&proof).is_empty() {
        host.bank_play_permissions(state, &proof).map_err(|error| effect_error(entry, error))?;
    }
    Ok(host.exile_proof_arrivals(&proof).to_vec())
}

fn move_impulse_cohort(
    host: &dyn EffectsZonesHost,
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
    let ZoneProgress::Complete(draft) =
        host.prepare_zone_change(state, catalog, proposals)
            .map_err(|error| effect_error(entry, error))?
    else {
        return Err(invalid_state(
            "face-up exile encountered an unrepresented destination choice",
        ));
    };
    host.commit_zone_change_with_demands(state, catalog, draft, demands)
        .map_err(|error| effect_error(entry, error))
}

pub(super) use np_card_program::vocabulary::zone_results::is_creature_exile_body;

pub(super) use np_card_program::vocabulary::zone_results::graveyard_creature_life_or_draw;

/// The result must use the type of the exact card exiled by the first child.
pub use np_card_program::vocabulary::zone_results::exact_food_token;

/// Allowed derivatives of the committed creature-card exile result.
pub(super) use np_card_program::vocabulary::zone_results::admitted_graveyard_creature_token;

pub(super) use np_card_program::vocabulary::zone_results::graveyard_creature_exile_token;

/// Select the printed public scope once and send every exact proposal through
/// the ordinary replacement batch. There is no per-recipient mutation loop.
pub fn public_moves(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    selection: &np_card_program::artifacts::instruction::PublicZoneSelection,
) -> Result<Vec<ZoneProposal>, Error> {
    use np_card_program::artifacts::instruction::{
        PublicZoneRelationAxis, PublicZoneSeatScope, PublicZoneSelection,
    };
    use np_card_program::artifacts::object_predicate::ControllerRelation;
    let actor = entry.object.controller;
    let (objects, destination, resolved_controller) = match selection {
        PublicZoneSelection::ExileAllHandsAndGraveyards {
            include_artifacts_creatures_and_lands,
        } => return mixed_exile::proposals(host, state, catalog, entry, *include_artifacts_creatures_and_lands),
        PublicZoneSelection::CurrentTurnGraveyard { scope } => {
            use np_card_program::artifacts::instruction::CurrentTurnGraveyardReturn as Return;
            if !host.has_event_time(state) {
                return Err(invalid_state("graveyard arrivals require a timed journal"));
            }
            // Use the exact arrival incarnation. A later move out and back is a new object.
            let mut arrivals = std::collections::BTreeSet::new();
            for row in host.journal(state).iter().rev() {
                let stamp = host.event_turn_sequence(state, row.id)
                    .ok_or_else(|| invalid_state("graveyard arrival lost its turn stamp"))?;
                if stamp != state.turn_sequence() {
                    break;
                }
                if let np_rules_state_data::events::EventKind::ZoneChanged {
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
            use np_card_program::artifacts::CardType;
            let all_seats = matches!(scope, Return::AllCreaturesToBattlefield
                | Return::AllArtifactsCreaturesEnchantmentsLandsToOwnerBattlefield);
            let mut objects = Vec::new();
            for seat in host.apnap_order(state) {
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
                    if required.is_empty() || host.current_characteristics(state, catalog, object)?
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
            let maximum = host.bindings_paid_announced_x(state, catalog, entry)?;
            return public_moves(host, state, catalog, entry, &PublicZoneSelection::Filtered {
                origin: Zone::Graveyard, destination: Zone::Battlefield,
                axis: PublicZoneRelationAxis::Owner, scope: PublicZoneSeatScope::Actor,
                exclude_source: false,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_any: vec![CardType::Creature, CardType::Planeswalker],
                    token: Some(false),
                    mana_value: Some(np_card_program::artifacts::object_predicate::ManaValueFilter::AtMost(maximum)),
                    ..Default::default()
                },
                battlefield_controller: None, battlefield_tapped: false,
            });
        }
        PublicZoneSelection::OpponentCreaturesByIslandCountToHand => {
            use crate::host::CharacteristicRead;
            let context = crate::compat::match_context(entry);
            let land = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Land],
                subtypes_all: vec!["island".to_owned()],
                ..ObjectPredicate::default()
            };
            let island_count = i32::try_from(host.layers_select_battlefield(state, catalog, &land, context)?.len())
                .map_err(|_| invalid_state("Island count exceeds i32"))?;
            let creatures = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::Opponent,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            };
            let facts = CharacteristicRead::new(host, state, catalog);
            let mut objects = Vec::new();
            for object in host.layers_select_battlefield(state, catalog, &creatures, context)? {
                if facts.current(object)?.and_then(|card| card.toughness)
                    .is_some_and(|toughness| toughness <= island_count)
                {
                    objects.push(object);
                }
            }
            (objects, Zone::Hand, None)
        }
        PublicZoneSelection::BattlefieldCreaturePowerAgainstHandSize { greater } => {
            use np_card_program::artifacts::object_predicate::PowerBound;
            let count = i32::try_from(state.objects_in(actor, Zone::Hand).len())
                .map_err(|_| invalid_state("hand size exceeds supported power bounds"))?;
            let bound = if *greater {
                PowerBound::AtLeast(count.checked_add(1).ok_or_else(|| invalid_state("hand size exceeds power bounds"))?)
            } else {
                PowerBound::AtMost(count - 1)
            };
            let predicate = ObjectPredicate { zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature], power: Some(bound), ..Default::default() };
            let sources = host.layers_select_battlefield(
                state, catalog, &predicate, crate::compat::match_context(entry),
            )?;
            (sources, Zone::Exile, None)
        }
        PublicZoneSelection::BattlefieldCreaturesToHand => {
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            };
            let objects = host.layers_select_battlefield(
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
            for &target in host.bindings_bound_target_group(entry, 0)? {
                let Target::Player { seat } = target else {
                    return Err(invalid_state("announced graveyard group lost a player target"));
                };
                if host.target_is_legal(state,catalog,host.bindings_target_context(entry),
                    &np_card_program::artifacts::TargetRequirement::Player,&target)?
                {
                    seats.insert(seat);
                }
            }
            let mut objects = Vec::new();
            for seat in host.apnap_order(state) {
                if !seats.contains(&seat) { continue; }
                for id in state.objects_in(seat,Zone::Graveyard) {
                    let card = state.card(*id).ok_or_else(|| invalid_state("announced graveyard member disappeared"))?;
                    objects.push(card.reference());
                }
            }
            (objects,Zone::Exile,None)
        }
        PublicZoneSelection::OpponentsGraveyardsToExile => {
            let objects = host.apnap_order(state)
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
                        let seats = host.bindings_bound_player_set(state, entry, recipient)?;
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
                    match host.bindings_current_bound_target(state, entry, usize::from(slot))? {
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
                    let owners = host.bindings_bound_player_set(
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
                    let mut objects = host.layers_select_battlefield(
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
                    for seat in host.apnap_order(state) {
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
                            let Some(facts) = host.current_characteristics(state, catalog, reference)?
                            else {
                                continue;
                            };
                            if host.layers_matches(&facts, &graveyard_predicate, context) {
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
                host.bindings_current_bound_target(state, entry, usize::from(*target))?
            else {
                return Ok(Vec::new());
            };
            let Target::Object { object: anchor } = bound else {
                return Err(invalid_state(
                    "same-name public zone move target slot did not bind an object",
                ));
            };
            let Some(anchor_facts) = host.current_characteristics(state, catalog, anchor)? else {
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
                    let mut objects = host.layers_select_battlefield(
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
                        host.current_characteristics(state, catalog, *object)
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
                    for seat in host.apnap_order(state) {
                        if !seat_in_scope(seat) {
                            continue;
                        }
                        for &id in state.objects_in(seat, Zone::Graveyard) {
                            let card = state.card(id).ok_or_else(|| {
                                invalid_state("public graveyard lost its checked object")
                            })?;
                            let reference = card.reference();
                            let Some(facts) = host.current_characteristics(state, catalog, reference)?
                            else {
                                continue;
                            };
                            if !host.layers_matches_with_state(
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
pub fn destroy_target_facts(
    host: &dyn EffectsZonesHost,
    state: &State, catalog: &Catalog, entry: &StackEntry,
) -> Result<Option<np_rules_state_data::layers::CharacteristicFacts>, Error> {
    let [Target::Object { object }] = entry.object.targets.as_slice() else {
        return Err(invalid_state("destruction result lost its original target"));
    };
    if state.object(*object).is_ok_and(|card| card.zone == Zone::Battlefield) {
        return host.current_characteristics(state, catalog, *object);
    }
    let receipt = host.departure(state, *object).filter(|receipt| {
        receipt.before.object == *object && receipt.before.origin == Zone::Battlefield
            && receipt.cause == np_rules_state_data::events::departures::DepartureCause::Move
            && crate::compat::cause(entry).is_some_and(|cause|
                host.event_at(state, receipt.event).is_some_and(|row| row.cause == Some(cause)))
    });
    Ok(receipt.and_then(np_rules_state_data::events::departures::DepartureReceipt::effective).cloned())
}

pub fn life_from_destroy_target_subtype(
    host: &dyn EffectsZonesHost,
    state: &mut State, catalog: &Catalog, entry: &StackEntry, subtype: &str,
) -> Result<crate::compat::EffectProgress, Error> {
    if !state.player(entry.object.controller)?.in_game {
        return Ok(crate::compat::completed(false));
    }
    let amount = destroy_target_facts(host, state, catalog, entry)?.filter(|facts| facts.all_creature_types
        || facts.subtypes.iter().any(|name| name.eq_ignore_ascii_case(subtype)))
        .and_then(|facts| facts.toughness).and_then(|toughness| u32::try_from(toughness).ok())
        .unwrap_or(0);
    if amount == 0 {
        return Ok(crate::compat::completed(false));
    }
    let source = host.bindings_source_facts(state, catalog, entry)?;
    host.apply_life_batch(state, catalog, LifeBatch {
        losses: Vec::new(),
        gain: LifeGainPlan::Fixed { seat: entry.object.controller, amount },
        source, cause: crate::compat::cause(entry),
    }).map_err(|error| effect_error(entry, error))?;
    Ok(crate::compat::completed(true))
}

/// Resolve one fixed drain after the first qualifying committed exile arrival.
pub fn drain_after_creature_exile(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    arrivals: &[ZoneArrival],
) -> Result<crate::compat::EffectProgress, Error> {
    let mut creature_exile = None;
    for arrival in arrivals {
        if arrival.destination == Zone::Exile
            && arrival.departure.origin == Zone::Graveyard
            && host.current_characteristics(state, catalog, arrival.object)?
                .is_some_and(|facts| facts.has_type(CardType::Creature))
        {
            creature_exile = Some(arrival.event);
            break;
        }
    }
    let Some(cause) = creature_exile else {
        return Ok(crate::compat::completed(!arrivals.is_empty()));
    };
    let actor = entry.object.controller;
    let losses = host.apnap_order(state).into_iter()
        .filter(|seat| *seat != actor).map(|seat| (seat, 2)).collect();
    host.apply_life_batch(state, catalog, LifeBatch {
        losses,
        gain: LifeGainPlan::Fixed { seat: actor, amount: 2 },
        source: host.bindings_source_facts(state, catalog, entry)?,
        cause: Some(cause),
    }).map_err(|error| effect_error(entry, error))?;
    Ok(crate::compat::completed(true))
}

/// Bind each target to its announced battlefield controller or graveyard owner.
pub fn retained_player_moves(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    group: &np_card_program::artifacts::action_targets::TargetGroup,
    destination: Zone,
) -> Result<Vec<ZoneProposal>, Error> {
    let declarations = host.bindings_effective_target_groups(state, entry)?;
    let [declared] = declarations else {
        return Err(invalid_state("per-opponent movement requires one declared group"));
    };
    let targets = host.bound_group(declarations, &entry.object.targets, group.id)?;
    use np_card_program::artifacts::action_targets::TargetGroup;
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
        if !host.target_is_legal(
            state, catalog, host.bindings_target_context(entry), &group.requirement, target,
        )? {
            continue;
        }
        let object = crate::compat::object_operand(Some(*target))?;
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
pub fn public_moves_enters_tapped(
    selection: &np_card_program::artifacts::instruction::PublicZoneSelection,
    proposals: &[ZoneProposal],
) -> Vec<ObjectRef> {
    use np_card_program::artifacts::instruction::PublicZoneSelection;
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
pub fn execute_recycle_graveyards_into_libraries(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    players: &RecipientRef,
    include_hand: bool,
    include_source: bool,
    nonland_only: bool,
    return_owned_commanders: bool,
    placement: np_card_program::artifacts::instruction::RecycleLibraryPlacement,
) -> Result<crate::compat::EffectProgress, Error> {
    use np_card_program::artifacts::instruction::RecycleLibraryPlacement;
    use np_rules_state_data::scheduler::StackKind;

    let bound_seats = host.bindings_bound_player_set(state, entry, players)?;
    let seat_set: BTreeSet<SeatId> = bound_seats.into_iter().collect();
    let apnap = host.apnap_order(state);
    let ordered_seats: Vec<SeatId> = apnap
        .iter()
        .copied()
        .filter(|seat| seat_set.contains(seat))
        .collect();
    if ordered_seats.is_empty() {
        return Ok(crate::compat::completed(false));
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
                    let is_land = match host.current_characteristics(state, catalog, reference)? {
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
        let source = host.bindings_live_battlefield_source(state, entry).or_else(|| {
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
                match host.current_characteristics(state, catalog, source)? {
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
                let swap = host
                    .random_below(state, Some("recycle-random-bottom"), (index + 1) as u64)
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
            library_positions.push(np_rules_state_data::events::zone::LibraryPlacement {
                object,
                position: library_position,
            });
        }
    }

    if proposals.is_empty() {
        if matches!(placement,
        RecycleLibraryPlacement::Shuffle | RecycleLibraryPlacement::ShuffleGainLifePerArrival
    ) {
            let shuffle_cause = crate::compat::cause(entry);
            for seat in ordered_seats {
                host.shuffle_library_for_effect(state, seat, shuffle_cause)
                    .map_err(|error| effect_error(entry, error))?;
            }
            return Ok(crate::compat::completed(true));
        }
        return Ok(crate::compat::completed(false));
    }

    let options = ZoneOptions {
        library_positions,
        cause: if catalog.schema_version() >= 5 {
            crate::compat::cause(entry)
        } else {
            None
        },
        ..ZoneOptions::default()
    };
    let progress = host.prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    match progress {
        ZoneProgress::Complete(draft) => {
            let arrivals =
                host.commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())
                    .map_err(|error| effect_error(entry, error))?;
            finish_recycle_graveyards_arrivals(host, state, catalog, entry, &ordered_seats, placement, &arrivals)
        }
        ZoneProgress::Awaiting(continuation) => Ok(crate::compat::pending_effect(host, entry,
            np_rules_state_data::effects::PendingInstruction::RecycleGraveyards {
                request: RecycleGraveyardsContinuation {
                    ordered_seats,
                    placement,
                    continuation,
                },
            },
        )),
    }
}


/// Step result from resuming a paused `RecycleGraveyardsContinuation`.
#[allow(dead_code)]
#[derive(Debug)]
pub enum RecycleGraveyardsStep {
    Complete(crate::compat::EffectProgress),
    Awaiting(RecycleGraveyardsContinuation),
}

/// Revalidate the selected recipients and the exact library placement before resuming.
pub fn validate_recycle_graveyards_continuation(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: &RecycleGraveyardsContinuation,
) -> Result<(), Error> {
    use np_card_program::artifacts::instruction::RecycleLibraryPlacement;
    let Some(current) = host.current_instruction(catalog, entry)? else {
        return Err(invalid_state("recycle continuation lacks its active instruction"));
    };
    let Operation::RecycleGraveyardsIntoLibraries { players, placement, .. } = current.operation else {
        return Err(invalid_state("recycle continuation changed its operation"));
    };
    let seats = host.bindings_bound_player_set(state, entry, players)?;
    let ordered: Vec<_> = host.apnap_order(state).into_iter()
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
            if host.current_characteristics(state, catalog, object)?.is_some_and(|facts| !facts.has_type(CardType::Land)) {
                expected.push(zone_proposal_for(state, entry, object, Zone::Library, None)?);
            }
        }
        if expected.as_slice() != request.continuation.proposals()
            || request.continuation.options().cause != crate::compat::cause(entry)
        {
            return Err(invalid_state("arrival life continuation changed the original nonland graveyard"));
        }
    }
    host.validate_zone_continuation(state, catalog, &request.continuation)
        .map_err(|error| effect_error(entry, error))
}

/// Resume a paused `Operation::RecycleGraveyardsIntoLibraries` zone batch,
/// keeping its seat/placement context across chained replacement choices and
/// running `finish_recycle_graveyards_arrivals` once the batch commits.
#[allow(dead_code)]
pub fn resume_recycle_graveyards_into_libraries(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: RecycleGraveyardsContinuation,
    selected: np_rules_state_data::events::zone::ZoneSelection,
) -> Result<RecycleGraveyardsStep, Error> {
    let progress = host.resume_zone_change(state, catalog, request.continuation, selected)
        .map_err(|error| effect_error(entry, error))?;
    match progress {
        ZoneProgress::Complete(draft) => {
            let arrivals =
                host.commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())
                    .map_err(|error| effect_error(entry, error))?;
            let effect = finish_recycle_graveyards_arrivals(host, state,
                catalog,
                entry,
                &request.ordered_seats,
                request.placement,
                &arrivals,
            )?;
            Ok(RecycleGraveyardsStep::Complete(effect))
        }
        ZoneProgress::Awaiting(continuation) => {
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
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    ordered_seats: &[SeatId],
    placement: np_card_program::artifacts::instruction::RecycleLibraryPlacement,
    arrivals: &[ZoneArrival],
) -> Result<crate::compat::EffectProgress, Error> {
    use np_card_program::artifacts::instruction::RecycleLibraryPlacement;

    if matches!(placement,
        RecycleLibraryPlacement::Shuffle | RecycleLibraryPlacement::ShuffleGainLifePerArrival
    ) {
        let mut shuffle_seats: BTreeSet<SeatId> = ordered_seats.iter().copied().collect();
        let mut first_library_event_by_owner: BTreeMap<SeatId, np_rules_state_data::events::EventId> = BTreeMap::new();
        for arrival in arrivals {
            if arrival.destination == Zone::Library {
                shuffle_seats.insert(arrival.departure.owner);
                first_library_event_by_owner
                    .entry(arrival.departure.owner)
                    .or_insert(arrival.event);
            }
        }
        for seat in host.apnap_order(state) {
            if !shuffle_seats.contains(&seat) {
                continue;
            }
            let shuffle_cause = first_library_event_by_owner
                .get(&seat)
                .copied()
                .or_else(|| crate::compat::cause(entry));
            host.shuffle_library_for_effect(state, seat, shuffle_cause)
                .map_err(|error| effect_error(entry, error))?;
        }
        if placement == RecycleLibraryPlacement::ShuffleGainLifePerArrival {
            let seat = entry.object.controller;
            let count = arrivals.iter().filter(|arrival| arrival.destination == Zone::Library
                && arrival.departure.origin == Zone::Graveyard && arrival.departure.owner == seat)
                .count();
            let amount = u32::try_from(count).map_err(|_| invalid_state("recycled card count overflow"))?;
            if amount > 0 {
                let source = host.bindings_source_facts(state, catalog, entry)?;
                host.apply_life_batch(state, catalog, LifeBatch {
                    losses: Vec::new(), gain: LifeGainPlan::Fixed { seat, amount },
                    source,
                    cause: crate::compat::cause(entry),
                }).map_err(|error| effect_error(entry, error))?;
            }
        }
        return Ok(crate::compat::completed(true));
    }
    Ok(crate::compat::completed(!arrivals.is_empty()))
}

pub fn apply_movement_life_result(
    host: &dyn EffectsZonesHost,
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
    operation: &Operation, arrivals: &[ZoneArrival],
) -> Result<bool, Error> {
    let (target, origin) = match operation {
        Operation::ReturnElfCardAndGainPowerLife { target } => (*target, Zone::Graveyard),
        Operation::ExileCreatureAndLoseToughnessLifeWithoutHuman { target } => (*target, Zone::Battlefield),
        _ => return Err(invalid_state("unexpected movement life result")),
    };
    let [arrival] = arrivals else { return Err(invalid_state("movement life result requires one arrival")); };
    let receipt = host.bindings_prior_zone_target_in(state, entry, usize::from(target), origin)?;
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
            controller: np_card_program::artifacts::ControllerRelation::ContextController,
            subtypes_any: vec!["human".into()],
            ..Default::default()
        };
        if !host.layers_select_battlefield(state, catalog, &humans, crate::compat::match_context(entry))?.is_empty() {
            return Ok(true);
        }
        (facts.toughness.unwrap_or(0), false)
    };
    let amount = u32::try_from(amount).unwrap_or(0);
    if amount != 0 {
        let source = host.bindings_source_facts(state, catalog, entry)?;
        let life = if gain { LifeGainPlan::Fixed { seat: actor, amount } } else { LifeGainPlan::None };
        host.apply_life_batch(state, catalog, LifeBatch {
            losses: if gain { Vec::new() } else { vec![(actor, amount)] },
            gain: life, source, cause: Some(arrival.event),
        }).map_err(|error| effect_error(entry, error))?;
    }
    Ok(true)
}

pub(super) use np_card_program::vocabulary::zone_results::return_to_hand_draw_condition;

pub fn return_to_hand_result(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: u8,
    check: &np_card_program::artifacts::instruction_path::ReturnToHandCheck,
) -> Result<bool, Error> {
    use np_card_program::artifacts::instruction_path::ReturnToHandCheck;
    let origin = match check {
        ReturnToHandCheck::ControlledByActor => Zone::Battlefield,
        ReturnToHandCheck::GraveyardCardSubtype { .. } => Zone::Graveyard,
    };
    let Some(Target::Object { object }) = entry.object.targets.get(usize::from(slot)) else {
        return Err(invalid_state("return result has no announced object"));
    };
    if let Some(receipt) = host.departure(state, *object) {
        if receipt.before.origin != origin || receipt.cause != np_rules_state_data::events::departures::DepartureCause::Move
            || !host.event_at(state, receipt.event).is_some_and(|event| event.cause == crate::compat::cause(entry))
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
            Ok(host.current_characteristics(state, catalog, *object)?.is_some_and(|facts|
                facts.all_creature_types || facts.subtypes.iter().any(|item| item == subtype))),
    }
}

pub(super) use np_card_program::vocabulary::zone_results::is_departed_name_search;

pub(super) use np_card_program::vocabulary::zone_results::prior_zone_permanent_condition_target;

pub(crate) use np_card_program::vocabulary::zone_results::is_permanent_card_type;

fn prior_zone_matches(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: usize,
    origin: Zone,
    facts_predicate: impl FnOnce(&np_rules_state_data::layers::CharacteristicFacts) -> bool,
    definition_predicate: impl FnOnce(&np_card_program::artifacts::CardDefinition) -> bool,
) -> Result<bool, Error> {
    let receipt = host.bindings_prior_zone_target_in(state, entry, slot, origin)?;
    let public = matches!(
        receipt.destination,
        Zone::Battlefield | Zone::Graveyard | Zone::Exile | Zone::Command | Zone::Stack
    );
    let current = if public
        && state
            .object(receipt.arrival)
            .is_ok_and(|card| !card.face_down)
    {
        host.current_characteristics(state, catalog, receipt.arrival)?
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
pub fn prior_zone_has_card_type(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: usize,
    origin: Zone,
    card_type: CardType,
) -> Result<bool, Error> {
    prior_zone_matches(host, state,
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
pub fn prior_zone_is_permanent_card(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: usize,
    origin: Zone,
) -> Result<bool, Error> {
    prior_zone_matches(host, state,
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
    pub departure_event: np_rules_state_data::events::EventId,
    pub redirect: np_rules_state_data::events::zone::MadnessRedirect,
}

/// Record `ExileDesignationKind::Madness` for every committed hand-to-exile
/// discard arrival whose card definition carries an authored madness redirect.
/// Fails closed on stale/invalid arrivals, competing madness rules, or missing
/// card definitions.
#[allow(dead_code)]
pub(crate) fn record_madness_redirects(
    host: &dyn EffectsZonesHost,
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
        let Some(redirect) = host.madness_discard_redirect(definition).map_err(Error::from)?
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
        host
            .mark_exile_designation(state, owner, arrival.object, ExileDesignationKind::Madness)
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
pub fn validate_madness_cast_choice(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    authored: &InstructionPath,
    exiled_object: ObjectRef,
    cast_instead: bool,
) -> Result<Option<np_rules_state_data::events::zone::MadnessRedirect>, Error> {
    if !entry.targets_checked {
        return Err(invalid_state(
            "madness cast choice has not passed resolution preflight",
        ));
    }
    let Operation::MadnessCastChoice { mana } = host.path_operation_at(catalog, entry, authored)?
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
    if !host.has_live_madness(state, actor, exiled_object) {
        return Err(invalid_state(
            "madness cast choice lacks an active madness exile designation",
        ));
    }
    let definition = catalog
        .card(&card.definition)
        .ok_or_else(|| invalid_state("madness card lacks an admitted definition"))?;
    let redirect = host.madness_discard_redirect(definition)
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
pub fn decline_madness_to_graveyard(
    host: &dyn EffectsZonesHost,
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
    if !host.has_live_madness(state, actor, exiled_object) {
        return Err(invalid_state(
            "declined madness card lacks an active madness exile designation",
        ));
    }
    let cleared = host.clear_exile_designation(state, exiled_object);
    if cleared.is_none() {
        return Err(invalid_state(
            "declined madness designation disappeared before clearing",
        ));
    }
    zone_proposal_for(state, entry, exiled_object, Zone::Graveyard, None)
}

/// Checks whether a target requirement encodes an owned graveyard permanent
/// card capped by printed mana value (e.g. Sun Titan).
pub(crate) use np_card_program::vocabulary::zone_results::is_bounded_own_graveyard_permanent_target;

/// Revalidate one bounded owned-graveyard permanent candidate before moving it
/// through the ordinary zone-change batch.
pub(crate) fn validate_bounded_own_graveyard_permanent(
    host: &dyn EffectsZonesHost,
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
    if host
        .printed_mana_value(catalog, &printed.id)?
        .is_none_or(|mv| mv > maximum_mana_value)
        || !printed
            .card_types
            .iter()
            .copied()
            .any(is_permanent_card_type)
    {
        return Ok(false);
    }
    let Some(facts) = host.current_characteristics(state, catalog, object)? else {
        return Ok(false);
    };
    Ok(host.layers_matches(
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
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    object: ObjectRef,
    maximum_mana_value: u32,
    predicate: &ObjectPredicate,
) -> Result<Option<ZoneProposal>, Error> {
    let actor = entry.object.controller;
    if !validate_bounded_own_graveyard_permanent(host, state,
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
    host: &dyn EffectsZonesHost,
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
    host
        .validate_distinct_opponent_battlefield_targets(state, actor, targets)
        .map_err(|error| effect_error(entry, error))?;
    let context = MatchContext {
        controller: actor,
        source: entry.object.source,
    };
    let mut proposals = Vec::with_capacity(targets.len());
    for &object in targets {
        let Some(facts) = host.current_characteristics(state, catalog, object)? else {
            continue;
        };
        if !host.layers_matches(&facts, predicate, context) {
            continue;
        }
        proposals.push(zone_proposal_for(state, entry, object, Zone::Exile, None)?);
    }
    Ok(proposals)
}

/// Bind committed exile arrivals to their authorized source occurrence.
pub(crate) fn commit_linked_exile_arrivals(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    entry: &StackEntry,
    source: ObjectRef,
    lifetime: ExileLinkLifetime,
    arrivals: &[ZoneArrival],
) -> Result<(), Error> {
    if arrivals.is_empty() {
        return Ok(());
    }
    host
        .bind_exile_links(state, source, lifetime, arrivals)
        .map_err(|error| effect_error(entry, error))
}

/// Build return-to-battlefield proposals under each exiled card's owner's
/// control for every live card linked to `(source, lifetime)`.
pub(crate) fn linked_exile_return_proposals(
    host: &dyn EffectsZonesHost,
    state: &State,
    source: ObjectRef,
    lifetime: ExileLinkLifetime,
) -> Result<Vec<ZoneProposal>, Error> {
    host
        .linked_exile_return_targets(state, source, lifetime)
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
    host: &dyn EffectsZonesHost,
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
        let facts = host.current_characteristics(state, catalog, subject)?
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
    host: &dyn EffectsZonesHost,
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
    let Some(host_departure) = host.departure(state, departed_host) else {
        return Ok(None);
    };
    if !host_departure.left_battlefield_to_graveyard() {
        return Ok(None);
    }
    let Some(aura_departure) = host.departure(state, aura_source) else {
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
/// `host_obj` on entry to the battlefield (e.g. Mantle of the Ancients).
pub(crate) fn graveyard_attachment_can_attach_to(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    candidate: ObjectRef,
    host_obj: ObjectRef,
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
    let Some(host_facts) = host.current_characteristics(state, catalog, host_obj)? else {
        return Ok(false);
    };
    if host_facts.zone != Zone::Battlefield {
        return Ok(false);
    }
    let Some(candidate_facts) = host.current_characteristics(state, catalog, candidate)? else {
        return Ok(false);
    };
    if host.protected_from(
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
        return Ok(host.layers_matches(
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
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    host_obj: ObjectRef,
    allowed_subtypes: &[&str],
) -> Result<Vec<ObjectRef>, Error> {
    let mut eligible = Vec::new();
    for &id in state.objects_in(actor, Zone::Graveyard) {
        let Some(card) = state.card(id) else {
            continue;
        };
        let reference = card.reference();
        if graveyard_attachment_can_attach_to(host, state,
            catalog,
            actor,
            reference,
            host_obj,
            allowed_subtypes,
        )? {
            eligible.push(reference);
        }
    }
    Ok(eligible)
}

/// Build ordinary battlefield return proposals for a distinct set of owned
/// graveyard attachment cards scoped to `host_obj` (e.g. Mantle of the Ancients).
pub(crate) fn graveyard_attachment_return_proposals(
    host: &dyn EffectsZonesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    targets: &[ObjectRef],
    host_obj: ObjectRef,
    allowed_subtypes: &[&str],
) -> Result<Vec<ZoneProposal>, Error> {
    let actor = entry.object.controller;
    if !on_battlefield(state, host_obj) {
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
        if !graveyard_attachment_can_attach_to(host, state,
            catalog,
            actor,
            candidate,
            host_obj,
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
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn mixed_exile_commits_one_cohort_and_leaves_libraries_and_enchantments() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn island_count_return_uses_current_opponent_toughness_at_resolution() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn graveyard_mana_value_demand_names_only_the_matching_slot_zero_move() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn exile_token_quantity_requests_only_its_adjacent_target_mana_value() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn zone_movement_life_reads_the_exact_departure_power_or_toughness() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn return_draw_uses_departure_controller_not_the_hand_owner() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn opponent_top_permission_is_bound_to_one_actor_and_ends_this_turn() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn public_moves_filtered_battlefield_controller_and_exclude_source() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn public_moves_filtered_battlefield_owner_target_player() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn current_turn_returns_only_the_live_graveyard_incarnation() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn public_moves_filtered_graveyard_scopes_and_guards() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn public_moves_filtered_graveyard_to_battlefield_controller_and_tapped() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn execute_recycle_graveyards_into_libraries_shuffle_and_commanders() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn execute_recycle_graveyards_into_libraries_commander_redirect_and_shuffle() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn execute_recycle_graveyards_into_libraries_random_bottom() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn departure_demands_standalone_shuffle_into_owner_library() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn departure_demands_destroy_or_exile_then_target_owner_life_gain() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn mana_value_token_demand_requires_same_destroyed_slot() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn departure_demands_destruction_batch_then_target_owner_life_gain() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn departure_demands_return_to_hand_then_target_controller_life_loss() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn public_moves_same_name_and_target_owner_select_exact_objects() {}
}
