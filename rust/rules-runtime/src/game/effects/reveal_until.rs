//! Execute `LibraryInstruction::RevealUntil` by revealing cards from the top of
//! the controller's library until `stop_count` cards match `predicate_groups`
//! (or the library runs out), publishing the full public reveal receipt,
//! moving selected cards (`Matching` or `AllRevealed`) to their destination,
//! and routing the remaining revealed cards to graveyard or library bottom.

use super::library::{self, LibraryProgress, LibraryRequest};
use super::{bindings, cause, effect_error, invalid_state};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::library::{
    LibraryInstruction, RemainderOrder, RevealUntilSelectedDestination, RevealUntilSelection,
};
use crate::game::artifacts::quantity::AmountExpr;
use crate::game::artifacts::{Catalog, ObjectPredicate};
use crate::game::events::{self, ZoneOptions, ZoneProgress, ZoneProposal};
use crate::game::layers::{self, predicates::MatchContext};
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceValue, Error, ErrorCode, Selection, Target};
use std::collections::BTreeSet;

pub(crate) const REVEAL_UNTIL_BOTTOM: &str = "reveal_until_bottom";
pub(crate) const REVEAL_UNTIL_GRAVEYARD: &str = "reveal_until_graveyard";

fn matches_predicate_groups(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    owner: SeatId,
    reference: ObjectRef,
    predicate_groups: &[Vec<ObjectPredicate>],
) -> Result<bool, Error> {
    let card = state
        .object(reference)
        .map_err(|error| effect_error(entry, error))?;
    let Some(facts) = layers::current_characteristics(state, catalog, reference)
        .map_err(|error| effect_error(entry, error))?
    else {
        return Ok(false);
    };
    let context = MatchContext {
        controller: owner,
        source: bindings::live_battlefield_source(state, entry),
    };
    Ok(predicate_groups.iter().any(|group| {
        group.iter().any(|predicate| {
            layers::predicates::matches_with_state(
                state, catalog, card, &facts, predicate, context,
            )
        })
    }))
}

fn shuffle_objects(
    state: &mut State,
    entry: &StackEntry,
    stream: &str,
    objects: &mut [ObjectRef],
) -> Result<(), Error> {
    if objects.len() <= 1 {
        return Ok(());
    }
    for i in (1..objects.len()).rev() {
        let upper = u64::try_from(i + 1)
            .map_err(|_| invalid_state("library remainder shuffle range exceeds u64"))?;
        let j = state
            .random_below(Some(stream), upper)
            .map_err(|error| effect_error(entry, error))?;
        let j = usize::try_from(j)
            .map_err(|_| invalid_state("library remainder shuffle index exceeds usize"))?;
        objects.swap(i, j);
    }
    Ok(())
}

fn move_selected_cards(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    owner: SeatId,
    cards: &[ObjectRef],
    selected_destination: RevealUntilSelectedDestination,
    entry_tapped: bool,
    move_cause: Option<events::EventId>,
) -> Result<(), Error> {
    if cards.is_empty() {
        return Ok(());
    }
    let (destination, controller, enters_tapped) = match selected_destination {
        RevealUntilSelectedDestination::Hand => (Zone::Hand, None, Vec::new()),
        RevealUntilSelectedDestination::Battlefield => (
            Zone::Battlefield,
            Some(owner),
            if entry_tapped {
                cards.to_vec()
            } else {
                Vec::new()
            },
        ),
    };
    let proposals = cards
        .iter()
        .map(|&object| {
            ZoneProposal::for_object(state, object, destination, controller)
                .map_err(|error| effect_error(entry, error))
        })
        .collect::<Result<Vec<_>, _>>()?;
    let ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
        state,
        catalog,
        proposals,
        ZoneOptions {
            enters_tapped,
            cause: move_cause,
            ..ZoneOptions::default()
        },
    )
    .map_err(|error| effect_error(entry, error))?
    else {
        return Err(invalid_state(
            "reveal-until selected move encountered an unrepresented destination choice",
        ));
    };
    events::commit_zone_change_with_demands(
        state,
        catalog,
        draft,
        std::collections::BTreeMap::new(),
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(())
}

#[allow(clippy::too_many_arguments)]
pub(super) fn begin(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    instruction: LibraryInstruction,
    predicate_groups: &[Vec<ObjectPredicate>],
    selection: RevealUntilSelection,
    stop_count: u16,
    stop_count_expr: Option<&AmountExpr>,
    selected_destination: RevealUntilSelectedDestination,
    entry_tapped: bool,
    remainder_destination: crate::game::artifacts::private_selection::LibraryRestDestination,
    remainder_order: RemainderOrder,
) -> Result<LibraryProgress, Error> {
    let owner = entry.object.controller;
    if !state
        .player(owner)
        .map_err(|error| effect_error(entry, error))?
        .in_game
    {
        return Err(invalid_state(
            "reveal-until instruction has no active controller",
        ));
    }

    let library = state
        .library_objects(owner)
        .map_err(|error| effect_error(entry, error))?;
    if library.is_empty() {
        return Ok(LibraryProgress::Complete);
    }

    let target_matches = match stop_count_expr {
        Some(expr) => usize::try_from(super::amounts::magnitude(state, catalog, entry, expr)?)
            .unwrap_or(usize::MAX),
        None => usize::from(stop_count),
    };
    if target_matches == 0 {
        return Ok(LibraryProgress::Complete);
    }
    let mut revealed = Vec::new();
    let mut matched = Vec::new();
    let mut unmatched = Vec::new();
    for reference in library {
        revealed.push(reference);
        let is_match =
            matches_predicate_groups(state, catalog, entry, owner, reference, predicate_groups)?;
        if is_match {
            matched.push(reference);
            if matched.len() == target_matches {
                break;
            }
        } else {
            unmatched.push(reference);
        }
    }

    let reveal_event =
        events::publish_selected_library_reveal(state, owner, &revealed, cause(entry))
            .map_err(|error| effect_error(entry, error))?;
    let move_cause = reveal_event.or_else(|| cause(entry));

    let (selected, remainder) = match selection {
        RevealUntilSelection::Matching => (matched, unmatched),
        RevealUntilSelection::AllRevealed => (revealed, Vec::new()),
    };

    move_selected_cards(
        state,
        catalog,
        entry,
        owner,
        &selected,
        selected_destination,
        entry_tapped,
        move_cause,
    )?;

    if remainder.is_empty() {
        return Ok(LibraryProgress::Complete);
    }

    if remainder_order == RemainderOrder::Chosen && remainder.len() > 1 {
        state.begin_scry_knowledge(owner, remainder.len(), &remainder)
            .map_err(|error| effect_error(entry, error))?;
        return Ok(LibraryProgress::Pending(LibraryRequest::reveal_until_order_request(
            entry, owner, path, instruction, remainder,
        )));
    }
    match remainder_destination {
        crate::game::artifacts::private_selection::LibraryRestDestination::Graveyard => {
            library::move_library_cards_with_cause(
                state,
                catalog,
                entry,
                &remainder,
                Zone::Graveyard,
                move_cause,
            )?;
            Ok(LibraryProgress::Complete)
        }
        crate::game::artifacts::private_selection::LibraryRestDestination::Bottom => {
            if remainder.len() == 1 {
                state
                    .finish_scry(owner, 1, &remainder, &[], &remainder)
                    .map_err(|error| effect_error(entry, error))?;
                return Ok(LibraryProgress::Complete);
            }
            match remainder_order {
                RemainderOrder::Random => {
                    let mut bottom = remainder.clone();
                    let stream = format!("library-bottom-order:{}", owner.0);
                    shuffle_objects(state, entry, &stream, &mut bottom)?;
                    state
                        .finish_scry(owner, remainder.len(), &remainder, &[], &bottom)
                        .map_err(|error| effect_error(entry, error))?;
                    Ok(LibraryProgress::Complete)
                }
                RemainderOrder::Chosen => unreachable!("chosen orders handled before movement"),
                RemainderOrder::ControllerChosen =>
                    Err(invalid_state("reveal-until does not take a simultaneous private order")),
            }
        }
    }
}

/// All libraries are read before any movement. Preserve active-player order;
/// unlike mill, this action reveals its exact boundary and is never marked milled.
fn land_prefixes(
    state: &State, catalog: &Catalog, entry: &StackEntry, damaged_player: bool,
) -> Result<Vec<(SeatId, Vec<ObjectRef>)>, Error> {
    let owners: Vec<_> = if damaged_player {
        let events::TriggerContext::Damage { event } = entry.trigger_context else {
            return Err(invalid_state("land prefix lost its damage context"));
        };
        let Some(events::EventKind::Damage {
            target: events::DamageTarget::Player(owner), combat: true, dealt, ..
        }) = events::event_at(state, event).map(|row| &row.kind) else {
            return Err(invalid_state("land prefix lost the damaged player"));
        };
        if *dealt == 0 { return Err(invalid_state("damage was prevented")) }
        state.player(*owner)?.in_game.then_some(*owner).into_iter().collect()
    } else {
        if !matches!(entry.trigger_context, events::TriggerContext::Cast { .. }) {
            return Err(invalid_state("opponent prefixes require a cast"));
        }
        crate::game::scheduler::apnap_order(state).into_iter()
            .filter(|seat| *seat != entry.object.controller).collect()
    };
    let mut result = Vec::new();
    for owner in owners {
        let mut cards = Vec::new();
        let mut remaining = if damaged_player { 4 } else { 1 };
        for reference in state.library_objects(owner)? {
            cards.push(reference);
            let facts = layers::current_characteristics(state, catalog, reference)?
                .ok_or_else(|| invalid_state("missing revealed card characteristics"))?;
            if facts.has_type(crate::game::artifacts::CardType::Land) {
                remaining -= 1;
                if remaining == 0 { break; }
            }
        }
        if !cards.is_empty() { result.push((owner, cards)); }
    }
    Ok(result)
}

pub(super) enum PrefixPlan {
    Order(SeatId, Vec<ObjectRef>),
    Ready(Vec<ZoneProposal>),
}

fn validated_order(expected: &[ObjectRef], choice: &[ObjectRef]) -> Result<(), Error> {
    if expected.len() != choice.len()
        || expected.iter().collect::<BTreeSet<_>>() != choice.iter().collect::<BTreeSet<_>>()
    {
        return Err(invalid_state("accepted graveyard order changed its visible prefix"));
    }
    Ok(())
}

pub(super) fn prefix_plan(
    state: &State, catalog: &Catalog, entry: &StackEntry, damaged_player: bool,
) -> Result<PrefixPlan, Error> {
    let prefixes = land_prefixes(state, catalog, entry, damaged_player)?;
    let mut proposals = Vec::new();
    let mut prior = None;
    for (owner, cards) in prefixes {
        let reveal = events::journal(state).iter().rev().find(|row| {
            row.cause == cause(entry) && matches!(&row.kind,
                events::EventKind::SelectedLibraryRevealed { owner: recorded, contents }
                if *recorded == owner && contents.iter().map(|card| card.object).eq(cards.iter().copied()))
        }).ok_or_else(|| invalid_state("lost a committed public library prefix"))?;
        let order = if cards.len() > 1 {
            let mut accepted = events::journal(state).iter().filter_map(|row| match &row.kind {
                events::EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::EffectObjectsAccepted {
                    actor, stack, path, objects, ..
                }) if *stack == entry.id && *actor == owner && path.root() == entry.instruction
                    && path.children().is_empty() && row.id > reveal.id => Some((row.id,objects)),
                _ => None,
            });
            let Some((id, ordered)) = accepted.next() else {
                return Ok(PrefixPlan::Order(owner, cards));
            };
            if accepted.next().is_some() || prior.is_some_and(|previous| previous >= id) {
                return Err(invalid_state("duplicate or unordered public graveyard reply"));
            }
            prior = Some(id);
            validated_order(&cards, ordered)?;
            ordered.clone()
        } else { cards };
        for object in order.into_iter().rev() {
            proposals.push(ZoneProposal::for_object(state, object, Zone::Graveyard, None)
                .map_err(|error| effect_error(entry, error))?);
        }
    }
    Ok(PrefixPlan::Ready(proposals))
}

pub(super) fn resolve_prefix(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,
    damaged_player: bool, first: bool,
) -> Result<super::EffectProgress, Error> {
    if first {
        for (owner, cards) in land_prefixes(state, catalog, entry, damaged_player)? {
            events::publish_selected_library_reveal(state, owner, &cards, cause(entry))
                .map_err(|error| effect_error(entry, error))?;
        }
    }
    let instruction = LibraryInstruction::RevealThroughLand { damaged_player };
    match prefix_plan(state, catalog, entry, damaged_player)? {
        PrefixPlan::Order(owner, cards) => {
            let request = LibraryRequest::reveal_until_order_request(entry,owner,path.clone(),instruction,cards);
            Ok(super::pending_effect(entry, super::PendingInstruction::Library { request }))
        }
        PrefixPlan::Ready(_) => super::start_zone_change(
            state, catalog, entry, &crate::game::artifacts::Operation::Library { instruction }, None, path,
        ),
    }
}

pub(crate) fn decode_remainder_order(
    slot: &str,
    selection: &Selection,
    expected: &[ObjectRef],
) -> Result<Vec<ObjectRef>, Error> {
    if selection.choices.len() != 1 {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Expected one reveal-until remainder ordering slot",
        ));
    }
    let choice = &selection.choices[0];
    if choice.slot != slot {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Unexpected reveal-until remainder ordering slot",
        ));
    }
    let allowed: BTreeSet<ObjectRef> = expected.iter().copied().collect();
    if allowed.len() != expected.len() {
        return Err(invalid_state(
            "issued reveal-until remainder domain contains duplicates",
        ));
    }
    let mut seen = BTreeSet::new();
    let mut bottom = Vec::with_capacity(choice.values.len());
    for value in &choice.values {
        let ChoiceValue::Target {
            target: Target::Object { object },
        } = value
        else {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Expected an offered revealed library card object",
            ));
        };
        if !allowed.contains(object) || !seen.insert(*object) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Revealed library card was duplicated or outside the remainder ordering domain",
            ));
        }
        bottom.push(*object);
    }
    if seen.len() != allowed.len() {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Reveal-until bottom ordering must include every remaining revealed card",
        ));
    }
    Ok(bottom)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::private_selection::LibraryRestDestination;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationSpec, CardDefinition, CardProvenance, CardType,
        ManaColor, Operation, fixture_catalog_v6_with_tokens,
    };
    use crate::game::events::EventKind;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectId};
    use crate::game::wire::ChoiceInput;

    const SPELL_ID: &str = "70000000-0000-0000-0000-000000000001";
    const BASIC_LAND: &str = "70000000-0000-0000-0000-000000000002";
    const NONBASIC_LAND: &str = "70000000-0000-0000-0000-000000000003";
    const CREATURE: &str = "70000000-0000-0000-0000-000000000004";
    const LEGENDARY_CREATURE: &str = "70000000-0000-0000-0000-000000000005";
    const SORCERY: &str = "70000000-0000-0000-0000-000000000006";

    fn empty_spell_ability(id: &str) -> AbilityDefinition {
        AbilityDefinition {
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
        }
    }

    fn mana_ability(id: &str, color: ManaColor) -> AbilityDefinition {
        AbilityDefinition {
            id: format!("{id}:mana"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec::from_v1(color),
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
        }
    }

    fn card_def(
        id: &str,
        card_types: Vec<CardType>,
        basic: bool,
        legendary: bool,
        abilities: Vec<AbilityDefinition>,
    ) -> CardDefinition {
        let pin = "1".repeat(64);
        let is_creature = card_types.contains(&CardType::Creature);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: id.into(),
            card_types,
            legendary,
            basic,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: vec![],
            color_identity: vec![],
            mana_cost: None,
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

    fn setup(
        instruction: LibraryInstruction,
        library_bottom_to_top: &[&str],
    ) -> (Catalog, State, StackEntry) {
        let (catalog, state, entry, _) = setup_with_announcement(instruction, library_bottom_to_top);
        (catalog, state, entry)
    }

    fn setup_with_announcement(
        instruction: LibraryInstruction,
        library_bottom_to_top: &[&str],
    ) -> (Catalog, State, StackEntry, ObjectRef) {
        use crate::game::artifacts::cost::{AnnouncedXLimit, CostSpec};
        use crate::game::artifacts::quantity::BoundAmountRef;
        let spell_ability = AbilityDefinition {
            id: format!("{SPELL_ID}:spell"),
            kind: AbilityKind::Spell,
            targets: vec![],
            instructions: vec![Operation::Library {
                instruction: instruction.clone(),
            }],
            costs: matches!(&instruction, LibraryInstruction::RevealUntil {
                stop_count_expr: Some(AmountExpr::Captured(BoundAmountRef::AnnouncedX)), ..
            }).then(|| CostSpec {
                x_units: 1,
                x_limit: Some(AnnouncedXLimit::PlayersInGame),
                ..CostSpec::default()
            }),
            modes: vec![],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: vec![],
        };
        let sorcery_ability = AbilityDefinition {
            id: format!("{SORCERY}:spell"),
            kind: AbilityKind::Spell,
            targets: vec![],
            instructions: vec![Operation::GainLife { amount: 1 }],
            costs: None,
            modes: vec![],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: vec![],
        };
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                card_def(SPELL_ID, vec![CardType::Sorcery], false, false, vec![spell_ability]),
                card_def(
                    BASIC_LAND,
                    vec![CardType::Land],
                    true,
                    false,
                    vec![mana_ability(BASIC_LAND, ManaColor::Green)],
                ),
                card_def(
                    NONBASIC_LAND,
                    vec![CardType::Land],
                    false,
                    false,
                    vec![mana_ability(NONBASIC_LAND, ManaColor::Colorless)],
                ),
                card_def(
                    CREATURE,
                    vec![CardType::Creature],
                    false,
                    false,
                    vec![empty_spell_ability(CREATURE)],
                ),
                card_def(
                    LEGENDARY_CREATURE,
                    vec![CardType::Creature],
                    false,
                    true,
                    vec![empty_spell_ability(LEGENDARY_CREATURE)],
                ),
                card_def(
                    SORCERY,
                    vec![CardType::Sorcery],
                    false,
                    false,
                    vec![sorcery_ability],
                ),
            ],
            vec![],
        )
        .unwrap();
        let mut cards = vec![FixtureCard {
            definition: SPELL_ID.into(),
            owner: SeatId(0),
            controller: SeatId(0),
            zone: Zone::Hand,
            tapped: false,
            commander: false,
        }];
        for def in library_bottom_to_top {
            cards.push(FixtureCard {
                definition: (*def).into(),
                owner: SeatId(0),
                controller: SeatId(0),
                zone: Zone::Library,
                tapped: false,
                commander: false,
            });
        }
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-reveal-until".into(),
                seed: 42,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 40,
                    },
                ],
                cards,
            },
        )
        .unwrap();
        let spell_id = state.objects_in(SeatId(0), Zone::Hand)[0];
        let spell_ref = state.card(spell_id).unwrap().reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(SeatId(0)))
            .unwrap();
        let entry = StackEntry {
            id: crate::game::state::StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: vec![],
            triggered_target_groups: vec![],
            triggered_damage_shares: vec![],
            trigger_declaration: None,
            trigger_occurrence: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            object: StackObject {
                controller: SeatId(0),
                kind: StackKind::Spell,
                source: Some(stack_source),
                program: ProgramRef {
                    card: SPELL_ID.into(),
                    ability: Some(format!("{SPELL_ID}:spell")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: vec![],
            reflexive_paid_x: None,
        };
        (catalog, state, entry, spell_ref)
    }

    fn defs_in<'a>(state: &'a State, ids: &[ObjectId]) -> Vec<&'a str> {
        ids.iter()
            .map(|id| state.card(*id).unwrap().definition.as_str())
            .collect()
    }

    fn revealed_defs(state: &State, before: events::EventId) -> Vec<Vec<String>> {
        events::events_after(state, before)
            .iter()
            .filter_map(|event| match &event.kind {
                EventKind::SelectedLibraryRevealed { contents, .. } => Some(
                    contents
                        .iter()
                        .map(|face| face.definition.clone())
                        .collect(),
                ),
                _ => None,
            })
            .collect()
    }

    fn nonland_predicate() -> ObjectPredicate {
        ObjectPredicate {
            zones: vec![Zone::Library],
            types_none: vec![CardType::Land],
            ..ObjectPredicate::default()
        }
    }

    #[test]
    fn land_prefix_order_rejects_foreign_or_duplicate_objects() {
        let (catalog,state,mut entry) = setup(LibraryInstruction::Scry { count: 1 },
            &[BASIC_LAND,CREATURE,NONBASIC_LAND,SORCERY]);
        let visible = state.library_objects(SeatId(0)).unwrap();
        assert!(validated_order(&visible[..2], &[visible[1], visible[0]]).is_ok());
        assert!(validated_order(&visible[..2], &[visible[1], visible[1]]).is_err());
        assert!(validated_order(&visible[..2], &[visible[0], visible[2]]).is_err());
        assert!(validated_order(&visible[..2], &visible[..1]).is_err());
        assert!(land_prefixes(&state,&catalog,&entry,false).is_err());
        entry.object.controller = SeatId(1);
        entry.trigger_context = events::TriggerContext::Cast {
            spell: entry.object.source.unwrap(), caster: SeatId(1),
        };
        assert_eq!(land_prefixes(&state,&catalog,&entry,false).unwrap(),
            vec![(SeatId(0),visible[..2].to_vec())]);
        assert!(land_prefixes(&state,&catalog,&entry,true).is_err());
    }

    #[test]
    fn treasure_hunt_reveals_until_nonland_and_puts_all_revealed_in_hand() {
        let instr = LibraryInstruction::RevealUntil {
            predicate_groups: vec![vec![nonland_predicate()]],
            selection: RevealUntilSelection::AllRevealed,
            stop_count: 1,
            stop_count_expr: None,
            selected_destination: RevealUntilSelectedDestination::Hand,
            entry_tapped: false,
            remainder_destination: LibraryRestDestination::Graveyard,
            remainder_order: RemainderOrder::Chosen,
        };
        // Bottom -> Top: [CREATURE, SORCERY, BASIC_LAND, NONBASIC_LAND]
        let (catalog, mut state, entry) = setup(
            instr.clone(),
            &[CREATURE, SORCERY, BASIC_LAND, NONBASIC_LAND],
        );
        let before = events::tail(&state);
        let progress = library::begin(
            &mut state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            instr,
        )
        .unwrap();
        assert!(matches!(progress, LibraryProgress::Complete));
        assert_eq!(
            revealed_defs(&state, before),
            vec![vec![
                NONBASIC_LAND.to_owned(),
                BASIC_LAND.to_owned(),
                SORCERY.to_owned(),
            ]]
        );
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 3);
        assert_eq!(
            defs_in(&state, state.objects_in(SeatId(0), Zone::Library)),
            vec![CREATURE]
        );
        assert!(state.objects_in(SeatId(0), Zone::Graveyard).is_empty());
    }

    #[test]
    fn treasure_hunt_with_all_lands_puts_entire_library_in_hand() {
        let instr = LibraryInstruction::RevealUntil {
            predicate_groups: vec![vec![nonland_predicate()]],
            selection: RevealUntilSelection::AllRevealed,
            stop_count: 1,
            stop_count_expr: None,
            selected_destination: RevealUntilSelectedDestination::Hand,
            entry_tapped: false,
            remainder_destination: LibraryRestDestination::Graveyard,
            remainder_order: RemainderOrder::Chosen,
        };
        let (catalog, mut state, entry) = setup(instr.clone(), &[BASIC_LAND, NONBASIC_LAND]);
        let before = events::tail(&state);
        let progress = library::begin(
            &mut state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            instr,
        )
        .unwrap();
        assert!(matches!(progress, LibraryProgress::Complete));
        assert_eq!(
            revealed_defs(&state, before),
            vec![vec![NONBASIC_LAND.to_owned(), BASIC_LAND.to_owned()]]
        );
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 2);
        assert!(state.objects_in(SeatId(0), Zone::Library).is_empty());
    }

    #[test]
    fn hermit_druid_puts_basic_land_in_hand_and_rest_in_graveyard() {
        let pred = ObjectPredicate {
            zones: vec![Zone::Library],
            types_any: vec![CardType::Land],
            supertypes_all: vec!["basic".into()],
            ..ObjectPredicate::default()
        };
        let instr = LibraryInstruction::RevealUntil {
            predicate_groups: vec![vec![pred]],
            selection: RevealUntilSelection::Matching,
            stop_count: 1,
            stop_count_expr: None,
            selected_destination: RevealUntilSelectedDestination::Hand,
            entry_tapped: false,
            remainder_destination: LibraryRestDestination::Graveyard,
            remainder_order: RemainderOrder::Chosen,
        };
        // Bottom -> Top: [SORCERY, BASIC_LAND, CREATURE, NONBASIC_LAND]
        let (catalog, mut state, entry) = setup(
            instr.clone(),
            &[SORCERY, BASIC_LAND, CREATURE, NONBASIC_LAND],
        );
        let before = events::tail(&state);
        let progress = library::begin(
            &mut state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            instr,
        )
        .unwrap();
        let LibraryProgress::Pending(request) = progress else {
            panic!("multiple graveyard cards need an owner-selected order");
        };
        let slots = request.slots(&state, &catalog, &entry).unwrap();
        assert_eq!(slots[0].id, REVEAL_UNTIL_GRAVEYARD);
        assert_eq!((slots[0].min, slots[0].max), (2, 2));
        let request: LibraryRequest = serde_json::from_value(serde_json::to_value(request).unwrap()).unwrap();
        let choice = Selection { choices: vec![ChoiceInput {
            slot: REVEAL_UNTIL_GRAVEYARD.into(),
            values: slots[0].options.clone(),
        }] };
        request.resume(&mut state, &catalog, &entry, &choice).unwrap();
        assert_eq!(
            revealed_defs(&state, before),
            vec![vec![
                NONBASIC_LAND.to_owned(),
                CREATURE.to_owned(),
                BASIC_LAND.to_owned(),
            ]]
        );
        assert_eq!(
            defs_in(&state, state.objects_in(SeatId(0), Zone::Hand)),
            vec![BASIC_LAND]
        );
        assert_eq!(
            defs_in(&state, state.objects_in(SeatId(0), Zone::Graveyard)),
            vec![CREATURE, NONBASIC_LAND]
        );
        assert_eq!(
            defs_in(&state, state.objects_in(SeatId(0), Zone::Library)),
            vec![SORCERY]
        );
    }

    #[test]
    fn hermit_druid_with_no_basic_land_mills_entire_library() {
        let pred = ObjectPredicate {
            zones: vec![Zone::Library],
            types_any: vec![CardType::Land],
            supertypes_all: vec!["basic".into()],
            ..ObjectPredicate::default()
        };
        let instr = LibraryInstruction::RevealUntil {
            predicate_groups: vec![vec![pred]],
            selection: RevealUntilSelection::Matching,
            stop_count: 1,
            stop_count_expr: None,
            selected_destination: RevealUntilSelectedDestination::Hand,
            entry_tapped: false,
            remainder_destination: LibraryRestDestination::Graveyard,
            remainder_order: RemainderOrder::Chosen,
        };
        let (catalog, mut state, entry) = setup(instr.clone(), &[NONBASIC_LAND, CREATURE]);
        let before = events::tail(&state);
        let progress = library::begin(
            &mut state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            instr,
        )
        .unwrap();
        let LibraryProgress::Pending(request) = progress else {
            panic!("multiple graveyard cards need an owner-selected order");
        };
        let slots = request.slots(&state, &catalog, &entry).unwrap();
        assert_eq!(slots[0].id, REVEAL_UNTIL_GRAVEYARD);
        assert_eq!((slots[0].min, slots[0].max), (2, 2));
        let request: LibraryRequest = serde_json::from_value(serde_json::to_value(request).unwrap()).unwrap();
        let choice = Selection { choices: vec![ChoiceInput {
            slot: REVEAL_UNTIL_GRAVEYARD.into(),
            values: slots[0].options.clone(),
        }] };
        request.resume(&mut state, &catalog, &entry, &choice).unwrap();
        assert_eq!(
            revealed_defs(&state, before),
            vec![vec![CREATURE.to_owned(), NONBASIC_LAND.to_owned()]]
        );
        assert!(state.objects_in(SeatId(0), Zone::Hand).is_empty());
        assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 2);
        assert!(state.objects_in(SeatId(0), Zone::Library).is_empty());
    }

    #[test]
    fn land_to_battlefield_tapped_shuffles_remainder_to_bottom() {
        let pred = ObjectPredicate {
            zones: vec![Zone::Library],
            types_any: vec![CardType::Land],
            ..ObjectPredicate::default()
        };
        let instr = LibraryInstruction::RevealUntil {
            predicate_groups: vec![vec![pred]],
            selection: RevealUntilSelection::Matching,
            stop_count: 1,
            stop_count_expr: None,
            selected_destination: RevealUntilSelectedDestination::Battlefield,
            entry_tapped: true,
            remainder_destination: LibraryRestDestination::Bottom,
            remainder_order: RemainderOrder::Random,
        };
        // Bottom -> Top: [BASIC_LAND, NONBASIC_LAND, CREATURE, SORCERY]
        let (catalog, mut state, entry) = setup(
            instr.clone(),
            &[BASIC_LAND, NONBASIC_LAND, CREATURE, SORCERY],
        );
        let before = events::tail(&state);
        let progress = library::begin(
            &mut state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            instr,
        )
        .unwrap();
        assert!(matches!(progress, LibraryProgress::Complete));
        assert_eq!(
            revealed_defs(&state, before),
            vec![vec![
                SORCERY.to_owned(),
                CREATURE.to_owned(),
                NONBASIC_LAND.to_owned(),
            ]]
        );
        let bf = state.objects_in(SeatId(0), Zone::Battlefield);
        assert_eq!(defs_in(&state, bf), vec![NONBASIC_LAND]);
        assert!(state.card(bf[0]).unwrap().tapped);
        let lib = defs_in(&state, state.objects_in(SeatId(0), Zone::Library));
        assert_eq!(lib.len(), 3);
        assert_eq!(lib[2], BASIC_LAND);
        assert!(lib[..2].contains(&CREATURE) && lib[..2].contains(&SORCERY));
    }

    #[test]
    fn jalira_skips_legendary_creature_and_enters_untapped() {
        let pred = ObjectPredicate {
            zones: vec![Zone::Library],
            types_any: vec![CardType::Creature],
            supertypes_none: vec!["legendary".into()],
            ..ObjectPredicate::default()
        };
        let instr = LibraryInstruction::RevealUntil {
            predicate_groups: vec![vec![pred]],
            selection: RevealUntilSelection::Matching,
            stop_count: 1,
            stop_count_expr: None,
            selected_destination: RevealUntilSelectedDestination::Battlefield,
            entry_tapped: false,
            remainder_destination: LibraryRestDestination::Bottom,
            remainder_order: RemainderOrder::Random,
        };
        // Bottom -> Top: [BASIC_LAND, CREATURE, SORCERY, LEGENDARY_CREATURE]
        let (catalog, mut state, entry) = setup(
            instr.clone(),
            &[BASIC_LAND, CREATURE, SORCERY, LEGENDARY_CREATURE],
        );
        let progress = library::begin(
            &mut state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            instr,
        )
        .unwrap();
        assert!(matches!(progress, LibraryProgress::Complete));
        let bf = state.objects_in(SeatId(0), Zone::Battlefield);
        assert_eq!(defs_in(&state, bf), vec![CREATURE]);
        assert!(!state.card(bf[0]).unwrap().tapped);
        let lib = defs_in(&state, state.objects_in(SeatId(0), Zone::Library));
        assert_eq!(lib.len(), 3);
        assert_eq!(lib[2], BASIC_LAND);
        assert!(lib[..2].contains(&LEGENDARY_CREATURE) && lib[..2].contains(&SORCERY));
    }

    #[test]
    fn fathom_trawl_stops_at_three_nonlands_and_prompts_chosen_bottom_order() {
        let instr = LibraryInstruction::RevealUntil {
            predicate_groups: vec![vec![nonland_predicate()]],
            selection: RevealUntilSelection::Matching,
            stop_count: 3,
            stop_count_expr: None,
            selected_destination: RevealUntilSelectedDestination::Hand,
            entry_tapped: false,
            remainder_destination: LibraryRestDestination::Bottom,
            remainder_order: RemainderOrder::Chosen,
        };
        // Bottom -> Top: [SORCERY(untouched), CREATURE, BASIC_LAND, SORCERY, NONBASIC_LAND, CREATURE]
        let (catalog, mut state, entry) = setup(
            instr.clone(),
            &[
                SORCERY,
                CREATURE,
                BASIC_LAND,
                SORCERY,
                NONBASIC_LAND,
                CREATURE,
            ],
        );
        let progress = library::begin(
            &mut state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            instr,
        )
        .unwrap();
        let LibraryProgress::Pending(request) = progress else {
            panic!("expected pending chosen bottom ordering for 2 lands");
        };
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 3);
        let slots = request.slots(&state, &catalog, &entry).unwrap();
        assert_eq!(slots.len(), 1);
        assert_eq!(slots[0].id, REVEAL_UNTIL_BOTTOM);
        assert_eq!(slots[0].min, 2);
        assert_eq!(slots[0].max, 2);
        // Reverse order: place the second option on the absolute bottom.
        let mut reversed = slots[0].options.clone();
        reversed.reverse();
        let bottom_first_ref = match reversed[0] {
            ChoiceValue::Target {
                target: Target::Object { object },
            } => object,
            _ => panic!("expected object choice value"),
        };
        let bottom_second_ref = match reversed[1] {
            ChoiceValue::Target {
                target: Target::Object { object },
            } => object,
            _ => panic!("expected object choice value"),
        };
        let selection = Selection {
            choices: vec![ChoiceInput {
                slot: REVEAL_UNTIL_BOTTOM.into(),
                values: reversed,
            }],
        };
        request
            .resume(&mut state, &catalog, &entry, &selection)
            .unwrap();
        let lib = state.objects_in(SeatId(0), Zone::Library);
        assert_eq!(lib.len(), 3);
        assert_eq!(lib[0], bottom_first_ref.id);
        assert_eq!(lib[1], bottom_second_ref.id);
    }

    #[test]
    fn empty_library_completes_without_reveal_event() {
        let instr = LibraryInstruction::RevealUntil {
            predicate_groups: vec![vec![nonland_predicate()]],
            selection: RevealUntilSelection::AllRevealed,
            stop_count: 1,
            stop_count_expr: None,
            selected_destination: RevealUntilSelectedDestination::Hand,
            entry_tapped: false,
            remainder_destination: LibraryRestDestination::Graveyard,
            remainder_order: RemainderOrder::Chosen,
        };
        let (catalog, mut state, entry) = setup(instr.clone(), &[]);
        let before = events::tail(&state);
        let progress = library::begin(
            &mut state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
            instr,
        )
        .unwrap();
        assert!(matches!(progress, LibraryProgress::Complete));
        assert!(revealed_defs(&state, before).is_empty());
        assert!(state.objects_in(SeatId(0), Zone::Hand).is_empty());
    }

    #[test]
    fn validate_rejects_invalid_reveal_until_shapes_and_roundtrips() {
        let valid = LibraryInstruction::RevealUntil {
            predicate_groups: vec![vec![nonland_predicate()]],
            selection: RevealUntilSelection::Matching,
            stop_count: 1,
            stop_count_expr: None,
            selected_destination: RevealUntilSelectedDestination::Battlefield,
            entry_tapped: true,
            remainder_destination: LibraryRestDestination::Bottom,
            remainder_order: RemainderOrder::Random,
        };
        assert!(valid.clone().validate().is_ok());
        assert!(valid.clone().requires_v6());
        assert!(!valid.clone().is_closed());
        let json = serde_json::to_value(&valid).unwrap();
        assert_eq!(
            serde_json::from_value::<LibraryInstruction>(json).unwrap(),
            valid
        );

        assert!(
            LibraryInstruction::RevealUntil {
                predicate_groups: vec![vec![nonland_predicate()]],
                selection: RevealUntilSelection::Matching,
                stop_count: 0,
                stop_count_expr: None,
                selected_destination: RevealUntilSelectedDestination::Hand,
                entry_tapped: false,
                remainder_destination: LibraryRestDestination::Bottom,
                remainder_order: RemainderOrder::Random,
            }
            .validate()
            .is_err()
        );
        assert!(
            LibraryInstruction::RevealUntil {
                predicate_groups: vec![],
                selection: RevealUntilSelection::Matching,
                stop_count: 1,
                stop_count_expr: None,
                selected_destination: RevealUntilSelectedDestination::Hand,
                entry_tapped: false,
                remainder_destination: LibraryRestDestination::Bottom,
                remainder_order: RemainderOrder::Random,
            }
            .validate()
            .is_err()
        );
        assert!(
            LibraryInstruction::RevealUntil {
                predicate_groups: vec![vec![nonland_predicate()]],
                selection: RevealUntilSelection::Matching,
                stop_count: 1,
                stop_count_expr: None,
                selected_destination: RevealUntilSelectedDestination::Hand,
                entry_tapped: true,
                remainder_destination: LibraryRestDestination::Bottom,
                remainder_order: RemainderOrder::Random,
            }
            .validate()
            .is_err()
        );
        assert!(
            LibraryInstruction::RevealUntil {
                predicate_groups: vec![vec![nonland_predicate()]],
                selection: RevealUntilSelection::Matching,
                stop_count: 1,
                stop_count_expr: None,
                selected_destination: RevealUntilSelectedDestination::Hand,
                entry_tapped: false,
                remainder_destination: LibraryRestDestination::Graveyard,
                remainder_order: RemainderOrder::Random,
            }
            .validate()
            .is_err()
        );

        // Dynamic stop_count_expr requires sentinel stop_count == 1.
        let bad_sentinel = LibraryInstruction::RevealUntil {
            predicate_groups: vec![vec![nonland_predicate()]],
            selection: RevealUntilSelection::Matching,
            stop_count: 2,
            stop_count_expr: Some(AmountExpr::Captured(
                crate::game::artifacts::quantity::BoundAmountRef::AnnouncedX,
            )),
            selected_destination: RevealUntilSelectedDestination::Battlefield,
            entry_tapped: true,
            remainder_destination: LibraryRestDestination::Bottom,
            remainder_order: RemainderOrder::Random,
        };
        assert!(bad_sentinel.validate().is_err());
    }

    #[test]
    fn dynamic_announced_x_stop_count_handles_zero_and_positive_matches() {
        use crate::game::artifacts::cost::{
            CostDeclaration, PaidCostReceipt,
        };
        use crate::game::artifacts::quantity::BoundAmountRef;

        let land_pred = ObjectPredicate {
            zones: vec![Zone::Library],
            types_any: vec![CardType::Land],
            ..ObjectPredicate::default()
        };
        let instr = LibraryInstruction::RevealUntil {
            predicate_groups: vec![vec![land_pred]],
            selection: RevealUntilSelection::Matching,
            stop_count: 1,
            stop_count_expr: Some(AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
            selected_destination: RevealUntilSelectedDestination::Battlefield,
            entry_tapped: true,
            remainder_destination: LibraryRestDestination::Bottom,
            remainder_order: RemainderOrder::Random,
        };
        assert!(instr.clone().validate().is_ok());

        let with_x = |x: u32, lib: &[&str]| {
            let (catalog, state, mut entry, announced_source) =
                setup_with_announcement(instr.clone(), lib);
            entry.paid_cost = Some(PaidCostReceipt {
                payer: SeatId(0),
                announced_source,
                ability: format!("{SPELL_ID}:spell"),
                declaration: CostDeclaration {
                    announced_x: Some(x),
                    ..CostDeclaration::default()
                },
                mana_spent: [0, 0, 0, 0, 2, x],
                spent_sources: vec![],
                default_destination: None,
                intrinsic_counter_prohibition: false,
                objects: vec![],
                source_damage: None,
                source_payment: None,
                counter: None,
                activation_price: None,
                granted_play: None,
            });
            (catalog, state, entry)
        };

        // A receipt naming the post-cast incarnation must remain invalid.
        let (catalog, mut state, mut stale) = with_x(1, &[BASIC_LAND]);
        stale.paid_cost.as_mut().unwrap().announced_source = stale.object.source.unwrap();
        let before = events::tail(&state);
        assert!(library::begin(
            &mut state, &catalog, &stale, InstructionPath::flat(0).unwrap(), instr.clone(),
        ).is_err());
        assert_eq!(events::tail(&state), before);

        // X = 0 reveals 0 cards and performs no reveal event.
        let (catalog, mut state, entry) = with_x(0, &[BASIC_LAND, CREATURE]);
        let before = events::tail(&state);
        assert!(matches!(
            library::begin(&mut state, &catalog, &entry, InstructionPath::flat(0).unwrap(), instr.clone()).unwrap(),
            LibraryProgress::Complete
        ));
        assert!(revealed_defs(&state, before).is_empty());
        assert!(state.objects_in(SeatId(0), Zone::Battlefield).is_empty());
        assert_eq!(state.objects_in(SeatId(0), Zone::Library).len(), 2);

        // X = 2 reveals until 2 lands, puts both tapped onto battlefield, shuffles rest to bottom.
        let (catalog, mut state, entry) = with_x(2, &[SORCERY, BASIC_LAND, CREATURE, NONBASIC_LAND]);
        let before = events::tail(&state);
        assert!(matches!(
            library::begin(&mut state, &catalog, &entry, InstructionPath::flat(0).unwrap(), instr).unwrap(),
            LibraryProgress::Complete
        ));
        assert_eq!(
            revealed_defs(&state, before),
            vec![vec![
                NONBASIC_LAND.to_owned(),
                CREATURE.to_owned(),
                BASIC_LAND.to_owned(),
            ]]
        );
        let bf = state.objects_in(SeatId(0), Zone::Battlefield);
        assert_eq!(bf.len(), 2);
        assert!(bf.iter().all(|id| state.card(*id).unwrap().tapped));
        assert_eq!(state.objects_in(SeatId(0), Zone::Library).len(), 2);
    }
}
