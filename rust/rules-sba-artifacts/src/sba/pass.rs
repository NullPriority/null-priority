pub use np_rules_state_data::sba::pass::{PassBasis, SbaDestructionContinuation};

use super::choices::validate_prefix;
use super::{
    CommanderZoneDecision, Error, SbaChoice, SbaCommit, SbaEvent, SbaProgress, SbaSelection, emit,
    invalid_state, unsupported,
};
use crate::artifacts::CardDefinitionExt as _;
use crate::artifacts::recipient::RegenerationPolicy;
use crate::artifacts::{AbilityKind, CardType, Catalog, Keyword, TriggerEvent};
use crate::callbacks::{SbaCallbacks, SbaLayerRead};
use np_rule_kernel::state_based::{
    AttachmentStateBasedAction, CreatureStateBasedAction, attachment_state_based_action,
    battle_zero_defense_put_into_graveyard, card_copy_ceases, creature_state_based_action,
    opposing_counter_pairs, poison_defeats, token_ceases, world_rule_removals,
    zero_loyalty_put_into_graveyard,
};
use np_rules_combat::combat::rule_modes::CommanderDamageIdentity;
use np_rules_events_core::triggers::{
    has_waiting_trigger_from, reanimation::has_leave_to_exile, waiting_triggers_for_source,
};
use np_rules_events_departures::events::destruction_regeneration::{
    DestructionContinuationExt as _, DestructionDraft, DestructionProgress,
};
use np_rules_events_zones::events::zone::{ZoneDraft, ZoneProgress, ZoneProposalExt as _};
use np_rules_layers::{CharacteristicFacts, CharacteristicFactsExt as _};
use np_rules_state::{
    CardExt as _, StateCountersExt2 as _, StateExt as _, StateLinksExt as _,
    StateObjectFormsExt as _, StateObjectsExt as _, StatePureExt as _, StateLinksPureExt as _, StateObjectFormsPureExt as _, StateObjectsPureExt as _ };
use np_rules_state_data::events::EventKind;
use np_rules_state_data::events::destruction_regeneration::{
    DestructionCause, DestructionChoice, DestructionProposal, DestructionSelection,
};
use np_rules_state_data::events::zone::ZoneProposal;
use np_rules_state_data::scheduler::StackKind;
use np_rules_state_data::state::{AttachmentTarget, Card, ObjectKind, ObjectRef, Player, SeatId, State, Zone};
use std::collections::{BTreeMap, BTreeSet};

pub trait PassBasisExt: Sized {
    fn is_stable(&self) -> bool;
}

impl PassBasisExt for PassBasis {
    fn is_stable(&self) -> bool {
        self.defeated.is_empty()
            && self.protected_draws.is_empty()
            && self.start_speed.is_empty()
            && self.graveyard.is_empty()
            && self.destruction.is_empty()
            && self.detach.is_empty()
            && self.opposed_counters.is_empty()
            && self.deathtouch.is_empty()
            && self.cease.is_empty()
            && self.finished_dungeons.is_empty()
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

fn is_live_player(state: &State, seat: SeatId) -> bool {
    state.player(seat).is_ok_and(|player| player.in_game)
}

fn has_pending_trigger_from(state: &State, object: ObjectRef) -> bool {
    state.scheduler.stack.iter().any(|entry| {
        entry.object.kind == StackKind::TriggeredAbility && entry.object.source == Some(object)
    }) || has_waiting_trigger_from(state, object)
}

fn is_saga_chapter_ability(catalog: &Catalog, card_id: &str, ability_id: &str) -> bool {
    catalog
        .card(card_id)
        .and_then(|card| {
            card.all_face_abilities()
                .find(|ability| ability.id == ability_id)
        })
        .is_some_and(|ability| {
            matches!(
                &ability.kind,
                AbilityKind::Triggered {
                    event: TriggerEvent::SagaChapter { .. }
                }
            )
        })
}

fn has_pending_chapter_trigger_from(catalog: &Catalog, state: &State, object: ObjectRef) -> bool {
    let on_stack = state.scheduler.stack.iter().any(|entry| {
        entry.object.kind == StackKind::TriggeredAbility
            && entry.object.source == Some(object)
            && entry
                .object
                .program
                .ability
                .as_deref()
                .is_some_and(|ability_id| {
                    is_saga_chapter_ability(catalog, &entry.object.program.card, ability_id)
                })
    });
    on_stack
        || waiting_triggers_for_source(state, object)
            .iter()
            .any(|trigger| is_saga_chapter_ability(catalog, &trigger.card, &trigger.ability))
}

fn has_subtype(facts: &CharacteristicFacts, name: &str) -> bool {
    facts
        .subtypes
        .iter()
        .any(|value| value.eq_ignore_ascii_case(name))
}

pub fn capture(
    callbacks: &impl SbaCallbacks,
    catalog: &Catalog,
    state: &State,
    apnap: &[SeatId],
) -> Result<PassBasis, Error> {
    if apnap != callbacks.apnap_order(state) {
        return Err(invalid_state(
            "State-based player order differs from live APNAP order",
        ));
    }
    let characteristics = callbacks.layer_read(state, catalog);
    let mut basis = PassBasis {
        apnap: apnap.to_vec(),
        defeated: Vec::new(),
        protected_draws: Vec::new(),
        start_speed: Vec::new(),
        graveyard: BTreeSet::new(),
        destruction: BTreeSet::new(),
        detach: Vec::new(),
        opposed_counters: Vec::new(),
        deathtouch: BTreeSet::new(),
        finished_dungeons: callbacks.ready_finished_dungeons(catalog, state, apnap)?,
        cease: BTreeSet::new(),
        choices: Vec::new(),
    };
    let config = state.config();
    for &seat in apnap {
        let player = state.player(seat)?;
        if player.life <= 0
            || player.attempted_empty_draw
            || poison_defeats(player.poison, config.poison_to_lose)
            || commander_damage_defeats(state, player, config.commander_damage_to_lose)?
        {
            if !characteristics.match_outcome_prohibited(seat, false)? {
                basis.defeated.push(seat);
            } else if player.attempted_empty_draw {
                // CR 704.5b considers only attempts since the previous check.
                basis.protected_draws.push(seat);
            }
        }
    }

    let mut start_speed = BTreeSet::new();
    let mut protector_choices = BTreeMap::<SeatId, Vec<SbaChoice>>::new();
    let mut roles = BTreeMap::<(SeatId, ObjectRef), (u64, ObjectRef)>::new();
    let mut legends = BTreeMap::<(SeatId, String), Vec<ObjectRef>>::new();
    let mut worlds = Vec::<(ObjectRef, u64, ())>::new();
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
        if catalog.tracks_player_speed()
            && state.player(facts.controller)?.speed.is_none()
            && !basis.defeated.contains(&facts.controller)
            && characteristics.has_active_start_your_engines(object)?
        {
            start_speed.insert(facts.controller);
        }
        // CR 704.5k: `facts.world` carries printed/copied/layer world status (and
        // clears it for face-down); also respect explicit `world_supertype_timestamp`
        // when a face-up permanent gained the world supertype after entering.
        if facts.world || (!card.face_down && card.world_supertype_timestamp().is_some()) {
            worlds.push((
                object,
                card.world_supertype_timestamp().unwrap_or(card.timestamp),
                (),
            ));
        }
        if facts.has_type(CardType::Battle) {
            let defense = i64::from(card.counters.get("defense").copied().unwrap_or(0));
            // CR 704.5v/w: a battle with 0 defense stays until any triggered
            // ability it sourced has left the stack and waiting-trigger queue.
            let zero_defense_to_graveyard = if battle_zero_defense_put_into_graveyard(
                defense,
                has_pending_trigger_from(state, object),
            ) {
                basis.graveyard.insert(object);
                true
            } else {
                false
            };
            if !zero_defense_to_graveyard
                && !card.battle_protector.is_some_and(|protector| {
                    protector != card.controller && is_live_player(state, protector)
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
        // CR 704.5j: nameless permanents (e.g. face-down) do not share a name.
        if facts.legendary && !facts.name.is_empty() {
            legends
                .entry((card.controller, facts.name.clone()))
                .or_default()
                .push(object);
        }
        // CR 704.5s / 714.4: a Saga with lore counters >= its final chapter number
        // and no unresolved chapter ability from that Saga is sacrificed (put into
        // its owner's graveyard).
        if has_subtype(&facts, "saga") {
            let final_chapter = state.saga_final_chapter(object).or_else(|| {
                // An ordinary entry has a new incarnation and no retained
                // chapter override. Its active printed face supplies the limit.
                catalog.card(&card.definition).and_then(|definition| {
                    definition.live_secondary_face(card).map_or(
                        definition.saga_final_chapter,
                        |face| face.saga_final_chapter,
                    )
                })
            });
            if final_chapter.is_some_and(|chapter| state.saga_lore_counters(object) >= chapter)
                && !has_pending_chapter_trigger_from(catalog, state, object)
            {
                basis.graveyard.insert(object);
            }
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
        // CR 704.5: among Roles controlled by the same player on the
        // same permanent, retain only the most recent attachment timestamp.
        if has_subtype(&facts, "role")
            && has_subtype(&facts, "aura")
            && let Some(AttachmentTarget::Object(host)) = card.attached_to
        {
            let stamp = card
                .attachment_timestamp
                .ok_or_else(|| invalid_state("attached Role lacks an ordering timestamp"))?;
            let current = roles
                .entry((facts.controller, host))
                .or_insert((stamp, object));
            if current.1 != object {
                let older = if current.0 < stamp {
                    std::mem::replace(current, (stamp, object)).1
                } else {
                    object
                };
                basis.graveyard.insert(older);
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

    // CR 704.5k: when two or more permanents have the world supertype, all
    // except the one that has had it for the shortest time are put into their
    // owners' graveyards (ties remove every world permanent).
    if let Some(removed_worlds) = world_rule_removals(&worlds, |_, _| Some(true)) {
        basis.graveyard.extend(removed_worlds);
    }

    // Shield-counter (CR 122.1c) and finality-counter (CR 122.1h) destruction
    // replacements are handled directly in `events::destruction_regeneration`.

    for card in state.cards() {
        let object = card.reference();
        // CR 704.5d / 704.5e: nonbattlefield tokens cease; non-token copies cease
        // outside stack, battlefield, and outside-the-game. (`Card` does not yet
        // distinguish spell copies from card copies or retained prepare spells, so
        // `ObjectKind::Copy` evaluates `card_copy_ceases` with `retained_prepare_spell = false`.)
        let should_cease = match card.kind {
            ObjectKind::Token => {
                card.kind.ceases_in_zone(card.zone)
                    && token_ceases(card.zone == Zone::Battlefield, card.zone == Zone::Outside)
            }
            ObjectKind::Copy => {
                state.should_copy_cease(object)
                    && card_copy_ceases(
                        card.zone == Zone::Battlefield,
                        card.zone == Zone::Stack,
                        card.zone == Zone::Outside,
                        false,
                        card.zone == Zone::Exile,
                    )
            }
            ObjectKind::Card => false,
        };
        if should_cease {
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
        basis.start_speed = apnap
            .iter()
            .copied()
            .filter(|seat| start_speed.contains(seat))
            .collect();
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
    player: &Player,
    threshold: u32,
) -> Result<bool, Error> {
    if threshold == 0 {
        return Ok(false);
    }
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
    characteristics: &impl SbaLayerRead,
    card: &Card,
    facts: &CharacteristicFacts,
) -> Result<Option<AttachmentStateBasedAction>, Error> {
    let aura = has_subtype(facts, "aura");
    let equipment = has_subtype(facts, "equipment");
    let fortification = has_subtype(facts, "fortification");
    let creature_or_battle =
        facts.types.contains(&CardType::Creature) || facts.types.contains(&CardType::Battle);
    let illegal = match card.attached_to {
        Some(AttachmentTarget::Player(_)) if aura => {
            !characteristics.ongoing_attachment_is_legal(facts)?
        }
        Some(AttachmentTarget::Player(_)) => true,
        Some(AttachmentTarget::Object(_)) if aura || equipment || fortification => {
            !characteristics.ongoing_attachment_is_legal(facts)?
        }
        _ => false,
    };
    if card.is_bestowed() && illegal {
        return Ok(Some(AttachmentStateBasedAction::Detach));
    }
    Ok(attachment_state_based_action(
        aura,
        equipment || fortification,
        creature_or_battle,
        card.attached_to.is_some(),
        illegal,
    ))
}

pub trait SbaDestructionContinuationExt: Sized {
    fn choice(&self) -> &DestructionChoice;
}

impl SbaDestructionContinuationExt for SbaDestructionContinuation {
    fn choice(&self) -> &DestructionChoice {
        self.held.choice()
    }
}

pub struct PassInputs {
    pub destruction: Vec<DestructionProposal>,
    pub proposals: Vec<ZoneProposal>,
    pub commander_declines: Vec<ObjectRef>,
    pub battle_protectors: Vec<(ObjectRef, SeatId)>,
    pub outcomes: Vec<SbaEvent>,
}

pub fn inputs(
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
            (
                SbaChoice::BattleProtector { object, .. },
                SbaSelection::BattleProtector { protector },
            ) => {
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
    // CR 122.1h / CR 702.84a: finality counters redirect battlefield->graveyard to exile;
    // unearthed permanents redirect any non-exile departure to exile.
    for (object, destination) in destinations.iter_mut() {
        if *destination == Zone::Graveyard && state.has_finality_counter(*object) {
            *destination = Zone::Exile;
        } else if *destination != Zone::Exile
            && (state
                .object(*object)
                .is_ok_and(|card| card.permanent_statuses().unearthed)
                || has_leave_to_exile(state, *object))
        {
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

pub fn plan(
    callbacks: &impl SbaCallbacks,
    catalog: &Catalog,
    state: &State,
    basis: PassBasis,
    accepted: Vec<SbaSelection>,
) -> Result<SbaProgress, Error> {
    let mut inputs = inputs(state, &basis, &accepted)?;
    if !inputs.destruction.is_empty() {
        let progress = callbacks.prepare_destruction_progress(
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
            callbacks.prepare_zone_change(state, catalog, std::mem::take(&mut inputs.proposals))?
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
    progress: DestructionProgress,
) -> Result<SbaProgress, Error> {
    Ok(match progress {
        DestructionProgress::Complete(draft) => {
            ready_plan(state, basis, Some(PassTransition::Destroy(draft)), inputs)
        }
        DestructionProgress::Awaiting(held) => {
            SbaProgress::AwaitingDestruction(Box::new(SbaDestructionContinuation {
                basis,
                accepted,
                held,
            }))
        }
    })
}

pub fn validate_destruction(
    callbacks: &impl SbaCallbacks,
    catalog: &Catalog,
    state: &State,
    apnap: &[SeatId],
    continuation: &SbaDestructionContinuation,
) -> Result<PassInputs, Error> {
    if capture(callbacks, catalog, state, apnap)? != continuation.basis {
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
    callbacks.validate_destruction_continuation(state, catalog, &continuation.held)?;
    Ok(inputs)
}

pub fn resume_destruction(
    callbacks: &impl SbaCallbacks,
    catalog: &Catalog,
    state: &State,
    apnap: &[SeatId],
    continuation: SbaDestructionContinuation,
    selection: DestructionSelection,
) -> Result<SbaProgress, Error> {
    let inputs = validate_destruction(callbacks, catalog, state, apnap, &continuation)?;
    let progress = callbacks.resume_destruction(state, catalog, continuation.held, selection)?;
    finish_destruction_plan(
        state,
        continuation.basis,
        continuation.accepted,
        inputs,
        progress,
    )
}

pub fn commit(
    callbacks: &impl SbaCallbacks,
    catalog: &Catalog,
    state: &mut State,
    plan: SbaPlan,
) -> Result<SbaCommit, Error> {
    if state.revision() != plan.revision
        || capture(callbacks, catalog, state, &plan.basis.apnap)? != plan.basis
    {
        return Err(invalid_state("State-based action plan is stale"));
    }
    apply(callbacks, catalog, state, plan)
}

pub fn commit_compatible(
    callbacks: &impl SbaCallbacks,
    catalog: &Catalog,
    state: &mut State,
    plan: SbaPlan,
) -> Result<SbaCommit, Error> {
    let mut current = capture(callbacks, catalog, state, &plan.basis.apnap)?;
    current.choices.truncate(1);
    if state.revision() != plan.revision || current != plan.basis {
        return Err(invalid_state("Legacy commander choice pass is stale"));
    }
    apply(callbacks, catalog, state, plan)
}

fn apply(
    callbacks: &impl SbaCallbacks,
    catalog: &Catalog,
    state: &mut State,
    plan: SbaPlan,
) -> Result<SbaCommit, Error> {
    let mut performed = !plan.basis.defeated.is_empty() || !plan.basis.start_speed.is_empty();
    let mut state_changed =
        !plan.commander_declines.is_empty() || !plan.basis.protected_draws.is_empty();
    for &seat in &plan.basis.protected_draws {
        state.player_mut(seat)?.attempted_empty_draw = false;
    }
    // This pass only moves cards to the graveyard, exile (finality), or command
    // zone. Commit canonical departures against pre-pass characteristics.
    let aura_deaths: BTreeMap<_, _> = plan
        .basis
        .graveyard
        .iter()
        .copied()
        .filter_map(|aura| {
            callbacks
                .aura_sba_host_death(state, catalog, aura)
                .map(|death| (aura, death))
        })
        .collect();
    let (arrivals, damage_cleared_protected, shield_protected) = match plan.transition {
        Some(PassTransition::Zone(draft)) => (
            callbacks.commit_zone_change(state, catalog, draft)?,
            BTreeSet::new(),
            Vec::new(),
        ),
        Some(PassTransition::Destroy(draft)) => {
            let outcome = callbacks.commit_destructions(state, catalog, draft)?;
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
    for arrival in &arrivals {
        if arrival.destination == Zone::Graveyard
            && let Some(&host_death) = aura_deaths.get(&arrival.previous)
        {
            callbacks.emit_caused(
                state,
                arrival.event,
                EventKind::StateBased(SbaEvent::UnattachedAuraDeath {
                    aura: arrival.previous,
                    host_death,
                }),
            )?;
        }
    }
    performed |=
        !arrivals.is_empty() || !damage_cleared_protected.is_empty() || !shield_protected.is_empty();
    let movers = arrivals
        .iter()
        .map(|row| row.previous)
        .collect::<BTreeSet<_>>();
    for &seat in &plan.basis.start_speed {
        callbacks.start_player_speed(state, seat)?;
    }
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
            if callbacks.detach(state, object)? != Some(target) {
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
    for (owner, visit, source) in plan.basis.finished_dungeons {
        callbacks.finish_dungeon(catalog, state, owner, visit, source)?;
        performed = true;
    }
    performed |= !non_zone_events.is_empty();
    for event in non_zone_events.into_iter().chain(plan.outcomes) {
        emit(callbacks, state, event)?;
    }
    state_changed |= performed;
    Ok(SbaCommit {
        state_changed,
        performed,
        defeated: plan.basis.defeated,
    })
}
