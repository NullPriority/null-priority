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
use crate::game::state::{AttachmentTarget, ExileLinkLifetime, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, Target};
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
        .map(|object| zone_proposal_for(state, entry, object, destination, None))
        .collect()
}

pub(crate) fn is_permanent_card_type(card_type: CardType) -> bool {
    !matches!(card_type, CardType::Instant | CardType::Sorcery)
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
