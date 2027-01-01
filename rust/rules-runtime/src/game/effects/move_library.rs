//! Move targeted objects or an ability's source permanent to their owner's
//! library (at an exact `LibraryPosition`) or owner's zone through the ordinary
//! replacement-aware zone-change pipeline (CR 400.7).

use super::{
    EffectProgress, PendingInstruction, bindings, cause, completed, effect_error, invalid_state,
    pending_effect, zone_results,
};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::Catalog;
use crate::game::events::{self, LibraryPlacement, ZoneOptions, ZoneProgress, ZoneProposal};
use crate::game::scheduler::{StackEntry, StackKind};
use crate::game::state::{LibraryPosition, ObjectRef, State, Zone};
use crate::game::wire::{Error, Target};

fn zone_options_for_move(
    catalog: &Catalog,
    entry: &StackEntry,
    object: ObjectRef,
    destination: Zone,
    position: Option<LibraryPosition>,
) -> ZoneOptions {
    let library_positions = match (destination, position) {
        (Zone::Library, Some(position)) => vec![LibraryPlacement { object, position }],
        _ => Vec::new(),
    };
    ZoneOptions {
        library_positions,
        cause: if catalog.schema_version() >= 5 {
            cause(entry)
        } else {
            None
        },
        ..ZoneOptions::default()
    }
}

fn prepare_and_commit_owner_move(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    object: ObjectRef,
    destination: Zone,
    position: Option<LibraryPosition>,
    path: Option<&InstructionPath>,
) -> Result<EffectProgress, Error> {
    let owner = state
        .object(object)
        .map_err(|error| effect_error(entry, error))?
        .owner;
    let proposal = ZoneProposal::for_object(state, object, destination, None)
        .map_err(|error| effect_error(entry, error))?;
    let options = zone_options_for_move(catalog, entry, object, destination, position);
    let progress = events::prepare_zone_with_options(state, catalog, vec![proposal], options)
        .map_err(|error| effect_error(entry, error))?;
    match progress {
        ZoneProgress::Complete(draft) => {
            let demands = zone_results::departure_demands(catalog, entry, path)?;
            let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, demands)
                .map_err(|error| effect_error(entry, error))?;
            if destination == Zone::Library
                && position == Some(LibraryPosition::Shuffle)
                && !arrivals.is_empty()
            {
                if catalog.schema_version() >= 5 {
                    let shuffle_cause =
                        arrivals.first().map(|arrival| arrival.event).or_else(|| cause(entry));
                    events::shuffle_library_for_effect(state, owner, shuffle_cause)
                        .map_err(|error| effect_error(entry, error))?;
                } else {
                    state
                        .shuffle_library(owner)
                        .map_err(|error| effect_error(entry, error))?;
                }
            }
            Ok(completed(!arrivals.is_empty()))
        }
        ZoneProgress::Awaiting(continuation) => Ok(pending_effect(
            entry,
            PendingInstruction::Zone { continuation },
        )),
    }
}

/// Execute `Operation::MoveToOwnerLibrary { target, position }`.
///
/// If the bound target is missing or its CR 400.7 incarnation is no longer
/// live, returns `InstructionOutcome::Skipped` without mutating state.
pub(super) fn execute_move_to_owner_library(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: u8,
    position: LibraryPosition,
    path: Option<&InstructionPath>,
) -> Result<EffectProgress, Error> {
    position.validate().map_err(invalid_state)?;
    let Some(bound) = bindings::current_bound_target(state, entry, usize::from(target))? else {
        return Ok(completed(false));
    };
    let Target::Object { object } = bound else {
        return Err(invalid_state(
            "move to owner library requires an object target",
        ));
    };
    if state.object(object).is_err() {
        return Ok(completed(false));
    }
    prepare_and_commit_owner_move(
        state,
        catalog,
        entry,
        object,
        Zone::Library,
        Some(position),
        path,
    )
}

/// The only graveyard source move here is a direct child of an owner
/// death-trigger payment. Recheck the exact trigger and source incarnation:
/// a second waiting trigger must never follow the card to another zone.
fn recover_source(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    destination: Zone,
    path: &InstructionPath,
) -> Option<ObjectRef> {
    use crate::game::artifacts::instruction_path::InstructionBranch;

    if catalog.schema_version() < 6 || entry.object.kind != StackKind::TriggeredAbility {
        return None;
    }
    let source = entry.object.source?;
    let card = state.object(source).ok()?;
    if card.zone != Zone::Graveyard || card.definition != entry.object.program.card {
        return None;
    }
    let events::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
        return None;
    };
    let death = events::departure(state, subject)?;
    if entry.trigger_occurrence?.cause != event
        || death.event != event
        || death.before.object != subject
        || death.before.owner != card.owner
        || !death.left_battlefield_to_graveyard()
        || !death.effective()?.has_type(crate::game::artifacts::CardType::Creature)
        || subject.id == source.id
    {
        return None;
    }
    let ability_id = entry.object.program.ability.as_deref()?;
    if catalog.card_for_ability(ability_id)?.id != card.definition {
        return None;
    }
    let ability = catalog.ability(ability_id)?;
    if !ability.is_recover_trigger() || path.root() != 0 {
        return None;
    }
    let [child] = path.children() else {
        return None;
    };
    (child.slot == 0
        && matches!(
            (child.branch, destination),
            (InstructionBranch::Then, Zone::Hand) | (InstructionBranch::Else, Zone::Exile)
        ))
    .then_some(source)
}

pub(crate) fn is_end_step_source_shuffle(
    ability: &crate::game::artifacts::AbilityDefinition,
) -> bool {
    use crate::game::artifacts::{AbilityKind, Operation};
    use crate::game::artifacts::trigger::PlayerRelation;
    use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Timing};
    use crate::game::scheduler::Step;
    ability.targets.is_empty() && ability.target_groups.is_empty() && !ability.has_mode_shape()
        && matches!(ability.instructions.as_slice(), [Operation::MoveSourceToOwnerZone {
            destination: Zone::Library, position: Some(LibraryPosition::Shuffle),
        }])
        && matches!(&ability.kind, AbilityKind::Triggered { event }
            if matches!(event.subscriptions(), [sub]
                if sub.source == SourceRoster::Battlefield
                    && sub.cardinality == Cardinality::EachMember
                    && sub.limit.is_none() && sub.intervening.is_none()
                    && sub.timing == (Timing::Step {
                        step: Step::End, player: StepPlayer::Controller(PlayerRelation::Any),
                        only_first_postcombat_main: false,
                    })))
}

pub(super) fn is_graveyard_death_source_exile(ability: &crate::game::artifacts::AbilityDefinition) -> bool {
    use crate::game::artifacts::{AbilityKind, Operation, TriggerEvent};
    use crate::game::events::{InterveningCondition, SourceRoster};
    use crate::game::events::death_observers::{DiesObserverFilter, DiesOwnerRelation};
    ability.targets.is_empty() && ability.target_groups.is_empty() && ability.costs.is_none()
        && !ability.has_mode_shape()
        && ability.instructions == [Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None }]
        && matches!(&ability.kind, AbilityKind::Triggered {
            event: TriggerEvent::DiesObserverFiltered {
                source: SourceRoster::Graveyard, filter,
                intervening: Some(InterveningCondition::SourceInZone { zone: Zone::Graveyard }),
            },
        } if *filter == (DiesObserverFilter { require_creature: true, owner: DiesOwnerRelation::NotSourceOwner,
            ..Default::default() }))
}

/// The battlefield form with an owner-relative death condition has no
/// graveyard source or intervening condition. Only its exact body can exile
/// the observing battlefield incarnation.
pub(super) fn is_opponent_death_battlefield_source_exile(
    ability: &crate::game::artifacts::AbilityDefinition,
) -> bool {
    use crate::game::artifacts::{AbilityKind, Operation, TriggerEvent};
    use crate::game::events::SourceRoster;
    use crate::game::events::death_observers::{DiesObserverFilter, DiesOwnerRelation};
    direct_source_exile(ability)
        && matches!(&ability.kind, AbilityKind::Triggered {
            event: TriggerEvent::DiesObserverFiltered {
                source: SourceRoster::Battlefield, filter, intervening: None,
            },
        } if *filter == (DiesObserverFilter {
            owner: DiesOwnerRelation::NotSourceController, ..Default::default()
        }))
}

pub(super) fn is_opponent_target_source_exile(
    ability: &crate::game::artifacts::AbilityDefinition,
) -> bool {
    use crate::game::artifacts::{AbilityKind, trigger::PlayerRelation};
    use crate::game::events::{BecameTargetSubject, Cardinality, SourceRoster, Timing};
    direct_source_exile(ability)
        && matches!(&ability.kind, AbilityKind::Triggered { event }
            if matches!(event.subscriptions(), [sub]
                if sub.source == SourceRoster::Battlefield
                    && sub.cardinality == Cardinality::EachMember
                    && sub.limit.is_none() && sub.intervening.is_none()
                    && matches!(&sub.timing, Timing::BecameTarget {
                        subject: BecameTargetSubject::Source,
                        stack_controller: PlayerRelation::Opponent,
                        stack_kinds, first_time_each_turn: false,
                    } if stack_kinds.is_empty())))
}

fn direct_source_exile(ability: &crate::game::artifacts::AbilityDefinition) -> bool {
    use crate::game::artifacts::Operation;
    ability.targets.is_empty() && ability.target_groups.is_empty() && ability.costs.is_none()
        && !ability.has_mode_shape()
        && ability.instructions == [Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None }]
}

pub(super) fn is_counter_reset_source_exile(
    ability: &crate::game::artifacts::AbilityDefinition,
) -> bool {
    use crate::game::artifacts::{AbilityKind, ObjectPredicate, Operation, RecipientRef};
    use crate::game::artifacts::instruction::RecycleLibraryPlacement;
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Timing};
    ability.targets.is_empty() && ability.target_groups.is_empty() && ability.costs.is_none()
        && !ability.has_mode_shape()
        && matches!(ability.instructions.as_slice(), [
            Operation::RecycleGraveyardsIntoLibraries {
                players: RecipientRef::Controller, include_hand: true, include_source: false,
                nonland_only: false, return_owned_commanders: false, placement: RecycleLibraryPlacement::Shuffle,
            },
            Operation::Draw { amount: 7 },
            Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None },
        ])
        && matches!(&ability.kind, AbilityKind::Triggered { event }
            if matches!(event.subscriptions(), [sub]
                if sub.source == SourceRoster::Battlefield
                    && sub.cardinality == Cardinality::EachMember
                    && sub.limit.is_none() && sub.intervening.is_none()
                    && matches!(&sub.timing, Timing::CounterPlaced {
                        subject: SubjectRelation::Source, predicate, counter: Some(counter),
                        per_counter: false, threshold: Some(12), actor_controller: false,
                    } if counter == "hour" && *predicate == (ObjectPredicate {
                        zones: vec![Zone::Battlefield], ..ObjectPredicate::default()
                    }))))
}

fn graveyard_death_exile_source(
    state: &State, catalog: &Catalog, entry: &StackEntry, destination: Zone, path: &InstructionPath,
) -> Option<ObjectRef> {
    if catalog.schema_version() < 6 || entry.object.kind != StackKind::TriggeredAbility
        || destination != Zone::Exile || *path != InstructionPath::flat(0)?
    {
        return None;
    }
    let ability = entry.object.program.ability.as_deref()?;
    if !catalog.ability(ability).is_some_and(is_graveyard_death_source_exile) {
        return None;
    }
    let source = entry.object.source?;
    let card = state.object(source).ok()?;
    let events::TriggerContext::SubscribedZone { subject, event } = entry.trigger_context else {
        return None;
    };
    let death = events::departure(state, subject)?;
    (entry.trigger_occurrence?.cause == event && death.event == event
        && death.before.object == subject && death.before.owner != card.owner
        && death.left_battlefield_to_graveyard()
        && death.effective()?.has_type(crate::game::artifacts::CardType::Creature)
        && card.zone == Zone::Graveyard && !card.face_down
        && card.owner == entry.object.controller
        && card.definition == entry.object.program.card
        && catalog.card_for_ability(ability)?.id == card.definition).then_some(source)
}

/// Execute `Operation::MoveSourceToOwnerZone { destination, position }`.
///
/// Supports owner `Hand`, `Exile`, `Graveyard` (`position == None`), and
/// `Library` (`position == Some(pos)`). Resolves either a live battlefield
/// permanent, a non-copy resolving spell, or a recover payment source.
/// If the source is absent, phased out, no longer in the required zone,
/// or has changed CR 400.7 incarnation, returns
/// `InstructionOutcome::Skipped`.
pub(super) fn execute_move_source_to_owner_zone(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    destination: Zone,
    position: Option<LibraryPosition>,
    path: Option<&InstructionPath>,
) -> Result<EffectProgress, Error> {
    match (destination, position) {
        (Zone::Hand | Zone::Exile | Zone::Graveyard, None) => {}
        (Zone::Library, Some(pos)) => {
            pos.validate().map_err(invalid_state)?;
        }
        _ => {
            return Err(invalid_state(
                "source owner-zone move requires hand/exile/graveyard without position or library with position",
            ));
        }
    }
    let source = bindings::live_battlefield_source(state, entry).or_else(|| {
        if entry.object.kind == StackKind::TriggeredAbility {
            let path = path?;
            return recover_source(state, catalog, entry, destination, path)
                .or_else(|| graveyard_death_exile_source(state, catalog, entry, destination, path));
        }
        if entry.object.kind != StackKind::Spell || entry.is_copy {
            return None;
        }
        entry.object.source.filter(|source| {
            state
                .object(*source)
                .is_ok_and(|card| card.zone == Zone::Stack && !card.phased_out)
        })
    });
    let Some(source) = source else {
        let end_step_shuffle = destination == Zone::Library
            && position == Some(LibraryPosition::Shuffle)
            && entry.object.kind == StackKind::TriggeredAbility
            && entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
                .is_some_and(is_end_step_source_shuffle);
        if !end_step_shuffle {
            return Ok(completed(false));
        }
        let source = entry.object.source.ok_or_else(|| invalid_state("end-step shuffle lost its source"))?;
        let occurrence = entry.trigger_occurrence.ok_or_else(|| invalid_state("end-step shuffle lost its occurrence"))?;
        if !matches!(events::event_at(state, occurrence.cause).map(|event| &event.kind),
            Some(events::EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::StepBegan {
                step: crate::game::scheduler::Step::End, ..
            })))
        {
            return Err(invalid_state("end-step shuffle does not bind the end-step event"));
        }
        let owner = state.object(source).ok().filter(|card| card.zone == Zone::Battlefield)
            .map(|card| card.owner)
            .or_else(|| events::departure(state, source).filter(|receipt|
                receipt.before.origin == Zone::Battlefield && receipt.before.object == source)
                .map(|receipt| receipt.before.owner));
        let Some(owner) = owner.filter(|owner| state.player(*owner).is_ok_and(|player| player.in_game))
        else {
            return Ok(completed(false));
        };
        events::shuffle_library_for_effect(state, owner, cause(entry))
            .map_err(|error| effect_error(entry, error))?;
        return Ok(completed(true));
    };
    prepare_and_commit_owner_move(
        state,
        catalog,
        entry,
        source,
        destination,
        position,
        path,
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor,
        ManaCost, Operation, TargetRequirement, fixture_catalog_v6_with_tokens,
    };
    use crate::game::effects::InstructionOutcome;
    use crate::game::scheduler::{ProgramRef, StackObject};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, StackId,
    };

    const OWNER: SeatId = SeatId(0);
    const CONTROLLER: SeatId = SeatId(1);
    const SPELL: &str = "30000000-0000-0000-0000-000000000001";
    const CREATURE_A: &str = "30000000-0000-0000-0000-000000000002";
    const CREATURE_B: &str = "30000000-0000-0000-0000-000000000003";
    const CREATURE_C: &str = "30000000-0000-0000-0000-000000000004";

    fn card_def(id: &str, name: &str, card_type: CardType, ops: Vec<Operation>) -> CardDefinition {
        let is_creature = card_type == CardType::Creature;
        let pin = "1".repeat(64);
        let targets = if is_creature
            || !ops
                .iter()
                .any(|op| matches!(op, Operation::MoveToOwnerLibrary { .. }))
        {
            Vec::new()
        } else {
            vec![TargetRequirement::Creature]
        };
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets,
                instructions: if is_creature { Vec::new() } else { ops },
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
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn fixture_card(definition: &str, owner: SeatId, controller: SeatId, zone: Zone) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller,
            zone,
            tapped: false,
            commander: false,
        }
    }

    fn build_catalog(spell_ops: Vec<Operation>) -> Catalog {
        fixture_catalog_v6_with_tokens(
            vec![
                card_def(SPELL, "Test Move", CardType::Instant, spell_ops),
                card_def(CREATURE_A, "Creature A", CardType::Creature, vec![]),
                card_def(CREATURE_B, "Creature B", CardType::Creature, vec![]),
                card_def(CREATURE_C, "Creature C", CardType::Creature, vec![]),
            ],
            vec![],
        )
        .unwrap()
    }

    fn build_state(catalog: &Catalog, cards: Vec<FixtureCard>) -> State {
        State::from_fixture(
            catalog,
            Fixture {
                game_id: "move-library-tests".into(),
                seed: 11,
                first_player: OWNER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Owner".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "Controller".into(),
                        life: 40,
                    },
                ],
                cards,
            },
        )
        .unwrap()
    }

    fn make_entry(controller: SeatId, source: Option<ObjectRef>, targets: Vec<Target>) -> StackEntry {
        StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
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
                controller,
                kind: StackKind::Spell,
                source,
                program: ProgramRef {
                    card: SPELL.into(),
                    ability: Some(format!("{SPELL}:spell")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    #[test]
    fn graveyard_self_exile_binds_the_opponent_owned_death_and_exact_source() {
        use crate::game::artifacts::TriggerEvent;
        use crate::game::events::{InterveningCondition, SourceRoster, TriggerContext, TriggerId, TriggerReceiptId};
        use crate::game::events::death_observers::{DiesObserverFilter, DiesOwnerRelation};
        let mut source = card_def(SPELL, "Graveyard death observer", CardType::Enchantment, vec![]);
        let mut trigger = source.abilities[0].clone();
        trigger.id = format!("{SPELL}:death");
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::DiesObserverFiltered {
            source: SourceRoster::Graveyard,
            filter: DiesObserverFilter { owner: DiesOwnerRelation::NotSourceOwner, ..Default::default() },
            intervening: Some(InterveningCondition::SourceInZone { zone: Zone::Graveyard }),
        }};
        trigger.instructions = vec![Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None }];
        source.abilities.push(trigger);
        let catalog = fixture_catalog_v6_with_tokens(vec![
            source, card_def(CREATURE_A, "Subject", CardType::Creature, vec![]),
        ], vec![]).unwrap();
        for owner in [OWNER, CONTROLLER] {
            let mut state = build_state(&catalog, vec![
                fixture_card(SPELL, OWNER, OWNER, Zone::Graveyard),
                fixture_card(CREATURE_A, owner, CONTROLLER, Zone::Battlefield),
            ]);
            let source = state.card(state.objects_in(OWNER, Zone::Graveyard)[0]).unwrap().reference();
            let subject = state.battlefield().next().unwrap().reference();
            let proposal = events::ZoneProposal::for_object(&state, subject, Zone::Graveyard, None).unwrap();
            let events::ZoneProgress::Complete(draft) =
                events::prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
            else { panic!("unexpected zone choice") };
            let demand = events::DepartureDemand { effective: true, ..Default::default() };
            let event = events::commit_zone_change_with_demands(&mut state, &catalog, draft,
                [(subject, demand)].into_iter().collect()).unwrap()[0].event;

            let mut entry = make_entry(OWNER, Some(source), vec![]);
            entry.object.kind = StackKind::TriggeredAbility;
            entry.object.program.ability = Some(format!("{SPELL}:death"));
            entry.trigger_occurrence = Some(TriggerReceiptId {
                id: TriggerId(1), cause: event, discovery: Some(events::EventId(event.0 + 1)),
            });
            entry.trigger_context = TriggerContext::SubscribedZone { subject, event };
            let path = InstructionPath::flat(0).unwrap();
            let progress = execute_move_source_to_owner_zone(
                &mut state, &catalog, &entry, Zone::Exile, None, Some(&path),
            ).unwrap();
            let moved = owner == CONTROLLER;
            assert_eq!(state.objects_in(OWNER, Zone::Exile).len(), usize::from(moved));
            assert!(matches!(progress, EffectProgress::Complete(InstructionOutcome::Applied)) == moved);
            if moved {
                assert!(matches!(execute_move_source_to_owner_zone(
                    &mut state, &catalog, &entry, Zone::Exile, None, Some(&path),
                ).unwrap(), EffectProgress::Complete(InstructionOutcome::Skipped)));
            }
        }
    }

    #[test]
    fn battlefield_source_exile_admits_only_the_bound_trigger_and_ordered_body() {
        use crate::game::artifacts::{ObjectPredicate, RecipientRef, TriggerEvent, fixture_ability, trigger::PlayerRelation};
        use crate::game::artifacts::instruction::RecycleLibraryPlacement;
        use crate::game::events::{
            BecameTargetSubject, Cardinality, SourceRoster, SubjectRelation, Subscription, Timing,
        };
        use crate::game::events::death_observers::{DiesObserverFilter, DiesOwnerRelation};

        let exile = Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None };
        let subscription = |timing| TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, timing, cardinality: Cardinality::EachMember,
            limit: None, intervening: None,
        });
        let targeted = subscription(Timing::BecameTarget {
            subject: BecameTargetSubject::Source, stack_controller: PlayerRelation::Opponent,
            stack_kinds: vec![], first_time_each_turn: false,
        });
        let opposing_death = TriggerEvent::DiesObserverFiltered {
            source: SourceRoster::Battlefield,
            filter: DiesObserverFilter { owner: DiesOwnerRelation::NotSourceController, ..Default::default() },
            intervening: None,
        };
        let threshold = subscription(Timing::CounterPlaced {
            subject: SubjectRelation::Source,
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
            counter: Some("hour".into()), per_counter: false, threshold: Some(12), actor_controller: false,
        });
        let reset = vec![
            Operation::RecycleGraveyardsIntoLibraries {
                players: RecipientRef::Controller, include_hand: true, include_source: false,
                nonland_only: false, return_owned_commanders: false, placement: RecycleLibraryPlacement::Shuffle,
            },
            Operation::Draw { amount: 7 },
            exile.clone(),
        ];
        let catalog = build_catalog(vec![Operation::MoveToOwnerLibrary {
            target: 0, position: LibraryPosition::Top,
        }]);
        for (event, instructions) in [
            (targeted, vec![exile.clone()]),
            (opposing_death, vec![exile.clone()]),
            (threshold, reset),
        ] {
            let ability = fixture_ability(format!("{SPELL}:trigger"), AbilityKind::Triggered { event },
                vec![], instructions);
            assert!(crate::game::effects::admission::admit_ability_body(&catalog, &ability, None).is_ok());
            let mut wrong = ability.clone();
            match &mut wrong.kind {
                AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) } =>
                    match &mut sub.timing {
                        Timing::BecameTarget { stack_controller, .. } => *stack_controller = PlayerRelation::Any,
                        Timing::CounterPlaced { threshold, .. } => *threshold = Some(11),
                        _ => unreachable!(),
                    },
                AbilityKind::Triggered { event: TriggerEvent::DiesObserverFiltered { filter, .. } } =>
                    filter.owner = DiesOwnerRelation::SourceController,
                _ => unreachable!(),
            }
            assert!(crate::game::effects::admission::admit_ability_body(&catalog, &wrong, None).is_err());
            let mut wrong = ability.clone();
            wrong.instructions.insert(0, Operation::Draw { amount: 1 });
            assert!(crate::game::effects::admission::admit_ability_body(&catalog, &wrong, None).is_err());
        }
    }

    #[test]
    fn move_to_owner_library_top_bottom_and_from_top_placement() {
        let catalog = build_catalog(vec![Operation::MoveToOwnerLibrary {
            target: 0,
            position: LibraryPosition::Top,
        }]);

        // Top placement: lands at back of owner's library vector.
        {
            let mut state = build_state(
                &catalog,
                vec![
                    fixture_card(CREATURE_A, OWNER, OWNER, Zone::Library),
                    fixture_card(CREATURE_B, OWNER, OWNER, Zone::Library),
                    fixture_card(CREATURE_C, OWNER, OWNER, Zone::Battlefield),
                ],
            );
            let existing = state.objects_in(OWNER, Zone::Library).to_vec();
            let target_id = state.objects_in(OWNER, Zone::Battlefield)[0];
            let target_ref = state.card(target_id).unwrap().reference();
            let entry = make_entry(OWNER, None, vec![Target::Object { object: target_ref }]);

            let progress = execute_move_to_owner_library(
                &mut state,
                &catalog,
                &entry,
                0,
                LibraryPosition::Top,
                None,
            )
            .unwrap();
            assert!(matches!(
                progress,
                EffectProgress::Complete(InstructionOutcome::Applied)
            ));
            let lib = state.objects_in(OWNER, Zone::Library);
            assert_eq!(lib.len(), 3);
            assert_eq!(&lib[..2], existing.as_slice());
            assert_eq!(lib[2], target_id);
        }

        // Bottom placement: lands at index 0 of owner's library vector.
        {
            let mut state = build_state(
                &catalog,
                vec![
                    fixture_card(CREATURE_A, OWNER, OWNER, Zone::Library),
                    fixture_card(CREATURE_B, OWNER, OWNER, Zone::Library),
                    fixture_card(CREATURE_C, OWNER, OWNER, Zone::Battlefield),
                ],
            );
            let existing = state.objects_in(OWNER, Zone::Library).to_vec();
            let target_id = state.objects_in(OWNER, Zone::Battlefield)[0];
            let target_ref = state.card(target_id).unwrap().reference();
            let entry = make_entry(OWNER, None, vec![Target::Object { object: target_ref }]);

            let progress = execute_move_to_owner_library(
                &mut state,
                &catalog,
                &entry,
                0,
                LibraryPosition::Bottom,
                None,
            )
            .unwrap();
            assert!(matches!(
                progress,
                EffectProgress::Complete(InstructionOutcome::Applied)
            ));
            let lib = state.objects_in(OWNER, Zone::Library);
            assert_eq!(lib.len(), 3);
            assert_eq!(lib[0], target_id);
            assert_eq!(&lib[1..], existing.as_slice());
        }

        // FromTop(2): lands one below the top card (index len - 1).
        {
            let mut state = build_state(
                &catalog,
                vec![
                    fixture_card(CREATURE_A, OWNER, OWNER, Zone::Library),
                    fixture_card(CREATURE_B, OWNER, OWNER, Zone::Library),
                    fixture_card(CREATURE_C, OWNER, OWNER, Zone::Battlefield),
                ],
            );
            let existing = state.objects_in(OWNER, Zone::Library).to_vec();
            let target_id = state.objects_in(OWNER, Zone::Battlefield)[0];
            let target_ref = state.card(target_id).unwrap().reference();
            let entry = make_entry(OWNER, None, vec![Target::Object { object: target_ref }]);

            let progress = execute_move_to_owner_library(
                &mut state,
                &catalog,
                &entry,
                0,
                LibraryPosition::FromTop(2),
                None,
            )
            .unwrap();
            assert!(matches!(
                progress,
                EffectProgress::Complete(InstructionOutcome::Applied)
            ));
            let lib = state.objects_in(OWNER, Zone::Library);
            assert_eq!(lib, &[existing[0], target_id, existing[1]]);
        }
    }

    #[test]
    fn move_to_owner_library_routes_to_owner_not_controller_and_bumps_incarnation() {
        let catalog = build_catalog(vec![Operation::MoveToOwnerLibrary {
            target: 0,
            position: LibraryPosition::Top,
        }]);
        let mut state = build_state(
            &catalog,
            vec![FixtureCard {
                definition: CREATURE_A.into(),
                owner: OWNER,
                controller: CONTROLLER,
                zone: Zone::Battlefield,
                tapped: true,
                commander: false,
            }],
        );
        let target_id = state.objects_in(CONTROLLER, Zone::Battlefield)[0];
        let before_ref = state.card(target_id).unwrap().reference();
        let entry = make_entry(
            CONTROLLER,
            None,
            vec![Target::Object { object: before_ref }],
        );

        let progress = execute_move_to_owner_library(
            &mut state,
            &catalog,
            &entry,
            0,
            LibraryPosition::Top,
            None,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.objects_in(OWNER, Zone::Library), &[target_id]);
        assert!(state.objects_in(CONTROLLER, Zone::Library).is_empty());

        let moved = state.card(target_id).unwrap();
        assert_eq!(moved.zone, Zone::Library);
        assert_eq!(moved.owner, OWNER);
        assert!(!moved.tapped);
        assert_eq!(moved.reference().incarnation, before_ref.incarnation + 1);
        assert!(state.object(before_ref).is_err());
    }

    #[test]
    fn move_to_owner_library_bottom_routes_to_owner_not_controller_and_rejects_player_target() {
        let catalog = build_catalog(vec![Operation::MoveToOwnerLibrary {
            target: 0,
            position: LibraryPosition::Bottom,
        }]);
        let mut state = build_state(
            &catalog,
            vec![
                fixture_card(CREATURE_B, OWNER, OWNER, Zone::Library),
                FixtureCard {
                    definition: CREATURE_A.into(),
                    owner: OWNER,
                    controller: CONTROLLER,
                    zone: Zone::Battlefield,
                    tapped: true,
                    commander: false,
                },
            ],
        );
        let existing_owner_lib = state.objects_in(OWNER, Zone::Library).to_vec();
        let target_id = state.objects_in(CONTROLLER, Zone::Battlefield)[0];
        let before_ref = state.card(target_id).unwrap().reference();
        let entry = make_entry(
            CONTROLLER,
            None,
            vec![Target::Object { object: before_ref }],
        );

        let progress = execute_move_to_owner_library(
            &mut state,
            &catalog,
            &entry,
            0,
            LibraryPosition::Bottom,
            None,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(
            state.objects_in(OWNER, Zone::Library),
            &[target_id, existing_owner_lib[0]]
        );
        assert!(state.objects_in(CONTROLLER, Zone::Library).is_empty());

        let moved = state.card(target_id).unwrap();
        assert_eq!(moved.zone, Zone::Library);
        assert_eq!(moved.owner, OWNER);
        assert!(!moved.tapped);
        assert_eq!(moved.reference().incarnation, before_ref.incarnation + 1);
        assert!(state.object(before_ref).is_err());

        // Player target must be rejected without mutating libraries.
        let player_entry = make_entry(
            CONTROLLER,
            None,
            vec![Target::Player { seat: CONTROLLER }],
        );
        let err = execute_move_to_owner_library(
            &mut state,
            &catalog,
            &player_entry,
            0,
            LibraryPosition::Bottom,
            None,
        )
        .expect_err("player target must be rejected");
        assert!(err.detail.contains("object target"));
        assert_eq!(state.objects_in(OWNER, Zone::Library).len(), 2);
        assert!(state.objects_in(CONTROLLER, Zone::Library).is_empty());
    }

    #[test]
    fn move_to_owner_library_stale_incarnation_is_noop() {
        let catalog = build_catalog(vec![Operation::MoveToOwnerLibrary {
            target: 0,
            position: LibraryPosition::Top,
        }]);
        let mut state = build_state(
            &catalog,
            vec![fixture_card(CREATURE_A, OWNER, OWNER, Zone::Battlefield)],
        );
        let target_id = state.objects_in(OWNER, Zone::Battlefield)[0];
        let stale_ref = state.card(target_id).unwrap().reference();
        // Move the object so its incarnation increments; old reference is now stale (CR 400.7).
        state
            .move_object(stale_ref, Zone::Graveyard, Some(OWNER))
            .unwrap();
        let entry = make_entry(OWNER, None, vec![Target::Object { object: stale_ref }]);

        let progress = execute_move_to_owner_library(
            &mut state,
            &catalog,
            &entry,
            0,
            LibraryPosition::Top,
            None,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(state.objects_in(OWNER, Zone::Library).is_empty());
        assert_eq!(state.objects_in(OWNER, Zone::Graveyard), &[target_id]);
    }

    #[test]
    fn move_source_to_owner_zone_routes_to_owner_hand_and_library() {
        let catalog = build_catalog(vec![Operation::MoveToOwnerLibrary {
            target: 0,
            position: LibraryPosition::Top,
        }]);

        // Hand
        {
            let mut state = build_state(
                &catalog,
                vec![fixture_card(CREATURE_A, OWNER, CONTROLLER, Zone::Battlefield)],
            );
            let source_id = state.objects_in(CONTROLLER, Zone::Battlefield)[0];
            let source_ref = state.card(source_id).unwrap().reference();
            let entry = make_entry(CONTROLLER, Some(source_ref), vec![]);

            let progress = execute_move_source_to_owner_zone(
                &mut state,
                &catalog,
                &entry,
                Zone::Hand,
                None,
                None,
            )
            .unwrap();
            assert!(matches!(
                progress,
                EffectProgress::Complete(InstructionOutcome::Applied)
            ));
            assert_eq!(state.objects_in(OWNER, Zone::Hand), &[source_id]);
            assert!(state.objects_in(CONTROLLER, Zone::Hand).is_empty());
            assert_eq!(
                state.card(source_id).unwrap().reference().incarnation,
                source_ref.incarnation + 1
            );
        }

        // Library bottom
        {
            let mut state = build_state(
                &catalog,
                vec![
                    fixture_card(CREATURE_B, OWNER, OWNER, Zone::Library),
                    fixture_card(CREATURE_A, OWNER, CONTROLLER, Zone::Battlefield),
                ],
            );
            let existing = state.objects_in(OWNER, Zone::Library).to_vec();
            let source_id = state.objects_in(CONTROLLER, Zone::Battlefield)[0];
            let source_ref = state.card(source_id).unwrap().reference();
            let entry = make_entry(CONTROLLER, Some(source_ref), vec![]);

            let progress = execute_move_source_to_owner_zone(
                &mut state,
                &catalog,
                &entry,
                Zone::Library,
                Some(LibraryPosition::Bottom),
                None,
            )
            .unwrap();
            assert!(matches!(
                progress,
                EffectProgress::Complete(InstructionOutcome::Applied)
            ));
            let lib = state.objects_in(OWNER, Zone::Library);
            assert_eq!(lib, &[source_id, existing[0]]);
            assert!(state.objects_in(CONTROLLER, Zone::Library).is_empty());
        }

        // Exile
        {
            let mut state = build_state(
                &catalog,
                vec![fixture_card(CREATURE_A, OWNER, CONTROLLER, Zone::Battlefield)],
            );
            let source_id = state.objects_in(CONTROLLER, Zone::Battlefield)[0];
            let source_ref = state.card(source_id).unwrap().reference();
            let entry = make_entry(CONTROLLER, Some(source_ref), vec![]);

            let progress = execute_move_source_to_owner_zone(
                &mut state,
                &catalog,
                &entry,
                Zone::Exile,
                None,
                None,
            )
            .unwrap();
            assert!(matches!(
                progress,
                EffectProgress::Complete(InstructionOutcome::Applied)
            ));
            assert_eq!(state.objects_in(OWNER, Zone::Exile), &[source_id]);
            assert!(state.objects_in(CONTROLLER, Zone::Exile).is_empty());
        }
    }

    #[test]
    fn recover_moves_only_the_graveyard_incarnation_observing_an_owned_death() {
        use crate::game::artifacts::{ObjectPredicate, RecipientRef, TriggerEvent, fixture_ability};
        use crate::game::artifacts::instruction_path::InstructionBranch;
        use crate::game::events::death_observers::{DiesObserverFilter, DiesOwnerRelation};

        // Typed form of the captured Grim Harvest CardProgram.
        let recover_card = "231ca538-b277-4c12-979f-57640a0e87f0";
        let mut spell = card_def(
            recover_card,
            "Grim Harvest",
            CardType::Instant,
            vec![Operation::ReturnToHand { target: 0 }],
        );
        spell.colors = vec![ManaColor::Black];
        spell.color_identity = vec![ManaColor::Black];
        spell.mana_cost = Some(ManaCost { generic: 1, colored: [0, 0, 1, 0, 0, 0] });
        spell.abilities[0].targets = vec![TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Creature],
                ..Default::default()
            },
            maximum_mana_value: None,
        }];
        let ability_id = format!("{recover_card}:trigger:front:n2");
        spell.abilities.push(fixture_ability(
            ability_id.clone(),
            AbilityKind::Triggered {
                event: TriggerEvent::DiesObserverFiltered {
                    source: events::SourceRoster::Graveyard,
                    filter: DiesObserverFilter {
                        owner: DiesOwnerRelation::SourceOwner, ..Default::default()
                    },
                    intervening: None,
                },
            },
            Vec::new(),
            vec![Operation::OfferOptionalManaPayment {
                payer: RecipientRef::Controller,
                price: ManaCost { generic: 2, colored: [0, 0, 1, 0, 0, 0] },
                then_body: vec![Operation::MoveSourceToOwnerZone {
                    destination: Zone::Hand, position: None,
                }],
                else_body: vec![Operation::MoveSourceToOwnerZone {
                    destination: Zone::Exile, position: None,
                }],
            }],
        ));
        let creature = card_def(CREATURE_A, "Creature", CardType::Creature, vec![]);
        let mut wrong_owner = spell.clone();
        let AbilityKind::Triggered {
            event: TriggerEvent::DiesObserverFiltered { filter, .. },
        } = &mut wrong_owner.abilities[1].kind
        else {
            unreachable!();
        };
        filter.owner = DiesOwnerRelation::SourceController;
        let rejection = fixture_catalog_v6_with_tokens(vec![wrong_owner, creature.clone()], vec![])
            .err().unwrap();
        assert!(rejection.to_string().contains("unsupported triggered ability form"));

        let mut half_life = spell.abilities[1].clone();
        let [Operation::OfferOptionalManaPayment { then_body, else_body, .. }] =
            half_life.instructions.as_slice() else { unreachable!() };
        half_life.instructions = vec![Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller,
            cost: crate::game::artifacts::instruction::OptionalPaymentCost::PayHalfCurrentLifeRoundedUp,
            mandatory: false,
            then_body: then_body.clone(),
            else_body: else_body.clone(),
        }];
        let catalog = fixture_catalog_v6_with_tokens(vec![spell, creature], vec![]).unwrap();
        assert!(crate::game::effects::admission::admit_ability_body(&catalog, &half_life, None).is_ok());
        let [Operation::OfferOptionalPayment { then_body, else_body, .. }] =
            half_life.instructions.as_mut_slice() else { unreachable!() };
        std::mem::swap(then_body, else_body);
        assert!(crate::game::effects::admission::admit_ability_body(&catalog, &half_life, None).is_err());
        for (branch, destination) in [
            (InstructionBranch::Then, Zone::Hand),
            (InstructionBranch::Else, Zone::Exile),
        ] {
            let mut state = build_state(&catalog, vec![
                fixture_card(recover_card, OWNER, OWNER, Zone::Graveyard),
                fixture_card(CREATURE_A, CONTROLLER, CONTROLLER, Zone::Battlefield),
                fixture_card(CREATURE_A, OWNER, CONTROLLER, Zone::Battlefield),
            ]);
            let source = state.card(state.objects_in(OWNER, Zone::Graveyard)[0]).unwrap().reference();
            for owner in [CONTROLLER, OWNER] {
                let subject = state.battlefield().find(|card| card.owner == owner).unwrap().reference();
                let proposal = ZoneProposal::for_object(&state, subject, Zone::Graveyard, None).unwrap();
                events::move_zone(&mut state, &catalog, proposal).unwrap();
                assert_eq!(events::waiting_triggers_for_source(&state, source).len(),
                    usize::from(owner == OWNER));
            }
            let trigger = events::waiting_triggers_for_source(&state, source).pop().unwrap();
            let mut entry = make_entry(OWNER, Some(source), vec![]);
            entry.object.kind = StackKind::TriggeredAbility;
            entry.object.program.card = recover_card.into();
            entry.object.program.ability = Some(ability_id.clone());
            entry.trigger_context = trigger.context;
            entry.trigger_occurrence = Some(events::TriggerReceiptId {
                id: trigger.id, cause: trigger.cause, discovery: trigger.discovery,
            });
            let path = InstructionPath::flat(0).unwrap().child(branch, 0).unwrap();
            assert!(recover_source(&state, &catalog, &entry, Zone::Library, &path).is_none());
            let result = execute_move_source_to_owner_zone(
                &mut state, &catalog, &entry, destination, None, Some(&path),
            ).unwrap();
            assert!(matches!(result, EffectProgress::Complete(InstructionOutcome::Applied)));
            let moved = state.card(source.id).unwrap();
            assert_eq!(moved.zone, destination);
            let back = ZoneProposal::for_object(&state, moved.reference(), Zone::Graveyard, None).unwrap();
            events::move_zone(&mut state, &catalog, back).unwrap();
            let repeat = execute_move_source_to_owner_zone(
                &mut state, &catalog, &entry, destination, None, Some(&path),
            ).unwrap();
            assert!(matches!(repeat, EffectProgress::Complete(InstructionOutcome::Skipped)));
            assert_eq!(state.card(source.id).unwrap().zone, Zone::Graveyard);
        }
    }

    #[test]
    fn move_source_to_owner_zone_missing_or_moved_source_is_noop() {
        let catalog = build_catalog(vec![Operation::MoveToOwnerLibrary {
            target: 0,
            position: LibraryPosition::Top,
        }]);
        let mut state = build_state(
            &catalog,
            vec![fixture_card(CREATURE_A, OWNER, OWNER, Zone::Battlefield)],
        );

        // Missing source
        let missing_entry = make_entry(OWNER, None, vec![]);
        let progress = execute_move_source_to_owner_zone(
            &mut state,
            &catalog,
            &missing_entry,
            Zone::Hand,
            None,
            None,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));

        // Moved source (CR 400.7 incarnation changed)
        let source_id = state.objects_in(OWNER, Zone::Battlefield)[0];
        let stale_source = state.card(source_id).unwrap().reference();
        state
            .move_object(stale_source, Zone::Graveyard, Some(OWNER))
            .unwrap();
        let moved_entry = make_entry(OWNER, Some(stale_source), vec![]);
        let progress = execute_move_source_to_owner_zone(
            &mut state,
            &catalog,
            &moved_entry,
            Zone::Hand,
            None,
            None,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(state.objects_in(OWNER, Zone::Hand).is_empty());
        assert_eq!(state.objects_in(OWNER, Zone::Graveyard), &[source_id]);
    }

    #[test]
    fn move_source_to_owner_zone_routes_stack_spell_to_owner_exile_and_library() {
        let catalog = build_catalog(vec![Operation::MoveSourceToOwnerZone {
            destination: Zone::Exile,
            position: None,
        }]);

        // Exile
        {
            let mut state = build_state(&catalog, vec![]);
            let source_ref = state
                .insert_card(
                    fixture_card(SPELL, OWNER, CONTROLLER, Zone::Stack),
                    crate::game::state::ObjectKind::Card,
                )
                .unwrap();
            let source_id = source_ref.id;
            let entry = make_entry(CONTROLLER, Some(source_ref), vec![]);

            let progress = execute_move_source_to_owner_zone(
                &mut state,
                &catalog,
                &entry,
                Zone::Exile,
                None,
                None,
            )
            .unwrap();
            assert!(matches!(
                progress,
                EffectProgress::Complete(InstructionOutcome::Applied)
            ));
            assert_eq!(state.objects_in(OWNER, Zone::Exile), &[source_id]);
            assert!(state.objects_in(CONTROLLER, Zone::Exile).is_empty());
            assert_eq!(state.card(source_id).unwrap().zone, Zone::Exile);
            assert_eq!(state.card(source_id).unwrap().owner, OWNER);
            assert_eq!(
                state.card(source_id).unwrap().reference().incarnation,
                source_ref.incarnation + 1
            );
        }

        // Library bottom
        {
            let mut state = build_state(
                &catalog,
                vec![fixture_card(CREATURE_B, OWNER, OWNER, Zone::Library)],
            );
            let existing = state.objects_in(OWNER, Zone::Library).to_vec();
            let source_ref = state
                .insert_card(
                    fixture_card(SPELL, OWNER, CONTROLLER, Zone::Stack),
                    crate::game::state::ObjectKind::Card,
                )
                .unwrap();
            let source_id = source_ref.id;
            let entry = make_entry(CONTROLLER, Some(source_ref), vec![]);

            let progress = execute_move_source_to_owner_zone(
                &mut state,
                &catalog,
                &entry,
                Zone::Library,
                Some(LibraryPosition::Bottom),
                None,
            )
            .unwrap();
            assert!(matches!(
                progress,
                EffectProgress::Complete(InstructionOutcome::Applied)
            ));
            let lib = state.objects_in(OWNER, Zone::Library);
            assert_eq!(lib, &[source_id, existing[0]]);
            assert!(state.objects_in(CONTROLLER, Zone::Library).is_empty());
            assert_eq!(state.card(source_id).unwrap().zone, Zone::Library);
            assert_eq!(state.card(source_id).unwrap().owner, OWNER);
            assert_eq!(
                state.card(source_id).unwrap().reference().incarnation,
                source_ref.incarnation + 1
            );
        }
    }

    #[test]
    fn move_source_to_owner_zone_stack_spell_skips_copy_non_spell_and_stale() {
        let catalog = build_catalog(vec![Operation::MoveSourceToOwnerZone {
            destination: Zone::Exile,
            position: None,
        }]);
        let mut state = build_state(&catalog, vec![]);
        let source_ref = state
            .insert_card(
                fixture_card(SPELL, OWNER, CONTROLLER, Zone::Stack),
                crate::game::state::ObjectKind::Card,
            )
            .unwrap();
        let source_id = source_ref.id;

        // Copy of a spell does not move the underlying card on the stack.
        let mut copy_entry = make_entry(CONTROLLER, Some(source_ref), vec![]);
        copy_entry.is_copy = true;
        let progress = execute_move_source_to_owner_zone(
            &mut state,
            &catalog,
            &copy_entry,
            Zone::Exile,
            None,
            None,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(state.card(source_id).unwrap().zone, Zone::Stack);
        assert_eq!(state.card(source_id).unwrap().controller, CONTROLLER);
        assert!(state.objects_in(OWNER, Zone::Exile).is_empty());

        // Non-spell stack entry does not use the stack-spell source path.
        let mut non_spell = make_entry(CONTROLLER, Some(source_ref), vec![]);
        non_spell.object.kind = StackKind::ActivatedAbility;
        let progress = execute_move_source_to_owner_zone(
            &mut state,
            &catalog,
            &non_spell,
            Zone::Exile,
            None,
            None,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(state.card(source_id).unwrap().zone, Zone::Stack);
        assert_eq!(state.card(source_id).unwrap().controller, CONTROLLER);
        assert!(state.objects_in(OWNER, Zone::Exile).is_empty());

        // Stale incarnation (already left stack) is skipped.
        state
            .move_object(source_ref, Zone::Graveyard, Some(OWNER))
            .unwrap();
        let stale_entry = make_entry(CONTROLLER, Some(source_ref), vec![]);
        let progress = execute_move_source_to_owner_zone(
            &mut state,
            &catalog,
            &stale_entry,
            Zone::Exile,
            None,
            None,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(state.objects_in(OWNER, Zone::Exile).is_empty());
        assert_eq!(state.objects_in(OWNER, Zone::Graveyard), &[source_id]);
    }

    #[test]
    fn end_step_source_shuffle_uses_owner_after_source_departure() {
        use crate::game::artifacts::{TriggerEvent, fixture_ability};
        use crate::game::artifacts::trigger::PlayerRelation;
        use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
        use crate::game::scheduler::{SchedulerEvent, Step};

        let mut creature = card_def(CREATURE_A, "Departing Creature", CardType::Creature, vec![]);
        let ability = format!("{CREATURE_A}:shuffle");
        creature.abilities.push(fixture_ability(
            ability.clone(),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step {
                    step: Step::End, player: StepPlayer::Controller(PlayerRelation::Any),
                    only_first_postcombat_main: false,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            })},
            vec![],
            vec![Operation::MoveSourceToOwnerZone {
                destination: Zone::Library,
                position: Some(LibraryPosition::Shuffle),
            }],
        ));
        let catalog = fixture_catalog_v6_with_tokens(vec![creature], vec![]).unwrap();
        let mut state = build_state(&catalog, vec![
            fixture_card(CREATURE_A, OWNER, CONTROLLER, Zone::Battlefield),
            fixture_card(CREATURE_A, OWNER, OWNER, Zone::Library),
        ]);
        let source = state.battlefield().next().unwrap().reference();
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = CONTROLLER;
        state.scheduler.turn.step = Step::Opening;
        events::emit(&mut state, events::EventKind::Scheduler(SchedulerEvent::TurnBegan {
            active: CONTROLLER, number: 1,
        })).unwrap();
        state.scheduler.turn.step = Step::End;
        state.scheduler.step_occurrence = 1;
        events::publish_step(&mut state, &catalog, 1, CONTROLLER, Step::End).unwrap();
        let trigger = events::waiting_triggers_for_source(&state, source).pop().unwrap();
        let proposal = ZoneProposal::for_object(&state, source, Zone::Graveyard, None).unwrap();
        events::move_zone(&mut state, &catalog, proposal).unwrap();
        let mut entry = make_entry(CONTROLLER, Some(source), Vec::new());
        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.program.card = CREATURE_A.into();
        entry.object.program.ability = Some(ability);
        entry.trigger_context = trigger.context;
        entry.trigger_occurrence = Some(events::TriggerReceiptId {
            id: trigger.id, cause: trigger.cause, discovery: trigger.discovery,
        });
        let result = execute_move_source_to_owner_zone(
            &mut state, &catalog, &entry, Zone::Library, Some(LibraryPosition::Shuffle), None,
        ).unwrap();
        assert!(matches!(result, EffectProgress::Complete(InstructionOutcome::Applied)));
        assert_eq!(state.card(source.id).unwrap().zone, Zone::Graveyard);
        let seats: Vec<_> = events::journal(&state).iter().filter_map(|event| match event.kind {
            events::EventKind::LibraryShuffled { owner } => Some(owner),
            _ => None,
        }).collect();
        assert_eq!(seats, vec![OWNER]);
    }

    #[test]
    fn move_source_to_owner_library_shuffle_inserts_and_shuffles() {
        let catalog = build_catalog(vec![Operation::MoveSourceToOwnerZone {
            destination: Zone::Library,
            position: Some(LibraryPosition::Shuffle),
        }]);
        let mut state = build_state(
            &catalog,
            vec![
                fixture_card(CREATURE_A, OWNER, OWNER, Zone::Library),
                fixture_card(CREATURE_B, OWNER, OWNER, Zone::Library),
                fixture_card(CREATURE_C, OWNER, OWNER, Zone::Library),
            ],
        );
        let source_ref = state
            .insert_card(
                fixture_card(SPELL, OWNER, CONTROLLER, Zone::Stack),
                crate::game::state::ObjectKind::Card,
            )
            .unwrap();
        let source_id = source_ref.id;
        let entry = make_entry(CONTROLLER, Some(source_ref), vec![]);

        let progress = execute_move_source_to_owner_zone(
            &mut state,
            &catalog,
            &entry,
            Zone::Library,
            Some(LibraryPosition::Shuffle),
            None,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(state.objects_in(CONTROLLER, Zone::Stack).is_empty());
        let lib = state.objects_in(OWNER, Zone::Library);
        assert_eq!(lib.len(), 4);
        assert!(lib.contains(&source_id));
        let owner_shuffles = events::events_after(&state, events::EventId(0))
            .iter()
            .filter(|row| {
                matches!(
                    row.kind,
                    events::EventKind::LibraryShuffled { owner } if owner == OWNER
                )
            })
            .count();
        assert_eq!(owner_shuffles, 1);
        assert!(state.objects_in(CONTROLLER, Zone::Library).is_empty());
        assert_eq!(
            state.card(source_id).unwrap().reference().incarnation,
            source_ref.incarnation + 1
        );
    }
}
