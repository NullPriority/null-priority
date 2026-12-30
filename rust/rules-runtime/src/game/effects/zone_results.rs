//! Bind authored zone-result operands without another zone mutation path.

use super::{effect_error, invalid_state};
use crate::game::artifacts::instruction_path::{
    EffectCondition, InstructionBranch, InstructionPath,
};
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use crate::game::artifacts::{CardType, Catalog, Operation, RecipientRef, TargetRequirement};
use crate::game::events::{self, DepartureDemand, QuantityDemand, ZoneProposal};
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, State, Zone};
use crate::game::wire::{Error, Target};
use std::collections::BTreeMap;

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
        && super::next_operation(catalog, entry)?.is_some_and(is_creature_exile_body)
    {
        let Some(Target::Object { object }) = entry.object.targets.first() else {
            return Err(invalid_state("graveyard result lost its exact target"));
        };
        return Ok(BTreeMap::from([(*object, DepartureDemand::default())]));
    }
    if !path.children().is_empty() {
        return Ok(BTreeMap::new());
    }
    let Some(current) = super::current_instruction(catalog, entry)? else {
        return Ok(BTreeMap::new());
    };
    let (target, quantities) = match current.body.get(path.root()..).unwrap_or_default() {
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
            Operation::ShuffleTargetIntoOwnerLibrary { target },
            Operation::RevealLibraryTopFor {
                recipient: RecipientRef::TargetOwner { slot },
            },
            ..,
        ] if target == slot => (*target, Vec::new()),
        [Operation::Exile { target }, Operation::OptionalControlled { optional }, ..]
            if optional.actor == (RecipientRef::TargetController { slot: *target }) =>
            (*target, Vec::new()),
        [Operation::Exile { target }, Operation::CreateToken { recipient: Some(RecipientRef::TargetController { slot }), .. }, ..]
            if target == slot => (*target, Vec::new()),
        _ => return Ok(BTreeMap::new()),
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
    let proof = events::publish_face_up_exile(state, actor, &arrivals, super::cause(entry), price)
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
    selection: crate::game::artifacts::instruction::PublicZoneSelection,
) -> Result<Vec<ZoneProposal>, Error> {
    use crate::game::artifacts::{ObjectPredicate, instruction::PublicZoneSelection};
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
                crate::game::layers::MatchContext {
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
    };
    objects
        .into_iter()
        .map(|object| {
            ZoneProposal::for_object(state, object, destination, None)
                .map_err(|error| effect_error(entry, error))
        })
        .collect()
}
