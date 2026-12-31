//! Bind authored zone-result operands without another zone mutation path.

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
    AttachmentTarget, ExileDesignationKind, ExileLinkLifetime, ObjectRef, SeatId, State, Zone,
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
        if is_creature_exile_body(next) {
            let Some(Target::Object { object }) = entry.object.targets.first() else {
                return Err(invalid_state("graveyard result lost its exact target"));
            };
            return Ok(BTreeMap::from([(*object, DepartureDemand::default())]));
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
    if !path.children().is_empty() {
        return Ok(BTreeMap::new());
    }
    let Some(current) = super::current_instruction(catalog, entry)? else {
        return Ok(BTreeMap::new());
    };
    let Some((target, quantities)) =
        departure_demands_for_body(current.body.get(path.root()..).unwrap_or_default())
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
            ..DepartureDemand::default()
        },
    )]))
}

fn departure_demands_for_body(body: &[Operation]) -> Option<(u8, Vec<QuantityDemand>)> {
    let (target, quantities) = match body {
        [
            Operation::Exile { target },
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
            Operation::Exile { target },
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
            },
            ..,
        ] if batch.recipients == (RecipientRef::AnnouncedTarget { slot: *slot }) => {
            (*slot, Vec::new())
        }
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

pub(super) fn exile_top_and_permit(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    count: usize,
    graveyard_free: bool,
    duration: crate::game::artifacts::library::ImpulseDuration,
) -> Result<(), Error> {
    let actor = entry.object.controller;
    let cards = state
        .scry_candidates(actor, count)
        .map_err(|error| effect_error(entry, error))?;
    if cards.is_empty() {
        return Ok(());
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
    let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, demands)
        .map_err(|error| effect_error(entry, error))?;
    let proof = events::publish_face_up_exile_with_duration(
        state,
        actor,
        &arrivals,
        super::cause(entry),
        price,
        crate::game::state::PlayPermissionDuration::from_impulse_duration(duration),
    )
    .map_err(|error| effect_error(entry, error))?;
    if !proof.arrivals().is_empty() {
        state
            .bank_play_permissions(&proof)
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(())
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
    let (objects, destination) = match selection {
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
            (objects, Zone::Hand)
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
            (objects, Zone::Exile)
        }
        PublicZoneSelection::Filtered {
            origin,
            destination,
            axis,
            scope,
            exclude_source,
            predicate,
        } => {
            if !matches!(destination, Zone::Hand | Zone::Exile) {
                return Err(invalid_state(
                    "public zone move destination must be hand or exile",
                ));
            }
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
                _ => None,
            };
            let seat_in_scope = |seat: SeatId| -> bool {
                match *scope {
                    PublicZoneSeatScope::Any => true,
                    PublicZoneSeatScope::Actor => seat == actor,
                    PublicZoneSeatScope::Opponents => seat != actor,
                    PublicZoneSeatScope::TargetPlayer { .. } => target_seat == Some(seat),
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
                            PublicZoneSeatScope::Any | PublicZoneSeatScope::TargetPlayer { .. } => {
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
                    (objects, *destination)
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
                    (objects, *destination)
                }
                _ => {
                    return Err(invalid_state(
                        "public zone move origin must be battlefield or graveyard",
                    ));
                }
            }
        }
    };
    objects
        .into_iter()
        .map(|object| zone_proposal_for(state, entry, object, destination, None))
        .collect()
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
                            sacrifice_source: false,
                            exile_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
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
                target_groups: vec![],
            }]
        };
        let colors = if is_creature {
            vec![ManaColor::Blue]
        } else {
            vec![]
        };
        CardDefinition {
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
        }
    }

    fn fixture_two_player(cards: Vec<FixtureCard>) -> (Catalog, State) {
        let creature_id = "30000000-0000-0000-0000-000000000001";
        let artifact_id = "30000000-0000-0000-0000-000000000002";
        let land_id = "30000000-0000-0000-0000-000000000003";
        let catalog = fixture_catalog_with_tokens(
            vec![
                test_card_def(creature_id, "Test Creature", vec![CardType::Creature]),
                test_card_def(artifact_id, "Test Artifact", vec![CardType::Artifact]),
                test_card_def(land_id, "Test Land", vec![CardType::Land]),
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
        };
        let proposals = public_moves(&state, &catalog, &entry, &selection).unwrap();
        assert_eq!(proposals.len(), 1);
        assert_eq!(proposals[0].object, stolen_ref);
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
        };
        assert!(public_moves(&state, &catalog, &entry, &bad_axis).is_err());

        let bad_exclude = PublicZoneSelection::Filtered {
            origin: Zone::Graveyard,
            destination: Zone::Exile,
            axis: PublicZoneRelationAxis::Owner,
            scope: PublicZoneSeatScope::Any,
            exclude_source: true,
            predicate: ObjectPredicate::default(),
        };
        assert!(public_moves(&state, &catalog, &entry, &bad_exclude).is_err());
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

        // Adjacent reject: TargetController (fixed amount) does not match TargetOwner arm.
        let wrong_recipient = [
            Operation::Destroy { target: 0 },
            Operation::GainLifeAmount {
                amount: AmountExpr::Fixed(4),
                recipient: RecipientRef::TargetController { slot: 0 },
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
}
