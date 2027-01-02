//! Thin forwarding shim for `np_rules_view::browser`.

use serde_json::Value;

use super::Observation;
use super::runtime_host::{MutGameHost, ReadGameHost, RuntimeViewHost};
use crate::game::Game;
use crate::game::scheduler::PriorityEdit;
use crate::game::state::SeatId;
use crate::game::wire::{Command, Error};

pub use np_rules_view::browser::{BrowserResponse, step_name};

pub fn priority_holds_recorded(
    game: &mut Game,
    seat: SeatId,
    seats: &[String],
    body: Option<&[u8]>,
    legacy_nonce: &str,
) -> Result<(Value, Option<PriorityEdit>), Error> {
    let mut host = MutGameHost(game);
    np_rules_view::browser::priority_holds_recorded(&mut host, seat, seats, body, legacy_nonce)
}

pub fn capture(observation: &Observation) -> Result<Value, Error> {
    np_rules_view::browser::capture(&RuntimeViewHost, observation)
}

pub fn quote_payment(game: &Game, pilot: SeatId, data: &[u8]) -> Result<Value, Error> {
    let host = ReadGameHost(game);
    np_rules_view::browser::quote_payment(&host, pilot, data)
}

pub fn quote_payment_input(
    game: &Game,
    pilot: SeatId,
    input: BrowserResponse,
) -> Result<Value, Error> {
    let host = ReadGameHost(game);
    np_rules_view::browser::quote_payment_input(&host, pilot, input)
}

pub fn submit(game: &mut Game, pilot: SeatId, data: &[u8]) -> Result<Value, Error> {
    let mut host = MutGameHost(game);
    np_rules_view::browser::submit(&mut host, pilot, data)
}

pub fn submit_recorded(
    game: &mut Game,
    pilot: SeatId,
    data: &[u8],
) -> Result<(Value, Command), Error> {
    let mut host = MutGameHost(game);
    np_rules_view::browser::submit_recorded(&mut host, pilot, data)
}

pub fn submit_recorded_input(
    game: &mut Game,
    pilot: SeatId,
    input: BrowserResponse,
) -> Result<(Value, Command), Error> {
    let mut host = MutGameHost(game);
    np_rules_view::browser::submit_recorded_input(&mut host, pilot, input)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::{CardType, Keyword};
    use crate::game::state::{ExileDesignationKind, FaceDownForm, ObjectId, ObjectRef, SeatId, SiegeMode};
    use crate::game::wire::Viewer;
    use np_rules_view::browser::project_card;
    use np_rules_view::view::CardView;
    use serde_json::json;
    use std::collections::BTreeMap;

    #[test]
    fn browser_keyword_labels_delegate_directly_to_enum_labels() {
        let all = [
            Keyword::Flying,
            Keyword::Reach,
            Keyword::Vigilance,
            Keyword::Haste,
            Keyword::Defender,
            Keyword::FirstStrike,
            Keyword::DoubleStrike,
            Keyword::Trample,
            Keyword::Deathtouch,
            Keyword::Lifelink,
            Keyword::Menace,
            Keyword::Hexproof,
            Keyword::Shroud,
            Keyword::Indestructible,
            Keyword::Phasing,
            Keyword::Banding,
            Keyword::Annihilator,
            Keyword::BattleCry,
            Keyword::Cascade,
            Keyword::Changeling,
            Keyword::Convoke,
            Keyword::Decayed,
            Keyword::Delve,
            Keyword::Dethrone,
            Keyword::Devoid,
            Keyword::Exalted,
            Keyword::Extort,
            Keyword::Fear,
            Keyword::Flanking,
            Keyword::Flash,
            Keyword::Forestwalk,
            Keyword::Horsemanship,
            Keyword::Infect,
            Keyword::Intimidate,
            Keyword::Islandwalk,
            Keyword::ArtifactLandwalk,
            Keyword::LegendaryLandwalk,
            Keyword::Melee,
            Keyword::Modular,
            Keyword::Mountainwalk,
            Keyword::Myriad,
            Keyword::Persist,
            Keyword::Plainswalk,
            Keyword::Protection,
            Keyword::Prowess,
            Keyword::Rebound,
            Keyword::Riot,
            Keyword::Shadow,
            Keyword::Skulk,
            Keyword::SplitSecond,
            Keyword::Storm,
            Keyword::Sunburst,
            Keyword::Swampwalk,
            Keyword::Toxic,
            Keyword::Training,
            Keyword::Undying,
            Keyword::Ward,
            Keyword::Wither,
        ];
        let mut seen = std::collections::BTreeSet::new();
        for keyword in all {
            let label = keyword.label();
            assert!(!label.is_empty());
            assert!(seen.insert(label), "duplicate keyword label: {label}");
        }
        assert_eq!(seen.len(), 58);
        assert_eq!(Keyword::ArtifactLandwalk.label(), "Artifact landwalk");
        assert_eq!(Keyword::LegendaryLandwalk.label(), "Legendary landwalk");
        assert_eq!(Keyword::FirstStrike.label(), "First strike");
        assert_eq!(Keyword::DoubleStrike.label(), "Double strike");
        assert_eq!(Keyword::Banding.label(), "Banding");
        assert_eq!(Keyword::BattleCry.label(), "Battle cry");
        assert_eq!(Keyword::SplitSecond.label(), "Split second");
        assert_eq!(Keyword::Ward.label(), "Ward");
        assert_eq!(Keyword::Toxic.label(), "Toxic");
        assert_eq!(Keyword::Wither.label(), "Wither");
    }

    #[test]
    fn project_card_exposes_ward_equip_grant_and_protector_without_leaking_face_down_identity() {
        let observation = super::super::observe(
            &crate::game::artifacts::fixture_catalog(vec![super::super::fixture_land_definition(
                "60000000-0000-4000-8000-000000000020",
                "View Browser Fixture Land",
            )])
            .unwrap(),
            &crate::game::state::State::from_fixture(
                &crate::game::artifacts::fixture_catalog(vec![super::super::fixture_land_definition(
                    "60000000-0000-4000-8000-000000000020",
                    "View Browser Fixture Land",
                )])
                .unwrap(),
                crate::game::state::Fixture {
                    game_id: "browser-card-fields".into(),
                    seed: 5,
                    first_player: SeatId(0),
                    config: crate::game::state::GameConfig::default(),
                    players: ["A", "B"]
                        .into_iter()
                        .map(|label| crate::game::state::FixturePlayer {
                            label: label.into(),
                            life: 40,
                        })
                        .collect(),
                    cards: Vec::new(),
                },
            )
            .unwrap(),
            Viewer::Spectator,
            None,
        )
        .unwrap();

        let disguise = CardView {
            reference: ObjectRef {
                id: ObjectId(90),
                incarnation: 1,
            },
            public_ref: "O90".into(),
            definition: None,
            name: None,
            printing: None,
            owner: SeatId(0),
            controller: SeatId(0),
            tapped: false,
            face_down: true,
            phased_out: false,
            prepared: false,
            case_solved: false,
            card_types: vec![CardType::Creature],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![Keyword::Flying],
            attached_to: None,
            paired_with: None,
            encoded_on: None,
            battle_protector: None,
            face_down_form: Some(FaceDownForm::Disguise),
            ward_two: true,
            has_equip_grant: false,
            is_copy: false,
            world: false,
            saga_chapter: None,
            exile_designation: None,
            siege_mode: None,
            leveler_progress: None,
            unlocked_doors: None,
            colors: Vec::new(),
            protection: Vec::new(),
            current_characteristics: true,
            counters: BTreeMap::new(),
            marked_damage: 0,
            controlled_since_turn_start: false,
        };
        let rendered = project_card(&observation, &disguise);
        assert_eq!(rendered["fd"], json!(1));
        assert_eq!(rendered["face_down_form"], json!("disguise"));
        assert_eq!(rendered["ward"], json!(2));
        assert_eq!(rendered["p"], json!(2));
        assert_eq!(rendered["q"], json!(2));
        assert_eq!(rendered["k"], json!(["Flying"]));
        assert!(rendered.get("n").is_none());
        assert!(rendered.get("cid").is_none());
        assert!(rendered.get("printing").is_none());
        assert!(rendered.get("equip_grant").is_none());
        assert!(rendered.get("is_copy").is_none());
        assert!(rendered.get("world").is_none());
        assert!(rendered.get("saga_chapter").is_none());
        assert!(rendered.get("siege_mode").is_none());
        assert!(rendered.get("leveler").is_none());
        assert!(rendered.get("exile_designation").is_none());

        let mut grantor = disguise.clone();
        grantor.face_down = false;
        grantor.ward_two = false;
        grantor.face_down_form = None;
        grantor.name = Some("Puresteel Paladin".into());
        grantor.definition = Some("60000000-0000-4000-8000-000000000021".into());
        grantor.card_types = vec![CardType::Kindred, CardType::Enchantment];
        grantor.has_equip_grant = true;
        grantor.is_copy = true;
        grantor.world = true;
        grantor.saga_chapter = Some(2);
        grantor.siege_mode = Some(SiegeMode::Dragons);
        grantor.battle_protector = Some(SeatId(1));
        grantor.leveler_progress = Some(np_rules_view::view::LevelerProgressView {
            level: 3,
            active_band: Some(1),
            minimum_level: Some(3),
            maximum_level: None,
            power: Some(5),
            toughness: Some(5),
            keywords: vec![Keyword::Flying, Keyword::Ward],
        });
        let rendered_grantor = project_card(&observation, &grantor);
        assert_eq!(rendered_grantor["t"], json!("Kindred Enchantment"));
        assert_eq!(rendered_grantor["equip_grant"], json!(true));
        assert_eq!(rendered_grantor["is_copy"], json!(true));
        assert_eq!(rendered_grantor["world"], json!(true));
        assert_eq!(rendered_grantor["saga_chapter"], json!(2));
        assert_eq!(rendered_grantor["siege_mode"], json!("dragons"));
        assert_eq!(rendered_grantor["protect"], json!("B"));
        assert_eq!(rendered_grantor["leveler"]["level"], json!(3));
        assert_eq!(rendered_grantor["leveler"]["active_band"], json!(1));
        assert_eq!(rendered_grantor["leveler"]["min_level"], json!(3));
        assert!(rendered_grantor["leveler"].get("max_level").is_none());
        assert_eq!(rendered_grantor["leveler"]["p"], json!(5));
        assert_eq!(rendered_grantor["leveler"]["q"], json!(5));
        assert_eq!(rendered_grantor["leveler"]["k"], json!(["Flying", "Ward"]));
        assert!(rendered_grantor.get("ward").is_none());

        let mut foretold = disguise.clone();
        foretold.face_down_form = None;
        foretold.ward_two = false;
        foretold.current_characteristics = false;
        foretold.card_types.clear();
        foretold.power = None;
        foretold.toughness = None;
        foretold.keywords.clear();
        foretold.exile_designation = Some(ExileDesignationKind::Foretell);
        let rendered_foretold = project_card(&observation, &foretold);
        assert_eq!(rendered_foretold["fd"], json!(1));
        assert_eq!(rendered_foretold["exile_designation"], json!("foretell"));
        assert!(rendered_foretold.get("n").is_none());
        assert!(rendered_foretold.get("cid").is_none());
        assert!(rendered_foretold.get("t").is_none());
        assert!(rendered_foretold.get("k").is_none());
        assert!(rendered_foretold.get("p").is_none());
        assert!(rendered_foretold.get("q").is_none());
    }
}
