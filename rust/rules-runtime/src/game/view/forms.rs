//! Full-runtime integration tests retained after wiring `np_rules_view::forms`.

#[allow(unused_imports)]
use super::Observation;
#[allow(unused_imports)]
use super::runtime_host::RuntimeViewHost;
#[allow(unused_imports)]
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, Offer};
#[allow(unused_imports)]
use serde_json::Value;

#[allow(dead_code)]
fn choice_field(observation: &Observation, slot: &ChoiceSlot, index: usize) -> Result<Value, Error> {
    np_rules_view::forms::choice_field(&RuntimeViewHost, observation, slot, index)
}

#[allow(dead_code)]
fn slot_ref(observation: &Observation, index: usize, slot: &ChoiceSlot) -> String {
    np_rules_view::forms::slot_ref(observation, index, slot)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::combat::{AttackedPermanentKind, attack_aim_option_id};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, State, Zone};
    use crate::game::wire::{Target, Viewer};
    use serde_json::json;

    fn test_observation_with_battlefield_card(face_down: bool) -> (Observation, ObjectRef) {
        let id = "60000000-0000-4000-8000-000000000030";
        let catalog = crate::game::artifacts::fixture_catalog(vec![
            super::super::fixture_land_definition(id, "SENTINEL_AIM_SECRET"),
        ])
        .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "forms-view-test".into(),
                seed: 7,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: ["A", "B"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![FixtureCard {
                    definition: id.into(),
                    owner: SeatId(1),
                    controller: SeatId(1),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let target = state.cards().next().unwrap().reference();
        if face_down {
            let card = state.object_mut(target).unwrap();
            card.face_down = true;
            card.known_to = std::collections::BTreeSet::from([SeatId(1)]);
            card.revealed_to.clear();
        }
        let observation = super::super::observe(&catalog, &state, Viewer::Seat(SeatId(0)), None).unwrap();
        (observation, target)
    }

    #[test]
    fn forms_expose_multi_mode_damage_share_battle_protector_and_dual_role_aim() {
        let (observation, target) = test_observation_with_battlefield_card(false);

        let multi_mode = ChoiceSlot {
            id: "mode".into(),
            min: 2,
            max: 2,
            options: vec![
                ChoiceValue::Option { id: "mode_0".into() },
                ChoiceValue::Option { id: "mode_1".into() },
                ChoiceValue::Option { id: "mode_2".into() },
            ],
        };
        let mode_field = choice_field(&observation, &multi_mode, 0).unwrap();
        assert_eq!(mode_field["name"], json!("mode"));
        assert_eq!(mode_field["mode_count"], json!(2));
        assert_eq!(mode_field["label"], json!("Choose 2 modes"));

        let damage_share = ChoiceSlot {
            id: "share_0_1".into(),
            min: 1,
            max: 1,
            options: vec![ChoiceValue::NumberRange {
                minimum: 1,
                maximum: 3,
                suggested: Some(1),
            }],
        };
        let share_field = choice_field(&observation, &damage_share, 0).unwrap();
        assert_eq!(share_field["name"], json!("share_0_1"));
        assert_eq!(
            share_field["native_damage_share"],
            json!({"group": 0, "occurrence": 1})
        );

        let protector = ChoiceSlot {
            id: "battle_protector".into(),
            min: 1,
            max: 1,
            options: vec![ChoiceValue::Target {
                target: Target::Player { seat: SeatId(1) },
            }],
        };
        let protector_field = choice_field(&observation, &protector, 0).unwrap();
        assert_eq!(protector_field["name"], json!("battle_protector"));
        assert_eq!(protector_field["label"], json!("Battle protector"));
        assert_eq!(protector_field["native_battle_protector"], json!(true));

        let aim_slot = ChoiceSlot {
            id: crate::game::combat::declaration_slot_id(target),
            min: 0,
            max: 1,
            options: vec![
                ChoiceValue::Option {
                    id: attack_aim_option_id(target, AttackedPermanentKind::Planeswalker),
                },
                ChoiceValue::Option {
                    id: attack_aim_option_id(target, AttackedPermanentKind::Battle),
                },
            ],
        };
        let aim_field = choice_field(&observation, &aim_slot, 0).unwrap();
        let target_public_ref = observation.visible_card(target).unwrap().public_ref.clone();
        assert_eq!(aim_field["name"], json!(target_public_ref));
        let options = aim_field["options"].as_array().unwrap();
        assert_eq!(options.len(), 2);
        assert_eq!(options[0]["role"], json!("planeswalker"));
        assert_eq!(options[1]["role"], json!("battle"));
        assert_eq!(options[0]["target_ref"], options[1]["target_ref"]);
        assert!(options[0]["label"].as_str().unwrap().contains("planeswalker"));
        assert!(options[1]["label"].as_str().unwrap().contains("battle"));

        // Face-down target must not leak name in dual-role aim label.
        let (hidden_obs, hidden_target) = test_observation_with_battlefield_card(true);
        let hidden_slot = ChoiceSlot {
            id: "1:1".into(),
            min: 0,
            max: 1,
            options: vec![ChoiceValue::Option {
                id: attack_aim_option_id(hidden_target, AttackedPermanentKind::Battle),
            }],
        };
        let hidden_field = choice_field(&hidden_obs, &hidden_slot, 0).unwrap();
        assert!(!hidden_field.to_string().contains("SENTINEL_AIM_SECRET"));
        assert_eq!(
            hidden_field["options"][0]["role"],
            json!("battle")
        );

        let unseen = ObjectRef {
            id: crate::game::state::ObjectId(999),
            incarnation: 4,
        };
        let unseen_slot = ChoiceSlot {
            id: crate::game::combat::declaration_slot_id(unseen),
            min: 0,
            max: 1,
            options: Vec::new(),
        };
        assert_eq!(slot_ref(&observation, 2, &unseen_slot), "slot-3");
        let exert_slot = |object| ChoiceSlot {
            id: format!("exert:{}", crate::game::combat::declaration_slot_id(object)),
            min: 0,
            max: 1,
            options: vec![ChoiceValue::Option { id: "exert:0".into() }],
        };
        let exert = choice_field(&observation, &exert_slot(target), 0).unwrap();
        assert_eq!(exert["name"], json!(format!("exert:{target_public_ref}")));
        assert_eq!(exert["options"][0]["label"], json!("Exert"));
        assert_eq!(slot_ref(&observation, 2, &exert_slot(unseen)), "slot-3");
        let hidden = choice_field(&hidden_obs, &exert_slot(hidden_target), 0).unwrap();
        assert!(!hidden.to_string().contains("SENTINEL_AIM_SECRET"));

        for (id, expected_label) in [
            ("siege_mode", "Siege mode"),
            ("choose_cards_apnap", "Choose cards"),
            ("optional_mana_payment", "Optional mana payment"),
            ("reanimate_targets", "Cards to return from graveyard"),
            ("madness_cast_choice", "Madness cast choice"),
            ("split_amount", "Split amount per target"),
            ("each_target", "Amount for each target"),
        ] {
            let slot = ChoiceSlot {
                id: id.into(),
                min: 1,
                max: 1,
                options: vec![ChoiceValue::Option { id: "accept".into() }],
            };
            let field = choice_field(&observation, &slot, 0).unwrap();
            assert_eq!(field["name"], json!(id));
            assert_eq!(field["label"], json!(expected_label));
        }
    }
}
