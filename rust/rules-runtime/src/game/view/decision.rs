//! Full-runtime integration tests retained after wiring `np_rules_view::decision`.

#[allow(unused_imports)]
use super::Observation;
#[allow(unused_imports)]
use super::runtime_host::RuntimeViewHost;
#[allow(unused_imports)]
use crate::game::wire::{Decision, Error};
#[allow(unused_imports)]
use serde_json::Value;

#[allow(dead_code)]
fn project_decision(observation: &Observation, decision: &Decision) -> Result<Value, Error> {
    np_rules_view::decision::project_decision(&RuntimeViewHost, observation, decision)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::state::{Fixture, FixturePlayer, GameConfig, SeatId, State};
    use crate::game::wire::{Action, ChoiceSlot, ChoiceValue, DecisionId, DecisionKind, Offer, OfferId, Viewer};
    use serde_json::json;

    fn test_observation() -> Observation {
        let catalog = crate::game::artifacts::fixture_catalog(vec![
            super::super::fixture_land_definition(
                "60000000-0000-4000-8000-000000000050",
                "Decision View Fixture Land",
            ),
        ])
        .unwrap();
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "decision-view-test".into(),
                seed: 3,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: ["A", "B"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: Vec::new(),
            },
        )
        .unwrap();
        super::super::observe(&catalog, &state, Viewer::Seat(SeatId(0)), None).unwrap()
    }

    #[test]
    fn projects_all_new_semantic_prompt_families_with_preserved_slot_ids() {
        let observation = test_observation();
        for (slot_id, option_id, expected_kind, expected_title) in [
            ("siege_mode", "khans", "choose_siege_mode", "Choose siege mode"),
            ("choose_cards_apnap", "accept", "choose_cards_apnap", "Choose cards"),
            (
                "optional_mana_payment",
                "pay_mana",
                "offer_optional_mana_payment",
                "Optional mana payment",
            ),
            (
                "reanimate_targets",
                "accept",
                "reanimate_targets",
                "Choose targets to reanimate",
            ),
            (
                "madness_cast_choice",
                "cast_madness",
                "madness_cast_choice",
                "Madness cast choice",
            ),
            ("split_amount", "accept", "split_amount", "Split amount per target"),
            ("each_target", "accept", "each_target", "Amount for each target"),
            (
                "battle_protector",
                "accept",
                "state.battle_protector",
                "Choose Battle protector",
            ),
        ] {
            let decision = Decision {
                id: DecisionId(1),
                actor: SeatId(0),
                revision: observation.revision,
                kind: DecisionKind::Choice,
                offers: vec![Offer {
                    id: OfferId(1),
                    action: Action::Choose,
                    choices: vec![ChoiceSlot {
                        id: slot_id.into(),
                        min: 1,
                        max: 1,
                        options: vec![ChoiceValue::Option {
                            id: option_id.into(),
                        }],
                    }],
                }],
            };
            let projected = project_decision(&observation, &decision).unwrap();
            assert_eq!(projected["kind"], json!(expected_kind));
            assert_eq!(projected["ctx"]["presentation"]["title"], json!(expected_title));
            assert_eq!(
                projected["legal_actions"][0]["form"]["fields"][0]["name"],
                json!(slot_id)
            );
        }
    }
}
