//! Thin forwarding shim wiring `np-rules-view` into `np-rules-native`.

pub mod browser;
pub(crate) mod colors;
pub(crate) mod commander;
#[cfg(test)]
mod decision;
pub mod events;
#[cfg(test)]
mod forms;
pub(crate) mod initiative;
pub(crate) mod motion;
pub(crate) mod opening;
pub(crate) mod runtime_host;

use runtime_host::RuntimeViewHost;

pub use np_rules_view::view::{
    CardView, EntryAdvice, EquipmentAdvice, GroupModifierAdvice, GroupThreatAdvice,
    GroupThreatKind, LibraryAdvice, LibraryCandidateView, Observation, PlayerView,
    PrivateSelectionAdvice, StackTargetAdvice, StackView,
};
pub use np_rules_view::initiative::Initiative;
pub use np_rules_view::opening::OpeningPlan;

use crate::game::artifacts::Catalog;
use crate::game::state::State;
use crate::game::wire::{Decision, Error, Viewer};

#[cfg(feature = "native-game")]
pub mod motion_projection {
    //! Narrow read-only façade for attaching motion cues across an established projection gap.

    use serde_json::Value;

    use super::{Observation, motion};
    use crate::game::events::{Event, EventId};
    use crate::game::state::State;

    /// Opaque projection boundary retained only with an authenticated prior view cursor.
    pub struct VisibleBoundary(motion::VisibleBoundary);

    impl VisibleBoundary {
        pub fn capture(view: &Observation, state: &State, timeline: Option<String>) -> Self {
            Self(motion::VisibleBoundary::capture(&super::runtime_host::RuntimeViewHost, view, state, timeline))
        }

        pub fn follows(&self, previous: &Self) -> bool {
            self.0.follows(&previous.0)
        }

        pub fn revision(&self) -> u64 {
            self.0.revision
        }

        pub fn event(&self) -> EventId {
            self.0.event
        }
    }

    pub fn attach(
        previous: &VisibleBoundary,
        current: &VisibleBoundary,
        view: &Observation,
        state: &State,
        journal: &[Event],
        rows: &mut [Value],
    ) {
        motion::attach(&previous.0, &current.0, view, state, journal, rows);
    }
}

pub fn observe(
    catalog: &Catalog,
    state: &State,
    viewer: Viewer,
    decision: Option<Decision>,
) -> Result<Observation, Error> {
    np_rules_view::view::observe(&RuntimeViewHost, catalog, state, viewer, decision)
}

pub(crate) fn populate_policy_advice(
    catalog: &Catalog,
    state: &State,
    observation: &mut Observation,
) -> Result<(), Error> {
    np_rules_view::view::populate_policy_advice(&RuntimeViewHost, catalog, state, observation)
}

pub(crate) fn populate_tactical_advice(
    catalog: &Catalog,
    state: &State,
    observation: &mut Observation,
) -> Result<(), Error> {
    np_rules_view::view::populate_tactical_advice(&RuntimeViewHost, catalog, state, observation)
}

pub(crate) fn populate_kicked_entry_advice(
    catalog: &Catalog,
    state: &State,
    observation: &mut Observation,
) {
    np_rules_view::view::populate_kicked_entry_advice(&RuntimeViewHost, catalog, state, observation)
}

pub(crate) fn populate_continuation_advice(
    catalog: &Catalog,
    state: &State,
    observation: &mut Observation,
) {
    np_rules_view::view::populate_continuation_advice(&RuntimeViewHost, catalog, state, observation)
}

pub(crate) fn populate_damage_estimates(
    catalog: &Catalog,
    state: &State,
    observation: &mut Observation,
) -> Result<(), Error> {
    np_rules_view::view::populate_damage_estimates(&RuntimeViewHost, catalog, state, observation)
}

#[cfg(test)]
pub(super) fn fixture_land_definition(
    id: &str,
    name: &str,
) -> super::artifacts::CardDefinition {
    use super::artifacts::activation::ActivationSpec;
    use super::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor,
    };
    CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: id.into(),
        name: name.into(),
        card_types: vec![CardType::Land],
        legendary: false,
        world: false,
        basic: true,
        snow: false,
        token: false,
        subtypes: vec!["Mountain".into()],
        power: None,
        toughness: None,
        keywords: Vec::new(),
        colors: Vec::new(),
        color_identity: vec![ManaColor::Red],
        mana_cost: None,
        aura_enchant: None,
        abilities: vec![AbilityDefinition {
            id: format!("{id}:fixture:mana"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec::from_v1(ManaColor::Red),
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }],
        source: CardProvenance {
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            card_program_fingerprint: "0".repeat(64),
            commander_legal: true,
        },
        saga_final_chapter: None,
    }
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, CardType, Keyword, ManaColor,
        fixture_catalog, fixture_catalog_v6,
    };
    use crate::game::effects::static_permissions::StaticActionPermission;
    use crate::game::state::{
        FaceDownForm, Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, Zone,
    };
    use crate::game::wire::{ChoiceValue, Target};
    use np_rules_state_data::artifacts::CardPrinting;
    use np_rules_view::view::{SelectionPreviewDomain, selection_previews, visible_printing};

    #[test]
    fn printing_view_keeps_display_metadata_without_provider_or_face_information() {
        let printing = CardPrinting {
            set_code: Some("tst".into()),
            collector_number: Some("10".into()),
            provider_id: Some("provider-fixture".into()),
            faces: vec!["alternate-fixture".into()],
            ..CardPrinting::default()
        };
        let shown = serde_json::to_value(visible_printing(&printing).unwrap()).unwrap();
        assert_eq!(
            shown,
            serde_json::json!({"set_code": "tst", "collector_number": "10"})
        );
        assert!(
            visible_printing(&CardPrinting {
                provider_id: Some("provider-fixture".into()),
                ..CardPrinting::default()
            })
            .is_none()
        );
    }

    fn preview_fixture(zone: Zone) -> (Catalog, State) {
        let id = "60000000-0000-4000-8000-000000000001";
        let catalog = fixture_catalog(vec![fixture_land_definition(id, "Private top")]).unwrap();
        let owner = SeatId(0);
        let opponent = SeatId(1);
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "private-library-top".into(),
                seed: 13,
                first_player: owner,
                config: GameConfig::default(),
                players: ["A", "B"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: [owner, owner, opponent]
                    .into_iter()
                    .map(|seat| FixtureCard {
                        definition: id.into(),
                        owner: seat,
                        controller: seat,
                        zone,
                        tapped: false,
                        commander: false,
                    })
                    .collect(),
            },
        )
        .unwrap();
        (catalog, state)
    }

    #[test]
    fn mill_previews_require_observed_face_up_graveyard_cards() {
        let (catalog, mut state) = preview_fixture(Zone::Graveyard);
        let object = state
            .cards()
            .find(|card| card.owner == SeatId(1))
            .unwrap()
            .reference();
        let options = [ChoiceValue::Target {
            target: Target::Object { object },
        }];
        let preview = |state: &State, zone, observed: &[ObjectRef]| {
            selection_previews(
                &RuntimeViewHost, &catalog, state, SeatId(0), SelectionPreviewDomain::Zone(zone), observed, &options,
            )
        };
        assert_eq!(
            preview(&state, Zone::Graveyard, &[object]).unwrap().len(),
            1
        );
        assert!(preview(&state, Zone::Graveyard, &[]).is_err());
        assert!(preview(&state, Zone::Library, &[object]).is_err());
        state.object_mut(object).unwrap().face_down = true;
        assert!(preview(&state, Zone::Graveyard, &[object]).is_err());
    }

    #[test]
    fn departed_name_previews_reject_observed_cards_outside_their_owner() {
        let (catalog, mut state) = preview_fixture(Zone::Graveyard);
        let owner = SeatId(0);
        let foreign = state.cards().find(|card| card.owner != owner).unwrap().reference();
        let local = state.cards().find(|card| card.owner == owner).unwrap().reference();
        let preview = |state: &State, object, observed: &[ObjectRef]| selection_previews(
            &RuntimeViewHost, &catalog, state, owner, SelectionPreviewDomain::DepartedName, observed,
            &[ChoiceValue::Target { target: Target::Object { object } }],
        );
        assert!(preview(&state, local, &[local]).is_ok());
        assert!(preview(&state, local, &[]).is_err());
        assert!(preview(&state, foreign, &[foreign]).is_err());
        let moved = state.move_object(local, Zone::Exile, None).unwrap();
        assert!(preview(&state, moved, &[moved]).is_err());
    }

    #[test]
    fn library_top_life_play_visibility_is_private_and_expires() {
        let (catalog, mut state) = preview_fixture(Zone::Library);
        let owner = SeatId(0);
        let opponent = SeatId(1);
        state.scheduler.turn.number = 1;
        let source = state.top_of_library(owner).unwrap();
        state
            .grant_library_top_life_play_turn(owner, source)
            .unwrap();
        for viewer in [
            Viewer::Seat(owner),
            Viewer::Seat(opponent),
            Viewer::Spectator,
        ] {
            let scoped = observe(&catalog, &state, viewer, None).unwrap();
            let visible = viewer == Viewer::Seat(owner);
            assert_eq!(
                scoped.player(owner).unwrap().known_library_top.len(),
                usize::from(visible)
            );
            assert!(
                scoped
                    .player(opponent)
                    .unwrap()
                    .known_library_top
                    .is_empty()
            );
            assert_eq!(
                browser::capture(&scoped)
                    .unwrap()
                    .to_string()
                    .contains("Private top"),
                visible
            );
        }
        state.scheduler.turn.number = 2;
        let scoped = observe(&catalog, &state, Viewer::Seat(owner), None).unwrap();
        assert!(scoped.player(owner).unwrap().known_library_top.is_empty());
    }

    #[test]
    fn private_library_reveal_stays_private_after_elimination_and_ends_on_shuffle() {
        let id = "60000000-0000-4000-8000-000000000001";
        let catalog = fixture_catalog(vec![fixture_land_definition(
            id,
            "Private fixture Mountain",
        )])
        .unwrap();
        let owner = SeatId(0);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "private-reveal-view".into(),
                seed: 13,
                first_player: owner,
                config: GameConfig::default(),
                players: ["A", "B", "C"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![FixtureCard {
                    definition: id.into(),
                    owner,
                    controller: owner,
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let reference = state.cards().next().unwrap().reference();
        state
            .object_mut(reference)
            .unwrap()
            .revealed_to
            .extend([owner, SeatId(1)]);
        let library = |state: &State, viewer: Viewer| {
            let scoped = observe(&catalog, state, viewer, None).unwrap();
            if viewer == Viewer::Spectator {
                assert!(
                    !browser::capture(&scoped)
                        .unwrap()
                        .to_string()
                        .contains("Private fixture Mountain")
                );
            }
            scoped.player(owner).unwrap().known_library_top.len()
        };
        assert_eq!(1, library(&state, Viewer::Seat(SeatId(1))));
        assert_eq!(0, library(&state, Viewer::Spectator));
        state.eliminate_many(&[SeatId(2)]).unwrap();
        assert_eq!(1, library(&state, Viewer::Seat(SeatId(1))));
        assert_eq!(0, library(&state, Viewer::Spectator));
        state.shuffle_library(owner).unwrap();
        assert_eq!(0, library(&state, Viewer::Seat(SeatId(1))));
        assert_eq!(0, library(&state, Viewer::Spectator));
    }

    fn fixture_creature_definition(
        id: &str,
        name: &str,
        power: i32,
        toughness: i32,
        keywords: Vec<Keyword>,
    ) -> super::super::artifacts::CardDefinition {
        use super::super::artifacts::{CardDefinition, CardProvenance, ManaCost};
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            world: false,
            basic: false,
            snow: false,
            token: false,
            subtypes: vec!["Bear".into()],
            power: Some(power),
            toughness: Some(toughness),
            keywords,
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 3,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![super::super::artifacts::fixture_ability(
                format!("{id}:spell"),
                super::super::artifacts::AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
            source: CardProvenance {
                oracle_source_hash: "0".repeat(64),
                rulings_source_hash: "0".repeat(64),
                card_program_fingerprint: "0".repeat(64),
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    #[test]
    fn privacy_redaction_blocks_hidden_hand_library_exile_and_face_down_sentinels() {
        let secret_hand_id = "60000000-0000-4000-8000-000000000010";
        let secret_lib_id = "60000000-0000-4000-8000-000000000011";
        let secret_foretell_id = "60000000-0000-4000-8000-000000000012";
        let secret_disguise_id = "60000000-0000-4000-8000-000000000013";
        let secret_revealed_id = "60000000-0000-4000-8000-000000000014";
        let catalog = super::super::artifacts::fixture_catalog_v6(vec![
            fixture_creature_definition(
                secret_hand_id,
                "SENTINEL_HAND_SECRET",
                7,
                7,
                vec![Keyword::Flying],
            ),
            fixture_creature_definition(
                secret_lib_id,
                "SENTINEL_LIBRARY_SECRET",
                6,
                6,
                vec![Keyword::Trample],
            ),
            fixture_creature_definition(
                secret_foretell_id,
                "SENTINEL_FORETELL_SECRET",
                5,
                5,
                vec![Keyword::Haste],
            ),
            fixture_creature_definition(
                secret_disguise_id,
                "SENTINEL_DISGUISE_SECRET",
                9,
                8,
                vec![Keyword::Deathtouch],
            ),
            fixture_creature_definition(
                secret_revealed_id,
                "SENTINEL_PRIVATE_HAND_REVEAL",
                4,
                4,
                vec![Keyword::Reach],
            ),
        ])
        .unwrap();
        let owner = SeatId(0);
        let seat1 = SeatId(1);
        let seat2 = SeatId(2);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "privacy-redaction-sentinels".into(),
                seed: 29,
                first_player: owner,
                config: GameConfig::default(),
                players: ["A", "B", "C"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![
                    FixtureCard {
                        definition: secret_hand_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: secret_lib_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: secret_foretell_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Exile,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: secret_disguise_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: secret_revealed_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let refs: Vec<ObjectRef> = state.cards().map(|card| card.reference()).collect();
        let foretell_ref = refs[2];
        let disguise_ref = state
            .move_object(refs[3], Zone::Battlefield, Some(owner))
            .unwrap();
        let revealed_ref = refs[4];
        {
            let foretell = state.object_mut(foretell_ref).unwrap();
            foretell.face_down = true;
            foretell.known_to = std::collections::BTreeSet::from([owner]);
            foretell.revealed_to.clear();
            foretell.counters.insert("+1/+1".into(), 2);
            foretell.marked_damage = 3;
        }
        state
            .install_face_down_form(
                &catalog,
                disguise_ref,
                FaceDownForm::Disguise,
                Some(super::super::artifacts::ManaCost {
                    generic: 3,
                    colored: [0; 6],
                }),
            )
            .unwrap();
        state
            .object_mut(revealed_ref)
            .unwrap()
            .revealed_to
            .extend([owner, seat1]);

        let secrets = [
            "SENTINEL_HAND_SECRET",
            "SENTINEL_LIBRARY_SECRET",
            "SENTINEL_FORETELL_SECRET",
            "SENTINEL_DISGUISE_SECRET",
            secret_hand_id,
            secret_lib_id,
            secret_foretell_id,
            secret_disguise_id,
        ];

        for viewer in [Viewer::Seat(seat1), Viewer::Seat(seat2), Viewer::Spectator] {
            let scoped = observe(&catalog, &state, viewer, None).unwrap();
            let serialized = browser::capture(&scoped).unwrap().to_string();
            for sentinel in secrets {
                assert!(
                    !serialized.contains(sentinel),
                    "viewer {viewer:?} leaked {sentinel}"
                );
            }
            let owner_view = scoped.player(owner).unwrap();
            assert_eq!(owner_view.hand_count, 2);
            assert_eq!(owner_view.library_count, 1);
            assert!(owner_view.known_library_top.is_empty());

            let exile_card = owner_view
                .exile
                .iter()
                .find(|card| card.reference == foretell_ref)
                .unwrap();
            assert!(exile_card.face_down);
            assert!(exile_card.definition.is_none());
            assert!(exile_card.name.is_none());
            assert!(exile_card.printing.is_none());
            assert!(exile_card.card_types.is_empty());
            assert!(exile_card.power.is_none());
            assert!(exile_card.toughness.is_none());
            assert!(exile_card.keywords.is_empty());
            assert!(exile_card.counters.is_empty());
            assert_eq!(exile_card.marked_damage, 0);
            assert!(!exile_card.ward_two);
            assert!(exile_card.face_down_form.is_none());
            assert!(!exile_card.is_copy);
            assert!(!exile_card.world);
            assert!(exile_card.saga_chapter.is_none());
            assert!(exile_card.siege_mode.is_none());
            assert!(exile_card.leveler_progress.is_none());

            let disguise_card = owner_view
                .battlefield
                .iter()
                .find(|card| card.reference == disguise_ref)
                .unwrap();
            assert!(disguise_card.face_down);
            assert!(disguise_card.definition.is_none());
            assert!(disguise_card.name.is_none());
            assert!(disguise_card.printing.is_none());
            assert_eq!(disguise_card.power, Some(2));
            assert_eq!(disguise_card.toughness, Some(2));
            assert_eq!(disguise_card.card_types, vec![CardType::Creature]);
            assert!(disguise_card.colors.is_empty());
            assert!(disguise_card.keywords.is_empty());
            assert!(disguise_card.ward_two);
            assert_eq!(disguise_card.face_down_form, Some(FaceDownForm::Disguise));
            assert!(!disguise_card.is_copy);
            assert!(!disguise_card.world);
            assert!(disguise_card.saga_chapter.is_none());
            assert!(disguise_card.siege_mode.is_none());
            assert!(disguise_card.leveler_progress.is_none());

            if viewer == Viewer::Seat(seat1) {
                assert!(serialized.contains("SENTINEL_PRIVATE_HAND_REVEAL"));
            } else {
                assert!(!serialized.contains("SENTINEL_PRIVATE_HAND_REVEAL"));
                assert!(!serialized.contains(secret_revealed_id));
            }
        }

        // Eliminating seat 2 must not promote seat 1's private reveal to public.
        state.eliminate_many(&[seat2]).unwrap();
        let spec_after = observe(&catalog, &state, Viewer::Spectator, None).unwrap();
        assert!(
            !browser::capture(&spec_after)
                .unwrap()
                .to_string()
                .contains("SENTINEL_PRIVATE_HAND_REVEAL")
        );
        let owner_scoped = observe(&catalog, &state, Viewer::Seat(owner), None).unwrap();
        let owner_disguise = owner_scoped
            .player(owner)
            .unwrap()
            .battlefield
            .iter()
            .find(|card| card.reference == disguise_ref)
            .unwrap();
        assert_eq!(owner_disguise.name.as_deref(), Some("SENTINEL_DISGUISE_SECRET"));
        assert!(owner_disguise.printing.is_none());
        assert_eq!(owner_disguise.power, Some(2));
        assert_eq!(owner_disguise.toughness, Some(2));
        assert!(owner_disguise.ward_two);
    }

    #[test]
    fn named_token_copy_exposes_override_name_and_face_down_redacts_copied_name() {
        use crate::game::artifacts::instruction::TokenCopyException;

        let source_id = "60000000-0000-4000-8000-000000000020";
        let face_down_id = "60000000-0000-4000-8000-000000000021";
        let mut relic = fixture_creature_definition(
            source_id,
            "SENTINEL_ORIGINAL_ARTIFACT",
            0,
            0,
            Vec::new(),
        );
        relic.card_types = vec![CardType::Artifact];
        relic.subtypes = vec!["Vehicle".into()];
        relic.legendary = true;
        relic.power = None;
        relic.toughness = None;
        relic.colors = Vec::new();
        let catalog = super::super::artifacts::fixture_catalog_v6(vec![
            relic,
            fixture_creature_definition(
                face_down_id,
                "SENTINEL_FACEDOWN_ORIGINAL",
                8,
                8,
                vec![Keyword::Trample],
            ),
        ])
        .unwrap();
        let owner = SeatId(0);
        let opponent = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "named-copy-view-privacy".into(),
                seed: 31,
                first_player: owner,
                config: GameConfig::default(),
                players: ["A", "B"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![
                    FixtureCard {
                        definition: source_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: face_down_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let refs: Vec<ObjectRef> = state.cards().map(|card| card.reference()).collect();
        let source_ref = refs[0];
        let face_down_ref = state
            .move_object(refs[1], Zone::Battlefield, Some(owner))
            .unwrap();
        state
            .install_face_down_form(
                &catalog,
                face_down_ref,
                FaceDownForm::Disguise,
                Some(super::super::artifacts::ManaCost {
                    generic: 3,
                    colored: [0; 6],
                }),
            )
            .unwrap();

        let warform_ref = state
            .create_token_copy_of_permanent_with_exception(
                &catalog,
                owner,
                owner,
                source_ref,
                false,
                None,
                Some(TokenCopyException {
                    name: Some("Mishra's Warform".into()),
                    add_card_types: vec![CardType::Creature],
                    add_subtypes: vec!["Warform".into()],
                    add_keywords: vec![Keyword::Flying],
                    set_colors: Some(vec![ManaColor::Red]),
                    power: Some(4),
                    toughness: Some(4),
                    remove_legendary: true,
                    ..TokenCopyException::default()
                }),
            )
            .unwrap();

        let hidden_copy_ref = state
            .create_token_copy_of_permanent_with_exception(
                &catalog,
                owner,
                owner,
                source_ref,
                false,
                None,
                Some(TokenCopyException {
                    name: Some("SENTINEL_HIDDEN_COPY_NAME".into()),
                    ..TokenCopyException::default()
                }),
            )
            .unwrap();
        {
            let hidden_copy = state.object_mut(hidden_copy_ref).unwrap();
            hidden_copy.face_down = true;
            hidden_copy.known_to = std::collections::BTreeSet::from([owner]);
            hidden_copy.revealed_to.clear();
        }
        state
            .set_face_down_form_for_test(hidden_copy_ref, Some(FaceDownForm::Disguise))
            .unwrap();

        for viewer in [Viewer::Seat(opponent), Viewer::Spectator] {
            let scoped = observe(&catalog, &state, viewer, None).unwrap();
            let serialized = browser::capture(&scoped).unwrap().to_string();
            assert!(serialized.contains("Mishra's Warform"));
            for sentinel in [
                "SENTINEL_FACEDOWN_ORIGINAL",
                "SENTINEL_HIDDEN_COPY_NAME",
                face_down_id,
            ] {
                assert!(
                    !serialized.contains(sentinel),
                    "viewer {viewer:?} leaked {sentinel}"
                );
            }

            let owner_bf = &scoped.player(owner).unwrap().battlefield;
            let warform_view = owner_bf
                .iter()
                .find(|card| card.reference == warform_ref)
                .unwrap();
            assert_eq!(warform_view.name.as_deref(), Some("Mishra's Warform"));
            assert!(warform_view.is_copy);
            assert_eq!(warform_view.power, Some(4));
            assert_eq!(warform_view.toughness, Some(4));
            assert!(warform_view.card_types.contains(&CardType::Artifact));
            assert!(warform_view.card_types.contains(&CardType::Creature));
            assert_eq!(warform_view.colors, vec![ManaColor::Red]);
            assert!(warform_view.keywords.contains(&Keyword::Flying));

            for hidden_ref in [face_down_ref, hidden_copy_ref] {
                let hidden_view = owner_bf
                    .iter()
                    .find(|card| card.reference == hidden_ref)
                    .unwrap();
                assert!(hidden_view.face_down);
                assert!(hidden_view.definition.is_none());
                assert!(hidden_view.name.is_none());
                assert!(hidden_view.printing.is_none());
                assert!(!hidden_view.is_copy);
                assert_eq!(hidden_view.power, Some(2));
                assert_eq!(hidden_view.toughness, Some(2));
                assert_eq!(hidden_view.card_types, vec![CardType::Creature]);
                assert!(hidden_view.colors.is_empty());
                assert!(hidden_view.keywords.is_empty());
                assert!(hidden_view.ward_two);
                assert_eq!(hidden_view.face_down_form, Some(FaceDownForm::Disguise));
            }
        }

        // Controller sees the overridden name on the face-up copy and keeps
        // their own printed name on face-down permanents.
        let owner_scoped = observe(&catalog, &state, Viewer::Seat(owner), None).unwrap();
        let owner_bf = &owner_scoped.player(owner).unwrap().battlefield;
        assert_eq!(
            owner_bf
                .iter()
                .find(|card| card.reference == warform_ref)
                .unwrap()
                .name
                .as_deref(),
            Some("Mishra's Warform")
        );
        assert_eq!(
            owner_bf
                .iter()
                .find(|card| card.reference == face_down_ref)
                .unwrap()
                .name
                .as_deref(),
            Some("SENTINEL_FACEDOWN_ORIGINAL")
        );
        assert_eq!(
            owner_bf
                .iter()
                .find(|card| card.reference == hidden_copy_ref)
                .unwrap()
                .name
                .as_deref(),
            Some("SENTINEL_ORIGINAL_ARTIFACT")
        );
    }

    #[test]
    fn public_library_top_reveal_exposes_only_exact_top_and_ends_on_shuffle() {
        let first_id = "60000000-0000-4000-8000-000000000011";
        let second_id = "60000000-0000-4000-8000-000000000012";
        let catalog = fixture_catalog(vec![
            fixture_land_definition(first_id, "Library First Sentinel"),
            fixture_land_definition(second_id, "Library Second Sentinel"),
        ])
        .unwrap();
        let owner = SeatId(0);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "public-reveal-view".into(),
                seed: 17,
                first_player: owner,
                config: GameConfig::default(),
                players: ["A", "B"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![
                    FixtureCard {
                        definition: first_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: second_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();

        let shuffle = super::super::events::shuffle_library_for_effect(&mut state, owner, None)
            .unwrap();
        let receipt = super::super::events::reveal_public_library_top(&mut state, owner, shuffle)
            .unwrap()
            .unwrap();
        let top_ref = receipt.object();
        let (top_name, hidden_name) = if receipt.card() == first_id {
            ("Library First Sentinel", "Library Second Sentinel")
        } else {
            ("Library Second Sentinel", "Library First Sentinel")
        };

        for viewer in [Viewer::Seat(owner), Viewer::Seat(SeatId(1)), Viewer::Spectator] {
            let scoped = observe(&catalog, &state, viewer, None).unwrap();
            let top = &scoped.player(owner).unwrap().known_library_top;
            assert_eq!(top.len(), 1);
            assert_eq!(top[0].reference, top_ref);
            assert_eq!(top[0].name.as_deref(), Some(top_name));
            let serialized = browser::capture(&scoped).unwrap().to_string();
            assert!(!serialized.contains(hidden_name));
        }

        super::super::events::shuffle_library_for_effect(&mut state, owner, None).unwrap();
        for viewer in [Viewer::Seat(owner), Viewer::Seat(SeatId(1)), Viewer::Spectator] {
            let scoped = observe(&catalog, &state, viewer, None).unwrap();
            assert!(scoped.player(owner).unwrap().known_library_top.is_empty());
        }
    }

    #[test]
    fn public_hand_visibility_respects_scope_phase_out_and_zone() {
        use super::super::artifacts::{AbilityDefinition, CardDefinition, CardProvenance};
        use super::super::effects::static_permissions::HandVisibilityScope;

        let hand_vis_def = |id: &str, name: &str, scope: HandVisibilityScope| CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            world: false,
            basic: false,
            snow: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![
                AbilityDefinition {
                    id: format!("{id}:fixture:spell"),
                    kind: AbilityKind::Spell,
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
                AbilityDefinition {
                    id: format!("{id}:fixture:hand-vis"),
                    kind: AbilityKind::StaticActionPermission {
                        permission: StaticActionPermission::PublicHandVisibility { scope },
                    },
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
            ],
            source: CardProvenance {
                oracle_source_hash: "0".repeat(64),
                rulings_source_hash: "0".repeat(64),
                card_program_fingerprint: "0".repeat(64),
                commander_legal: true,
            },
            saga_final_chapter: None,
        };

        let all_id = "60000000-0000-4000-8000-000000000101";
        let opp_id = "60000000-0000-4000-8000-000000000102";
        let p0_card_id = "60000000-0000-4000-8000-000000000103";
        let p1_card_id = "60000000-0000-4000-8000-000000000104";
        let catalog = fixture_catalog_v6(vec![
            hand_vis_def(all_id, "Revelation Fixture", HandVisibilityScope::AllPlayers),
            hand_vis_def(
                opp_id,
                "Telepathy Fixture",
                HandVisibilityScope::SourceOpponents,
            ),
            fixture_land_definition(p0_card_id, "P0 Hand Sentinel"),
            fixture_land_definition(p1_card_id, "P1 Hand Sentinel"),
        ])
        .unwrap();
        let p0 = SeatId(0);
        let p1 = SeatId(1);
        let players = || {
            ["A", "B"]
                .into_iter()
                .map(|label| FixturePlayer {
                    label: label.into(),
                    life: 40,
                })
                .collect()
        };
        let make_state = |game_id: &str, enabler_def: &str, enabler_zone: Zone| {
            State::from_fixture(
                &catalog,
                Fixture {
                    game_id: game_id.into(),
                    seed: 19,
                    first_player: p0,
                    config: GameConfig::default(),
                    players: players(),
                    cards: vec![
                        FixtureCard {
                            definition: enabler_def.into(),
                            owner: p0,
                            controller: p0,
                            zone: enabler_zone,
                            tapped: false,
                            commander: false,
                        },
                        FixtureCard {
                            definition: p0_card_id.into(),
                            owner: p0,
                            controller: p0,
                            zone: Zone::Hand,
                            tapped: false,
                            commander: false,
                        },
                        FixtureCard {
                            definition: p1_card_id.into(),
                            owner: p1,
                            controller: p1,
                            zone: Zone::Hand,
                            tapped: false,
                            commander: false,
                        },
                    ],
                },
            )
            .unwrap()
        };

        // AllPlayers on battlefield reveals both hands to seats and spectators.
        let mut all_state = make_state("hand-vis-all", all_id, Zone::Battlefield);
        for viewer in [Viewer::Seat(p0), Viewer::Seat(p1), Viewer::Spectator] {
            let scoped = observe(&catalog, &all_state, viewer, None).unwrap();
            assert_eq!(scoped.player(p0).unwrap().hand.len(), 1);
            assert_eq!(
                scoped.player(p0).unwrap().hand[0].name.as_deref(),
                Some("P0 Hand Sentinel")
            );
            assert_eq!(scoped.player(p1).unwrap().hand.len(), 1);
            assert_eq!(
                scoped.player(p1).unwrap().hand[0].name.as_deref(),
                Some("P1 Hand Sentinel")
            );
        }

        // Phasing out hides each player's hand from opponents and spectators again.
        let enabler = all_state.objects_in(p0, Zone::Battlefield)[0];
        let enabler_ref = all_state.card(enabler).unwrap().reference();
        all_state.object_mut(enabler_ref).unwrap().phased_out = true;
        let p0_view = observe(&catalog, &all_state, Viewer::Seat(p0), None).unwrap();
        assert_eq!(p0_view.player(p0).unwrap().hand.len(), 1);
        assert!(p0_view.player(p1).unwrap().hand.is_empty());
        let p1_view = observe(&catalog, &all_state, Viewer::Seat(p1), None).unwrap();
        assert!(p1_view.player(p0).unwrap().hand.is_empty());
        assert_eq!(p1_view.player(p1).unwrap().hand.len(), 1);
        let spec_view = observe(&catalog, &all_state, Viewer::Spectator, None).unwrap();
        assert!(spec_view.player(p0).unwrap().hand.is_empty());
        assert!(spec_view.player(p1).unwrap().hand.is_empty());

        // SourceOpponents on battlefield reveals only opponents' hands.
        let opp_state = make_state("hand-vis-opp", opp_id, Zone::Battlefield);
        let p0_view = observe(&catalog, &opp_state, Viewer::Seat(p0), None).unwrap();
        assert_eq!(p0_view.player(p0).unwrap().hand.len(), 1);
        assert_eq!(p0_view.player(p1).unwrap().hand.len(), 1);
        let p1_view = observe(&catalog, &opp_state, Viewer::Seat(p1), None).unwrap();
        assert!(p1_view.player(p0).unwrap().hand.is_empty());
        assert_eq!(p1_view.player(p1).unwrap().hand.len(), 1);
        let spec_view = observe(&catalog, &opp_state, Viewer::Spectator, None).unwrap();
        assert!(spec_view.player(p0).unwrap().hand.is_empty());
        assert_eq!(spec_view.player(p1).unwrap().hand.len(), 1);

        // Off-battlefield source (graveyard) grants no extra hand visibility.
        let gy_state = make_state("hand-vis-gy", all_id, Zone::Graveyard);
        let p0_view = observe(&catalog, &gy_state, Viewer::Seat(p0), None).unwrap();
        assert_eq!(p0_view.player(p0).unwrap().hand.len(), 1);
        assert!(p0_view.player(p1).unwrap().hand.is_empty());
        let p1_view = observe(&catalog, &gy_state, Viewer::Seat(p1), None).unwrap();
        assert!(p1_view.player(p0).unwrap().hand.is_empty());
        assert_eq!(p1_view.player(p1).unwrap().hand.len(), 1);
        let spec_view = observe(&catalog, &gy_state, Viewer::Spectator, None).unwrap();
        assert!(spec_view.player(p0).unwrap().hand.is_empty());
        assert!(spec_view.player(p1).unwrap().hand.is_empty());
    }
}
