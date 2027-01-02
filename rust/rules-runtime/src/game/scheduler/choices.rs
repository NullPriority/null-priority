//! Thin forwarding shim over `np_rules_scheduler_core::scheduler::choices`.

pub const ZONE_REPLACEMENT_SLOT: &str = "replacement";
use np_rules_scheduler_core::scheduler::choices as co;
use super::CORE;
use crate::game::artifacts::Catalog;
use crate::game::events::{DestructionChoice, ReplacementChoice, ZoneSelection};
use crate::game::scheduler::{PendingDecision, PendingKind};
use crate::game::state::{SeatId, State};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Decision, Error, Offer, Selection};

pub(crate) fn decision_for(catalog: &Catalog, state: &State, pending: &PendingDecision) -> Result<Decision, Error> {
    co::decision_for(&CORE, catalog, state, pending)
}
pub(crate) fn priority_context(state: &State, seat: SeatId) -> crate::game::actions::PriorityContext {
    let c = co::priority_context(state, seat);
    crate::game::actions::PriorityContext {
        is_active_player: c.is_active_player,
        in_main_phase: c.in_main_phase,
        stack_is_empty: c.stack_is_empty,
    }
}
pub(crate) fn stack_has_split_second(catalog: &Catalog, state: &State) -> bool {
    co::stack_has_split_second(catalog, state)
}
pub(crate) fn exact_option_id<'a>(selection: &'a Selection, slot: &str) -> Result<&'a str, Error> {
    co::exact_option_id(selection, slot)
}
pub(crate) fn exact_single_value<'a>(selection: &'a Selection, slot: &str) -> Result<&'a ChoiceValue, Error> {
    co::exact_single_value(selection, slot)
}
pub(crate) fn objects_for(selection: &Selection, slot: &str) -> Result<Vec<crate::game::state::ObjectRef>, Error> {
    co::objects_for(selection, slot)
}
pub(crate) fn decode_zone_replacement(selection: &Selection) -> Result<ZoneSelection, Error> {
    co::decode_zone_replacement(selection)
}
pub(crate) fn damage_replacement_slot(choice: &ReplacementChoice) -> ChoiceSlot {
    co::damage_replacement_slot(choice)
}
pub(crate) fn damage_source_choice_slot(candidates: &[crate::game::state::ObjectRef]) -> Result<ChoiceSlot, Error> {
    co::damage_source_choice_slot(candidates)
}
pub(crate) fn decode_damage_replacement(choice: &ReplacementChoice, selection: &Selection) -> Result<crate::game::events::ReplacementSelection, Error> {
    co::decode_damage_replacement(choice, selection)
}
pub(crate) fn decode_damage_source_choice(candidates: &[crate::game::state::ObjectRef], selection: &Selection) -> Result<crate::game::state::ObjectRef, Error> {
    co::decode_damage_source_choice(candidates, selection)
}
pub(crate) fn destruction_replacement_slot(choice: &DestructionChoice) -> ChoiceSlot {
    co::destruction_replacement_slot(choice)
}
pub(crate) fn decode_destruction_replacement(choice: &DestructionChoice, selection: &Selection) -> Result<crate::game::events::DestructionSelection, Error> {
    co::decode_destruction_replacement(choice, selection)
}
pub(crate) fn optional_effect_slot() -> ChoiceSlot {
    co::optional_effect_slot()
}
pub(crate) fn decode_optional_effect(selection: &Selection) -> Result<crate::game::effects::OptionalAnswer, Error> {
    Ok(match co::decode_optional_effect(selection)? {
        np_rules_scheduler_core::host::OptionalAnswer::Apply => crate::game::effects::OptionalAnswer::Apply,
        np_rules_scheduler_core::host::OptionalAnswer::Decline => crate::game::effects::OptionalAnswer::Decline,
    })
}
pub(crate) fn madness_cast_slot() -> ChoiceSlot {
    co::madness_cast_slot()
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::{AbilityKind, ActivationResult, Keyword};
    use crate::game::effects::OptionalAnswer;
    use crate::game::events::{
        DestructionOption, DestructionReplacement, DestructionSelection, EventId, ModifierId,
        ReplacementOption, ReplacementSelection, Trigger, TriggerContext, TriggerId, TriggerOrder,
    };
    use crate::game::sba::{CommanderZoneDecision, SbaChoice, SbaSelection};
    use crate::game::state::{ObjectId, ObjectRef};
    use crate::game::wire::{Action, ChoiceInput, Target};
    use np_rules_scheduler_core::scheduler::choices::{
        APNAP_CARD_CHOICE_SLOT, BATTLE_PROTECTOR_SLOT, DAMAGE_SOURCE_CHOICE_SLOT,
        MADNESS_CAST_SLOT, MadnessCastAnswer, OPTIONAL_EFFECT_SLOT, OPTIONAL_MANA_PAYMENT_SLOT,
        OptionalManaAnswer, REPLACEMENT_SLOT, action_allowed_under_split_second,
        apnap_card_choice_slot, decode_apnap_card_choice, decode_madness_cast_choice,
        decode_optional_mana_payment, object_option, selected_commander_move, selected_sba,
        selected_trigger_order, trigger_option,
    };

    fn obj(id: u64, incarnation: u32) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation,
        }
    }

    fn single_option_reply(slot: &str, id: &str) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: slot.into(),
                values: vec![ChoiceValue::Option { id: id.into() }],
            }],
        }
    }

    fn extra_slot_reply(slot: &str, id: &str) -> Selection {
        Selection {
            choices: vec![
                ChoiceInput {
                    slot: slot.into(),
                    values: vec![ChoiceValue::Option { id: id.into() }],
                },
                ChoiceInput {
                    slot: "forged".into(),
                    values: vec![ChoiceValue::Option { id: "x".into() }],
                },
            ],
        }
    }

    fn sample_trigger(id: u64) -> Trigger {
        Trigger {
            id: TriggerId(id),
            source: Some(obj(id, 1)),
            controller: SeatId(0),
            card: "card".into(),
            ability: "ab".into(),
            cause: EventId(1),
            context: TriggerContext::None,
            source_damage: None,
            discovery: None,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            granted: false,
        }
    }

    #[test]
    fn option_decoders_reject_extra_slots_and_forged_ids() {
        assert_eq!(
            decode_optional_effect(&single_option_reply(OPTIONAL_EFFECT_SLOT, "apply")).unwrap(),
            OptionalAnswer::Apply
        );
        assert_eq!(
            decode_optional_effect(&single_option_reply(OPTIONAL_EFFECT_SLOT, "decline")).unwrap(),
            OptionalAnswer::Decline
        );
        assert!(decode_optional_effect(&extra_slot_reply(OPTIONAL_EFFECT_SLOT, "apply")).is_err());
        assert!(decode_optional_effect(&single_option_reply(OPTIONAL_EFFECT_SLOT, "maybe")).is_err());
        assert!(decode_optional_effect(&Selection::default()).is_err());

        assert_eq!(
            selected_commander_move(&single_option_reply("commander_zone", "command")).unwrap(),
            true
        );
        assert!(selected_commander_move(&extra_slot_reply("commander_zone", "command")).is_err());
        assert!(selected_commander_move(&single_option_reply("commander_zone", "exile")).is_err());

        assert_eq!(
            decode_zone_replacement(&single_option_reply(REPLACEMENT_SLOT, "command")).unwrap(),
            ZoneSelection::Command
        );
        assert!(decode_zone_replacement(&extra_slot_reply(REPLACEMENT_SLOT, "normal")).is_err());
        assert!(decode_zone_replacement(&single_option_reply(REPLACEMENT_SLOT, "graveyard")).is_err());
    }

    #[test]
    fn indexed_replacement_decoders_reject_out_of_range_and_extra_slots() {
        let dmg = ReplacementChoice {
            actor: SeatId(0),
            alternatives: vec![ReplacementOption {
                label: "shield".into(),
                selection: ReplacementSelection {
                    event: EventId(3),
                    modifier: ModifierId(7),
                },
            }],
        };
        assert_eq!(
            decode_damage_replacement(&dmg, &single_option_reply(REPLACEMENT_SLOT, "replacement:0"))
                .unwrap(),
            dmg.alternatives[0].selection
        );
        assert!(
            decode_damage_replacement(&dmg, &single_option_reply(REPLACEMENT_SLOT, "replacement:1"))
                .is_err()
        );
        assert!(
            decode_damage_replacement(&dmg, &extra_slot_reply(REPLACEMENT_SLOT, "replacement:0"))
                .is_err()
        );

        let destr = DestructionChoice {
            actor: SeatId(0),
            options: vec![DestructionOption {
                label: "shield_counter".into(),
                selection: DestructionSelection {
                    subject: obj(10, 2),
                    replacement: DestructionReplacement::ShieldCounter,
                },
            }],
        };
        assert_eq!(
            decode_destruction_replacement(
                &destr,
                &single_option_reply(REPLACEMENT_SLOT, "replacement:0"),
            )
            .unwrap(),
            destr.options[0].selection
        );
        assert!(
            decode_destruction_replacement(
                &destr,
                &single_option_reply(REPLACEMENT_SLOT, "replacement:1"),
            )
            .is_err()
        );
        assert!(
            decode_destruction_replacement(
                &destr,
                &extra_slot_reply(REPLACEMENT_SLOT, "replacement:0"),
            )
            .is_err()
        );
    }

    #[test]
    fn sba_and_object_decoders_reject_unoffered_duplicates_and_extra_slots() {
        let [a, b, stale] = [obj(1, 2), obj(2, 2), obj(1, 1)];
        let dup_reply = Selection {
            choices: vec![ChoiceInput {
                slot: "discard".into(),
                values: vec![object_option(a), object_option(a)],
            }],
        };
        assert!(objects_for(&dup_reply, "discard").is_err());

        let legend = SbaChoice::Legend {
            controller: SeatId(0),
            candidates: vec![a, b],
        };
        let keep_a = Selection {
            choices: vec![ChoiceInput {
                slot: "keep_legend".into(),
                values: vec![object_option(a)],
            }],
        };
        assert_eq!(
            selected_sba(&legend, &keep_a).unwrap(),
            SbaSelection::KeepLegend { object: a }
        );
        let keep_stale = Selection {
            choices: vec![ChoiceInput {
                slot: "keep_legend".into(),
                values: vec![object_option(stale)],
            }],
        };
        assert!(selected_sba(&legend, &keep_stale).is_err());

        let protector = SbaChoice::BattleProtector {
            controller: SeatId(0),
            object: a,
            options: vec![SeatId(1), SeatId(2)],
        };
        let pick_valid = Selection {
            choices: vec![ChoiceInput {
                slot: BATTLE_PROTECTOR_SLOT.into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: SeatId(2) },
                }],
            }],
        };
        assert_eq!(
            selected_sba(&protector, &pick_valid).unwrap(),
            SbaSelection::BattleProtector {
                protector: SeatId(2)
            }
        );
        let pick_forged = Selection {
            choices: vec![ChoiceInput {
                slot: BATTLE_PROTECTOR_SLOT.into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Player { seat: SeatId(3) },
                }],
            }],
        };
        assert!(selected_sba(&protector, &pick_forged).is_err());

        let commander = SbaChoice::Commander(CommanderZoneDecision {
            owner: SeatId(0),
            object: a,
        });
        assert_eq!(
            selected_sba(&commander, &single_option_reply("commander_zone", "remain")).unwrap(),
            SbaSelection::CommanderZone {
                move_to_command: false
            }
        );
        assert!(selected_sba(&commander, &extra_slot_reply("commander_zone", "remain")).is_err());
    }

    #[test]
    fn trigger_order_requires_exact_unique_permutation() {
        let request = TriggerOrder {
            actor: SeatId(0),
            triggers: vec![sample_trigger(11), sample_trigger(22)],
        };
        let valid = Selection {
            choices: vec![ChoiceInput {
                slot: "trigger_order".into(),
                values: vec![trigger_option(TriggerId(22)), trigger_option(TriggerId(11))],
            }],
        };
        assert_eq!(
            selected_trigger_order(&request, &valid).unwrap(),
            vec![TriggerId(22), TriggerId(11)]
        );
        let duplicate = Selection {
            choices: vec![ChoiceInput {
                slot: "trigger_order".into(),
                values: vec![trigger_option(TriggerId(11)), trigger_option(TriggerId(11))],
            }],
        };
        assert!(selected_trigger_order(&request, &duplicate).is_err());
        let short = Selection {
            choices: vec![ChoiceInput {
                slot: "trigger_order".into(),
                values: vec![trigger_option(TriggerId(11))],
            }],
        };
        assert!(selected_trigger_order(&request, &short).is_err());
        let forged = Selection {
            choices: vec![ChoiceInput {
                slot: "trigger_order".into(),
                values: vec![trigger_option(TriggerId(11)), trigger_option(TriggerId(99))],
            }],
        };
        assert!(selected_trigger_order(&request, &forged).is_err());
        let extra_slot = Selection {
            choices: vec![
                ChoiceInput {
                    slot: "trigger_order".into(),
                    values: vec![trigger_option(TriggerId(22)), trigger_option(TriggerId(11))],
                },
                ChoiceInput {
                    slot: "extra".into(),
                    values: vec![],
                },
            ],
        };
        assert!(selected_trigger_order(&request, &extra_slot).is_err());
    }

    #[test]
    fn split_second_blocks_casts_and_non_mana_activations_only() {
        use crate::game::artifacts::{
            AbilityDefinition, ActivationAccess, ActivationCost, ActivationRequirements,
            ActivationSpec, ActivationTiming, CardDefinition, CardProvenance, CardType, ManaColor,
            ManaCost, ManaOutput, Operation, fixture_ability, fixture_catalog_v6_with_tokens,
        };
        use crate::game::scheduler::{ProgramRef, StackEntry, StackObject};
        use crate::game::state::{Fixture, FixturePlayer, GameConfig};

        let pin = "1".repeat(64);
        let split_id = "50000000-0000-0000-0000-000000000001";
        let perm_id = "50000000-0000-0000-0000-000000000002";
        let mana_ab = format!("{perm_id}:mana");
        let stack_ab = format!("{perm_id}:stack");
        let spell_ab = format!("{split_id}:spell");

        let make_card = |id: &str,
                         card_types: Vec<CardType>,
                         keywords: Vec<Keyword>,
                         abilities: Vec<AbilityDefinition>| {
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                snow: false,
                world: false,
                id: id.into(),
                name: "Test".into(),
                card_types,
                legendary: false,
                basic: false,
                token: false,
                subtypes: vec![],
                power: None,
                toughness: None,
                keywords,
                colors: vec![ManaColor::Green],
                color_identity: vec![ManaColor::Green],
                mana_cost: Some(ManaCost {
                    generic: 1,
                    colored: [0, 0, 0, 0, 1, 0],
                }),
                aura_enchant: None,
                abilities,
                source: CardProvenance {
                    oracle_source_hash: pin.clone(),
                    rulings_source_hash: pin.clone(),
                    card_program_fingerprint: pin.clone(),
                    commander_legal: true,
                },
                    saga_final_chapter: None,
            }
        };
        let split_card = make_card(
            split_id,
            vec![CardType::Instant],
            vec![Keyword::SplitSecond],
            vec![fixture_ability(
                spell_ab.clone(),
                AbilityKind::Spell,
                vec![],
                vec![Operation::Draw { amount: 1 }],
            )],
        );
        let perm_card = make_card(
            perm_id,
            vec![CardType::Artifact],
            vec![],
            vec![
                fixture_ability(
                    format!("{perm_id}:spell"),
                    AbilityKind::Spell,
                    vec![],
                    vec![],
                ),
                AbilityDefinition {
                    id: mana_ab.clone(),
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
                                loyalty_delta: None,
                                crew_power: None,
                                energy_payment: 0,
                                selected_cost: None,
                                station: None,
                            },
                            result: ActivationResult::Mana(ManaOutput::FixedBundle([
                                0, 0, 0, 0, 1, 0,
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
                },
                AbilityDefinition {
                    id: stack_ab.clone(),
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
                                loyalty_delta: None,
                                crew_power: None,
                                energy_payment: 0,
                                selected_cost: None,
                                station: None,
                            },
                            result: ActivationResult::Stack,
                            spend_restriction: None,
                            requirements: ActivationRequirements::default(),
                        },
                    },
                    targets: vec![],
                    instructions: vec![Operation::Draw { amount: 1 }],
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                },
            ],
        );
        let catalog = fixture_catalog_v6_with_tokens(vec![split_card, perm_card], vec![]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "split-second-test".into(),
                seed: 1,
                first_player: SeatId(0),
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
                cards: vec![],
            },
        )
        .unwrap();
        assert!(!stack_has_split_second(&catalog, &state));
        state.scheduler.stack.push(StackEntry {
            id: crate::game::state::StackId(1),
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
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: SeatId(0),
                kind: super::super::StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: split_id.into(),
                    ability: Some(spell_ab.clone()),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: false,
        });
        assert!(stack_has_split_second(&catalog, &state));
        let source = obj(1, 1);
        assert!(!action_allowed_under_split_second(
            &catalog,
            &Action::Cast {
                source,
                ability: spell_ab,
            }
        ));
        assert!(!action_allowed_under_split_second(
            &catalog,
            &Action::Activate {
                source,
                ability: stack_ab,
            }
        ));
        assert!(!action_allowed_under_split_second(
            &catalog,
            &Action::Activate {
                source,
                ability: "missing:ability".into(),
            }
        ));
        assert!(action_allowed_under_split_second(
            &catalog,
            &Action::Activate {
                source,
                ability: mana_ab,
            }
        ));
        assert!(action_allowed_under_split_second(
            &catalog,
            &Action::PlayLand { source }
        ));
        assert!(action_allowed_under_split_second(
            &catalog,
            &Action::TurnFaceUp { source }
        ));
        assert!(action_allowed_under_split_second(
            &catalog,
            &Action::UndoMana { source }
        ));
        assert!(action_allowed_under_split_second(&catalog, &Action::Pass));
        assert!(action_allowed_under_split_second(
            &catalog,
            &Action::Concede
        ));
    }

    #[test]
    fn madness_optional_mana_and_apnap_decoders_enforce_closed_domains() {
        assert_eq!(
            decode_madness_cast_choice(&single_option_reply(MADNESS_CAST_SLOT, "cast")).unwrap(),
            MadnessCastAnswer::Cast
        );
        assert_eq!(
            decode_madness_cast_choice(&single_option_reply(MADNESS_CAST_SLOT, "decline")).unwrap(),
            MadnessCastAnswer::DeclineToGraveyard
        );
        assert!(
            decode_madness_cast_choice(&extra_slot_reply(MADNESS_CAST_SLOT, "cast")).is_err()
        );
        assert!(
            decode_madness_cast_choice(&single_option_reply(MADNESS_CAST_SLOT, "exile")).is_err()
        );

        assert_eq!(
            decode_optional_mana_payment(&single_option_reply(OPTIONAL_MANA_PAYMENT_SLOT, "pay"))
                .unwrap(),
            OptionalManaAnswer::Pay
        );
        assert_eq!(
            decode_optional_mana_payment(&single_option_reply(
                OPTIONAL_MANA_PAYMENT_SLOT,
                "decline"
            ))
            .unwrap(),
            OptionalManaAnswer::Decline
        );
        assert!(
            decode_optional_mana_payment(&extra_slot_reply(OPTIONAL_MANA_PAYMENT_SLOT, "pay"))
                .is_err()
        );
        assert!(
            decode_optional_mana_payment(&single_option_reply(OPTIONAL_MANA_PAYMENT_SLOT, "free"))
                .is_err()
        );

        let [a, b, c] = [obj(1, 1), obj(2, 1), obj(3, 1)];
        assert!(apnap_card_choice_slot(&[a, a], 1).is_err());
        assert!(apnap_card_choice_slot(&[a], 2).is_err());
        let slot = apnap_card_choice_slot(&[a, b, c], 2).unwrap();
        assert_eq!(slot.id, APNAP_CARD_CHOICE_SLOT);
        let pick = Selection {
            choices: vec![ChoiceInput {
                slot: APNAP_CARD_CHOICE_SLOT.into(),
                values: vec![object_option(c), object_option(a)],
            }],
        };
        assert_eq!(
            decode_apnap_card_choice(&[a, b, c], 2, &pick).unwrap(),
            vec![c, a]
        );
        let short = Selection {
            choices: vec![ChoiceInput {
                slot: APNAP_CARD_CHOICE_SLOT.into(),
                values: vec![object_option(a)],
            }],
        };
        assert!(decode_apnap_card_choice(&[a, b, c], 2, &short).is_err());
    }

    #[test]
    fn damage_source_choice_enforces_closed_domain() {
        let [a, b, c] = [obj(1, 1), obj(2, 1), obj(3, 1)];
        assert!(damage_source_choice_slot(&[]).is_err());
        assert!(damage_source_choice_slot(&[a, a]).is_err());
        let slot = damage_source_choice_slot(&[a, b]).unwrap();
        assert_eq!(slot.id, DAMAGE_SOURCE_CHOICE_SLOT);

        let valid = Selection {
            choices: vec![ChoiceInput {
                slot: DAMAGE_SOURCE_CHOICE_SLOT.into(),
                values: vec![object_option(b)],
            }],
        };
        assert_eq!(decode_damage_source_choice(&[a, b], &valid).unwrap(), b);

        let unoffered = Selection {
            choices: vec![ChoiceInput {
                slot: DAMAGE_SOURCE_CHOICE_SLOT.into(),
                values: vec![object_option(c)],
            }],
        };
        assert!(decode_damage_source_choice(&[a, b], &unoffered).is_err());
    }
}
