//! Thin forwarding shim over `np_rules_scheduler_core::scheduler::stabilization`.

pub use np_rules_scheduler_core::scheduler::stabilization::{
    post_resolution_priority_seat, priority_concession_resume_from,
};

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost,
        fixture_ability, fixture_catalog_with_tokens,
    };
    use crate::game::events::TriggerContext;
    use crate::game::scheduler::{ProgramRef, StackEntry, StackKind, StackObject};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, StackId, State, Zone,
    };
    use np_rules_scheduler_core::scheduler::stabilization::retain_live_stack;

    fn spell_def(id: &str) -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: "Spell".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(1),
            toughness: Some(1),
            keywords: vec![],
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{id}:spell"),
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

    fn stack_entry(
        id: u64,
        controller: SeatId,
        kind: StackKind,
        source: Option<crate::game::state::ObjectRef>,
        card: &str,
    ) -> StackEntry {
        StackEntry {
            id: StackId(id),
            trigger_context: TriggerContext::None,
            trigger_source_damage: None,
            trigger_occurrence: None,
            public_announcement: None,
            paid_cost: None,
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: vec![],
            triggered_target_groups: vec![],
            triggered_damage_shares: vec![],
            trigger_declaration: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            object: StackObject {
                controller,
                kind,
                source,
                program: ProgramRef {
                    card: card.into(),
                    ability: None,
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: false,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    #[test]
    fn mid_stack_elimination_retains_living_items_and_drops_departed_spells() {
        let def_id = "40000000-0000-0000-0000-000000000001";
        let catalog = fixture_catalog_with_tokens(vec![spell_def(def_id)], vec![]).unwrap();
        let [a, b, c] = [SeatId(0), SeatId(1), SeatId(2)];
        let card = |owner| FixtureCard {
            definition: def_id.into(),
            owner,
            controller: owner,
            zone: Zone::Hand,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "elim-stack".into(),
                seed: 3,
                first_player: a,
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
                    FixturePlayer {
                        label: "C".into(),
                        life: 40,
                    },
                ],
                cards: vec![card(a), card(b), card(c)],
            },
        )
        .unwrap();
        let a_hand = state.card(state.objects_in(a, Zone::Hand)[0]).unwrap().reference();
        let b_hand = state.card(state.objects_in(b, Zone::Hand)[0]).unwrap().reference();
        let c_hand = state.card(state.objects_in(c, Zone::Hand)[0]).unwrap().reference();
        let a_spell = state.move_object(a_hand, Zone::Stack, Some(a)).unwrap();
        let b_spell = state.move_object(b_hand, Zone::Stack, Some(b)).unwrap();
        let c_grave = state.move_object(c_hand, Zone::Graveyard, Some(c)).unwrap();

        state.eliminate_many(&[b]).unwrap();
        let entries = vec![
            stack_entry(1, a, StackKind::Spell, Some(a_spell), def_id),
            stack_entry(2, b, StackKind::Spell, Some(b_spell), def_id),
            stack_entry(3, b, StackKind::TriggeredAbility, None, def_id),
            stack_entry(4, c, StackKind::Spell, Some(c_grave), def_id),
            stack_entry(5, c, StackKind::TriggeredAbility, None, def_id),
        ];
        let retained = retain_live_stack(&state, entries);
        let ids: Vec<_> = retained.into_iter().map(|entry| entry.id).collect();
        assert_eq!(ids, vec![StackId(1), StackId(5)]);
    }
}
