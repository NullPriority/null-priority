//! Thin forwarding shims delegating `crate::game::effects::<mod>::*`
//! to `np-rules-host-effects-board` and `np-rules-host-effects-flow` macros.
#![allow(unused_imports, dead_code, ambiguous_glob_reexports, clippy::all)]

np_rules_host_effects_board::define_effects_board_shims!();
np_rules_host_effects_flow::define_effects_flow_shims!();

#[cfg(test)]
pub(crate) mod dungeon_tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use crate::game::artifacts::{AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, Catalog, ManaColor, ManaCost, Operation, fixture_catalog_v6};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, State, Zone};
    use crate::game::wire::{ChoiceInput, ChoiceValue, Selection};
    use np_rules_effects_rules::dungeon::DUNGEON_CHOICE_SLOT;
    const ALICE: SeatId = SeatId(0);
    const SPELL_ID: &str = "30000000-0000-0000-0000-000000000001";
    fn dummy_catalog() -> Catalog {
        let pin = "1".repeat(64);
        fixture_catalog_v6(vec![CardDefinition {
            layout: Default::default(), secondary_face: None, snow: false, world: false,
            id: SPELL_ID.into(), name: "Dungeon Test Spell".into(),
            card_types: vec![CardType::Sorcery], legendary: false, basic: false, token: false,
            subtypes: vec![], power: None, toughness: None, keywords: vec![],
            colors: vec![ManaColor::Black], color_identity: vec![ManaColor::Black],
            mana_cost: Some(ManaCost { generic: 1, colored: [0, 0, 1, 0, 0, 0] }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{SPELL_ID}:spell"), kind: AbilityKind::Spell, targets: vec![],
                instructions: vec![Operation::Draw { amount: 1 }], costs: None, modes: vec![],
                mode_count: None, min_modes: None, max_modes: None, allow_repeat_modes: false,
                target_groups: vec![],
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(), rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin, commander_legal: true,
            },
            saga_final_chapter: None,
        }]).unwrap()
    }
    pub(crate) fn setup_state(player_count: usize) -> (Catalog, State) {
        let mut catalog = dummy_catalog();
        catalog.install_dungeon_test_programs().unwrap();
        let players = (0..player_count).map(|i| FixturePlayer { label: format!("P{}", i + 1), life: 40 }).collect();
        let state = State::from_fixture(&catalog, Fixture {
            game_id: "fixture-dungeon-initiative".into(), seed: 7, first_player: ALICE,
            config: GameConfig::default(), players,
            cards: vec![FixtureCard {
                definition: SPELL_ID.into(), owner: ALICE, controller: ALICE,
                zone: Zone::Hand, tapped: false, commander: false,
            }],
        }).unwrap();
        (catalog, state)
    }
    pub(crate) fn pick(room: &str) -> Selection {
        Selection { choices: vec![ChoiceInput {
            slot: DUNGEON_CHOICE_SLOT.into(),
            values: vec![ChoiceValue::Option { id: room.into() }],
        }] }
    }
}
