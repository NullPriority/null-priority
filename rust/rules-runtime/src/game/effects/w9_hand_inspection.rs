//! Reusable, hidden-info-safe hand inspection primitives.
//!
//! Provides composable building blocks for cards that reveal an opponent's
//! hand, choose a card matching a filter (Thoughtseize, Duress, Tidehollow
//! Sculler, etc.), and optionally exile the chosen card linked to the source
//! permanent via `state::exile_links` (CR 610.3).
//!
//! All viewer and reply entrypoints enforce strict `ErrorCode::ForeignPilot`
//! checks before exposing any card identity or mutating `State`. All zone
//! movements flow through the ordinary `events::prepare_zone_with_options` /
//! `events::commit_zone_change_with_demands` pipeline.

#![allow(dead_code)]

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use super::effect_error;
use crate::game::artifacts::{CardType, Catalog};
use crate::game::events::{
    self, DepartureDemand, EventId, ZoneArrival, ZoneContinuation, ZoneOptions, ZoneProgress,
    ZoneProposal,
};
use crate::game::layers;
use crate::game::scheduler::StackEntry;
use crate::game::state::{ExileLinkLifetime, ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Selection, Target};

/// Wire choice slot ID for selecting a card from an inspected opponent hand.
pub(crate) const HAND_INSPECTION_SLOT: &str = "hand_inspection_card";

/// Closed filter predicate for selecting cards from a revealed hand.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum HandCardFilter {
    /// Any card in hand (no type restriction).
    #[default]
    Any,
    /// Thoughtseize-style: any nonland card.
    Nonland,
    /// Duress-style: any noncreature, nonland card.
    NoncreatureNonland,
    /// Matches if the card has at least one of the listed card types.
    AnyOfTypes { types: Vec<CardType> },
    /// Matches if the card has none of the listed card types.
    NoneOfTypes { types: Vec<CardType> },
}

impl HandCardFilter {
    /// Evaluate whether `object` satisfies this filter under current layers.
    ///
    /// Returns `Ok(false)` when the object has no live characteristics (e.g.
    /// left the zone or is unrecognized).
    pub(crate) fn matches(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<bool, Error> {
        let Some(facts) = layers::current_characteristics(state, catalog, object)? else {
            return Ok(false);
        };
        Ok(match self {
            Self::Any => true,
            Self::Nonland => !facts.has_type(CardType::Land),
            Self::NoncreatureNonland => {
                !facts.has_type(CardType::Creature) && !facts.has_type(CardType::Land)
            }
            Self::AnyOfTypes { types } => types.iter().any(|card_type| facts.has_type(*card_type)),
            Self::NoneOfTypes { types } => types.iter().all(|card_type| !facts.has_type(*card_type)),
        })
    }
}

/// Serializable record of one card exposed by a hand reveal.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct RevealedHandCard {
    pub(crate) object: ObjectRef,
    pub(crate) definition: String,
    pub(crate) owner: SeatId,
}

/// Hidden-info-safe snapshot of a revealed hand.
///
/// Card identities are only accessible through [`RevealedHand::cards_for_viewer`],
/// which enforces `ErrorCode::ForeignPilot` for any unauthorized seat when
/// `public` is `false`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct RevealedHand {
    pub(crate) target_owner: SeatId,
    pub(crate) authorized_viewer: SeatId,
    pub(crate) public: bool,
    pub(crate) source: Option<ObjectRef>,
    cards: Vec<RevealedHandCard>,
}

impl RevealedHand {
    /// Return the exact revealed card list if `viewer` is authorized to see it.
    ///
    /// When `public` is `true`, every seat may inspect the snapshot. Otherwise,
    /// only `authorized_viewer` and `target_owner` may read it; any other seat
    /// is rejected with `ErrorCode::ForeignPilot`.
    pub(crate) fn cards_for_viewer(&self, viewer: SeatId) -> Result<&[RevealedHandCard], Error> {
        if !self.public && viewer != self.authorized_viewer && viewer != self.target_owner {
            return Err(foreign_pilot_error(
                "revealed hand belongs to another pilot",
                self.source,
                Some(self.authorized_viewer),
            ));
        }
        Ok(&self.cards)
    }

    /// Return the exact `ObjectRef` occurrences in hand order for an authorized viewer.
    pub(crate) fn objects_for_viewer(&self, viewer: SeatId) -> Result<Vec<ObjectRef>, Error> {
        Ok(self
            .cards_for_viewer(viewer)?
            .iter()
            .map(|card| card.object)
            .collect())
    }

    /// Number of cards captured in the reveal (public metadata).
    pub(crate) fn len(&self) -> usize {
        self.cards.len()
    }

    /// Whether the revealed hand was empty (public metadata).
    pub(crate) fn is_empty(&self) -> bool {
        self.cards.is_empty()
    }
}

/// Reveal `target_owner`'s current hand to `viewer` (or publicly if `public`).
///
/// Fails closed if `target_owner` or `viewer` is not currently in the game.
/// Preserves exact `ObjectRef` occurrence identities for downstream selection
/// and exile-linking without mutating `State`.
pub(crate) fn reveal_hand(
    state: &State,
    viewer: SeatId,
    target_owner: SeatId,
    source: Option<ObjectRef>,
    public: bool,
) -> Result<RevealedHand, Error> {
    state
        .require_live_seat(viewer, "hand reveal viewer is out of the game")
        .map_err(|error| Error::new(ErrorCode::IllegalAction, error.to_string()))?;
    let objects = state
        .hand_objects(target_owner)
        .map_err(|error| Error::new(ErrorCode::IllegalAction, error.to_string()))?;
    let mut cards = Vec::with_capacity(objects.len());
    for object in objects {
        let card = state
            .object(object)
            .map_err(|error| Error::new(ErrorCode::InvalidState, error.to_string()))?;
        cards.push(RevealedHandCard {
            object,
            definition: card.definition.clone(),
            owner: card.owner,
        });
    }
    Ok(RevealedHand {
        target_owner,
        authorized_viewer: viewer,
        public,
        source,
        cards,
    })
}

/// Serializable held decision for choosing one card from a revealed opponent hand.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct HandInspectionOffer {
    pub(crate) stack: Option<StackId>,
    pub(crate) source: Option<ObjectRef>,
    pub(crate) actor: SeatId,
    pub(crate) target_owner: SeatId,
    pub(crate) filter: HandCardFilter,
    pub(crate) optional: bool,
    pub(crate) revealed: RevealedHand,
    eligible: Vec<ObjectRef>,
}

impl HandInspectionOffer {
    /// Return the eligible candidates authorized for `viewer`.
    ///
    /// Rejects any seat other than `self.actor` with `ErrorCode::ForeignPilot`
    /// so foreign seats cannot probe which cards matched the filter.
    pub(crate) fn eligible_for_viewer(&self, viewer: SeatId) -> Result<&[ObjectRef], Error> {
        if viewer != self.actor {
            return Err(foreign_pilot_error(
                "hand inspection offer belongs to another pilot",
                self.source,
                Some(self.actor),
            ));
        }
        Ok(&self.eligible)
    }

    /// Build the closed-domain `ChoiceSlot` for `viewer`.
    ///
    /// Rejects any seat other than `self.actor` with `ErrorCode::ForeignPilot`.
    pub(crate) fn choice_slot_for_viewer(&self, viewer: SeatId) -> Result<ChoiceSlot, Error> {
        let eligible = self.eligible_for_viewer(viewer)?;
        Ok(ChoiceSlot {
            id: HAND_INSPECTION_SLOT.into(),
            min: u16::from(!self.optional && !eligible.is_empty()),
            max: u16::from(!eligible.is_empty()),
            options: eligible
                .iter()
                .copied()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        })
    }

    /// Re-verify that the revealed hand snapshot and eligible objects are still
    /// live in `target_owner`'s hand before accepting a resumed reply.
    pub(crate) fn validate_live(&self, state: &State, catalog: &Catalog) -> Result<(), Error> {
        let current_hand = state
            .hand_objects(self.target_owner)
            .map_err(|error| Error::new(ErrorCode::InvalidState, error.to_string()))?;
        let revealed_objects: Vec<ObjectRef> =
            self.revealed.cards.iter().map(|card| card.object).collect();
        if current_hand != revealed_objects {
            return Err(Error::new(
                ErrorCode::StaleDecision,
                "inspected opponent hand changed before choice resolution",
            ));
        }
        for &object in &self.eligible {
            if !self.filter.matches(state, catalog, object)? {
                return Err(Error::new(
                    ErrorCode::StaleDecision,
                    "eligible card no longer satisfies hand inspection filter",
                ));
            }
        }
        Ok(())
    }

    /// Strictly validate `actor` and `selection` against this closed offer.
    ///
    /// Enforces `ErrorCode::ForeignPilot` first (before checking slot shape or
    /// domain membership), rejects stale state, extra/missing slots, duplicate
    /// selections, and forged or filtered-out `ObjectRef` values.
    pub(crate) fn accept_selection(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<Option<ObjectRef>, Error> {
        if actor != self.actor {
            return Err(foreign_pilot_error(
                "hand inspection reply belongs to another pilot",
                self.source,
                Some(self.actor),
            ));
        }
        self.validate_live(state, catalog)?;
        let values = match selection.choices.as_slice() {
            [choice] if choice.slot == HAND_INSPECTION_SLOT => choice.values.as_slice(),
            _ => {
                return Err(slot_error(
                    "expected exactly the offered hand_inspection_card slot",
                    self.source,
                    Some(self.actor),
                ));
            }
        };
        if values.is_empty() {
            if self.optional || self.eligible.is_empty() {
                return Ok(None);
            }
            return Err(slot_error(
                "hand inspection requires choosing one eligible card",
                self.source,
                Some(self.actor),
            ));
        }
        let [ChoiceValue::Target {
            target: Target::Object { object },
        }] = values
        else {
            return Err(slot_error(
                "expected exactly one object target from the revealed hand",
                self.source,
                Some(self.actor),
            ));
        };
        let allowed: BTreeSet<ObjectRef> = self.eligible.iter().copied().collect();
        if !allowed.contains(object) {
            return Err(slot_error(
                "selected card was not an eligible choice in the revealed hand",
                self.source,
                Some(self.actor),
            ));
        }
        Ok(Some(*object))
    }
}

/// Prepare a hidden-info-safe offer for `actor` to choose a card matching
/// `filter` from `target_owner`'s hand.
///
/// Rejects self-inspection (`actor == target_owner`) unless callers use
/// `state::private_domains` directly; this primitive is specifically for
/// opponent hand inspection.
pub(crate) fn choose_from_opponent_hand(
    state: &State,
    catalog: &Catalog,
    stack: Option<StackId>,
    source: Option<ObjectRef>,
    actor: SeatId,
    target_owner: SeatId,
    filter: HandCardFilter,
    optional: bool,
    public: bool,
) -> Result<HandInspectionOffer, Error> {
    if actor == target_owner {
        return Err(Error::new(
            ErrorCode::IllegalAction,
            "choose_from_opponent_hand requires target_owner to be an opponent",
        ));
    }
    let revealed = reveal_hand(state, actor, target_owner, source, public)?;
    let mut eligible = Vec::new();
    for card in revealed.cards_for_viewer(actor)? {
        if filter.matches(state, catalog, card.object)? {
            eligible.push(card.object);
        }
    }
    Ok(HandInspectionOffer {
        stack,
        source,
        actor,
        target_owner,
        filter,
        optional,
        revealed,
        eligible,
    })
}

/// Outcome of [`exile_hand_card_until_source_leaves`].
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) enum ExileHandOutcome {
    /// CR 610.3: source left the battlefield before exile committed; nothing exiled.
    SourceAlreadyDeparted,
    /// Card was exiled through the ordinary zone pipeline and linked in `state::exile_links`.
    Exiled { arrival: ZoneArrival },
    /// Ordinary zone-change pipeline suspended for a replacement choice.
    Awaiting { continuation: ZoneContinuation },
}

/// Exile `chosen` from `target_owner`'s hand and link it to `source` using
/// `state::exile_links` with `ExileLinkLifetime::ReturnOnSourceDeparture` (CR 610.3).
///
/// Enforces:
/// - `ErrorCode::ForeignPilot` when `caller != offer_actor`
/// - CR 610.3: if `source` is no longer on the battlefield before movement,
///   returns `Ok(ExileHandOutcome::SourceAlreadyDeparted)` without exiling or
///   binding any link.
/// - Exact hand membership: `chosen` must currently be in `target_owner`'s hand.
/// - Ordinary zone pipeline (`events::prepare_zone_with_options` /
///   `events::commit_zone_change_with_demands`) and `State::bind_card_exile_links`.
///
/// Note: Tidehollow Sculler returns the exiled card to its owner's *hand* when
/// the source leaves the battlefield (whereas Banishing Light returns to the
/// battlefield). Callers wiring Tidehollow Sculler into the scheduler should
/// route its LTB trigger / departure return destination to `Zone::Hand` while
/// reusing the `State::exile_links` record bound here.
pub(crate) fn exile_hand_card_until_source_leaves(
    state: &mut State,
    catalog: &Catalog,
    entry: Option<&StackEntry>,
    source: ObjectRef,
    offer_actor: SeatId,
    caller: SeatId,
    target_owner: SeatId,
    chosen: ObjectRef,
    cause: Option<EventId>,
) -> Result<ExileHandOutcome, Error> {
    if caller != offer_actor {
        return Err(foreign_pilot_error(
            "exile from opponent hand belongs to another pilot",
            Some(source),
            Some(offer_actor),
        ));
    }
    if !state.recognized_incarnation(source) {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "linked hand exile references an unrecognized source incarnation",
        ));
    }
    // CR 610.3: if the source already left the battlefield before resolution,
    // no card is exiled and no link is created.
    if !matches!(state.object(source), Ok(card) if card.zone == Zone::Battlefield) {
        return Ok(ExileHandOutcome::SourceAlreadyDeparted);
    }
    let chosen_card = state
        .object(chosen)
        .map_err(|error| Error::new(ErrorCode::StaleDecision, error.to_string()))?;
    if chosen_card.owner != target_owner || chosen_card.zone != Zone::Hand {
        return Err(Error::new(
            ErrorCode::StaleDecision,
            "chosen card is no longer in the target opponent's hand",
        ));
    }

    let proposal = ZoneProposal::for_object(state, chosen, Zone::Exile, None)
        .map_err(|error| map_event_error(entry, error))?;
    let mut demands = BTreeMap::new();
    demands.insert(proposal.object, DepartureDemand::default());
    let options = ZoneOptions {
        cause,
        ..ZoneOptions::default()
    };
    let progress = events::prepare_zone_with_options(state, catalog, vec![proposal], options)
        .map_err(|error| map_event_error(entry, error))?;
    match progress {
        ZoneProgress::Complete(draft) => {
            let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, demands)
                .map_err(|error| map_event_error(entry, error))?;
            // CR 610.3: recheck source presence on commit before binding.
            if matches!(state.object(source), Ok(card) if card.zone == Zone::Battlefield) {
                state
                    .bind_card_exile_links(
                        source,
                        ExileLinkLifetime::ReturnOnSourceDeparture,
                        &arrivals,
                    )
                    .map_err(|error| map_state_error(entry, error))?;
            }
            let arrival = arrivals
                .into_iter()
                .next()
                .ok_or_else(|| Error::new(ErrorCode::InvalidState, "exile commit produced no arrival"))?;
            Ok(ExileHandOutcome::Exiled { arrival })
        }
        ZoneProgress::Awaiting(continuation) => Ok(ExileHandOutcome::Awaiting { continuation }),
    }
}

fn foreign_pilot_error(
    detail: &'static str,
    source: Option<ObjectRef>,
    controller: Option<SeatId>,
) -> Error {
    Error::new(ErrorCode::ForeignPilot, detail).with_context(ErrorContext {
        slot: Some(HAND_INSPECTION_SLOT.into()),
        source,
        ability: None,
        controller,
    })
}

fn slot_error(
    detail: &'static str,
    source: Option<ObjectRef>,
    controller: Option<SeatId>,
) -> Error {
    Error::new(ErrorCode::InvalidSelection, detail).with_context(ErrorContext {
        slot: Some(HAND_INSPECTION_SLOT.into()),
        source,
        ability: None,
        controller,
    })
}

fn map_event_error(entry: Option<&StackEntry>, error: events::EventError) -> Error {
    match entry {
        Some(entry) => effect_error(entry, error),
        None => Error::new(ErrorCode::InvalidState, error.to_string()),
    }
}

fn map_state_error(entry: Option<&StackEntry>, error: crate::game::state::StateError) -> Error {
    match entry {
        Some(entry) => effect_error(entry, error),
        None => Error::new(ErrorCode::InvalidState, error.to_string()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationResult,
        ActivationSpec, ActivationTiming, CardDefinition, CardProvenance, CardType, ManaColor,
        ManaCost, ManaOutput, Operation, fixture_catalog_v6_with_tokens,
    };
    use crate::game::scheduler::Step;
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
    use crate::game::wire::ChoiceInput;

    const ALICE: SeatId = SeatId(0);
    const BOB: SeatId = SeatId(1);
    const CAROL: SeatId = SeatId(2);

    const SCULLER: &str = "90000000-0000-0000-0000-000000000001";
    const LAND_CARD: &str = "90000000-0000-0000-0000-000000000002";
    const CREATURE_CARD: &str = "90000000-0000-0000-0000-000000000003";
    const INSTANT_CARD: &str = "90000000-0000-0000-0000-000000000004";

    fn card_def(id: &str, name: &str, card_types: Vec<CardType>) -> CardDefinition {
        let is_creature = card_types.contains(&CardType::Creature);
        let is_land = card_types.contains(&CardType::Land);
        let is_instant = card_types.contains(&CardType::Instant);
        let pin = "1".repeat(64);
        let ability = if is_land {
            AbilityDefinition {
                id: format!("{id}:mana"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        spend_restriction: None,
                        requirements: Default::default(),
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: true,
                            sacrifice_source: false,
                            exile_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                        },
                        result: ActivationResult::Mana(ManaOutput::FixedBundle([
                            0, 0, 1, 0, 0, 0,
                        ])),
                    },
                },
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                target_groups: vec![],
            }
        } else {
            AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: if is_instant {
                    vec![Operation::Draw { amount: 1 }]
                } else {
                    vec![]
                },
                costs: None,
                modes: vec![],
                mode_count: None,
                target_groups: vec![],
            }
        };
        CardDefinition {
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types,
            legendary: false,
            basic: is_land,
            token: false,
            subtypes: if is_land { vec![name.into()] } else { vec![] },
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: if is_land {
                vec![]
            } else {
                vec![ManaColor::Black]
            },
            color_identity: vec![ManaColor::Black],
            mana_cost: (!is_land).then_some(ManaCost {
                generic: 1,
                colored: [0, 0, 1, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![ability],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn fixture(players: usize, cards: Vec<FixtureCard>) -> (Catalog, State) {
        let defs = vec![
            card_def(SCULLER, "Tidehollow Sculler", vec![CardType::Artifact, CardType::Creature]),
            card_def(LAND_CARD, "Swamp", vec![CardType::Land]),
            card_def(CREATURE_CARD, "Grizzly Bears", vec![CardType::Creature]),
            card_def(INSTANT_CARD, "Opt", vec![CardType::Instant]),
        ];
        let catalog = fixture_catalog_v6_with_tokens(defs, vec![]).unwrap();
        let fixture_players = (0..players)
            .map(|idx| FixturePlayer {
                label: format!("P{idx}"),
                life: 40,
            })
            .collect();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w9-hand-inspection-unit".into(),
                seed: 42,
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

    fn fc(definition: &str, owner: SeatId, zone: Zone) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        }
    }

    fn find_ref(state: &State, owner: SeatId, zone: Zone, definition: &str) -> ObjectRef {
        state
            .objects_in(owner, zone)
            .iter()
            .copied()
            .find_map(|id| {
                let card = state.card(id)?;
                (card.definition == definition).then_some(card.reference())
            })
            .expect("fixture card present")
    }

    fn select_card(object: ObjectRef) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: HAND_INSPECTION_SLOT.into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object },
                }],
            }],
        }
    }

    #[test]
    fn reveal_hand_enforces_foreign_pilot_privacy_unless_public() {
        let (_catalog, state) = fixture(
            3,
            vec![
                fc(LAND_CARD, BOB, Zone::Hand),
                fc(CREATURE_CARD, BOB, Zone::Hand),
            ],
        );

        let private_reveal = reveal_hand(&state, ALICE, BOB, None, false).unwrap();
        assert_eq!(private_reveal.len(), 2);
        assert_eq!(private_reveal.objects_for_viewer(ALICE).unwrap().len(), 2);
        assert_eq!(private_reveal.objects_for_viewer(BOB).unwrap().len(), 2);
        let err = private_reveal.objects_for_viewer(CAROL).unwrap_err();
        assert_eq!(err.code, ErrorCode::ForeignPilot);

        let public_reveal = reveal_hand(&state, ALICE, BOB, None, true).unwrap();
        assert_eq!(public_reveal.objects_for_viewer(CAROL).unwrap().len(), 2);
    }

    #[test]
    fn thoughtseize_filter_accepts_nonland_and_rejects_land_and_foreign_pilot() {
        let (catalog, state) = fixture(
            3,
            vec![
                fc(LAND_CARD, BOB, Zone::Hand),
                fc(CREATURE_CARD, BOB, Zone::Hand),
                fc(INSTANT_CARD, BOB, Zone::Hand),
            ],
        );
        let land = find_ref(&state, BOB, Zone::Hand, LAND_CARD);
        let creature = find_ref(&state, BOB, Zone::Hand, CREATURE_CARD);
        let instant = find_ref(&state, BOB, Zone::Hand, INSTANT_CARD);

        let offer = choose_from_opponent_hand(
            &state,
            &catalog,
            None,
            None,
            ALICE,
            BOB,
            HandCardFilter::Nonland,
            false,
            false,
        )
        .unwrap();

        assert_eq!(offer.eligible_for_viewer(ALICE).unwrap(), &[creature, instant]);
        assert_eq!(
            offer.eligible_for_viewer(CAROL).unwrap_err().code,
            ErrorCode::ForeignPilot
        );
        assert_eq!(
            offer
                .accept_selection(&state, &catalog, CAROL, &select_card(creature))
                .unwrap_err()
                .code,
            ErrorCode::ForeignPilot
        );
        assert_eq!(
            offer
                .accept_selection(&state, &catalog, ALICE, &select_card(land))
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(
            offer
                .accept_selection(&state, &catalog, ALICE, &select_card(creature))
                .unwrap(),
            Some(creature)
        );
    }

    #[test]
    fn duress_filter_accepts_only_noncreature_nonland_cards() {
        let (catalog, state) = fixture(
            2,
            vec![
                fc(LAND_CARD, BOB, Zone::Hand),
                fc(CREATURE_CARD, BOB, Zone::Hand),
                fc(INSTANT_CARD, BOB, Zone::Hand),
            ],
        );
        let creature = find_ref(&state, BOB, Zone::Hand, CREATURE_CARD);
        let land = find_ref(&state, BOB, Zone::Hand, LAND_CARD);
        let instant = find_ref(&state, BOB, Zone::Hand, INSTANT_CARD);

        let offer = choose_from_opponent_hand(
            &state,
            &catalog,
            None,
            None,
            ALICE,
            BOB,
            HandCardFilter::NoncreatureNonland,
            false,
            false,
        )
        .unwrap();

        assert_eq!(offer.eligible_for_viewer(ALICE).unwrap(), &[instant]);
        assert_eq!(
            offer
                .accept_selection(&state, &catalog, ALICE, &select_card(creature))
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(
            offer
                .accept_selection(&state, &catalog, ALICE, &select_card(land))
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(
            offer
                .accept_selection(&state, &catalog, ALICE, &select_card(instant))
                .unwrap(),
            Some(instant)
        );
    }

    #[test]
    fn tidehollow_sculler_exiles_and_links_cr610_3_and_skips_if_source_left() {
        let (catalog, mut state) = fixture(
            3,
            vec![
                fc(SCULLER, ALICE, Zone::Battlefield),
                fc(INSTANT_CARD, BOB, Zone::Hand),
            ],
        );
        let sculler = find_ref(&state, ALICE, Zone::Battlefield, SCULLER);
        let instant = find_ref(&state, BOB, Zone::Hand, INSTANT_CARD);

        // Foreign caller rejected before any mutation.
        let err = exile_hand_card_until_source_leaves(
            &mut state, &catalog, None, sculler, ALICE, CAROL, BOB, instant, None,
        )
        .unwrap_err();
        assert_eq!(err.code, ErrorCode::ForeignPilot);
        assert!(state.all_exile_links().is_empty());

        // Authorized exile binds ReturnOnSourceDeparture link in state::exile_links.
        let outcome = exile_hand_card_until_source_leaves(
            &mut state, &catalog, None, sculler, ALICE, ALICE, BOB, instant, None,
        )
        .unwrap();
        let ExileHandOutcome::Exiled { arrival } = outcome else {
            panic!("expected Exiled outcome");
        };
        assert_eq!(arrival.destination, Zone::Exile);
        assert!(state.is_exile_link_subject(arrival.object));
        assert!(state.has_exile_links_for_source(
            sculler,
            ExileLinkLifetime::ReturnOnSourceDeparture
        ));

        // Returning the exiled card to hand automatically clears the subject link.
        let _returned = state
            .move_object(arrival.object, Zone::Hand, Some(BOB))
            .unwrap();
        assert!(!state.has_any_exile_links_for_source(sculler));

        // CR 610.3: if source leaves before resolution, nothing is exiled or linked.
        let (catalog2, mut state2) = fixture(
            2,
            vec![
                fc(SCULLER, ALICE, Zone::Battlefield),
                fc(INSTANT_CARD, BOB, Zone::Hand),
            ],
        );
        let sculler2 = find_ref(&state2, ALICE, Zone::Battlefield, SCULLER);
        let instant2 = find_ref(&state2, BOB, Zone::Hand, INSTANT_CARD);
        let _departed = state2.move_object(sculler2, Zone::Graveyard, None).unwrap();
        let skipped = exile_hand_card_until_source_leaves(
            &mut state2, &catalog2, None, sculler2, ALICE, ALICE, BOB, instant2, None,
        )
        .unwrap();
        assert_eq!(skipped, ExileHandOutcome::SourceAlreadyDeparted);
        assert!(state2.all_exile_links().is_empty());
    }

    #[test]
    fn offer_and_reveal_survive_save_reopen_round_trip() {
        let (catalog, state) = fixture(
            3,
            vec![
                fc(LAND_CARD, BOB, Zone::Hand),
                fc(INSTANT_CARD, BOB, Zone::Hand),
            ],
        );
        let instant = find_ref(&state, BOB, Zone::Hand, INSTANT_CARD);
        let offer = choose_from_opponent_hand(
            &state,
            &catalog,
            None,
            None,
            ALICE,
            BOB,
            HandCardFilter::Nonland,
            false,
            false,
        )
        .unwrap();

        let json = serde_json::to_string(&offer).unwrap();
        let reopened: HandInspectionOffer = serde_json::from_str(&json).unwrap();
        assert_eq!(reopened, offer);
        assert_eq!(
            reopened.revealed.objects_for_viewer(CAROL).unwrap_err().code,
            ErrorCode::ForeignPilot
        );
        assert_eq!(
            reopened
                .accept_selection(&state, &catalog, ALICE, &select_card(instant))
                .unwrap(),
            Some(instant)
        );
    }
}
