//! Reusable CR 310 `Battle — Siege` runtime helpers.
//!
//! ## Scope
//! - Battle / Siege identification predicates aligned with `CardType::Battle` and subtype `"siege"`.
//! - Defense counter tracking (`CounterKind::Defense`) and last-defense-removed detection
//!   (CR 310.4b, CR 310.7, CR 310.11b, CR 704.5v).
//! - Protector assignment validation & mutation delegating to `State::set_battle_protector`
//!   (CR 310.3, CR 310.8a, CR 310.10).
//! - CR 310.11b Siege defeat exile + optional free cast of the transformed back face,
//!   reusing `State::exile_links` (`state/exile_links.rs`) with
//!   `ExileLinkLifetime::LinkedSourceEffect` and committing the exile through the ordinary
//!   `events::prepare_zone_with_options` / `events::commit_zone_change_with_demands` pipeline.
//!
//! ## Wiring notes (standalone module — not yet wired into `effects.rs`)
//! - Declare `pub(crate) mod w9_battle_siege;` in `src/game/effects.rs`.
//! - When `TriggerEvent` / `Operation` expose battle-defeat & cast-transformed-free variants,
//!   route `events::counters::is_last_counter_removed(update, CounterKind::Defense)` into the
//!   Siege defeat trigger and invoke `exile_defeated_siege_for_cast` ->
//!   `resolve_siege_optional_cast_choice`.

#![allow(dead_code)]

use std::collections::BTreeMap;

use super::invalid_state;
use crate::game::artifacts::{CardDefinition, CardType, Catalog, CounterKind};
use crate::game::events::{
    self, CounterAmountUpdate, CounterDirection, CounterReceipt, DepartureDemand, EventId,
    PreparedCounters, ResolvedCounterLeg, ZoneContinuation, ZoneOptions, ZoneProgress,
    ZoneProposal,
};
use crate::game::state::{
    ExileLink, ExileLinkLifetime, FaceState, ObjectRef, SeatId, State, Zone,
};
use crate::game::wire::Error;

/// Canonical subtype string for Siege battles (CR 310.11).
pub(crate) const SIEGE_SUBTYPE: &str = "siege";

/// Committed defense counter transition produced by `apply_defense_counter_change`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct DefenseCounterTransition {
    pub(crate) receipt: Option<CounterReceipt>,
    pub(crate) before: u32,
    pub(crate) after: u32,
    pub(crate) last_defense_removed: bool,
}

/// Authorized plan for the CR 310.11b optional free cast of an exiled Siege's
/// transformed back face.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct SiegeTransformedCastPlan {
    /// Exiled card occurrence bound in `State::exile_links`.
    pub(crate) exiled_object: ObjectRef,
    /// Pre-exile Battle permanent occurrence that originated the link.
    pub(crate) source_battle: ObjectRef,
    /// Committed `ZoneChanged` event that moved the Siege to exile.
    pub(crate) arrival_event: EventId,
    /// Player who controlled the Siege when the defeat trigger resolved (CR 310.11b).
    pub(crate) caster: SeatId,
    /// Always `true` for CR 310.11b: cast the transformed back face.
    pub(crate) cast_transformed_back_face: bool,
    /// Always `true` for CR 310.11b: without paying its mana cost.
    pub(crate) without_paying_mana_cost: bool,
}

/// Outcome of exiling a defeated `Battle — Siege` under CR 310.11b.
#[derive(Clone, Debug)]
pub(crate) enum SiegeDefeatOutcome {
    /// The object is not an eligible live front-face Siege with zero defense counters.
    NotEligible,
    /// The Siege was exiled and linked in `State::exile_links`; its controller may now
    /// choose whether to cast it transformed without paying its mana cost.
    ExiledAwaitingCastChoice {
        link: ExileLink,
        battle_controller: SeatId,
        cast_plan: SiegeTransformedCastPlan,
    },
    /// Moving the Siege to exile paused for a zone-change replacement choice. No exile
    /// link has been bound yet.
    AwaitingZoneReplacement { continuation: ZoneContinuation },
}

/// Resolution of the controller's optional CR 310.11b cast choice.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum SiegeCastResolution {
    /// Controller declined; the exile link was drained and the card remains in exile.
    Declined { drained_link: ExileLink },
    /// Controller accepted; the exile link was verified and drained, authorizing the
    /// transformed back-face cast without paying its mana cost.
    CastAuthorized {
        drained_link: ExileLink,
        cast_plan: SiegeTransformedCastPlan,
    },
}

// ---------------------------------------------------------------------------
// Battle / Siege predicates (CR 310 / CR 310.11)
// ---------------------------------------------------------------------------

/// True when `definition` carries `CardType::Battle`.
pub(crate) fn is_battle_card(definition: &CardDefinition) -> bool {
    definition.has_type(CardType::Battle)
}

/// True when `definition` is a `Battle — Siege` (CR 310.11).
pub(crate) fn is_siege_battle_card(definition: &CardDefinition) -> bool {
    is_battle_card(definition)
        && definition
            .subtypes
            .iter()
            .any(|subtype| subtype.eq_ignore_ascii_case(SIEGE_SUBTYPE))
}

/// Recognize the exact intrinsic source trigger emitted for a fully supported Siege.
pub(crate) fn defeat_program(definition: &CardDefinition) -> Option<&crate::game::artifacts::AbilityDefinition> {
    use crate::game::artifacts::{AbilityKind, Operation, TriggerEvent};
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Timing};

    if !is_siege_battle_card(definition) || definition.layout != crate::game::artifacts::CardLayout::Transform {
        return None;
    }
    let mut abilities = definition.abilities.iter().filter(|ability| {
        matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
            if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
            && sub.intervening.is_none() && sub.limit.is_none()
            && matches!(&sub.timing, Timing::CounterRemoved {
                subject: SubjectRelation::Source, predicate, counter: Some(counter),
                last_only: true, exile_source: false,
                owner_only: false,
            } if counter == "defense" && *predicate == crate::game::artifacts::ObjectPredicate {
                zones: vec![Zone::Battlefield], ..Default::default()
            }))
            && ability.targets.is_empty()
            && ability.target_groups.is_empty()
            && ability.costs.is_none()
            && !ability.has_mode_shape()
            && matches!(ability.instructions.as_slice(), [Operation::SiegeDefeatCast])
    });
    let first = abilities.next()?;
    abilities.next().is_none().then_some(first)
}

/// The one mana-less, ordinary permanent spell owned by this intrinsic trigger.
pub(crate) fn back_spell(definition: &CardDefinition) -> Option<&crate::game::artifacts::AbilityDefinition> {
    use crate::game::artifacts::{AbilityKind, EntryRule, entry::IntrinsicCounterType};

    defeat_program(definition)?;
    if !definition.abilities.iter().any(|ability| matches!(
        &ability.kind, AbilityKind::Entry { rule: EntryRule::IntrinsicCounter {
            counter: CounterKind::Defense, amount, required_type: Some(IntrinsicCounterType::Battle),
        }} if *amount > 0
    )) {
        return None;
    }
    let reverse = definition.secondary_face.as_ref()?;
    if reverse.mana_cost.is_some() || reverse.aura_enchant.is_some()
        || reverse.card_types.iter().any(|kind| matches!(
            kind, CardType::Land | CardType::Instant | CardType::Sorcery | CardType::Battle
        ))
    {
        return None;
    }
    let mut spells = reverse.abilities.iter().filter(|ability| matches!(ability.kind, AbilityKind::Spell));
    let spell = spells.next()?;
    (spells.next().is_none()
        && spell.has_empty_body()
        && spell.target_groups.is_empty()
        && spell.targets.is_empty()
        && spell.costs.is_none()
        && !spell.has_mode_shape()).then_some(spell)
}

/// True when `object` is a live permanent on the battlefield whose definition is a Battle.
pub(crate) fn is_battle_permanent(state: &State, catalog: &Catalog, object: ObjectRef) -> bool {
    let Ok(card) = state.object(object) else {
        return false;
    };
    card.zone == Zone::Battlefield
        && !card.phased_out
        && !card.face_down
        && catalog
            .card(&card.definition)
            .is_some_and(is_battle_card)
}

/// True when `object` is a live face-up battlefield permanent with `Battle — Siege`.
pub(crate) fn is_siege_battle_permanent(
    state: &State,
    catalog: &Catalog,
    object: ObjectRef,
) -> bool {
    let Ok(card) = state.object(object) else {
        return false;
    };
    card.zone == Zone::Battlefield
        && !card.phased_out
        && !card.face_down
        && catalog
            .card(&card.definition)
            .is_some_and(is_siege_battle_card)
}

/// True when `object` is a live face-up front-face `Battle — Siege` on the battlefield.
pub(crate) fn is_front_face_siege(state: &State, catalog: &Catalog, object: ObjectRef) -> bool {
    state.face_state(object) == Some(FaceState::Front)
        && is_siege_battle_permanent(state, catalog, object)
}

// ---------------------------------------------------------------------------
// Defense counter tracking (CR 310.4b, CR 310.7, CR 310.11b, CR 704.5v)
// ---------------------------------------------------------------------------

/// Return the current number of `CounterKind::Defense` counters on a live phased-in
/// battlefield permanent.
pub(crate) fn defense_counter_count(state: &State, object: ObjectRef) -> Result<u32, Error> {
    let card = state
        .object(object)
        .map_err(|error| invalid_state(error.to_string()))?;
    if card.zone != Zone::Battlefield || card.phased_out {
        return Err(invalid_state(
            "defense counter lookup requires a live phased-in battlefield permanent",
        ));
    }
    Ok(card
        .counters
        .get(CounterKind::Defense.name())
        .copied()
        .unwrap_or(0))
}

/// True when a committed counter update actually removed the last defense counter
/// from a permanent (`before > 0 && after == 0`).
pub(crate) fn is_last_defense_removed(update: CounterAmountUpdate) -> bool {
    update.counter == CounterKind::Defense && update.before > 0 && update.after == 0
}

/// True when `object` is a live phased-in face-up front-face Battle with zero defense
/// counters (defeated per CR 310.7 / CR 704.5v).
pub(crate) fn is_battle_defeated_by_counters(
    state: &State,
    catalog: &Catalog,
    object: ObjectRef,
) -> Result<bool, Error> {
    let card = state
        .object(object)
        .map_err(|error| invalid_state(error.to_string()))?;
    if card.zone != Zone::Battlefield
        || card.phased_out
        || card.face_down
        || state.face_state(object) != Some(FaceState::Front)
        || !catalog
            .card(&card.definition)
            .is_some_and(is_battle_card)
    {
        return Ok(false);
    }
    Ok(defense_counter_count(state, object)? == 0)
}

/// Prepare a single defense counter placement or removal through `events::prepare_resolved_counters`.
pub(crate) fn prepare_defense_counter_change(
    state: &State,
    object: ObjectRef,
    direction: CounterDirection,
    amount: u32,
    cause: Option<EventId>,
) -> Result<PreparedCounters, Error> {
    events::prepare_resolved_counters(
        state,
        vec![ResolvedCounterLeg {
            object,
            counter: CounterKind::Defense,
            direction,
            amount,
            cause,
        }],
    )
    .map_err(|error| invalid_state(error.to_string()))
}

/// Commit a defense counter placement or removal using the ordinary counter pipeline
/// and report whether the last defense counter was removed.
pub(crate) fn apply_defense_counter_change(
    state: &mut State,
    catalog: &Catalog,
    object: ObjectRef,
    direction: CounterDirection,
    amount: u32,
    cause: Option<EventId>,
) -> Result<DefenseCounterTransition, Error> {
    let before = defense_counter_count(state, object)?;
    let prepared = prepare_defense_counter_change(state, object, direction, amount, cause)?;
    let receipts = events::commit_counters_with_catalog(state, catalog, prepared)
        .map_err(|error| invalid_state(error.to_string()))?;
    let receipt = receipts.into_iter().next();
    let after = receipt.map_or(before, |row| row.update.after);
    let last_defense_removed = receipt.is_some_and(|row| is_last_defense_removed(row.update));
    Ok(DefenseCounterTransition {
        receipt,
        before,
        after,
        last_defense_removed,
    })
}

// ---------------------------------------------------------------------------
// Protector assignment validation (CR 310.3, CR 310.8a, CR 310.10)
// ---------------------------------------------------------------------------

/// Read the currently assigned protector seat for a live object, if any.
pub(crate) fn current_battle_protector(
    state: &State,
    battle: ObjectRef,
) -> Result<Option<SeatId>, Error> {
    let card = state
        .object(battle)
        .map_err(|error| invalid_state(error.to_string()))?;
    Ok(card.battle_protector)
}

/// Return all eligible protector seats for a front-face Battle (every live opponent
/// of its controller, in deterministic seat order).
///
/// Fails closed if `catalog.schema_version() < 6` or `battle` is not a live phased-in
/// face-up front-face Battle permanent.
pub(crate) fn eligible_battle_protectors(
    state: &State,
    catalog: &Catalog,
    battle: ObjectRef,
) -> Result<Vec<SeatId>, Error> {
    if catalog.schema_version() < 6 {
        return Err(invalid_state(
            "battle protector selection requires artifact schema 6",
        ));
    }
    let card = state
        .object(battle)
        .map_err(|error| invalid_state(error.to_string()))?;
    if card.zone != Zone::Battlefield
        || card.phased_out
        || card.face_down
        || state.face_state(battle) != Some(FaceState::Front)
        || !catalog
            .card(&card.definition)
            .is_some_and(is_battle_card)
    {
        return Err(invalid_state(
            "battle protector selection requires a live front-face Battle permanent",
        ));
    }
    let controller = card.controller;
    Ok(state
        .players()
        .iter()
        .filter(|player| player.in_game && player.id != controller)
        .map(|player| player.id)
        .collect())
}

/// Validate that `protector` may be assigned as the protector of `battle` under CR 310.
pub(crate) fn validate_battle_protector_assignment(
    state: &State,
    catalog: &Catalog,
    battle: ObjectRef,
    protector: SeatId,
) -> Result<(), Error> {
    let eligible = eligible_battle_protectors(state, catalog, battle)?;
    if !eligible.contains(&protector) {
        return Err(invalid_state(
            "Battle protector must be a live opponent of the Battle's controller",
        ));
    }
    Ok(())
}

/// Validate and assign `protector` on `battle`, delegating state mutation to
/// `State::set_battle_protector`.
pub(crate) fn assign_battle_protector(
    state: &mut State,
    catalog: &Catalog,
    battle: ObjectRef,
    protector: SeatId,
) -> Result<(), Error> {
    validate_battle_protector_assignment(state, catalog, battle, protector)?;
    state
        .set_battle_protector(catalog, battle, protector)
        .map_err(|error| invalid_state(error.to_string()))
}

// ---------------------------------------------------------------------------
// CR 310.11b Siege defeat exile + optional free cast of transformed back face
// ---------------------------------------------------------------------------

/// Exile a defeated front-face `Battle — Siege` (0 defense counters) and bind its
/// exile arrival in `State::exile_links` under `ExileLinkLifetime::LinkedSourceEffect`
/// so its controller may optionally cast the transformed back face without paying its
/// mana cost (CR 310.11b).
///
/// Uses `battle` as the `source` occurrence of the exile link; because moving `battle`
/// to exile creates a fresh incarnation (`arrival.object != battle`), the link satisfies
/// `State::valid_exile_link`'s distinct-occurrence invariant.
///
/// Returns:
/// - `SiegeDefeatOutcome::NotEligible` if `battle` is no longer a live front-face Siege
///   or still has defense counters.
/// - `SiegeDefeatOutcome::AwaitingZoneReplacement` if exile pauses for a replacement
///   choice (no link is bound yet).
/// - `SiegeDefeatOutcome::ExiledAwaitingCastChoice` once exile commits and the link
///   is recorded in `State::exile_links`.
pub(crate) fn exile_defeated_siege_for_cast(
    state: &mut State,
    catalog: &Catalog,
    battle: ObjectRef,
    cause: Option<EventId>,
) -> Result<SiegeDefeatOutcome, Error> {
    if catalog.schema_version() < 6 {
        return Err(invalid_state(
            "Siege defeat exile-and-cast requires artifact schema 6",
        ));
    }
    if !is_front_face_siege(state, catalog, battle) {
        return Ok(SiegeDefeatOutcome::NotEligible);
    }
    if defense_counter_count(state, battle)? != 0 {
        return Ok(SiegeDefeatOutcome::NotEligible);
    }
    let (battle_controller, owner) = {
        let card = state
            .object(battle)
            .map_err(|error| invalid_state(error.to_string()))?;
        (card.controller, card.owner)
    };
    if !state
        .player(battle_controller)
        .is_ok_and(|player| player.in_game)
    {
        return Ok(SiegeDefeatOutcome::NotEligible);
    }
    let proposal = ZoneProposal::for_object(state, battle, Zone::Exile, Some(owner))
        .map_err(|error| invalid_state(error.to_string()))?;
    let demands = BTreeMap::from([(proposal.object, DepartureDemand::default())]);
    let options = ZoneOptions {
        cause,
        ..ZoneOptions::default()
    };
    let draft = match events::prepare_zone_with_options(state, catalog, vec![proposal], options)
        .map_err(|error| invalid_state(error.to_string()))?
    {
        ZoneProgress::Complete(draft) => draft,
        ZoneProgress::Awaiting(continuation) => {
            return Ok(SiegeDefeatOutcome::AwaitingZoneReplacement { continuation });
        }
    };
    let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, demands)
        .map_err(|error| invalid_state(error.to_string()))?;
    let Some(exiled_arrival) = arrivals
        .iter()
        .find(|arrival| arrival.destination == Zone::Exile)
    else {
        return Ok(SiegeDefeatOutcome::NotEligible);
    };
    state
        .bind_card_exile_links(battle, ExileLinkLifetime::LinkedSourceEffect, &arrivals)
        .map_err(|error| invalid_state(error.to_string()))?;
    let link = state
        .exile_link_for_subject(exiled_arrival.object)
        .copied()
        .ok_or_else(|| {
            invalid_state("defeated Siege exile failed to bind its State::exile_links entry")
        })?;
    let cast_plan = SiegeTransformedCastPlan {
        exiled_object: link.subject,
        source_battle: link.source,
        arrival_event: link.arrival_event,
        caster: battle_controller,
        cast_transformed_back_face: true,
        without_paying_mana_cost: true,
    };
    Ok(SiegeDefeatOutcome::ExiledAwaitingCastChoice {
        link,
        battle_controller,
        cast_plan,
    })
}

/// Resolve the controller's optional CR 310.11b cast decision for a linked exiled Siege.
///
/// Re-verifies the exact `(source_battle, exiled_object, LinkedSourceEffect, arrival_event)`
/// occurrence in `State::exile_links` and drains the link atomically so the free cast can
/// never be claimed twice.
pub(crate) fn resolve_siege_optional_cast_choice(
    state: &mut State,
    plan: &SiegeTransformedCastPlan,
    accept_cast: bool,
) -> Result<SiegeCastResolution, Error> {
    if !plan.cast_transformed_back_face || !plan.without_paying_mana_cost {
        return Err(invalid_state(
            "CR 310.11b Siege cast plan must cast the transformed back face without paying its mana cost",
        ));
    }
    state
        .verify_exile_link_occurrence(
            plan.source_battle,
            plan.exiled_object,
            ExileLinkLifetime::LinkedSourceEffect,
            plan.arrival_event,
        )
        .map_err(|error| invalid_state(error.to_string()))?;
    if accept_cast
        && !state
            .player(plan.caster)
            .is_ok_and(|player| player.in_game)
    {
        return Err(invalid_state(
            "CR 310.11b Siege caster is no longer in the game",
        ));
    }
    let drained_link = state
        .drain_exile_link_for_subject(plan.exiled_object)
        .ok_or_else(|| invalid_state("CR 310.11b Siege exile link disappeared before drain"))?;
    if accept_cast {
        Ok(SiegeCastResolution::CastAuthorized {
            drained_link,
            cast_plan: *plan,
        })
    } else {
        Ok(SiegeCastResolution::Declined { drained_link })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::entry::IntrinsicCounterType;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, EntryRule, ManaColor, ManaCost,
        fixture_ability, fixture_catalog_v6_with_tokens, fixture_catalog_with_tokens,
    };
    use crate::game::scheduler::Step;
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const ALICE: SeatId = SeatId(0);
    const BOB: SeatId = SeatId(1);
    const CAROL: SeatId = SeatId(2);
    const SIEGE_ID: &str = "91000000-0000-0000-0000-000000000001";
    const BEAR_ID: &str = "91000000-0000-0000-0000-000000000002";

    fn siege_def() -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: SIEGE_ID.into(),
            name: "Invasion Fixture".into(),
            card_types: vec![CardType::Battle],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec!["Siege".into()],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                fixture_ability(
                    format!("{SIEGE_ID}:spell"),
                    AbilityKind::Spell,
                    vec![],
                    vec![],
                ),
                fixture_ability(
                    format!("{SIEGE_ID}:entry:defense"),
                    AbilityKind::Entry {
                        rule: EntryRule::IntrinsicCounter {
                            counter: CounterKind::Defense,
                            amount: 3,
                            required_type: Some(IntrinsicCounterType::Battle),
                        },
                    },
                    vec![],
                    vec![],
                ),
            ],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn bear_def() -> CardDefinition {
        let pin = "2".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: BEAR_ID.into(),
            name: "Grizzly Bears".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec!["Bear".into()],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{BEAR_ID}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn make_state(v6: bool, players: usize, cards: Vec<FixtureCard>) -> (Catalog, State) {
        let catalog = if v6 {
            fixture_catalog_v6_with_tokens(vec![siege_def(), bear_def()], vec![]).unwrap()
        } else {
            // Schema v3 catalogs reject CardType::Battle definitions at validation time.
            fixture_catalog_with_tokens(vec![bear_def()], vec![]).unwrap()
        };
        let mut fixture_players = Vec::with_capacity(players);
        for (seat, label) in ["Alice", "Bob", "Carol"].iter().take(players).enumerate() {
            fixture_players.push(FixturePlayer {
                label: format!("{label}-{seat}"),
                life: 40,
            });
        }
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w9-battle-siege-test".into(),
                seed: 310,
                first_player: ALICE,
                config: GameConfig::default(),
                players: fixture_players,
                cards,
            },
        )
        .unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.step = Step::PrecombatMain;
        (catalog, state)
    }

    fn battlefield_card(definition: &str, owner: SeatId, controller: SeatId) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        }
    }

    fn battle_ref(state: &State, owner: SeatId, definition: &str) -> ObjectRef {
        state
            .objects_in(owner, Zone::Battlefield)
            .iter()
            .copied()
            .find_map(|id| {
                let card = state.card(id)?;
                (card.definition == definition).then_some(card.reference())
            })
            .expect("expected permanent on battlefield")
    }

    #[test]
    fn is_siege_battle_and_defense_tracking() {
        let (catalog, mut state) = make_state(
            true,
            2,
            vec![
                battlefield_card(SIEGE_ID, ALICE, ALICE),
                battlefield_card(BEAR_ID, ALICE, ALICE),
            ],
        );
        let siege = battle_ref(&state, ALICE, SIEGE_ID);
        let bear = battle_ref(&state, ALICE, BEAR_ID);

        assert!(is_front_face_siege(&state, &catalog, siege));
        assert!(!is_front_face_siege(&state, &catalog, bear));
        assert_eq!(defense_counter_count(&state, siege).unwrap(), 0);
        assert!(is_battle_defeated_by_counters(&state, &catalog, siege).unwrap());
        assert!(!is_battle_defeated_by_counters(&state, &catalog, bear).unwrap());

        let placed = apply_defense_counter_change(
            &mut state,
            &catalog,
            siege,
            CounterDirection::Place,
            4,
            None,
        )
        .unwrap();
        assert_eq!((placed.before, placed.after), (0, 4));
        assert!(!placed.last_defense_removed);
        assert_eq!(defense_counter_count(&state, siege).unwrap(), 4);
        assert!(!is_battle_defeated_by_counters(&state, &catalog, siege).unwrap());

        let partial = apply_defense_counter_change(
            &mut state,
            &catalog,
            siege,
            CounterDirection::Remove,
            2,
            None,
        )
        .unwrap();
        assert_eq!((partial.before, partial.after), (4, 2));
        assert!(!partial.last_defense_removed);

        let last = apply_defense_counter_change(
            &mut state,
            &catalog,
            siege,
            CounterDirection::Remove,
            5,
            None,
        )
        .unwrap();
        assert_eq!((last.before, last.after), (2, 0));
        assert!(last.last_defense_removed);
        assert!(is_battle_defeated_by_counters(&state, &catalog, siege).unwrap());
    }

    #[test]
    fn protector_assignment_validation_enforces_cr310() {
        let (catalog, mut state) = make_state(
            true,
            3,
            vec![
                battlefield_card(SIEGE_ID, ALICE, ALICE),
                battlefield_card(BEAR_ID, ALICE, ALICE),
            ],
        );
        let siege = battle_ref(&state, ALICE, SIEGE_ID);
        let bear = battle_ref(&state, ALICE, BEAR_ID);

        assert_eq!(
            eligible_battle_protectors(&state, &catalog, siege).unwrap(),
            vec![BOB, CAROL]
        );
        assert!(validate_battle_protector_assignment(&state, &catalog, siege, ALICE).is_err());
        assert!(validate_battle_protector_assignment(&state, &catalog, bear, BOB).is_err());
        assert!(assign_battle_protector(&mut state, &catalog, siege, CAROL).is_ok());
        assert_eq!(current_battle_protector(&state, siege).unwrap(), Some(CAROL));
    }

    #[test]
    fn siege_defeat_exile_links_and_optional_free_cast_accept_and_decline() {
        // Accept path
        let (catalog, mut state) = make_state(
            true,
            2,
            vec![battlefield_card(SIEGE_ID, ALICE, ALICE)],
        );
        let siege = battle_ref(&state, ALICE, SIEGE_ID);
        assign_battle_protector(&mut state, &catalog, siege, BOB).unwrap();
        let outcome = exile_defeated_siege_for_cast(&mut state, &catalog, siege, None).unwrap();
        let SiegeDefeatOutcome::ExiledAwaitingCastChoice {
            link,
            battle_controller,
            cast_plan,
        } = outcome
        else {
            panic!("expected ExiledAwaitingCastChoice");
        };
        assert_eq!(battle_controller, ALICE);
        assert_eq!(link.source, siege);
        assert_ne!(link.subject, siege);
        assert_eq!(link.lifetime, ExileLinkLifetime::LinkedSourceEffect);
        assert!(cast_plan.cast_transformed_back_face);
        assert!(cast_plan.without_paying_mana_cost);
        assert_eq!(state.all_exile_links().len(), 1);

        let accepted = resolve_siege_optional_cast_choice(&mut state, &cast_plan, true).unwrap();
        assert_eq!(
            accepted,
            SiegeCastResolution::CastAuthorized {
                drained_link: link,
                cast_plan,
            }
        );
        assert!(state.all_exile_links().is_empty());
        // Cannot claim twice once drained.
        assert!(resolve_siege_optional_cast_choice(&mut state, &cast_plan, true).is_err());

        // Decline path
        let (catalog, mut state) = make_state(
            true,
            2,
            vec![battlefield_card(SIEGE_ID, ALICE, ALICE)],
        );
        let siege = battle_ref(&state, ALICE, SIEGE_ID);
        let outcome = exile_defeated_siege_for_cast(&mut state, &catalog, siege, None).unwrap();
        let SiegeDefeatOutcome::ExiledAwaitingCastChoice {
            link, cast_plan, ..
        } = outcome
        else {
            panic!("expected ExiledAwaitingCastChoice");
        };
        let declined = resolve_siege_optional_cast_choice(&mut state, &cast_plan, false).unwrap();
        assert_eq!(
            declined,
            SiegeCastResolution::Declined { drained_link: link }
        );
        assert!(state.all_exile_links().is_empty());
    }

    #[test]
    fn siege_defeat_fails_closed_below_schema_v6_and_with_remaining_defense() {
        let (v5_catalog, mut v5_state) = make_state(
            false,
            2,
            vec![battlefield_card(BEAR_ID, ALICE, ALICE)],
        );
        let v5_obj = battle_ref(&v5_state, ALICE, BEAR_ID);
        let protector_err = eligible_battle_protectors(&v5_state, &v5_catalog, v5_obj)
            .unwrap_err()
            .to_string();
        assert!(protector_err.contains("schema 6"), "{protector_err}");
        let exile_err = exile_defeated_siege_for_cast(&mut v5_state, &v5_catalog, v5_obj, None)
            .unwrap_err()
            .to_string();
        assert!(exile_err.contains("schema 6"), "{exile_err}");

        let (v6_catalog, mut v6_state) = make_state(
            true,
            2,
            vec![battlefield_card(SIEGE_ID, ALICE, ALICE)],
        );
        let v6_siege = battle_ref(&v6_state, ALICE, SIEGE_ID);
        apply_defense_counter_change(
            &mut v6_state,
            &v6_catalog,
            v6_siege,
            CounterDirection::Place,
            3,
            None,
        )
        .unwrap();
        assert!(matches!(
            exile_defeated_siege_for_cast(&mut v6_state, &v6_catalog, v6_siege, None).unwrap(),
            SiegeDefeatOutcome::NotEligible
        ));
        assert!(v6_state.all_exile_links().is_empty());
    }
}
