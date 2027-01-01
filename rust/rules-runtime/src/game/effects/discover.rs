//! Discover runtime helpers (CR 701.55 / CR 701.57).
//!
//! Resolves `Operation::Discover { amount }`:
//! - Evaluates the mana-value ceiling `N` via `amounts::magnitude`.
//! - Exiles cards from the top of the controller's library one at a time via
//!   `events::move_zone` until a nonland card with mana value `<= N` is exiled
//!   (or the library is empty). Under CR 202.3a, a nonland card with no mana
//!   cost has mana value 0. Under CR 709.4b, a split card off the stack uses
//!   the sum of both halves' mana values.
//! - If no eligible card is found, all exiled cards are placed on the bottom of
//!   their owner's library in a deterministic random order via
//!   `state.random_below(Some("discover-bottom"), ...)` and `state.finish_scry`
//!   (mirroring `scheduler::placement::bottom_cascade_exiled_cards`).
//! - If an eligible card is found, execution suspends with
//!   `PendingInstruction::Discover`, offering the controller the closed binary
//!   choice `"cast"` (cast it without paying its mana cost via a face-up exile
//!   play permission with `PermittedPlayPrice::PrintedOrWithoutBaseManaCost` and
//!   `PlayPermissionDuration::ThisTurn`) or `"hand"` (put it into their hand).
//!   After either choice, all other exiled cards are placed on the bottom of
//!   their owner's library in a deterministic random order.

use super::{
    EffectProgress, PendingInstruction, amounts, cause, completed, effect_error, invalid_state,
    pending_effect,
};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::quantity::AmountExpr;
use crate::game::artifacts::{CardDefinition, CardLayout, CardType, Catalog};
use crate::game::events::{self, EventId, ZoneArrival, ZoneDeparture, ZoneProposal};
use crate::game::layers;
use crate::game::scheduler::{self, StackEntry};
use crate::game::state::{
    ObjectRef, PermittedPlayPrice, PlayPermissionDuration, SeatId, State, Zone,
};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, Selection};
use serde::{Deserialize, Serialize};

pub(crate) const DISCOVER_CAST: &str = "discover_cast";
pub(crate) const DISCOVER_OPTION_CAST: &str = "cast";
pub(crate) const DISCOVER_OPTION_HAND: &str = "hand";
const DISCOVER_BOTTOM_RNG_STREAM: &str = "discover-bottom";

/// Closed choice slot offering the controller cast-without-paying or put-into-hand
/// for a discovered card (CR 701.55a).
pub(crate) fn choice_slot() -> ChoiceSlot {
    ChoiceSlot {
        id: DISCOVER_CAST.into(),
        min: 1,
        max: 1,
        options: vec![
            ChoiceValue::Option {
                id: DISCOVER_OPTION_CAST.into(),
            },
            ChoiceValue::Option {
                id: DISCOVER_OPTION_HAND.into(),
            },
        ],
    }
}

/// Serializable receipt for the committed exile arrival of a Discover hit.
/// Reconstructs `ZoneArrival` on resume so `publish_face_up_exile_with_duration`
/// can verify the genuine library-to-exile departure before banking a free-cast
/// play permission.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DiscoverArrival {
    pub(crate) previous: ObjectRef,
    pub(crate) object: ObjectRef,
    pub(crate) event: EventId,
    pub(crate) departure: ZoneDeparture,
}

impl DiscoverArrival {
    fn from_arrival(arrival: ZoneArrival) -> Self {
        Self {
            previous: arrival.previous,
            object: arrival.object,
            event: arrival.event,
            departure: arrival.departure,
        }
    }

    fn into_arrival(self) -> ZoneArrival {
        ZoneArrival {
            previous: self.previous,
            object: self.object,
            destination: Zone::Exile,
            event: self.event,
            departure: self.departure,
        }
    }
}

/// Held state while waiting for the controller's cast-or-hand Discover decision.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DiscoverRequest {
    pub(crate) actor: SeatId,
    pub(crate) path: InstructionPath,
    pub(crate) max_mana_value: u32,
    pub(crate) hit: DiscoverArrival,
    pub(crate) missed: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub(crate) allow_non_controller_actor: bool,
}

impl DiscoverRequest {
    pub(crate) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    pub(crate) fn validate(&self, state: &State, entry: &StackEntry) -> Result<(), Error> {
        if !self.allow_non_controller_actor && self.actor != entry.object.controller {
            return Err(invalid_state(
                "discover continuation lost its resolving controller",
            ));
        }
        if !state.player(self.actor).is_ok_and(|seat| seat.in_game) {
            return Err(invalid_state(
                "discover continuation lost its active controller",
            ));
        }
        let hit_card = state
            .object(self.hit.object)
            .map_err(|error| effect_error(entry, error))?;
        if hit_card.zone != Zone::Exile || hit_card.owner != self.actor || hit_card.face_down {
            return Err(invalid_state(
                "discover hit is no longer face-up in its owner's exile zone",
            ));
        }
        for &missed in &self.missed {
            let card = state
                .object(missed)
                .map_err(|error| effect_error(entry, error))?;
            if card.zone != Zone::Exile || card.owner != self.actor {
                return Err(invalid_state(
                    "discover missed card is no longer in its owner's exile zone",
                ));
            }
        }
        Ok(())
    }
}

/// Outcome of exiling cards from the top of a library for `discover N`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct DiscoverExileOutcome {
    /// Nonland card with mana value `<= N`, retained in `Zone::Exile` for the
    /// controller's cast-or-hand choice.
    pub(crate) hit: Option<DiscoverArrival>,
    /// All other cards exiled before the hit (or all cards if no hit was found),
    /// still in `Zone::Exile` until bottomed after the controller's choice.
    pub(crate) missed: Vec<ObjectRef>,
}

/// Printed mana value of a card in `Zone::Exile` for Discover eligibility.
///
/// - Cards with no mana cost have mana value 0 (CR 202.3a).
/// - Split cards off the stack sum the mana values of both halves (CR 709.4b).
/// - Other multi-face layouts use the front face's mana value (CR 712.8e).
pub(crate) fn discover_mana_value(card: &CardDefinition) -> u32 {
    let front = layers::printed_mana_value(card);
    if card.layout == CardLayout::Split {
        let back = card
            .secondary_face
            .as_ref()
            .and_then(|face| face.mana_cost)
            .map_or(0, |cost| {
                u32::from(cost.generic) + cost.colored.into_iter().map(u32::from).sum::<u32>()
            });
        front.saturating_add(back)
    } else {
        front
    }
}

/// CR 701.55a: True when `card` is a nonland card whose mana value is less than
/// or equal to `max_mv` (inclusive, unlike Cascade's strict `<`).
pub(crate) fn discover_card_is_eligible(card: &CardDefinition, max_mv: u32) -> bool {
    !card.has_type(CardType::Land) && discover_mana_value(card) <= max_mv
}

/// Exile cards from the top of `controller`'s library one at a time until a
/// nonland card with mana value `<= max_mv` is exiled (or the library is empty).
/// All exiled cards remain in `Zone::Exile` so the caller can resolve the
/// controller's cast-or-hand decision before bottoming `missed`.
pub(crate) fn exile_until_discover_hit(
    catalog: &Catalog,
    state: &mut State,
    controller: SeatId,
    max_mv: u32,
) -> Result<DiscoverExileOutcome, Error> {
    let mut missed = Vec::new();
    let mut hit = None;
    let library = state
        .library_objects(controller)
        .map_err(|error| invalid_state(error))?;
    for top in library {
        let Some(card_def) = state
            .object(top)
            .ok()
            .and_then(|card| catalog.card(&card.definition))
        else {
            break;
        };
        let eligible = discover_card_is_eligible(card_def, max_mv);
        let proposal = ZoneProposal::for_object(state, top, Zone::Exile, None)
            .map_err(|error| invalid_state(error))?;
        let arrival = events::move_zone(state, catalog, proposal)
            .map_err(|error| invalid_state(error))?;
        if eligible {
            hit = Some(DiscoverArrival::from_arrival(arrival));
            break;
        }
        missed.push(arrival.object);
    }
    Ok(DiscoverExileOutcome { hit, missed })
}

/// Return exiled Discover cards to the bottom of `owner`'s library in a
/// deterministic random order using `state.random_below`, mirroring
/// `scheduler::placement::bottom_cascade_exiled_cards`.
pub(crate) fn bottom_discover_exiled_cards(
    catalog: &Catalog,
    state: &mut State,
    owner: SeatId,
    exiled: &[ObjectRef],
) -> Result<Vec<ObjectRef>, Error> {
    if exiled.is_empty() {
        return Ok(Vec::new());
    }
    let mut moved = Vec::with_capacity(exiled.len());
    for &obj in exiled {
        let proposal = ZoneProposal::for_object(state, obj, Zone::Library, Some(owner))
            .map_err(|error| invalid_state(error))?;
        let arrival = events::move_zone(state, catalog, proposal)
            .map_err(|error| invalid_state(error))?;
        moved.push(arrival.object);
    }
    // `move_zone` pushes each card onto the top of the library, so the
    // resulting top-first window is `moved` reversed.
    let mut original_top = moved.clone();
    original_top.reverse();
    let mut bottom_order = moved;
    for index in (1..bottom_order.len()).rev() {
        let swap =
            state.random_below(Some(DISCOVER_BOTTOM_RNG_STREAM), (index + 1) as u64)? as usize;
        bottom_order.swap(index, swap);
    }
    state
        .finish_scry(owner, original_top.len(), &original_top, &[], &bottom_order)
        .map_err(|error| invalid_state(error))?;
    Ok(bottom_order)
}

/// Execute Discover `max_mv` for an explicit player seat (`actor`).
/// When `actor != entry.object.controller` (e.g. Zoyowa's Justice),
/// `allow_non_controller_actor` permits resume validation for that owner seat.
pub(crate) fn execute_discover_for_player(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    max_mv: u32,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    if !state.player(actor).is_ok_and(|seat| seat.in_game) {
        return Ok(completed(false));
    }
    let outcome = exile_until_discover_hit(catalog, state, actor, max_mv)?;
    match outcome.hit {
        Some(hit) => Ok(pending_effect(
            entry,
            PendingInstruction::Discover {
                request: DiscoverRequest {
                    actor,
                    path: path.clone(),
                    max_mana_value: max_mv,
                    hit,
                    missed: outcome.missed,
                    allow_non_controller_actor: actor != entry.object.controller,
                },
            },
        )),
        None => {
            let had_missed = !outcome.missed.is_empty();
            bottom_discover_exiled_cards(catalog, state, actor, &outcome.missed)?;
            Ok(completed(had_missed))
        }
    }
}

/// Execute `Operation::Discover { amount }`.
pub(crate) fn execute_discover(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    amount: &AmountExpr,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    let controller = entry.object.controller;
    if !state.player(controller).is_ok_and(|seat| seat.in_game) {
        return Ok(completed(false));
    }
    let max_mv = amounts::magnitude(state, catalog, entry, amount)?;
    execute_discover_for_player(state, catalog, entry, controller, max_mv, path)
}

/// Resume a suspended `PendingInstruction::Discover` choice (`"cast"` or `"hand"`).
pub(crate) fn resume_discover(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: DiscoverRequest,
    selection: &Selection,
) -> Result<EffectProgress, Error> {
    request.validate(state, entry)?;
    let cast_it = scheduler::replies::decode_binary_choice(
        selection,
        DISCOVER_CAST,
        DISCOVER_OPTION_CAST,
        DISCOVER_OPTION_HAND,
    )?;
    if cast_it {
        let arrival = request.hit.into_arrival();
        let proof = events::publish_face_up_exile_with_duration(
            state,
            request.actor,
            std::slice::from_ref(&arrival),
            cause(entry),
            PermittedPlayPrice::PrintedOrWithoutBaseManaCost,
            PlayPermissionDuration::ThisTurn,
        )
        .map_err(|error| effect_error(entry, error))?;
        if !proof.arrivals().is_empty() {
            state
                .bank_play_permissions(&proof)
                .map_err(|error| effect_error(entry, error))?;
        }
    } else {
        let proposal = ZoneProposal::for_object(state, request.hit.object, Zone::Hand, None)
            .map_err(|error| effect_error(entry, error))?;
        events::move_zone(state, catalog, proposal).map_err(|error| effect_error(entry, error))?;
    }
    bottom_discover_exiled_cards(catalog, state, request.actor, &request.missed)?;
    Ok(completed(true))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationRequirements,
        ActivationResult, ActivationSpec, ActivationTiming, CardFaceDefinition, CardProvenance,
        ManaColor, ManaCost, ManaOutput, Operation, fixture_catalog_v6,
    };
    use crate::game::effects::InstructionOutcome;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, StackId};
    use crate::game::wire::ChoiceInput;

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SOURCE_ID: &str = "30000000-0000-0000-0000-000000000001";
    const LAND_ID: &str = "30000000-0000-0000-0000-000000000002";
    const EXPENSIVE_ID: &str = "30000000-0000-0000-0000-000000000003";
    const EQUAL_MV_ID: &str = "30000000-0000-0000-0000-000000000004";
    const KEEPER_ID: &str = "30000000-0000-0000-0000-000000000005";
    const NO_COST_ID: &str = "30000000-0000-0000-0000-000000000006";
    const SPLIT_ID: &str = "30000000-0000-0000-0000-000000000007";

    fn mana(generic: u16, red: u16) -> ManaCost {
        ManaCost {
            generic,
            colored: [0, 0, 0, red, 0, 0],
        }
    }

    fn card_def(id: &str, types: Vec<CardType>, mana_cost: Option<ManaCost>) -> CardDefinition {
        let pin = "1".repeat(64);
        let is_spell = !types.contains(&CardType::Land);
        CardDefinition {
            layout: CardLayout::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: id.into(),
            card_types: types,
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: if is_spell && mana_cost.is_some() {
                vec![ManaColor::Red]
            } else {
                vec![]
            },
            color_identity: if is_spell && mana_cost.is_some() {
                vec![ManaColor::Red]
            } else {
                vec![]
            },
            mana_cost,
            aura_enchant: None,
            abilities: if is_spell {
                vec![AbilityDefinition {
                    id: format!("{id}:spell"),
                    kind: AbilityKind::Spell,
                    targets: vec![],
                    instructions: vec![Operation::Discover {
                        amount: AmountExpr::Fixed(3),
                    }],
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                }]
            } else {
                vec![AbilityDefinition {
                    id: format!("{id}:mana:0"),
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
                                untap_source: false,
                                sacrifice_source: false,
                                exile_source: false,
                                discard_source: false,
                                life_payment: 0,
                                energy_payment: 0,
                                loyalty_delta: None,
                                crew_power: None,
                                selected_cost: None,
                                station: None,
                            },
                            result: ActivationResult::Mana(ManaOutput::FixedBundle([
                                0, 0, 0, 0, 0, 1,
                            ])),
                            spend_restriction: None,
                            requirements: ActivationRequirements::default(),
                        },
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
                }]
            },
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn test_catalog() -> Catalog {
        let mut split = card_def(SPLIT_ID, vec![CardType::Instant], Some(mana(1, 1)));
        split.layout = CardLayout::Split;
        split.secondary_face = Some(CardFaceDefinition {
            face_id: "back".into(),
            name: "Split Back".into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            loyalty: None,
            defense: None,
            keywords: vec![],
            colors: vec![ManaColor::Red],
            mana_cost: Some(mana(2, 1)),
            aura_enchant: None,
            saga_final_chapter: None,
            abilities: vec![],
        });
        fixture_catalog_v6(vec![
            card_def(SOURCE_ID, vec![CardType::Sorcery], Some(mana(3, 1))),
            card_def(LAND_ID, vec![CardType::Land], None),
            card_def(EXPENSIVE_ID, vec![CardType::Sorcery], Some(mana(3, 1))), // MV 4
            card_def(EQUAL_MV_ID, vec![CardType::Instant], Some(mana(2, 1))),  // MV 3
            card_def(KEEPER_ID, vec![CardType::Instant], Some(mana(0, 1))),    // MV 1
            card_def(NO_COST_ID, vec![CardType::Sorcery], None),               // MV 0 (CR 202.3a)
            split,                                                              // MV 2 + 3 = 5 (CR 709.4b)
        ])
        .unwrap()
    }

    fn lib_card(def: &str) -> FixtureCard {
        FixtureCard {
            definition: def.into(),
            owner: CASTER,
            controller: CASTER,
            zone: Zone::Library,
            tapped: false,
            commander: false,
        }
    }

    /// Build a v6 `State` with event-time enabled on turn 1.
    /// `library_bottom_to_top` lists cards from bottom index to top index.
    fn test_state(catalog: &Catalog, seed: u64, library_bottom_to_top: &[&str]) -> (State, StackEntry) {
        let mut cards = vec![FixtureCard {
            definition: SOURCE_ID.into(),
            owner: CASTER,
            controller: CASTER,
            zone: Zone::Hand,
            tapped: false,
            commander: false,
        }];
        for &def in library_bottom_to_top {
            cards.push(lib_card(def));
        }
        let mut state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "discover-test".into(),
                seed,
                first_player: CASTER,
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
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = CASTER;

        let hand_id = state.objects_in(CASTER, Zone::Hand)[0];
        let hand_ref = state.card(hand_id).unwrap().reference();
        let stack_source = state
            .move_object(hand_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let entry = StackEntry {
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
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(stack_source),
                program: ProgramRef {
                    card: SOURCE_ID.into(),
                    ability: Some(format!("{SOURCE_ID}:spell")),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        (state, entry)
    }

    fn reply(option: &str) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: DISCOVER_CAST.into(),
                values: vec![ChoiceValue::Option { id: option.into() }],
            }],
        }
    }

    #[test]
    fn discover_eligibility_respects_inclusive_mv_no_cost_and_split() {
        let catalog = test_catalog();
        let land = catalog.card(LAND_ID).unwrap();
        let expensive = catalog.card(EXPENSIVE_ID).unwrap();
        let equal = catalog.card(EQUAL_MV_ID).unwrap();
        let no_cost = catalog.card(NO_COST_ID).unwrap();
        let split = catalog.card(SPLIT_ID).unwrap();

        assert!(!discover_card_is_eligible(land, 3));
        assert!(!discover_card_is_eligible(expensive, 3)); // MV 4 > 3
        assert!(discover_card_is_eligible(equal, 3));      // MV 3 <= 3 (inclusive!)
        assert!(discover_card_is_eligible(no_cost, 0));    // MV 0 (CR 202.3a)
        assert!(!discover_card_is_eligible(split, 4));     // MV 2 + 3 = 5 > 4 (CR 709.4b)
        assert!(discover_card_is_eligible(split, 5));      // MV 5 <= 5
    }

    #[test]
    fn discover_cast_hit_grants_free_cast_permission_and_bottoms_misses() {
        let catalog = test_catalog();
        // Top -> bottom: LAND_ID, EXPENSIVE_ID (MV 4), EQUAL_MV_ID (MV 3 hit), KEEPER_ID.
        let (mut state, entry) = test_state(
            &catalog,
            42,
            &[KEEPER_ID, EQUAL_MV_ID, EXPENSIVE_ID, LAND_ID],
        );
        let root_path = InstructionPath::flat(0).unwrap();
        let progress = execute_discover(
            &mut state,
            &catalog,
            &entry,
            &AmountExpr::Fixed(3),
            &root_path,
        )
        .unwrap();
        let EffectProgress::Pending(decision) = progress else {
            panic!("expected pending discover cast-or-hand choice");
        };
        assert_eq!(decision.actor, CASTER);
        let PendingInstruction::Discover { request } = decision.continuation.pending else {
            panic!("expected PendingInstruction::Discover");
        };
        assert_eq!(
            state.object(request.hit.object).unwrap().definition.as_str(),
            EQUAL_MV_ID
        );
        assert_eq!(request.missed.len(), 2);

        let hit_obj = request.hit.object;
        let resumed =
            resume_discover(&mut state, &catalog, &entry, request, &reply(DISCOVER_OPTION_CAST))
                .unwrap();
        assert!(matches!(
            resumed,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        // Hit remains face-up in exile with a free-cast permission for this turn.
        assert_eq!(state.object(hit_obj).unwrap().zone, Zone::Exile);
        let grant = state
            .play_permission(CASTER, hit_obj)
            .expect("expected free-cast play permission on discovered hit");
        assert_eq!(grant.price, PermittedPlayPrice::PrintedOrWithoutBaseManaCost);
        // Keeper remains on top; the 2 missed cards are on the bottom.
        let lib = state.library_objects(CASTER).unwrap();
        assert_eq!(lib.len(), 3);
        assert_eq!(state.object(lib[0]).unwrap().definition.as_str(), KEEPER_ID);
        let mut bottom_defs: Vec<&str> = lib[1..]
            .iter()
            .map(|&r| state.object(r).unwrap().definition.as_str())
            .collect();
        bottom_defs.sort();
        assert_eq!(bottom_defs, vec![LAND_ID, EXPENSIVE_ID]);
    }

    #[test]
    fn discover_decline_puts_hit_in_hand_without_permission_and_bottoms_misses() {
        let catalog = test_catalog();
        let (mut state, entry) = test_state(
            &catalog,
            42,
            &[KEEPER_ID, EQUAL_MV_ID, EXPENSIVE_ID, LAND_ID],
        );
        let root_path = InstructionPath::flat(0).unwrap();
        let EffectProgress::Pending(decision) = execute_discover(
            &mut state,
            &catalog,
            &entry,
            &AmountExpr::Fixed(3),
            &root_path,
        )
        .unwrap() else {
            panic!("expected pending discover choice");
        };
        let PendingInstruction::Discover { request } = decision.continuation.pending else {
            panic!("expected PendingInstruction::Discover");
        };
        let old_hit = request.hit.object;
        let resumed =
            resume_discover(&mut state, &catalog, &entry, request, &reply(DISCOVER_OPTION_HAND))
                .unwrap();
        assert!(matches!(
            resumed,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(state.play_permission(CASTER, old_hit).is_none());
        let hand = state.objects_in(CASTER, Zone::Hand);
        assert_eq!(hand.len(), 1);
        assert_eq!(
            state.card(hand[0]).unwrap().definition.as_str(),
            EQUAL_MV_ID
        );
        let lib = state.library_objects(CASTER).unwrap();
        assert_eq!(lib.len(), 3);
        assert_eq!(state.object(lib[0]).unwrap().definition.as_str(), KEEPER_ID);
    }

    #[test]
    fn discover_empty_library_and_all_lands_bottom_cleanly_without_prompt() {
        let catalog = test_catalog();
        let root_path = InstructionPath::flat(0).unwrap();

        // Empty library -> Skipped, no pending choice.
        let (mut empty_state, empty_entry) = test_state(&catalog, 7, &[]);
        let empty_res = execute_discover(
            &mut empty_state,
            &catalog,
            &empty_entry,
            &AmountExpr::Fixed(4),
            &root_path,
        )
        .unwrap();
        assert!(matches!(
            empty_res,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(empty_state.library_objects(CASTER).unwrap().is_empty());

        // All lands (and MV > N) -> Applied, all bottomed, no pending choice.
        let (mut lands_state, lands_entry) =
            test_state(&catalog, 7, &[LAND_ID, EXPENSIVE_ID, LAND_ID]);
        let lands_res = execute_discover(
            &mut lands_state,
            &catalog,
            &lands_entry,
            &AmountExpr::Fixed(3),
            &root_path,
        )
        .unwrap();
        assert!(matches!(
            lands_res,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(lands_state.library_objects(CASTER).unwrap().len(), 3);
        assert!(lands_state.objects_in(CASTER, Zone::Exile).is_empty());
    }

    #[test]
    fn discover_mv_above_limit_is_skipped_and_bottom_order_is_deterministic() {
        let catalog = test_catalog();
        let root_path = InstructionPath::flat(0).unwrap();
        let run_once = |seed| -> (Vec<String>, u64) {
            let (mut state, entry) = test_state(
                &catalog,
                seed,
                &[KEEPER_ID, EQUAL_MV_ID, EXPENSIVE_ID, SPLIT_ID, LAND_ID, EXPENSIVE_ID],
            );
            let EffectProgress::Pending(decision) = execute_discover(
                &mut state,
                &catalog,
                &entry,
                &AmountExpr::Fixed(3),
                &root_path,
            )
            .unwrap() else {
                panic!("expected pending discover choice");
            };
            let PendingInstruction::Discover { request } = decision.continuation.pending else {
                panic!("expected PendingInstruction::Discover");
            };
            assert_eq!(
                state.object(request.hit.object).unwrap().definition.as_str(),
                EQUAL_MV_ID
            );
            assert_eq!(request.missed.len(), 4);
            resume_discover(&mut state, &catalog, &entry, request, &reply(DISCOVER_OPTION_HAND))
                .unwrap();
            let lib = state.library_objects(CASTER).unwrap();
            assert_eq!(state.object(lib[0]).unwrap().definition.as_str(), KEEPER_ID);
            let bottom = lib[1..]
                .iter()
                .map(|&r| state.object(r).unwrap().definition.as_str().to_owned())
                .collect();
            (bottom, state.rng_position(Some(DISCOVER_BOTTOM_RNG_STREAM)))
        };

        let (order_a, rng_a) = run_once(12345);
        let (order_b, rng_b) = run_once(12345);
        assert_eq!(order_a, order_b);
        assert_eq!(rng_a, rng_b);
        assert!(rng_a > 0);
    }

    #[test]
    fn discover_rejects_invalid_reply_and_wrong_actor() {
        let catalog = test_catalog();
        let (mut state, entry) = test_state(&catalog, 9, &[EQUAL_MV_ID]);
        let root_path = InstructionPath::flat(0).unwrap();
        let EffectProgress::Pending(decision) = execute_discover(
            &mut state,
            &catalog,
            &entry,
            &AmountExpr::Fixed(3),
            &root_path,
        )
        .unwrap() else {
            panic!("expected pending discover choice");
        };
        let PendingInstruction::Discover { request } = decision.continuation.pending else {
            panic!("expected PendingInstruction::Discover");
        };
        let mut wrong_actor = request.clone();
        wrong_actor.actor = OPPONENT;
        assert!(wrong_actor.validate(&state, &entry).is_err());

        assert!(
            resume_discover(&mut state, &catalog, &entry, request, &reply("bogus")).is_err()
        );
    }
}
