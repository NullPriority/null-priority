use crate::game::artifacts::CardDefinitionExt as _;
use super::choices::validate_prefix;
use super::{
    CommanderZoneDecision, Error, SbaChoice, SbaCommit, SbaEvent, SbaProgress, SbaSelection, emit,
    invalid_state, unsupported,
};
use crate::game::artifacts::recipient::RegenerationPolicy;
use crate::game::artifacts::{AbilityKind, CardType, Catalog, Keyword, TriggerEvent};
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
    battle_zero_defense_put_into_graveyard, card_copy_ceases, creature_state_based_action,
    opposing_counter_pairs, poison_defeats, token_ceases, zero_loyalty_put_into_graveyard,
};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct PassBasis {
    apnap: Vec<SeatId>,
    defeated: Vec<SeatId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    protected_draws: Vec<SeatId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    start_speed: Vec<SeatId>,
    graveyard: BTreeSet<ObjectRef>,
    destruction: BTreeSet<ObjectRef>,
    detach: Vec<(ObjectRef, AttachmentTarget)>,
    opposed_counters: Vec<(ObjectRef, u32)>,
    deathtouch: BTreeSet<ObjectRef>,
    cease: BTreeSet<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    finished_dungeons: Vec<(SeatId, crate::game::effects::dungeon::DungeonVisit, ObjectRef)>,
    pub(super) choices: Vec<SbaChoice>,
}

impl PassBasis {
    pub(super) fn is_stable(&self) -> bool {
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
        entry.object.kind == crate::game::scheduler::StackKind::TriggeredAbility
            && entry.object.source == Some(object)
    }) || events::has_waiting_trigger_from(state, object)
}

fn is_saga_chapter_ability(catalog: &Catalog, card_id: &str, ability_id: &str) -> bool {
    catalog
        .card(card_id)
        .and_then(|card| card.all_face_abilities().find(|ability| ability.id == ability_id))
        .is_some_and(|ability| {
            matches!(
                &ability.kind,
                AbilityKind::Triggered {
                    event: TriggerEvent::SagaChapter { .. }
                }
            )
        })
}

fn has_pending_chapter_trigger_from(
    catalog: &Catalog,
    state: &State,
    object: ObjectRef,
) -> bool {
    let on_stack = state.scheduler.stack.iter().any(|entry| {
        entry.object.kind == crate::game::scheduler::StackKind::TriggeredAbility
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
    on_stack || events::waiting_triggers_for_source(state, object).iter()
        .any(|trigger| is_saga_chapter_ability(catalog, &trigger.card, &trigger.ability))
}

fn has_subtype(facts: &CharacteristicFacts, name: &str) -> bool {
    facts
        .subtypes
        .iter()
        .any(|value| value.eq_ignore_ascii_case(name))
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
        protected_draws: Vec::new(),
        start_speed: Vec::new(),
        graveyard: BTreeSet::new(),
        destruction: BTreeSet::new(),
        detach: Vec::new(),
        opposed_counters: Vec::new(),
        deathtouch: BTreeSet::new(),
        finished_dungeons: crate::game::effects::dungeon::rooms::ready(catalog, state, apnap)?,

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
            if !crate::game::layers::match_outcome_prohibited(&characteristics, seat, false)? {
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
            && let Some(active) = crate::game::layers::active_source_abilities(&characteristics, object)?
        {
            for ability in active.programs {
                if matches!(ability.kind, AbilityKind::StartYourEngines)
                    && characteristics.ability_available(object, &ability.id)?
                {
                    start_speed.insert(facts.controller);
                    break;
                }
            }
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
                        definition.saga_final_chapter, |face| face.saga_final_chapter,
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
        if has_subtype(&facts, "role") && has_subtype(&facts, "aura")
            && let Some(AttachmentTarget::Object(host)) = card.attached_to
        {
            let stamp = card.attachment_timestamp
                .ok_or_else(|| invalid_state("attached Role lacks an ordering timestamp"))?;
            let current = roles.entry((facts.controller, host)).or_insert((stamp, object));
            if current.1 != object {
                let older = if current.0 < stamp {
                    std::mem::replace(current, (stamp, object)).1
                } else { object };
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
    if let Some(removed_worlds) =
        crate::state_based::world_rule_removals(&worlds, |_, _| Some(true))
    {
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
        basis.start_speed = apnap.iter().copied().filter(|seat| start_speed.contains(seat)).collect();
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
    characteristics: &CharacteristicRead<'_>,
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
            !ongoing_attachment_is_legal_in(characteristics, facts)?
        }
        Some(AttachmentTarget::Player(_)) => true,
        Some(AttachmentTarget::Object(_)) if aura || equipment || fortification => {
            !ongoing_attachment_is_legal_in(characteristics, facts)?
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
    // CR 122.1h / CR 702.84a: finality counters redirect battlefield->graveyard to exile;
    // unearthed permanents redirect any non-exile departure to exile.
    for (object, destination) in destinations.iter_mut() {
        if *destination == Zone::Graveyard && state.has_finality_counter(*object) {
            *destination = Zone::Exile;
        } else if *destination != Zone::Exile
            && (state.object(*object).is_ok_and(|card| card.permanent_statuses().unearthed)
                || crate::game::events::has_leave_to_exile(state, *object))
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
    let mut performed = !plan.basis.defeated.is_empty() || !plan.basis.start_speed.is_empty();
    let mut state_changed = !plan.commander_declines.is_empty() || !plan.basis.protected_draws.is_empty();
    for &seat in &plan.basis.protected_draws {
        state.player_mut(seat)?.attempted_empty_draw = false;
    }
    // This pass only moves cards to the graveyard, exile (finality), or command
    // zone. Commit canonical departures against pre-pass characteristics.
    let aura_deaths: BTreeMap<_, _> = plan.basis.graveyard.iter().copied()
        .filter_map(|aura| crate::game::effects::death_returns::aura_sba_host_death(state, catalog, aura)
            .map(|death| (aura, death)))
        .collect();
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
    for arrival in &arrivals {
        if arrival.destination == Zone::Graveyard
            && let Some(&host_death) = aura_deaths.get(&arrival.previous)
        {
            events::emit_caused(state, arrival.event, events::EventKind::StateBased(
                SbaEvent::UnattachedAuraDeath { aura: arrival.previous, host_death },
            ))?;
        }
    }
    performed |=
        !arrivals.is_empty() || !damage_cleared_protected.is_empty() || !shield_protected.is_empty();
    let movers = arrivals
        .iter()
        .map(|row| row.previous)
        .collect::<BTreeSet<_>>();
    for &seat in &plan.basis.start_speed {
        events::player_speed::start(state, seat)?;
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
    for (owner, visit, source) in plan.basis.finished_dungeons {
        crate::game::effects::dungeon::rooms::finish(catalog, state, owner, visit, source)?;
        performed = true;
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
        artifacts::{
            AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CounterKind, ManaCost,
            entry::{EntryRule, IntrinsicCounterType},
            fixture_catalog_v6,
        },
        sba::{SbaContinuation, choices::CONTINUATION_VERSION},
        scheduler::{ProgramRef, StackEntry, StackKind, StackObject, apnap_order},
        state::{Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectId, StackId},
    };

    fn provenance() -> CardProvenance {
        CardProvenance {
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            card_program_fingerprint: "0".repeat(64),
            commander_legal: true,
        }
    }

    fn spell_ability(id: &str) -> AbilityDefinition {
        AbilityDefinition {
            id: id.into(),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
            instructions: Vec::new(),
        }
    }

    fn card_def(id: &str, name: &str, card_types: Vec<CardType>) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types,
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![spell_ability(&format!("{id}:spell"))],
            source: provenance(),
            saga_final_chapter: None,
        }
    }

    fn make_state(catalog: &Catalog, players: usize, cards: Vec<FixtureCard>) -> State {
        let fixture = Fixture {
            game_id: "sba-pass-test".into(),
            seed: 7,
            first_player: SeatId(0),
            config: GameConfig::default(),
            players: (0..players)
                .map(|index| FixturePlayer {
                    label: format!("seat-{index}"),
                    life: 40,
                })
                .collect(),
            cards,
        };
        State::from_fixture(catalog, fixture).unwrap()
    }

    #[test]
    fn speed_starts_from_current_control_and_first_opponent_life_loss_waits_for_apnap() {
        use crate::game::artifacts::quantity::PublicCondition;
        use crate::game::layers::{MatchContext, component_ability_active, public_condition_holds};

        let own = SeatId(0);
        let next = SeatId(1);
        let other = SeatId(2);
        let id = "60000000-0000-4000-8000-000000000089";
        let mut card = card_def(id, "Starter", vec![CardType::Artifact]);
        let mut starter = spell_ability(&format!("{id}:static:starter"));
        starter.kind = AbilityKind::StartYourEngines;
        card.abilities.push(starter);
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = make_state(&catalog, 3, vec![
            FixtureCard {
                definition: id.into(), owner: other, controller: own,
                zone: Zone::Battlefield, tapped: false, commander: false,
            },
            FixtureCard {
                definition: id.into(), owner: own, controller: own,
                zone: Zone::Battlefield, tapped: false, commander: false,
            },
            FixtureCard {
                definition: id.into(), owner: other, controller: other,
                zone: Zone::Hand, tapped: false, commander: false,
            },
        ]);
        events::enable_event_time(&mut state).unwrap();
        assert_eq!(state.player(own).unwrap().speed, None);
        events::lose_life(&mut state, &catalog, other, 1, None, None).unwrap();
        assert!(!events::has_waiting_triggers(&state));

        let order = crate::game::scheduler::apnap_order(&state);
        assert!(matches!(crate::game::sba::prepare(&catalog, &state, &order).unwrap(), SbaProgress::Ready(_)));
        crate::game::scheduler::initialize_fixture(&catalog, &mut state).unwrap();
        assert_eq!(state.player(own).unwrap().speed, Some(1));
        assert_eq!(state.player(other).unwrap().speed, None);
        assert_eq!(events::journal(&state).iter().filter(|row| matches!(
            row.kind, events::EventKind::PlayerSpeedChanged { seat, before: None, after: 1 } if seat == own
        )).count(), 1);
        assert!(matches!(crate::game::sba::prepare(&catalog, &state, &order).unwrap(), SbaProgress::Stable));

        let source = state.battlefield().next().unwrap().reference();
        let body = &state.object(source).unwrap().definition;
        let mut definition = catalog.card(body).unwrap().clone();
        let child = format!("{id}:child");
        let mut scope = spell_ability(&format!("{id}:scope"));
        scope.kind = AbilityKind::MaxSpeedScope { child_ability_id: child.clone() };
        definition.abilities.push(scope);
        assert!(!component_ability_active(&state, state.object(source).unwrap(), &definition, &child));
        assert!(!public_condition_holds(&state, &catalog, &PublicCondition::ControllerMaxSpeed,
            MatchContext { source: Some(source), controller: own }, None).unwrap());

        events::lose_life(&mut state, &catalog, own, 1, None, None).unwrap();
        events::lose_life(&mut state, &catalog, next, 0, None, None).unwrap();
        assert!(!events::has_waiting_triggers(&state));
        let losses =
            events::lose_life_batch(&mut state, &catalog, &[(next, 1), (other, 1)], None, None).unwrap();
        let [first_loss, _] = losses.as_slice() else {
            panic!("expected two committed positive life losses");
        };
        events::lose_life(&mut state, &catalog, next, 1, None, None).unwrap();
        assert_eq!(state.player(own).unwrap().speed, Some(1));

        let wire = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let snapshot: crate::game::state::Snapshot = serde_json::from_slice(&wire).unwrap();
        let mut restored = snapshot.restore(&catalog).unwrap();
        let events::TriggerProgress::Ready(waiting) = events::next_triggers(&mut restored, &order).unwrap()
            else { panic!("one inherent trigger needs no APNAP order choice"); };
        let [trigger] = waiting.as_slice() else { panic!("only one trigger per turn"); };
        assert_eq!(trigger.source, None);
        assert_eq!(trigger.controller, own);
        assert_eq!(trigger.cause, *first_loss);
        events::validate_trigger_receipt(&restored, &catalog, trigger).unwrap();
        let mut forged = trigger.clone();
        forged.controller = next;
        assert!(events::validate_trigger_receipt(&restored, &catalog, &forged).is_err());
        events::lose_life(&mut restored, &catalog, other, 1, None, None).unwrap();
        assert!(!events::has_waiting_triggers(&restored));
    }

    #[test]
    fn outcome_prohibitions_check_live_controller_and_empty_draw_once() {
        use crate::game::layers::match_outcome_prohibited;
        let own = SeatId(0);
        let opponent = SeatId(1);
        for (kind, protects_own) in [
            (AbilityKind::ControllerCannotLose, true),
            (AbilityKind::ControllerCannotWin, false),
        ] {
            let id = "60000000-0000-4000-8000-000000000018";
            let mut card = card_def(id, "Rule", vec![CardType::Enchantment]);
            let mut rule = spell_ability(&format!("{id}:static:rule"));
            rule.kind = kind;
            card.abilities.push(rule);
            let catalog = fixture_catalog_v6(vec![card]).unwrap();
            let mut state = make_state(&catalog, 3, vec![FixtureCard {
                definition: id.into(), owner: opponent, controller: own,
                zone: Zone::Battlefield, tapped: false, commander: false,
            }]);
            let source = state.battlefield().next().unwrap().reference();
            let read = CharacteristicRead::new(&state, &catalog);
            assert_eq!(match_outcome_prohibited(&read, own, true).unwrap(), !protects_own);
            assert_eq!(match_outcome_prohibited(&read, opponent, true).unwrap(), protects_own);
            let protected = if protects_own { own } else { opponent };
            let blocked_winner = if protects_own { opponent } else { own };
            let draw = events::commit_win_empty_library(&mut state, &catalog, blocked_winner, None).unwrap();
            assert!(matches!(draw, events::DrawReplacementOutcome::WinProhibited));
            assert!(state.result().is_none());
            assert!(!state.player(blocked_winner).unwrap().attempted_empty_draw);
            state.mark_empty_draw_attempt(protected).unwrap();
            let basis = capture(&catalog, &state, &apnap_order(&state)).unwrap();
            assert_eq!(basis.protected_draws, [protected]);
            assert!(basis.defeated.is_empty());
            assert!(!basis.is_stable());
            let SbaProgress::Ready(pass) = plan(&catalog, &state, basis, vec![]).unwrap() else {
                panic!("protected empty draw must clear without a choice");
            };
            assert!(commit(&catalog, &mut state, pass).unwrap().state_changed);
            assert!(!state.player(protected).unwrap().attempted_empty_draw);
            state.object_mut(source).unwrap().phased_out = true;
            assert!(capture(&catalog, &state, &apnap_order(&state)).unwrap().is_stable());
            state.mark_empty_draw_attempt(protected).unwrap();
            let basis = capture(&catalog, &state, &apnap_order(&state)).unwrap();
            assert_eq!(basis.defeated, [protected]);
            assert!(basis.protected_draws.is_empty());
        }
    }

    #[test]
    fn newest_role_is_scoped_to_one_controller_and_one_host() {
        use crate::game::artifacts::{AuraEnchant, ObjectPredicate, TargetRequirement};
        let mut creature = card_def("60000000-0000-4000-8000-000000000011", "Host", vec![CardType::Creature]);
        creature.power = Some(2);
        creature.toughness = Some(2);
        let mut aura = card_def("60000000-0000-4000-8000-000000000012", "Role", vec![CardType::Enchantment]);
        aura.subtypes = vec!["aura".into(), "role".into()];
        let predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            exclude_source: true, ..Default::default()
        };
        aura.aura_enchant = Some(AuraEnchant {
            ability: format!("{}:static:front:n1", aura.id),
            predicate: Some(predicate.clone()), player: None,
        });
        aura.abilities[0].targets = vec![TargetRequirement::Object { predicate }];
        let catalog = fixture_catalog_v6(vec![creature.clone(), aura.clone()]).unwrap();
        let first = SeatId(0);
        let second = SeatId(1);
        let fixture_row = |definition: &str, owner, zone, commander| FixtureCard {
            definition: definition.into(), owner, controller: owner, zone, tapped: false, commander,
        };
        let mut state = make_state(&catalog, 2, vec![
            fixture_row(&creature.id, first, Zone::Battlefield, false),
            fixture_row(&aura.id, first, Zone::Battlefield, false),
            fixture_row(&aura.id, first, Zone::Battlefield, false),
            fixture_row(&aura.id, second, Zone::Battlefield, false),
        ]);
        let refs = state.battlefield().map(|card| card.reference()).collect::<Vec<_>>();
        for &aura in &refs[1..] {
            state.attach_to_object(aura, refs[0]).unwrap();
        }
        let pass = capture(&catalog, &state, &apnap_order(&state)).unwrap();
        assert_eq!(pass.graveyard, BTreeSet::from([refs[1]]));
    }

    #[test]
    fn world_rule_keeps_newest_and_clears_ties_and_ignores_phased_out() {
        let mut world_a = card_def(
            "60000000-0000-4000-8000-000000000001",
            "World A",
            vec![CardType::Enchantment],
        );
        world_a.world = true;
        let mut world_b = card_def(
            "60000000-0000-4000-8000-000000000002",
            "World B",
            vec![CardType::Enchantment],
        );
        world_b.world = true;
        let catalog = fixture_catalog_v6(vec![world_a.clone(), world_b.clone()]).unwrap();

        let cards = vec![
            FixtureCard {
                definition: world_a.id.clone(),
                owner: SeatId(0),
                controller: SeatId(0),
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            },
            FixtureCard {
                definition: world_b.id.clone(),
                owner: SeatId(1),
                controller: SeatId(1),
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            },
        ];
        let mut state = make_state(&catalog, 2, cards);
        let refs: Vec<ObjectRef> = state.battlefield().map(Card::reference).collect();
        let (first, second) = (refs[0], refs[1]);

        // Newer timestamp survives; older goes to graveyard.
        state.object_mut(first).unwrap().timestamp = 1;
        state.object_mut(second).unwrap().timestamp = 2;
        let apnap = apnap_order(&state);
        let basis = capture(&catalog, &state, &apnap).unwrap();
        assert_eq!(basis.graveyard, BTreeSet::from([first]));

        // Exact timestamp tie puts both World permanents into their graveyards.
        state.object_mut(second).unwrap().timestamp = 1;
        let basis = capture(&catalog, &state, &apnap).unwrap();
        assert_eq!(basis.graveyard, BTreeSet::from([first, second]));

        // Phased-out World is ignored, leaving the active World stable.
        state.object_mut(second).unwrap().phased_out = true;
        let basis = capture(&catalog, &state, &apnap).unwrap();
        assert!(basis.is_stable());
    }

    #[test]
    fn legend_planeswalker_battle_counter_annihilation_and_commander_damage_sbas() {
        let mut legend_a = card_def(
            "60000000-0000-4000-8000-000000000003",
            "Hero",
            vec![CardType::Creature],
        );
        legend_a.legendary = true;
        legend_a.power = Some(3);
        legend_a.toughness = Some(3);

        let mut pw = card_def(
            "60000000-0000-4000-8000-000000000004",
            "Walker",
            vec![CardType::Planeswalker],
        );
        pw.legendary = true;
        pw.abilities.push(AbilityDefinition {
            id: format!("{}:entry:loyalty", pw.id),
            kind: AbilityKind::Entry {
                rule: EntryRule::IntrinsicCounter {
                    counter: CounterKind::Loyalty,
                    amount: 3,
                    required_type: Some(IntrinsicCounterType::Planeswalker),
                },
            },
            targets: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
            instructions: Vec::new(),
        });

        let mut battle = card_def(
            "60000000-0000-4000-8000-000000000005",
            "Siege",
            vec![CardType::Battle],
        );
        battle.abilities.push(AbilityDefinition {
            id: format!("{}:entry:defense", battle.id),
            kind: AbilityKind::Entry {
                rule: EntryRule::IntrinsicCounter {
                    counter: CounterKind::Defense,
                    amount: 3,
                    required_type: Some(IntrinsicCounterType::Battle),
                },
            },
            targets: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
            instructions: Vec::new(),
        });

        let catalog =
            fixture_catalog_v6(vec![legend_a.clone(), pw.clone(), battle.clone()]).unwrap();
        let fixture_row = |definition: &str, owner: SeatId, zone: Zone, commander: bool| {
            FixtureCard {
                definition: definition.into(),
                owner,
                controller: owner,
                zone,
                tapped: false,
                commander,
            }
        };
        let mut state = make_state(
            &catalog,
            3,
            vec![
                fixture_row(&legend_a.id, SeatId(0), Zone::Battlefield, true),
                fixture_row(&legend_a.id, SeatId(0), Zone::Battlefield, false),
                fixture_row(&pw.id, SeatId(0), Zone::Battlefield, false),
                fixture_row(&battle.id, SeatId(0), Zone::Battlefield, false),
            ],
        );
        let refs: Vec<ObjectRef> = state.battlefield().map(Card::reference).collect();
        let (cmd, legend_dup, pw_ref, battle_ref) = (refs[0], refs[1], refs[2], refs[3]);
        let designation = state.object(cmd).unwrap().commander.unwrap();

        // Opposing +1/+1 and -1/-1 counters annihilate to their minimum count.
        state.add_counters(cmd, "+1/+1", 3).unwrap();
        state.add_counters(cmd, "-1/-1", 2).unwrap();

        // Planeswalker with 0 loyalty goes to graveyard.
        state
            .object_mut(pw_ref)
            .unwrap()
            .counters
            .insert("loyalty".into(), 0);

        // Battle with 0 defense and a triggered ability on the stack stays alive
        // and prompts for protector reassignment (CR 704.5v/w).
        state
            .object_mut(battle_ref)
            .unwrap()
            .counters
            .insert("defense".into(), 0);
        state.scheduler.stack.push(StackEntry {
            id: StackId(1),
            trigger_context: events::TriggerContext::None,
            trigger_source_damage: None,
            trigger_occurrence: None,
            public_announcement: None,
            paid_cost: None,
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            object: StackObject {
                controller: SeatId(0),
                kind: StackKind::TriggeredAbility,
                source: Some(battle_ref),
                program: ProgramRef {
                    card: battle.id.clone(),
                    ability: None,
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: false,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        });

        // Simultaneous multiplayer elimination: seat 1 at 21 commander damage,
        // seat 2 at 0 life and 10 poison counters (CR 704.5a/c/u).
        state.commander_damage(SeatId(1), designation, 21).unwrap();
        state.player_mut(SeatId(2)).unwrap().life = 0;
        state.player_mut(SeatId(2)).unwrap().poison = 10;

        let apnap = apnap_order(&state);
        let basis = capture(&catalog, &state, &apnap).unwrap();
        assert_eq!(basis.defeated, vec![SeatId(1), SeatId(2)]);
        assert!(basis.graveyard.contains(&pw_ref));
        assert!(!basis.graveyard.contains(&battle_ref));
        assert_eq!(basis.opposed_counters, vec![(cmd, 2)]);
        assert!(basis.choices.iter().any(|choice| matches!(
            choice,
            SbaChoice::Legend { controller, candidates }
                if *controller == SeatId(0) && *candidates == vec![cmd, legend_dup]
        )));
        assert!(basis.choices.iter().any(|choice| matches!(
            choice,
            SbaChoice::BattleProtector { controller, object, .. }
                if *controller == SeatId(0) && *object == battle_ref
        )));

        // Legend rule choice resumption validates prefix and sends non-kept legend to graveyard.
        let legend_choice = basis
            .choices
            .iter()
            .find(|choice| matches!(choice, SbaChoice::Legend { .. }))
            .unwrap()
            .clone();
        assert!(legend_choice.accepts(&SbaSelection::KeepLegend { object: cmd }));
        assert!(!legend_choice.accepts(&SbaSelection::KeepLegend { object: pw_ref }));
        let accepted: Vec<SbaSelection> = basis
            .choices
            .iter()
            .map(|choice| match choice {
                SbaChoice::Legend { .. } => SbaSelection::KeepLegend { object: cmd },
                SbaChoice::BattleProtector { options, .. } => SbaSelection::BattleProtector {
                    protector: options[0],
                },
                SbaChoice::Commander(_) => SbaSelection::CommanderZone {
                    move_to_command: false,
                },
            })
            .collect();
        let pass_inputs = inputs(&state, &basis, &accepted).unwrap();
        assert!(
            pass_inputs
                .proposals
                .iter()
                .any(|proposal| proposal.object == legend_dup && proposal.destination == Zone::Graveyard)
        );
        assert!(
            !pass_inputs
                .proposals
                .iter()
                .any(|proposal| proposal.object == cmd)
        );

        // Once the Battle's pending trigger leaves the stack, 0 defense sends it to graveyard.
        state.scheduler.stack.clear();
        let basis = capture(&catalog, &state, &apnap).unwrap();
        assert!(basis.graveyard.contains(&battle_ref));
    }

    #[test]
    fn saga_final_chapter_ignores_non_chapter_trigger_on_stack() {
        use crate::game::artifacts::Operation;

        let mut saga = card_def(
            "60000000-0000-4000-8000-000000000010",
            "Test Saga",
            vec![CardType::Enchantment],
        );
        saga.subtypes = vec!["Saga".into()];
        let chapter_ability_id = format!("{}:chapter:3", saga.id);
        let non_chapter_ability_id = format!("{}:non_chapter", saga.id);
        saga.abilities.push(AbilityDefinition {
            id: chapter_ability_id.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SagaChapter { chapter: 3 },
            },
            targets: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
            instructions: vec![Operation::GainLife { amount: 1 }],
        });
        saga.abilities.push(AbilityDefinition {
            id: non_chapter_ability_id.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::Constellation,
            },
            targets: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
            instructions: vec![Operation::GainLife { amount: 1 }],
        });

        let catalog = fixture_catalog_v6(vec![saga.clone()]).unwrap();
        let mut state = make_state(
            &catalog,
            2,
            vec![FixtureCard {
                definition: saga.id.clone(),
                owner: SeatId(0),
                controller: SeatId(0),
                zone: Zone::Battlefield,
                tapped: false,
                commander: false,
            }],
        );
        let saga_ref = state.battlefield().next().unwrap().reference();
        state.set_saga_final_chapter(&catalog, saga_ref, 3).unwrap();
        state.add_counters(saga_ref, "lore", 3).unwrap();
        let apnap = apnap_order(&state);

        let push_trigger = |state: &mut State, stack_id: u64, ability_id: &str| {
            state.scheduler.stack.push(StackEntry {
                id: StackId(stack_id),
                trigger_context: events::TriggerContext::None,
                trigger_source_damage: None,
                trigger_occurrence: None,
                public_announcement: None,
                paid_cost: None,
                action_announcement: None,
                note: None,
                previous_effect_result: None,
                triggered_modes: Vec::new(),
                triggered_target_groups: Vec::new(),
                triggered_damage_shares: Vec::new(),
                trigger_declaration: None,
                counter_target_snapshot: None,
                is_copy: false,
                ward_payment: None,
                object: StackObject {
                    controller: SeatId(0),
                    kind: StackKind::TriggeredAbility,
                    source: Some(saga_ref),
                    program: ProgramRef {
                        card: saga.id.clone(),
                        ability: Some(ability_id.into()),
                    },
                    targets: Vec::new(),
                },
                instruction: 0,
                targets_checked: false,
                reflexive_body: Vec::new(),
                reflexive_paid_x: None,
            });
        };

        // Pending chapter trigger keeps the Saga on the battlefield (CR 704.5s).
        push_trigger(&mut state, 1, &chapter_ability_id);
        let basis = capture(&catalog, &state, &apnap).unwrap();
        assert!(!basis.graveyard.contains(&saga_ref));

        // Non-chapter triggered ability from the same Saga does NOT delay sacrifice.
        state.scheduler.stack.clear();
        push_trigger(&mut state, 2, &non_chapter_ability_id);
        let basis = capture(&catalog, &state, &apnap).unwrap();
        assert!(basis.graveyard.contains(&saga_ref));

        // With no pending triggers, the Saga at final chapter is sacrificed.
        state.scheduler.stack.clear();
        let basis = capture(&catalog, &state, &apnap).unwrap();
        assert!(basis.graveyard.contains(&saga_ref));
    }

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
                start_speed: Vec::new(),
                apnap: vec![SeatId(0), SeatId(1)],
                defeated: vec![],
                protected_draws: vec![],
                graveyard: BTreeSet::new(),
                destruction: BTreeSet::new(),
                detach: vec![(equipped, AttachmentTarget::Object(first))],
                opposed_counters: vec![(second, 1)],
                deathtouch: BTreeSet::new(),
                finished_dungeons: Vec::new(),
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
