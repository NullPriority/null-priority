//! Typed bodies of source-independent abilities on the ordinary stack.

use super::designations::{
    DayNightChange, DayNightDesignation, DesignationChange, DesignationState, TransformOutcome,
    TransformTracker, compute_day_night_transition, sync_daybound_nightbound,
};
use super::{effect_error, invalid_state};
use crate::game::artifacts::Catalog;
use crate::game::events;
use crate::game::scheduler::StackEntry;
use crate::game::state::{SeatId, State};
use crate::game::wire::Error;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum IntrinsicRule {
    MonarchDraw,
    AcquireMonarch { player: SeatId },
    DayNightCheck,
    SetDayNight { designation: DayNightDesignation },
}

impl IntrinsicRule {
    pub(crate) fn label(self) -> &'static str {
        match self {
            Self::MonarchDraw => "Monarch draw",
            Self::AcquireMonarch { .. } => "Monarch transfer",
            Self::DayNightCheck => "Day/night transition check",
            Self::SetDayNight {
                designation: DayNightDesignation::Day,
            } => "Become day",
            Self::SetDayNight {
                designation: DayNightDesignation::Night,
            } => "Become night",
        }
    }

    pub(crate) const fn is_monarch_rule(self) -> bool {
        matches!(self, Self::MonarchDraw | Self::AcquireMonarch { .. })
    }

    pub(crate) const fn is_day_night_rule(self) -> bool {
        matches!(self, Self::DayNightCheck | Self::SetDayNight { .. })
    }

    pub(crate) const fn target_seat(self) -> Option<SeatId> {
        match self {
            Self::AcquireMonarch { player } => Some(player),
            Self::MonarchDraw | Self::DayNightCheck | Self::SetDayNight { .. } => None,
        }
    }

    pub(crate) fn validate(self, state: &State) -> Result<(), Error> {
        if let Self::AcquireMonarch { player } = self {
            if !state
                .player(player)
                .is_ok_and(|candidate| candidate.in_game)
            {
                return Err(invalid_state(
                    "intrinsic monarch transfer targets a departed or unknown seat",
                ));
            }
        }
        Ok(())
    }

    /// Execute a monarch intrinsic rule against the authoritative `State` and
    /// `DesignationState`. Returns `true` when state changed (card drawn or
    /// monarch holder changed).
    pub(crate) fn execute_monarch(
        self,
        state: &mut State,
        catalog: &Catalog,
        designations: &mut DesignationState,
        entry: Option<&StackEntry>,
    ) -> Result<bool, Error> {
        match self {
            Self::MonarchDraw => {
                // CR 724.2a: draw for the monarch at trigger time (entry controller),
                // falling back to the current monarch when invoked without a stack entry.
                let Some(monarch) = entry
                    .map(|active| active.object.controller)
                    .or_else(|| designations.monarch())
                else {
                    return Ok(false);
                };
                if !state.player(monarch)?.in_game {
                    return Ok(false);
                }
                let drawn = state.draw(monarch, 1).map_err(|error| match entry {
                    Some(active) => effect_error(active, error),
                    None => Error::from(error),
                })?;
                if drawn.is_empty() {
                    return Ok(false);
                }
                events::publish_committed_draw(
                    state,
                    catalog,
                    monarch,
                    events::DrawMode::DuringPlay,
                )
                .map_err(|error| match entry {
                    Some(active) => effect_error(active, error),
                    None => Error::from(error),
                })?;
                Ok(true)
            }
            Self::AcquireMonarch { player } => {
                // CR 724.2b: if the recipient left the game before resolution, no-op.
                if !state.player(player)?.in_game {
                    return Ok(false);
                }
                if designations.monarch() == Some(player) {
                    return Ok(false);
                }
                let change = DesignationChange::new(designations.monarch(), Some(player));
                designations
                    .apply_monarch(state, change)
                    .map_err(|error| match entry {
                        Some(active) => effect_error(active, error),
                        None => Error::from(error),
                    })?;
                Ok(true)
            }
            Self::DayNightCheck | Self::SetDayNight { .. } => Err(invalid_state(
                "day/night intrinsic rule requires execute_day_night",
            )),
        }
    }

    /// Execute a day/night intrinsic rule and transform all matching tracked
    /// daybound/nightbound permanents in place (CR 702.145 / CR 730).
    pub(crate) fn execute_day_night(
        self,
        state: &mut State,
        catalog: &Catalog,
        designations: &mut DesignationState,
        tracker: &mut TransformTracker,
        previous_active_spells_cast: u32,
    ) -> Result<Vec<TransformOutcome>, Error> {
        let change = match self {
            Self::DayNightCheck => {
                compute_day_night_transition(designations.day_night(), previous_active_spells_cast)
            }
            Self::SetDayNight { designation } => {
                (designations.day_night() != Some(designation))
                    .then(|| DayNightChange::new(designations.day_night(), designation))
            }
            Self::MonarchDraw | Self::AcquireMonarch { .. } => {
                return Err(invalid_state(
                    "monarch intrinsic rule requires execute_monarch",
                ));
            }
        };
        let Some(change) = change else {
            return Ok(Vec::new());
        };
        designations.apply_day_night(change)?;
        sync_daybound_nightbound(state, catalog, designations, tracker)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost,
        fixture_ability, fixture_catalog_v6,
    };
    use crate::game::effects::designations::{FaceState, TransformFaceState};
    use crate::game::events::EventKind;
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, Zone};
    use crate::game::wire::ErrorCode;

    const ALICE: SeatId = SeatId(0);
    const BOB: SeatId = SeatId(1);
    const FRONT_ID: &str = "10000000-0000-0000-0000-000000000011";
    const BACK_ID: &str = "10000000-0000-0000-0000-000000000012";

    fn creature_def(id: &str) -> CardDefinition {
        let pin = "0".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: "Fixture Creature".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["Bear".into()],
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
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

    fn fixture_card(definition: &str, owner: SeatId, zone: Zone) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        }
    }

    fn fixture_world(cards: Vec<FixtureCard>) -> (Catalog, State) {
        let catalog = fixture_catalog_v6(vec![creature_def(FRONT_ID), creature_def(BACK_ID)])
            .expect("v6 fixture catalog should validate");
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-intrinsic-rules".into(),
                seed: 1,
                first_player: ALICE,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Alice".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "Bob".into(),
                        life: 40,
                    },
                ],
                cards,
            },
        )
        .expect("fixture state should validate");
        (catalog, state)
    }

    #[test]
    fn metadata_helpers_and_serde_roundtrip() {
        let cases = [
            (
                IntrinsicRule::MonarchDraw,
                "Monarch draw",
                true,
                false,
                None,
            ),
            (
                IntrinsicRule::AcquireMonarch { player: ALICE },
                "Monarch transfer",
                true,
                false,
                Some(ALICE),
            ),
            (
                IntrinsicRule::DayNightCheck,
                "Day/night transition check",
                false,
                true,
                None,
            ),
            (
                IntrinsicRule::SetDayNight {
                    designation: DayNightDesignation::Day,
                },
                "Become day",
                false,
                true,
                None,
            ),
            (
                IntrinsicRule::SetDayNight {
                    designation: DayNightDesignation::Night,
                },
                "Become night",
                false,
                true,
                None,
            ),
        ];

        for (rule, label, is_monarch, is_day_night, target_seat) in cases {
            assert_eq!(rule.label(), label);
            assert_eq!(rule.is_monarch_rule(), is_monarch);
            assert_eq!(rule.is_day_night_rule(), is_day_night);
            assert_eq!(rule.target_seat(), target_seat);

            let json = serde_json::to_string(&rule).expect("serialize intrinsic rule");
            let decoded: IntrinsicRule =
                serde_json::from_str(&json).expect("deserialize intrinsic rule");
            assert_eq!(decoded, rule);
        }

        assert_eq!(
            serde_json::to_string(&IntrinsicRule::SetDayNight {
                designation: DayNightDesignation::Night,
            })
            .unwrap(),
            r#"{"kind":"set_day_night","designation":"night"}"#,
        );
        // Serde's `deny_unknown_fields` on internally tagged enums does not
        // reject extra fields on unit variants; struct variants do reject them.
        assert_eq!(
            serde_json::from_str::<IntrinsicRule>(r#"{"kind":"monarch_draw","extra":true}"#)
                .unwrap(),
            IntrinsicRule::MonarchDraw
        );
        assert!(
            serde_json::from_str::<IntrinsicRule>(
                r#"{"kind":"acquire_monarch","player":0,"extra":true}"#
            )
            .is_err()
        );
        assert!(
            serde_json::from_str::<IntrinsicRule>(
                r#"{"kind":"set_day_night","designation":"twilight"}"#
            )
            .is_err()
        );
    }

    #[test]
    fn monarch_transfer_and_draw_semantics() {
        let (catalog, mut state) = fixture_world(vec![fixture_card(FRONT_ID, ALICE, Zone::Library)]);
        let mut designations = DesignationState::default();

        let cursor = events::tail(&state);
        assert!(
            !IntrinsicRule::MonarchDraw
                .execute_monarch(&mut state, &catalog, &mut designations, None)
                .unwrap()
        );
        assert_eq!(state.objects_in(ALICE, Zone::Library).len(), 1);
        assert!(events::events_after(&state, cursor).is_empty());

        assert!(
            IntrinsicRule::AcquireMonarch { player: ALICE }
                .execute_monarch(&mut state, &catalog, &mut designations, None)
                .unwrap()
        );
        assert_eq!(designations.monarch(), Some(ALICE));
        assert!(
            !IntrinsicRule::AcquireMonarch { player: ALICE }
                .execute_monarch(&mut state, &catalog, &mut designations, None)
                .unwrap()
        );

        let before_draw = events::tail(&state);
        assert!(
            IntrinsicRule::MonarchDraw
                .execute_monarch(&mut state, &catalog, &mut designations, None)
                .unwrap()
        );
        assert_eq!(state.objects_in(ALICE, Zone::Library).len(), 0);
        assert_eq!(state.objects_in(ALICE, Zone::Hand).len(), 1);
        let drawn_events = events::events_after(&state, before_draw);
        assert_eq!(drawn_events.len(), 1);
        assert!(matches!(
            drawn_events[0].kind,
            EventKind::CardDrawn { seat: ALICE, .. }
        ));

        let before_empty = events::tail(&state);
        assert!(
            !IntrinsicRule::MonarchDraw
                .execute_monarch(&mut state, &catalog, &mut designations, None)
                .unwrap()
        );
        assert!(events::events_after(&state, before_empty).is_empty());

        assert!(
            IntrinsicRule::AcquireMonarch { player: BOB }
                .execute_monarch(&mut state, &catalog, &mut designations, None)
                .unwrap()
        );
        assert_eq!(designations.monarch(), Some(BOB));
    }

    #[test]
    fn invalid_states_and_mismatched_executors_are_rejected() {
        let (catalog, mut state) = fixture_world(Vec::new());
        let mut designations = DesignationState::default();
        let mut tracker = TransformTracker::default();

        let unknown = IntrinsicRule::AcquireMonarch { player: SeatId(9) };
        assert_eq!(unknown.validate(&state).unwrap_err().code, ErrorCode::InvalidState);
        assert_eq!(
            unknown
                .execute_monarch(&mut state, &catalog, &mut designations, None)
                .unwrap_err()
                .code,
            ErrorCode::InvalidState
        );

        assert!(
            IntrinsicRule::AcquireMonarch { player: BOB }
                .execute_monarch(&mut state, &catalog, &mut designations, None)
                .unwrap()
        );
        state.player_mut(BOB).unwrap().in_game = false;
        // CR 724.2b: departed recipient gracefully no-ops.
        assert!(
            !IntrinsicRule::AcquireMonarch { player: BOB }
                .execute_monarch(&mut state, &catalog, &mut designations, None)
                .unwrap()
        );
        assert!(
            !IntrinsicRule::MonarchDraw
                .execute_monarch(&mut state, &catalog, &mut designations, None)
                .unwrap()
        );

        for rule in [
            IntrinsicRule::DayNightCheck,
            IntrinsicRule::SetDayNight {
                designation: DayNightDesignation::Day,
            },
        ] {
            assert_eq!(
                rule.execute_monarch(&mut state, &catalog, &mut designations, None)
                    .unwrap_err()
                    .code,
                ErrorCode::InvalidState
            );
        }
        for rule in [
            IntrinsicRule::MonarchDraw,
            IntrinsicRule::AcquireMonarch { player: ALICE },
        ] {
            assert_eq!(
                rule.execute_day_night(&mut state, &catalog, &mut designations, &mut tracker, 0)
                    .unwrap_err()
                    .code,
                ErrorCode::InvalidState
            );
        }
    }

    #[test]
    fn day_night_transitions_sync_daybound_nightbound_in_place() {
        let (catalog, mut state) =
            fixture_world(vec![fixture_card(FRONT_ID, ALICE, Zone::Battlefield)]);
        let id = state.objects_in(ALICE, Zone::Battlefield)[0];
        let permanent = state.card(id).unwrap().reference();
        let mut designations = DesignationState::default();
        let mut tracker = TransformTracker::default();
        tracker
            .register(
                &state,
                &catalog,
                TransformFaceState {
                    object: permanent,
                    active_face: FaceState::Front,
                    front_definition: FRONT_ID.into(),
                    back_definition: BACK_ID.into(),
                    daybound: true,
                    nightbound: true,
                    last_transform_event: None,
                },
            )
            .unwrap();

        assert!(
            IntrinsicRule::DayNightCheck
                .execute_day_night(&mut state, &catalog, &mut designations, &mut tracker, 0)
                .unwrap()
                .is_empty()
        );
        assert_eq!(designations.day_night(), None);

        assert!(
            IntrinsicRule::SetDayNight {
                designation: DayNightDesignation::Day,
            }
            .execute_day_night(&mut state, &catalog, &mut designations, &mut tracker, 0)
            .unwrap()
            .is_empty()
        );
        assert!(designations.is_day());
        assert_eq!(state.face_state(permanent), Some(FaceState::Front));

        // Setting the same designation is a no-op.
        assert!(
            IntrinsicRule::SetDayNight {
                designation: DayNightDesignation::Day,
            }
            .execute_day_night(&mut state, &catalog, &mut designations, &mut tracker, 0)
            .unwrap()
            .is_empty()
        );

        // One spell during Day keeps it Day.
        assert!(
            IntrinsicRule::DayNightCheck
                .execute_day_night(&mut state, &catalog, &mut designations, &mut tracker, 1)
                .unwrap()
                .is_empty()
        );
        assert!(designations.is_day());

        // Zero spells during Day flips to Night and transforms Front -> Back.
        let to_night = IntrinsicRule::DayNightCheck
            .execute_day_night(&mut state, &catalog, &mut designations, &mut tracker, 0)
            .unwrap();
        assert!(designations.is_night());
        assert_eq!(state.face_state(permanent), Some(FaceState::Back));
        assert_eq!(to_night.len(), 1);
        assert_eq!(to_night[0].object, permanent);
        assert_eq!(to_night[0].from_face, FaceState::Front);
        assert_eq!(to_night[0].to_face, FaceState::Back);
        assert_eq!(to_night[0].from_definition, FRONT_ID);
        assert_eq!(to_night[0].to_definition, BACK_ID);
        assert!(to_night[0].identity_preserved);

        // One spell during Night keeps it Night.
        assert!(
            IntrinsicRule::DayNightCheck
                .execute_day_night(&mut state, &catalog, &mut designations, &mut tracker, 1)
                .unwrap()
                .is_empty()
        );
        assert!(designations.is_night());

        // Two spells during Night flips to Day and transforms Back -> Front.
        let to_day = IntrinsicRule::DayNightCheck
            .execute_day_night(&mut state, &catalog, &mut designations, &mut tracker, 2)
            .unwrap();
        assert!(designations.is_day());
        assert_eq!(state.face_state(permanent), Some(FaceState::Front));
        assert_eq!(to_day.len(), 1);
        assert_eq!(to_day[0].object, permanent);
        assert_eq!(to_day[0].from_face, FaceState::Back);
        assert_eq!(to_day[0].to_face, FaceState::Front);
        assert!(to_day[0].identity_preserved);

        // Explicit SetDayNight { Night } flips directly back to Night and Back face.
        let forced_night = IntrinsicRule::SetDayNight {
            designation: DayNightDesignation::Night,
        }
        .execute_day_night(&mut state, &catalog, &mut designations, &mut tracker, 2)
        .unwrap();
        assert!(designations.is_night());
        assert_eq!(state.face_state(permanent), Some(FaceState::Back));
        assert_eq!(forced_night.len(), 1);
        assert_eq!(forced_night[0].object, permanent);
    }
}
