use super::choices::validate_prefix;
use super::{
    CommanderZoneDecision, Error, SbaChoice, SbaCommit, SbaEvent, SbaProgress, SbaSelection, emit,
    invalid_state, unsupported,
};
use crate::game::artifacts::recipient::RegenerationPolicy;
use crate::game::artifacts::{CardType, Catalog, Keyword};
use crate::game::attachments::ongoing_attachment_is_legal_in;
use crate::game::combat::rule_modes::CommanderDamageIdentity;
use crate::game::events::{
    self, DestructionCause, DestructionDraft, DestructionProposal, ZoneDraft, ZoneProgress,
    ZoneProposal,
};
use crate::game::layers::{CharacteristicFacts, CharacteristicRead};
use crate::game::state::{AttachmentTarget, Card, ObjectKind, ObjectRef, SeatId, State, Zone};
use crate::state_based::{
    AttachmentStateBasedAction, CreatureStateBasedAction, attachment_state_based_action,
    creature_state_based_action, opposing_counter_pairs, token_ceases,
    zero_loyalty_put_into_graveyard,
};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct PassBasis {
    apnap: Vec<SeatId>,
    defeated: Vec<SeatId>,
    graveyard: BTreeSet<ObjectRef>,
    destruction: BTreeSet<ObjectRef>,
    detach: Vec<(ObjectRef, AttachmentTarget)>,
    opposed_counters: Vec<(ObjectRef, u32)>,
    deathtouch: BTreeSet<ObjectRef>,
    cease: BTreeSet<ObjectRef>,
    pub(super) choices: Vec<SbaChoice>,
}

impl PassBasis {
    pub(super) fn is_stable(&self) -> bool {
        self.defeated.is_empty()
            && self.graveyard.is_empty()
            && self.destruction.is_empty()
            && self.detach.is_empty()
            && self.opposed_counters.is_empty()
            && self.deathtouch.is_empty()
            && self.cease.is_empty()
            && self.choices.is_empty()
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SbaPlan {
    revision: u64,
    basis: PassBasis,
    transition: Option<PassTransition>,
    commander_declines: Vec<ObjectRef>,
    battle_protectors: Vec<(ObjectRef, SeatId)>,
    outcomes: Vec<SbaEvent>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
enum PassTransition {
    Zone(ZoneDraft),
    Destroy(DestructionDraft),
}

pub(super) fn capture(
    catalog: &Catalog,
    state: &State,
    apnap: &[SeatId],
) -> Result<PassBasis, Error> {
    if apnap != crate::game::scheduler::apnap_order(state) {
        return Err(invalid_state(
            "State-based player order differs from live APNAP order",
        ));
    }
    let characteristics = CharacteristicRead::new(state, catalog);
    let mut basis = PassBasis {
        apnap: apnap.to_vec(),
        defeated: Vec::new(),
        graveyard: BTreeSet::new(),
        destruction: BTreeSet::new(),
        detach: Vec::new(),
        opposed_counters: Vec::new(),
        deathtouch: BTreeSet::new(),
        cease: BTreeSet::new(),
        choices: Vec::new(),
    };
    let config = state.config();
    for &seat in apnap {
        let player = state.player(seat)?;
        if player.life <= 0
            || player.attempted_empty_draw
            || player.poison >= config.poison_to_lose
            || commander_damage_defeats(state, player, config.commander_damage_to_lose)?
        {
            basis.defeated.push(seat);
        }
    }

    let mut protector_choices = BTreeMap::<SeatId, Vec<SbaChoice>>::new();
    let mut legends = BTreeMap::<(SeatId, String), Vec<ObjectRef>>::new();
    let mut commanders = BTreeMap::<SeatId, Vec<CommanderZoneDecision>>::new();
    for card in state.battlefield() {
        let object = card.reference();
        if card.deathtouch_damage {
            basis.deathtouch.insert(object);
        }
        if card.phased_out {
            continue;
        }
        let Some(facts) = characteristics.current(object)? else {
            continue;
        };
        if facts.has_type(CardType::Battle) {
            let defense = i64::from(card.counters.get("defense").copied().unwrap_or(0));
            let has_stack_trigger = state.scheduler.stack.iter().any(|entry| {
                entry.object.kind == crate::game::scheduler::StackKind::TriggeredAbility
                    && entry.object.source == Some(object)
            });
            // CR 704.5w: a battle with 0 defense stays until any triggered
            // ability it sourced has left the stack and waiting-trigger queue.
            let zero_defense_to_graveyard = if defense <= 0
                && !has_stack_trigger
                && !events::has_waiting_trigger_from(state, object)
            {
                basis.graveyard.insert(object);
                true
            } else {
                false
            };
            if !zero_defense_to_graveyard
                && !card.battle_protector.is_some_and(|protector| {
                    protector != card.controller
                        && state.player(protector).is_ok_and(|player| player.in_game)
                })
            {
                let options: Vec<_> = apnap
                    .iter()
                    .copied()
                    .filter(|seat| *seat != card.controller)
                    .collect();
                if options.is_empty() {
                    basis.graveyard.insert(object);
                } else {
                    protector_choices.entry(card.controller).or_default().push(
                        SbaChoice::BattleProtector {
                            controller: card.controller,
                            object,
                            options,
                        },
                    );
                }
            }
        }
        if facts.legendary {
            legends
                .entry((card.controller, facts.name.clone()))
                .or_default()
                .push(object);
        }
        if facts.has_type(CardType::Planeswalker)
            && zero_loyalty_put_into_graveyard(i64::from(
                card.counters.get("loyalty").copied().unwrap_or(0),
            ))
        {
            basis.graveyard.insert(object);
        }
        if let Some(toughness) = facts.toughness {
            match creature_state_based_action(
                i64::from(toughness),
                i64::from(card.marked_damage),
                card.deathtouch_damage,
            ) {
                Some(CreatureStateBasedAction::PutIntoGraveyard) => {
                    basis.graveyard.insert(object);
                }
                Some(CreatureStateBasedAction::Destroy)
                    if !facts.keywords.contains(&Keyword::Indestructible) =>
                {
                    basis.destruction.insert(object);
                }
                _ => {}
            }
        }
        match attachment_outcome(&characteristics, card, &facts)? {
            Some(AttachmentStateBasedAction::PutIntoGraveyard) => {
                basis.graveyard.insert(object);
            }
            Some(AttachmentStateBasedAction::Detach) => {
                let target = card
                    .attached_to
                    .ok_or_else(|| invalid_state("Detach lost its attachment endpoint"))?;
                basis.detach.push((object, target));
            }
            None => {}
        }
        let opposing = opposing_counter_pairs(
            i64::from(card.counters.get("+1/+1").copied().unwrap_or(0)),
            i64::from(card.counters.get("-1/-1").copied().unwrap_or(0)),
        );
        if opposing > 0 {
            basis.opposed_counters.push((
                object,
                u32::try_from(opposing).map_err(|error| invalid_state(error.to_string()))?,
            ));
        }
    }

    // Shield-counter (CR 122.1c) and finality-counter (CR 122.1h) destruction
    // replacements are handled directly in `events::destruction_regeneration`.

    for card in state.cards() {
        let object = card.reference();
        if card.kind == ObjectKind::Token
            && token_ceases(card.zone == Zone::Battlefield, card.zone == Zone::Outside)
        {
            basis.cease.insert(object);
        }
        if card.commander_zone_pending
            && card.commander.is_some()
            && matches!(card.zone, Zone::Graveyard | Zone::Exile)
            && apnap.contains(&card.owner)
        {
            commanders
                .entry(card.owner)
                .or_default()
                .push(CommanderZoneDecision {
                    owner: card.owner,
                    object,
                });
        }
    }
    basis.detach.sort_by_key(|(object, _)| *object);
    basis.opposed_counters.sort_by_key(|(object, _)| *object);
    for &seat in apnap {
        for ((controller, _), group) in &mut legends {
            if *controller == seat && group.len() > 1 {
                group.sort_unstable();
                basis.choices.push(SbaChoice::Legend {
                    controller: seat,
                    candidates: std::mem::take(group),
                });
            }
        }
        if let Some(mut choices) = protector_choices.remove(&seat) {
            choices.sort_by_key(|choice| match choice {
                SbaChoice::BattleProtector { object, .. } => Some(*object),
                _ => None,
            });
            basis.choices.extend(choices);
        }
        if let Some(eligible) = commanders.remove(&seat) {
            basis
                .choices
                .extend(eligible.into_iter().map(SbaChoice::Commander));
        }
    }
    Ok(basis)
}

fn commander_damage_defeats(
    state: &State,
    player: &crate::game::state::Player,
    threshold: u32,
) -> Result<bool, Error> {
    let hits = &player.commander_damage;
    if state.rules_profile().combat_modes().commander_damage == CommanderDamageIdentity::Designation
    {
        return Ok(hits.values().any(|amount| *amount >= threshold));
    }
    let mut by_definition = BTreeMap::<&str, u32>::new();
    for (&designation, &amount) in hits {
        let definition = state
            .commander_definition(designation)
            .ok_or_else(|| invalid_state("Commander damage lacks its registered card identity"))?;
        let total = by_definition.entry(definition).or_default();
        *total = total.saturating_add(amount);
        if *total >= threshold {
            return Ok(true);
        }
    }
    Ok(false)
}

fn attachment_outcome(
    characteristics: &CharacteristicRead<'_>,
    card: &Card,
    facts: &CharacteristicFacts,
) -> Result<Option<AttachmentStateBasedAction>, Error> {
    let has_subtype = |name: &str| {
        facts
            .subtypes
            .iter()
            .any(|value| value.eq_ignore_ascii_case(name))
    };
    let aura = has_subtype("aura");
    let equipment = has_subtype("equipment");
    let fortification = has_subtype("fortification");
    let creature_or_battle =
        facts.types.contains(&CardType::Creature) || facts.types.contains(&CardType::Battle);
    let illegal = match card.attached_to {
        Some(AttachmentTarget::Player(_)) if aura => {
            !ongoing_attachment_is_legal_in(characteristics, facts)?
        }
        Some(AttachmentTarget::Player(_)) => true,
        Some(AttachmentTarget::Object(_)) if aura || equipment || fortification => {
            !ongoing_attachment_is_legal_in(characteristics, facts)?
        }
        _ => false,
    };
    Ok(attachment_state_based_action(
        aura,
        equipment || fortification,
        creature_or_battle,
        card.attached_to.is_some(),
        illegal,
    ))
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SbaDestructionContinuation {
    basis: PassBasis,
    accepted: Vec<SbaSelection>,
    held: events::DestructionContinuation,
}

impl SbaDestructionContinuation {
    pub(super) fn choice(&self) -> &events::DestructionChoice {
        self.held.choice()
    }
}

pub(super) struct PassInputs {
    destruction: Vec<DestructionProposal>,
    proposals: Vec<ZoneProposal>,
    commander_declines: Vec<ObjectRef>,
    battle_protectors: Vec<(ObjectRef, SeatId)>,
    outcomes: Vec<SbaEvent>,
}

fn inputs(
    state: &State,
    basis: &PassBasis,
    accepted: &[SbaSelection],
) -> Result<PassInputs, Error> {
    validate_prefix(basis, accepted)?;
    if accepted.len() != basis.choices.len() {
        return Err(invalid_state(
            "State-based plan omitted a mandatory decision",
        ));
    }
    let mut destinations: BTreeMap<_, _> = basis
        .graveyard
        .iter()
        .map(|object| (*object, Zone::Graveyard))
        .collect();
    let mut commander_declines = Vec::new();
    let mut battle_protectors = Vec::new();
    let mut outcomes = Vec::new();
    for (prompt, &response) in basis.choices.iter().zip(accepted) {
        match (prompt, response) {
            (
                SbaChoice::Legend {
                    controller,
                    candidates,
                },
                SbaSelection::KeepLegend { object },
            ) => {
                destinations.extend(
                    candidates
                        .iter()
                        .filter(|candidate| **candidate != object)
                        .map(|candidate| (*candidate, Zone::Graveyard)),
                );
                outcomes.push(SbaEvent::LegendKept {
                    controller: *controller,
                    kept: object,
                });
            }
            (SbaChoice::BattleProtector { object, .. }, SbaSelection::BattleProtector { protector }) => {
                battle_protectors.push((*object, protector));
            }
            (SbaChoice::Commander(request), SbaSelection::CommanderZone { move_to_command }) => {
                if move_to_command {
                    destinations.insert(request.object, Zone::Command);
                } else {
                    commander_declines.push(request.object);
                }
                outcomes.push(SbaEvent::CommanderZone {
                    owner: request.owner,
                    object: request.object,
                    moved: move_to_command,
                });
            }
            _ => {
                return Err(invalid_state(
                    "State-based choice type changed before plan construction",
                ));
            }
        }
    }
    // CR 122.1h: a permanent with a finality counter put into a graveyard from
    // the battlefield is exiled instead.
    for (object, destination) in destinations.iter_mut() {
        if *destination == Zone::Graveyard && state.has_finality_counter(*object) {
            *destination = Zone::Exile;
        }
    }
    let destruction = basis
        .destruction
        .iter()
        .copied()
        .filter(|subject| !destinations.contains_key(subject))
        .map(|subject| DestructionProposal {
            subject,
            cause: if basis.deathtouch.contains(&subject) {
                DestructionCause::Deathtouch
            } else {
                DestructionCause::LethalDamage
            },
            regeneration: RegenerationPolicy::Allowed,
        })
        .collect::<Vec<_>>();
    let proposals = destinations
        .into_iter()
        .map(|(object, zone)| {
            ZoneProposal::for_object(state, object, zone, None).map_err(Error::from)
        })
        .collect::<Result<Vec<_>, _>>()?;
    Ok(PassInputs {
        destruction,
        proposals,
        commander_declines,
        battle_protectors,
        outcomes,
    })
}

pub(super) fn plan(
    catalog: &Catalog,
    state: &State,
    basis: PassBasis,
    accepted: Vec<SbaSelection>,
) -> Result<SbaProgress, Error> {
    let mut inputs = inputs(state, &basis, &accepted)?;
    if !inputs.destruction.is_empty() {
        let progress = events::prepare_destruction_progress(
            state,
            catalog,
            inputs.destruction.clone(),
            inputs.proposals.clone(),
        )?;
        return finish_destruction_plan(state, basis, accepted, inputs, progress);
    }
    let transition = if inputs.proposals.is_empty() {
        None
    } else {
        let ZoneProgress::Complete(draft) =
            events::prepare_zone_change(state, catalog, std::mem::take(&mut inputs.proposals))?
        else {
            return Err(unsupported(
                "This state-based zone batch requires a replacement response",
            ));
        };
        Some(PassTransition::Zone(draft))
    };
    Ok(ready_plan(state, basis, transition, inputs))
}

fn ready_plan(
    state: &State,
    basis: PassBasis,
    transition: Option<PassTransition>,
    inputs: PassInputs,
) -> SbaProgress {
    SbaProgress::Ready(SbaPlan {
        revision: state.revision(),
        basis,
        transition,
        commander_declines: inputs.commander_declines,
        battle_protectors: inputs.battle_protectors,
        outcomes: inputs.outcomes,
    })
}

fn finish_destruction_plan(
    state: &State,
    basis: PassBasis,
    accepted: Vec<SbaSelection>,
    inputs: PassInputs,
    progress: events::DestructionProgress,
) -> Result<SbaProgress, Error> {
    Ok(match progress {
        events::DestructionProgress::Complete(draft) => {
            ready_plan(state, basis, Some(PassTransition::Destroy(draft)), inputs)
        }
        events::DestructionProgress::Awaiting(held) => {
            SbaProgress::AwaitingDestruction(Box::new(SbaDestructionContinuation {
                basis,
                accepted,
                held,
            }))
        }
    })
}

pub(super) fn validate_destruction(
    catalog: &Catalog,
    state: &State,
    apnap: &[SeatId],
    continuation: &SbaDestructionContinuation,
) -> Result<PassInputs, Error> {
    if capture(catalog, state, apnap)? != continuation.basis {
        return Err(invalid_state("State-based destruction candidates changed"));
    }
    let inputs = inputs(state, &continuation.basis, &continuation.accepted)?;
    if inputs.destruction.is_empty()
        || continuation.held.proposals() != inputs.destruction
        || continuation.held.companions() != inputs.proposals
    {
        return Err(invalid_state(
            "State-based destruction does not reproduce its held event",
        ));
    }
    events::validate_destruction_continuation(state, catalog, &continuation.held)?;
    Ok(inputs)
}

pub(super) fn resume_destruction(
    catalog: &Catalog,
    state: &State,
    apnap: &[SeatId],
    continuation: SbaDestructionContinuation,
    selection: events::DestructionSelection,
) -> Result<SbaProgress, Error> {
    let inputs = validate_destruction(catalog, state, apnap, &continuation)?;
    let progress = events::resume_destruction(state, catalog, continuation.held, selection)?;
    finish_destruction_plan(
        state,
        continuation.basis,
        continuation.accepted,
        inputs,
        progress,
    )
}

pub(super) fn commit(
    catalog: &Catalog,
    state: &mut State,
    plan: SbaPlan,
) -> Result<SbaCommit, Error> {
    if state.revision() != plan.revision
        || capture(catalog, state, &plan.basis.apnap)? != plan.basis
    {
        return Err(invalid_state("State-based action plan is stale"));
    }
    apply(catalog, state, plan)
}

pub(super) fn commit_compatible(
    catalog: &Catalog,
    state: &mut State,
    plan: SbaPlan,
) -> Result<SbaCommit, Error> {
    let mut current = capture(catalog, state, &plan.basis.apnap)?;
    current.choices.truncate(1);
    if state.revision() != plan.revision || current != plan.basis {
        return Err(invalid_state("Legacy commander choice pass is stale"));
    }
    apply(catalog, state, plan)
}

fn apply(catalog: &Catalog, state: &mut State, plan: SbaPlan) -> Result<SbaCommit, Error> {
    let mut performed = !plan.basis.defeated.is_empty();
    let mut state_changed = !plan.commander_declines.is_empty();
    // This pass only moves cards to the graveyard, exile (finality), or command
    // zone. Commit canonical departures against pre-pass characteristics.
    let (arrivals, damage_cleared_protected, shield_protected) = match plan.transition {
        Some(PassTransition::Zone(draft)) => (
            events::commit_zone_change(state, catalog, draft)?,
            BTreeSet::new(),
            Vec::new(),
        ),
        Some(PassTransition::Destroy(draft)) => {
            let outcome = events::commit_destructions(state, catalog, draft)?;
            // Regeneration and umbra armor clear marked and deathtouch damage
            // inside `commit_destructions`, so skip clearing deathtouch again.
            // Shield counters (CR 122.1c) do NOT clear marked damage, and we
            // still clear CR 704.5h's "since the last time SBAs were checked"
            // deathtouch flag on shield-protected permanents so one deathtouch
            // hit cannot immediately destroy them again on the follow-up pass.
            let damage_cleared = outcome
                .regenerated
                .into_iter()
                .chain(outcome.umbra_protected)
                .collect();
            (outcome.arrivals, damage_cleared, outcome.shield_protected)
        }
        None => (Vec::new(), BTreeSet::new(), Vec::new()),
    };
    performed |=
        !arrivals.is_empty() || !damage_cleared_protected.is_empty() || !shield_protected.is_empty();
    let movers = arrivals
        .iter()
        .map(|row| row.previous)
        .collect::<BTreeSet<_>>();
    let mut non_zone_events = Vec::new();
    for (object, protector) in plan.battle_protectors {
        if !movers.contains(&object) {
            state.set_battle_protector(catalog, object, protector)?;
            non_zone_events.push(SbaEvent::BattleProtectorAssigned { object, protector });
        }
    }
    for object in plan.commander_declines {
        state.clear_commander_zone_pending(object)?;
    }
    for object in plan.basis.deathtouch.difference(&movers) {
        if damage_cleared_protected.contains(object) {
            continue;
        }
        state.clear_deathtouch_damage(*object)?;
        state_changed = true;
    }
    for (object, target) in plan.basis.detach {
        if !movers.contains(&object)
            && !matches!(target, AttachmentTarget::Object(recipient) if movers.contains(&recipient))
        {
            if state.detach(object)? != Some(target) {
                return Err(invalid_state(
                    "State-based detach endpoint changed before commit",
                ));
            }
            non_zone_events.push(SbaEvent::Detached { object, target });
        }
    }
    for (object, each) in plan.basis.opposed_counters {
        if !movers.contains(&object) {
            if state.cancel_opposed_counters(object)? != each {
                return Err(invalid_state(
                    "Opposing counters changed before state-based removal",
                ));
            }
            non_zone_events.push(SbaEvent::OpposedCountersCanceled { object, each });
        }
    }
    for object in plan.basis.cease {
        let ceased = state.cease_object(object)?;
        non_zone_events.push(SbaEvent::ObjectCeased {
            object,
            origin: ceased.zone,
            owner: ceased.owner,
        });
    }
    performed |= !non_zone_events.is_empty();
    for event in non_zone_events.into_iter().chain(plan.outcomes) {
        emit(state, event)?;
    }
    state_changed |= performed;
    Ok(SbaCommit {
        state_changed,
        performed,
        defeated: plan.basis.defeated,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::{
        sba::{SbaContinuation, choices::CONTINUATION_VERSION},
        state::ObjectId,
    };

    #[test]
    fn mandatory_choice_checkpoint_encodes_simultaneous_object_actions_as_rows() {
        let first = ObjectRef {
            id: ObjectId(1),
            incarnation: 2,
        };
        let second = ObjectRef {
            id: ObjectId(2),
            incarnation: 1,
        };
        let equipped = ObjectRef {
            id: ObjectId(3),
            incarnation: 9,
        };
        let choice = SbaChoice::Legend {
            controller: SeatId(0),
            candidates: vec![first, second],
        };
        let continuation = SbaContinuation {
            version: CONTINUATION_VERSION,
            basis: PassBasis {
                apnap: vec![SeatId(0), SeatId(1)],
                defeated: vec![],
                graveyard: BTreeSet::new(),
                destruction: BTreeSet::new(),
                detach: vec![(equipped, AttachmentTarget::Object(first))],
                opposed_counters: vec![(second, 1)],
                deathtouch: BTreeSet::new(),
                cease: BTreeSet::new(),
                choices: vec![choice.clone()],
            },
            accepted: vec![],
            pending: choice,
        };
        let encoded = serde_json::to_vec(&continuation).unwrap();
        let restored: SbaContinuation = serde_json::from_slice(&encoded).unwrap();
        assert_eq!(restored, continuation);
    }
}
