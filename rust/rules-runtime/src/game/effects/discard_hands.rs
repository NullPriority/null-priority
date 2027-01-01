//! Whole-hand and random-hand discard wheels (`Operation::DiscardHands`).
//!
//! Both modes resolve `players: RecipientRef` to live seats in APNAP order,
//! snapshot hand memberships, commit all chosen discards as one simultaneous
//! zone-change batch to `Zone::Graveyard` with `discard_actor = actor`, and
//! emit `EventKind::EffectDiscarded` once per affected seat whose committed
//! arrival set is non-empty. Random discard draws from the deterministic
//! native state RNG stream (`"discard-random"`) without exposing stream
//! positions or unchosen hand card identities.

use super::{completed, effect_error, invalid_state, path, pending_effect, EffectProgress};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::{Catalog, Operation, RecipientRef};
use crate::game::events::{
    self, DepartureDemand, DrawMode, DrawProgress, DrawReplacementOutcome, DrawResult,
    DrawWithReplacementResult, EventKind, ZoneContinuation, ZoneOptions, ZoneProgress,
    ZoneProposal, ZoneSelection,
};
use crate::game::scheduler::{self, StackEntry};
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::Error;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

const RANDOM_DISCARD_STREAM: &str = "discard-random";

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DiscardHandsMove {
    stack: StackId,
    path: InstructionPath,
    actor: SeatId,
    order: Vec<SeatId>,
    owners: Vec<SeatId>,
    objects: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    draw_offset: Option<i32>,
    continuation: ZoneContinuation,
}

impl DiscardHandsMove {
    pub(crate) fn actor(&self) -> SeatId {
        self.continuation.choice().actor
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    pub(crate) fn choice(&self) -> &events::ZoneChoice {
        self.continuation.choice()
    }

    pub(crate) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if !entry.targets_checked || entry.id != self.stack || entry.object.controller != self.actor
        {
            return Err(invalid_state(
                "held discard-hands move no longer matches its active stack entry",
            ));
        }
        match path::operation_at(catalog, entry, &self.path)? {
            Operation::DiscardHands { .. } if self.draw_offset.is_none() => {}
            Operation::DiscardHandsThenDraw { draw_offset, .. }
                if self.draw_offset == Some(*draw_offset) => {}
            _ => {
                return Err(invalid_state(
                    "held discard-hands move no longer matches its authored operand",
                ));
            }
        }
        if self.objects.is_empty() || self.owners.len() != self.objects.len() {
            return Err(invalid_state(
                "held discard-hands move has mismatched owners and objects",
            ));
        }
        let (proposals, options, _) = build_batch(state, entry, self.actor, &self.objects)?;
        if proposals != self.continuation.proposals() || &options != self.continuation.options() {
            return Err(invalid_state(
                "held discard-hands move changed its checked proposals or options",
            ));
        }
        events::validate_zone_continuation(state, catalog, &self.continuation)
            .map_err(|error| effect_error(entry, error))
    }

    pub(crate) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: ZoneSelection,
    ) -> Result<EffectProgress, Error> {
        let progress = events::resume_zone_change(state, catalog, self.continuation, selected)
            .map_err(|error| effect_error(entry, error))?;
        finish_commit(
            state,
            catalog,
            entry,
            self.path,
            self.actor,
            self.order,
            self.owners,
            self.objects,
            self.draw_offset,
            progress,
        )
    }
}

pub(super) fn execute(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    players: &RecipientRef,
    random_count: Option<u8>,
) -> Result<EffectProgress, Error> {
    if !entry.targets_checked {
        return Err(invalid_state(
            "discard hands has not passed resolution preflight",
        ));
    }
    if matches!(random_count, Some(0)) {
        return Err(invalid_state("random discard count must be positive"));
    }
    let actor = entry.object.controller;
    let order = resolve_live_players_apnap(state, catalog, entry, players)?;
    let (owners, objects) = collect_discard_objects(state, entry, &order, random_count)?;
    if objects.is_empty() {
        return Ok(completed(false));
    }
    let (proposals, options, _) = build_batch(state, entry, actor, &objects)?;
    let progress = events::prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    finish_commit(
        state,
        catalog,
        entry,
        path.clone(),
        actor,
        order,
        owners,
        objects,
        None,
        progress,
    )
}

/// Whole-hand discard wheel with per-player count capture and draw offset (CR 701.8).
///
/// Each resolved live player discards their entire hand simultaneously. After
/// committed zone-change arrivals and `EventKind::EffectDiscarded` events are
/// published, each resolved player draws `max(0, committed_discarded + draw_offset)`
/// cards in APNAP order. An empty hand with a positive `draw_offset` (e.g.
/// Heartwarming Redemption) still draws `draw_offset` cards with zero discard events.
pub(super) fn execute_then_draw(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    players: &RecipientRef,
    draw_offset: i32,
) -> Result<EffectProgress, Error> {
    if !entry.targets_checked {
        return Err(invalid_state(
            "discard hands then draw has not passed resolution preflight",
        ));
    }
    let actor = entry.object.controller;
    let order = resolve_live_players_apnap(state, catalog, entry, players)?;
    let (owners, objects) = collect_discard_objects(state, entry, &order, None)?;
    if objects.is_empty() {
        let discarded_counts = BTreeMap::new();
        let drew_any =
            draw_wheel_cards(state, catalog, entry, &order, &discarded_counts, draw_offset)?;
        return Ok(completed(drew_any));
    }
    let (proposals, options, _) = build_batch(state, entry, actor, &objects)?;
    let progress = events::prepare_zone_with_options(state, catalog, proposals, options)
        .map_err(|error| effect_error(entry, error))?;
    finish_commit(
        state,
        catalog,
        entry,
        path.clone(),
        actor,
        order,
        owners,
        objects,
        Some(draw_offset),
        progress,
    )
}

fn draw_wheel_cards(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    order: &[SeatId],
    discarded_counts: &BTreeMap<SeatId, usize>,
    draw_offset: i32,
) -> Result<bool, Error> {
    let cause = super::cause(entry);
    let mut drew_any = false;
    for &seat in order {
        let discarded = discarded_counts.get(&seat).copied().unwrap_or(0);
        let raw_amount = (discarded as i64) + i64::from(draw_offset);
        if raw_amount <= 0 {
            continue;
        }
        let amount = raw_amount.min(i64::from(u32::MAX)) as u32;
        let total = events::effective_draw_amount(state, catalog, seat, amount)
            .map_err(|error| effect_error(entry, error))?;
        for _ in 0..total {
            drew_any = true;
            let progress = events::prepare_draw_one(state, catalog, seat, cause)
                .map_err(|error| effect_error(entry, error))?;
            let draft = match progress {
                DrawProgress::Empty => None,
                DrawProgress::Zone(ZoneProgress::Complete(draft)) => Some(draft),
                DrawProgress::Zone(ZoneProgress::Awaiting(_)) => {
                    return Err(invalid_state(
                        "wheel discard-and-draw encountered a pending draw replacement choice",
                    ));
                }
            };
            match events::commit_draw_one_with_replacements(
                state,
                catalog,
                seat,
                DrawMode::DuringPlay,
                draft,
                cause,
                None,
            )
            .map_err(|error| effect_error(entry, error))?
            {
                DrawWithReplacementResult::Draw(DrawResult::Empty) => {
                    if !state
                        .player(seat)
                        .map_err(|error| effect_error(entry, error))?
                        .attempted_empty_draw
                    {
                        return Err(invalid_state(
                            "empty draw attempt did not record the empty-library loss mark",
                        ));
                    }
                    break;
                }
                DrawWithReplacementResult::Draw(DrawResult::Drawn { event, arrival, .. }) => {
                    let valid_observer = matches!(
                        events::event_at(state, event).map(|row| &row.kind),
                        Some(EventKind::CardDrawn { seat: actual, .. }) if *actual == seat
                    ) && events::drawn_card_matches(state, seat, arrival.object, event);
                    if !valid_observer {
                        return Err(invalid_state(
                            "committed wheel draw failed to publish its draw-count observer event",
                        ));
                    }
                }
                DrawWithReplacementResult::Draw(DrawResult::Replaced { .. }) => {}
                DrawWithReplacementResult::Replaced(DrawReplacementOutcome::WonEmptyLibrary {
                    ..
                }) => {
                    break;
                }
                DrawWithReplacementResult::Replaced(DrawReplacementOutcome::Dredged { .. }) => {
                    return Err(invalid_state(
                        "unexpected dredge replacement without a selected dredge source",
                    ));
                }
            }
        }
    }
    Ok(drew_any)
}

fn resolve_live_players_apnap(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    players: &RecipientRef,
) -> Result<Vec<SeatId>, Error> {
    let bound: BTreeSet<SeatId> = super::batch::Binding::new(state, catalog, entry)
        .bind_players(players, "discard hands requires player recipients")?
        .into_iter()
        .collect();
    Ok(scheduler::apnap_order(state)
        .into_iter()
        .filter(|seat| bound.contains(seat))
        .collect())
}

fn collect_discard_objects(
    state: &mut State,
    entry: &StackEntry,
    order: &[SeatId],
    random_count: Option<u8>,
) -> Result<(Vec<SeatId>, Vec<ObjectRef>), Error> {
    let mut owners = Vec::new();
    let mut objects = Vec::new();
    for &seat in order {
        let mut hand = state
            .hand_objects(seat)
            .map_err(|error| effect_error(entry, error))?;
        if hand.is_empty() {
            continue;
        }
        if let Some(count) = random_count {
            hand.sort_unstable();
            let take = usize::from(count).min(hand.len());
            if take < hand.len() {
                for index in 0..take {
                    let remaining = (hand.len() - index) as u64;
                    let offset = state
                        .random_below(Some(RANDOM_DISCARD_STREAM), remaining)
                        .map_err(|error| effect_error(entry, error))?
                        as usize;
                    hand.swap(index, index + offset);
                }
                hand.truncate(take);
            }
        }
        for object in hand {
            owners.push(seat);
            objects.push(object);
        }
    }
    Ok((owners, objects))
}

fn build_batch(
    state: &State,
    entry: &StackEntry,
    actor: SeatId,
    objects: &[ObjectRef],
) -> Result<(Vec<ZoneProposal>, ZoneOptions, BTreeMap<ObjectRef, DepartureDemand>), Error> {
    let mut proposals = Vec::with_capacity(objects.len());
    let mut demands = BTreeMap::new();
    for &object in objects {
        let proposal = ZoneProposal::for_object(state, object, Zone::Graveyard, None)
            .map_err(|error| effect_error(entry, error))?
            .with_discard_actor(actor)
            .map_err(|error| effect_error(entry, error))?;
        proposals.push(proposal);
        demands.insert(object, DepartureDemand::default());
    }
    let options = ZoneOptions {
        cause: super::cause(entry),
        ..ZoneOptions::default()
    };
    Ok((proposals, options, demands))
}

#[allow(clippy::too_many_arguments)]
fn finish_commit(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
    actor: SeatId,
    order: Vec<SeatId>,
    owners: Vec<SeatId>,
    objects: Vec<ObjectRef>,
    draw_offset: Option<i32>,
    progress: ZoneProgress,
) -> Result<EffectProgress, Error> {
    let draft = match progress {
        ZoneProgress::Complete(draft) => draft,
        ZoneProgress::Awaiting(continuation) => {
            return Ok(pending_effect(
                entry,
                super::PendingInstruction::DiscardHandsMove {
                    request: DiscardHandsMove {
                        stack: entry.id,
                        path,
                        actor,
                        order,
                        owners,
                        objects,
                        draw_offset,
                        continuation,
                    },
                },
            ));
        }
    };
    let demands = objects
        .iter()
        .map(|&object| (object, DepartureDemand::default()))
        .collect();
    let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, demands)
        .map_err(|error| effect_error(entry, error))?;
    if arrivals.len() != owners.len() {
        return Err(invalid_state(
            "discard hands commit returned a mismatched arrival count",
        ));
    }
    let mut discarded_counts = BTreeMap::new();
    for &seat in &order {
        let seat_arrivals: Vec<_> = arrivals
            .iter()
            .zip(&owners)
            .filter(|(_, owner)| **owner == seat)
            .map(|(arrival, _)| arrival.clone())
            .collect();
        if !seat_arrivals.is_empty() {
            discarded_counts.insert(seat, seat_arrivals.len());
            events::publish_effect_discard(
                state,
                catalog,
                actor,
                seat,
                &seat_arrivals,
                super::cause(entry),
            )
            .map_err(|error| effect_error(entry, error))?;
        }
    }
    if let Some(offset) = draw_offset {
        draw_wheel_cards(state, catalog, entry, &order, &discarded_counts, offset)?;
    }
    Ok(completed(true))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor,
        ManaCost, fixture_catalog_v6_with_tokens, fixture_catalog_with_tokens,
    };
    use crate::game::effects::InstructionOutcome;
    use crate::game::events::EventKind;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, Snapshot};

    fn test_card_def(card_id: &str, name: &str) -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: card_id.into(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![ManaColor::Black],
            color_identity: vec![ManaColor::Black],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 1, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{card_id}:spell"),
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

    fn test_entry(card_id: &str, controller: SeatId) -> StackEntry {
        StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            previous_effect_result: None,
            action_announcement: None,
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
                source: None,
                program: ProgramRef {
                    card: card_id.into(),
                    ability: Some(format!("{card_id}:spell")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    fn build_state(
        seed: u64,
        player_count: usize,
        hands: &[(SeatId, usize)],
    ) -> (Catalog, State, String) {
        let card_id = "20000000-0000-0000-0000-000000000050";
        let catalog =
            fixture_catalog_with_tokens(vec![test_card_def(card_id, "Hand Card")], vec![]).unwrap();
        let players = (0..player_count)
            .map(|i| FixturePlayer {
                label: format!("P{i}"),
                life: 40,
            })
            .collect();
        let mut cards = Vec::new();
        for &(owner, count) in hands {
            for _ in 0..count {
                cards.push(FixtureCard {
                    definition: card_id.into(),
                    owner,
                    controller: owner,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                });
            }
        }
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "discard-hands-test".into(),
                seed,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players,
                cards,
            },
        )
        .unwrap();
        (catalog, state, card_id.into())
    }

    fn effect_discard_events(state: &State) -> Vec<(SeatId, SeatId, usize)> {
        events::journal(state)
            .iter()
            .filter_map(|event| match &event.kind {
                EventKind::EffectDiscarded {
                    actor,
                    owner,
                    members,
                } => Some((*actor, *owner, members.len())),
                _ => None,
            })
            .collect()
    }

    #[test]
    fn whole_hand_wheel_discards_all_nonempty_hands_and_emits_per_seat() {
        let (catalog, mut state, card_id) = build_state(
            7,
            3,
            &[(SeatId(0), 2), (SeatId(1), 0), (SeatId(2), 3)],
        );
        let entry = test_entry(&card_id, SeatId(0));
        let path = InstructionPath::flat(0).unwrap();

        let progress = execute(
            &mut state,
            &catalog,
            &entry,
            &path,
            &RecipientRef::AllPlayers,
            None,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 0);
        assert_eq!(state.objects_in(SeatId(1), Zone::Hand).len(), 0);
        assert_eq!(state.objects_in(SeatId(2), Zone::Hand).len(), 0);
        assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 2);
        assert_eq!(state.objects_in(SeatId(1), Zone::Graveyard).len(), 0);
        assert_eq!(state.objects_in(SeatId(2), Zone::Graveyard).len(), 3);
        assert_eq!(
            effect_discard_events(&state),
            vec![(SeatId(0), SeatId(0), 2), (SeatId(0), SeatId(2), 3)]
        );
    }

    #[test]
    fn random_discard_is_reproducible_across_snapshot_reopen() {
        let (catalog, mut state_a, card_id) = build_state(42, 2, &[(SeatId(0), 5)]);
        let entry = test_entry(&card_id, SeatId(1));
        let path = InstructionPath::flat(0).unwrap();

        // Advance RNG once, then snapshot and reopen so both runs share the exact RNG position.
        let _ = state_a.random_below(Some(RANDOM_DISCARD_STREAM), 10).unwrap();
        let before_pos = state_a.rng_position(Some(RANDOM_DISCARD_STREAM));
        let checkpoint = serde_json::to_vec(&state_a.snapshot(catalog.fingerprint())).unwrap();
        let mut state_b = serde_json::from_slice::<Snapshot>(&checkpoint)
            .unwrap()
            .restore(&catalog)
            .unwrap();
        assert_eq!(state_b.rng_position(Some(RANDOM_DISCARD_STREAM)), before_pos);

        let progress_a = execute(
            &mut state_a,
            &catalog,
            &entry,
            &path,
            &RecipientRef::AllPlayers,
            Some(2),
        )
        .unwrap();
        let progress_b = execute(
            &mut state_b,
            &catalog,
            &entry,
            &path,
            &RecipientRef::AllPlayers,
            Some(2),
        )
        .unwrap();

        assert!(matches!(
            progress_a,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(matches!(
            progress_b,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state_a.objects_in(SeatId(0), Zone::Hand).len(), 3);
        assert_eq!(state_a.objects_in(SeatId(0), Zone::Graveyard).len(), 2);
        assert_eq!(
            state_a.objects_in(SeatId(0), Zone::Graveyard),
            state_b.objects_in(SeatId(0), Zone::Graveyard)
        );
        assert_eq!(
            state_a.objects_in(SeatId(0), Zone::Hand),
            state_b.objects_in(SeatId(0), Zone::Hand)
        );
        assert!(state_a.rng_position(Some(RANDOM_DISCARD_STREAM)) > before_pos);
        assert_eq!(
            state_a.rng_position(Some(RANDOM_DISCARD_STREAM)),
            state_b.rng_position(Some(RANDOM_DISCARD_STREAM))
        );
        assert_eq!(
            effect_discard_events(&state_a),
            vec![(SeatId(1), SeatId(0), 2)]
        );
        assert_eq!(
            effect_discard_events(&state_b),
            vec![(SeatId(1), SeatId(0), 2)]
        );
    }

    #[test]
    fn random_discard_exceeding_hand_size_discards_whole_hand_without_rng_draw() {
        let (catalog, mut state, card_id) = build_state(9, 2, &[(SeatId(0), 2)]);
        let entry = test_entry(&card_id, SeatId(0));
        let path = InstructionPath::flat(0).unwrap();
        let before_pos = state.rng_position(Some(RANDOM_DISCARD_STREAM));

        let progress = execute(
            &mut state,
            &catalog,
            &entry,
            &path,
            &RecipientRef::Controller,
            Some(4),
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 0);
        assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 2);
        assert_eq!(state.rng_position(Some(RANDOM_DISCARD_STREAM)), before_pos);
        assert_eq!(
            effect_discard_events(&state),
            vec![(SeatId(0), SeatId(0), 2)]
        );
    }

    #[test]
    fn empty_hands_are_noop_with_no_discard_events() {
        let (catalog, mut state, card_id) = build_state(11, 2, &[(SeatId(0), 0), (SeatId(1), 0)]);
        let entry = test_entry(&card_id, SeatId(0));
        let path = InstructionPath::flat(0).unwrap();

        let whole = execute(
            &mut state,
            &catalog,
            &entry,
            &path,
            &RecipientRef::AllPlayers,
            None,
        )
        .unwrap();
        let random = execute(
            &mut state,
            &catalog,
            &entry,
            &path,
            &RecipientRef::AllPlayers,
            Some(2),
        )
        .unwrap();
        assert!(matches!(
            whole,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(matches!(
            random,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(effect_discard_events(&state).is_empty());
    }

    #[test]
    fn eliminated_player_is_skipped() {
        let (catalog, mut state, card_id) = build_state(
            13,
            3,
            &[(SeatId(0), 1), (SeatId(1), 2), (SeatId(2), 1)],
        );
        state.eliminate_many(&[SeatId(1)]).unwrap();
        let entry = test_entry(&card_id, SeatId(0));
        let path = InstructionPath::flat(0).unwrap();

        let progress = execute(
            &mut state,
            &catalog,
            &entry,
            &path,
            &RecipientRef::AllPlayers,
            None,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 1);
        assert_eq!(state.objects_in(SeatId(1), Zone::Graveyard).len(), 0);
        assert_eq!(state.objects_in(SeatId(2), Zone::Graveyard).len(), 1);
        assert_eq!(
            effect_discard_events(&state),
            vec![(SeatId(0), SeatId(0), 1), (SeatId(0), SeatId(2), 1)]
        );
    }

    fn build_wheel_state(
        seed: u64,
        player_count: usize,
        hands: &[(SeatId, usize)],
        libraries: &[(SeatId, usize)],
    ) -> (Catalog, State, String) {
        let card_id = "20000000-0000-0000-0000-000000000050";
        let catalog =
            fixture_catalog_v6_with_tokens(vec![test_card_def(card_id, "Wheel Card")], vec![])
                .unwrap();
        let players = (0..player_count)
            .map(|i| FixturePlayer {
                label: format!("P{i}"),
                life: 40,
            })
            .collect();
        let mut cards = Vec::new();
        for &(owner, count) in hands {
            for _ in 0..count {
                cards.push(FixtureCard {
                    definition: card_id.into(),
                    owner,
                    controller: owner,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                });
            }
        }
        for &(owner, count) in libraries {
            for _ in 0..count {
                cards.push(FixtureCard {
                    definition: card_id.into(),
                    owner,
                    controller: owner,
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                });
            }
        }
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "discard-hands-wheel-test".into(),
                seed,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players,
                cards,
            },
        )
        .unwrap();
        (catalog, state, card_id.into())
    }

    fn card_drawn_counts(state: &State) -> BTreeMap<SeatId, usize> {
        let mut counts = BTreeMap::new();
        for event in events::journal(state) {
            if let EventKind::CardDrawn { seat, .. } = event.kind {
                *counts.entry(seat).or_insert(0) += 1;
            }
        }
        counts
    }

    #[test]
    fn wheel_all_players_captures_per_player_discard_count() {
        let (catalog, mut state, card_id) = build_wheel_state(
            21,
            3,
            &[(SeatId(0), 2), (SeatId(1), 0), (SeatId(2), 3)],
            &[(SeatId(0), 5), (SeatId(1), 5), (SeatId(2), 5)],
        );
        let entry = test_entry(&card_id, SeatId(0));
        let path = InstructionPath::flat(0).unwrap();

        let progress = execute_then_draw(
            &mut state,
            &catalog,
            &entry,
            &path,
            &RecipientRef::AllPlayers,
            0,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 2);
        assert_eq!(state.objects_in(SeatId(1), Zone::Graveyard).len(), 0);
        assert_eq!(state.objects_in(SeatId(2), Zone::Graveyard).len(), 3);
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 2);
        assert_eq!(state.objects_in(SeatId(1), Zone::Hand).len(), 0);
        assert_eq!(state.objects_in(SeatId(2), Zone::Hand).len(), 3);
        assert_eq!(
            effect_discard_events(&state),
            vec![(SeatId(0), SeatId(0), 2), (SeatId(0), SeatId(2), 3)]
        );
        let drawn = card_drawn_counts(&state);
        assert_eq!(drawn.get(&SeatId(0)).copied(), Some(2));
        assert_eq!(drawn.get(&SeatId(1)).copied(), None);
        assert_eq!(drawn.get(&SeatId(2)).copied(), Some(3));
    }

    #[test]
    fn wheel_empty_hand_with_positive_offset_still_draws() {
        let (catalog, mut state, card_id) =
            build_wheel_state(23, 2, &[(SeatId(0), 0)], &[(SeatId(0), 3)]);
        let entry = test_entry(&card_id, SeatId(0));
        let path = InstructionPath::flat(0).unwrap();

        let progress = execute_then_draw(
            &mut state,
            &catalog,
            &entry,
            &path,
            &RecipientRef::Controller,
            1,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 0);
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 1);
        assert!(effect_discard_events(&state).is_empty());
        assert_eq!(card_drawn_counts(&state).get(&SeatId(0)).copied(), Some(1));
    }

    #[test]
    fn wheel_empty_hand_with_zero_offset_is_skipped() {
        let (catalog, mut state, card_id) =
            build_wheel_state(25, 2, &[(SeatId(0), 0)], &[(SeatId(0), 3)]);
        let entry = test_entry(&card_id, SeatId(0));
        let path = InstructionPath::flat(0).unwrap();

        let progress = execute_then_draw(
            &mut state,
            &catalog,
            &entry,
            &path,
            &RecipientRef::Controller,
            0,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(effect_discard_events(&state).is_empty());
        assert!(card_drawn_counts(&state).is_empty());
    }

    #[test]
    fn wheel_nonempty_hand_with_offset_one_draws_count_plus_one() {
        let (catalog, mut state, card_id) =
            build_wheel_state(27, 2, &[(SeatId(0), 2)], &[(SeatId(0), 5)]);
        let entry = test_entry(&card_id, SeatId(0));
        let path = InstructionPath::flat(0).unwrap();

        let progress = execute_then_draw(
            &mut state,
            &catalog,
            &entry,
            &path,
            &RecipientRef::Controller,
            1,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.objects_in(SeatId(0), Zone::Graveyard).len(), 2);
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 3);
        assert_eq!(
            effect_discard_events(&state),
            vec![(SeatId(0), SeatId(0), 2)]
        );
        assert_eq!(card_drawn_counts(&state).get(&SeatId(0)).copied(), Some(3));
    }
}
