//! Thin forwarding shim over `np_rules_scheduler_core::scheduler::placement`.

pub use np_rules_scheduler_core::scheduler::placement::ProvisionalCast;
use np_rules_scheduler_core::scheduler::placement as co;
use super::CORE;
use crate::game::artifacts::{AbilityDefinition, Catalog, cost::CostDeclaration};
use crate::game::events::{EventId, Trigger, TriggerId};
use crate::game::scheduler::{ProgramRef, StackEntry, StackObject};
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{Error, Target};

pub fn equivalent_trigger_order(
    catalog: &Catalog,
    state: &State,
    viewer: SeatId,
) -> Result<Option<Vec<crate::game::wire::ChoiceValue>>, Error> {
    co::equivalent_trigger_order(&CORE, catalog, state, viewer)
}
pub fn stack_note<'a>(state: &'a State, entry: &StackEntry, author: SeatId) -> Option<&'a np_rules_state_data::actions::StackNote> {
    co::stack_note(&CORE, state, entry, author)
}
pub(crate) fn begin_cast_placement(state: &mut State, object: StackObject, declaration: &CostDeclaration, default_destination: Zone, arrival: EventId, child: Option<&super::child_cast::ChildQuote>) -> Result<ProvisionalCast, Error> {
    co::begin_cast_placement(&CORE, state, object, declaration, default_destination, arrival, child)
}
pub(crate) fn change_single_target(state: &mut State, catalog: &Catalog, entry: &StackEntry, original: StackId, previous: Target, replacement: Target, any_stack_item: bool) -> Result<(), Error> {
    co::change_single_target(&CORE, state, catalog, entry, original, previous, replacement, any_stack_item)
}
pub(crate) fn change_stack_targets(state: &mut State, catalog: &Catalog, resolver: &StackEntry, original: StackId, replacements: Vec<Target>) -> Result<bool, Error> {
    co::change_stack_targets(&CORE, state, catalog, resolver, original, replacements)
}
pub(crate) fn copy_stack_item_during_resolution(catalog: &Catalog, state: &mut State, parent: &StackEntry, original: StackId, targets: Option<Vec<Target>>) -> Result<Option<StackId>, Error> {
    co::copy_stack_item_during_resolution(&CORE, catalog, state, parent, original, targets)
}
pub(crate) fn original_source_transform_cause(state: &State, entry: &StackEntry) -> Result<EventId, Error> {
    co::original_source_transform_cause(state, entry)
}
pub(crate) fn public_stack_card<'a>(catalog: &'a Catalog, state: &State, entry: &StackEntry) -> Option<&'a crate::game::artifacts::CardDefinition> {
    co::public_stack_card(&CORE, catalog, state, entry)
}
pub(crate) fn trigger_order_previews(state: &State, viewer: SeatId) -> Vec<(crate::game::wire::ChoiceValue, ObjectRef)> {
    co::trigger_order_previews(&CORE, state, viewer)
}
pub(crate) fn granted_stack_program(catalog: &Catalog, state: &State, entry: &StackEntry) -> Option<AbilityDefinition> {
    co::granted_stack_program(&CORE, catalog, state, entry)
}
pub(crate) fn historical_spell_targets_match(catalog: &Catalog, state: &State, placement: &crate::game::events::Event, receipt: EventId, initial: &[Target], expected: &[Target]) -> bool {
    co::historical_spell_targets_match(&CORE, catalog, state, placement, receipt, initial, expected)
}
pub(crate) fn original_trigger_cause(state: &State, entry: &StackEntry) -> Result<EventId, Error> {
    co::original_trigger_cause(state, entry)
}
pub(crate) fn restored_target_matches(catalog: &Catalog, state: &State, entry: &StackEntry, targets: &[Target]) -> bool {
    co::restored_target_matches(&CORE, catalog, state, entry, targets)
}
pub(crate) fn validate_public_announcement(catalog: &Catalog, state: &State, entry: &StackEntry) -> Result<(), Error> {
    co::validate_public_announcement(&CORE, catalog, state, entry)
}
pub(crate) fn validate_trigger_declaration(catalog: &Catalog, state: &State, entry: &StackEntry) -> Result<(), Error> {
    co::validate_trigger_declaration(&CORE, catalog, state, entry)
}
#[cfg(test)]
use crate::game::artifacts::ManaCost;
#[cfg(test)]
use np_rules_scheduler_core::scheduler::placement::changed_target;
#[cfg(test)]
fn place_trigger(
    catalog: &Catalog,
    state: &mut State,
    trigger: Trigger,
    declaration: Option<np_rules_scheduler_core::host::DeclaredTriggerTargets>,
) -> Result<(), Error> {
    co::place_trigger(&CORE, catalog, state, trigger, declaration)
}
#[cfg(test)]
fn place_conspire_copies(catalog: &Catalog, state: &mut State, original_id: StackId) -> Result<(), Error> {
    co::place_conspire_copies(&CORE, catalog, state, original_id)
}
#[cfg(test)]
fn place_replicate_copies(catalog: &Catalog, state: &mut State, original_id: StackId) -> Result<(), Error> {
    co::place_replicate_copies(&CORE, catalog, state, original_id)
}
#[cfg(test)]
fn place_casualty_copies(catalog: &Catalog, state: &mut State, original_id: StackId) -> Result<(), Error> {
    co::place_casualty_copies(&CORE, catalog, state, original_id)
}
#[cfg(test)]
fn insert_stack(
    state: &mut State,
    object: StackObject,
    trigger_context: crate::game::events::TriggerContext,
    trigger_source_damage: Option<crate::game::events::DamageSource>,
    trigger_occurrence: Option<crate::game::events::TriggerReceiptId>,
    paid_cost: Option<np_rules_state_data::actions::PaidCostReceipt>,
) -> Result<(StackId, SeatId), Error> {
    co::insert_stack(&CORE, state, object, trigger_context, trigger_source_damage, trigger_occurrence, paid_cost)
}
#[cfg(test)]
fn copy_stack_item(
    catalog: &Catalog,
    state: &mut State,
    original_id: StackId,
    controller: SeatId,
    override_targets: Option<Vec<Target>>,
) -> Result<Option<StackId>, Error> {
    co::copy_stack_item(&CORE, catalog, state, original_id, controller, override_targets)
}
#[cfg(test)]
fn validate_stack_receipt(
    catalog: &Catalog,
    state: &State,
    entry: &StackEntry,
    ability: &AbilityDefinition,
) -> Result<(), Error> {
    co::validate_stack_receipt(&CORE, catalog, state, entry, ability)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use super::super::{StackKind, Step, stack};
    use crate::game::artifacts::{
        AbilityKind, ActivationAccess, ActivationCost, ActivationRequirements, ActivationResult,
        ActivationSpec, ActivationTiming, CardDefinition, CardProvenance, CardType, Keyword,
        ManaColor, ManaOutput, Operation, fixture_ability,
    };
    use crate::game::artifacts::cost::{
        CasualtyPayment, ConspirePayment, CostSlotId, DeclaredAddon, PaidCostReceipt,
    };
    use crate::game::effects;
    use crate::game::events::{self, TriggerContext};

    fn test_card(
        id: &str,
        card_types: Vec<CardType>,
        mana_cost: Option<ManaCost>,
        keywords: Vec<Keyword>,
    ) -> CardDefinition {
        let pin = "1".repeat(64);
        let is_land = card_types.contains(&CardType::Land);
        let (colors, abilities) = if is_land {
            (
                vec![],
                vec![fixture_ability(
                    format!("{id}:mana"),
                    AbilityKind::Activated {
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
                                0, 0, 0, 1, 0, 0,
                            ])),
                            spend_restriction: None,
                            requirements: ActivationRequirements::default(),
                        },
                    },
                    vec![],
                    vec![],
                )],
            )
        } else {
            (
                vec![ManaColor::Red],
                vec![fixture_ability(
                    format!("{id}:spell"),
                    AbilityKind::Spell,
                    vec![],
                    vec![crate::game::artifacts::Operation::Draw { amount: 1 }],
                )],
            )
        };
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: "Hook Test".into(),
            card_types,
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords,
            colors,
            color_identity: vec![ManaColor::Red],
            mana_cost,
            aura_enchant: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    #[test]
    fn zone_color_follows_only_the_exact_resolving_permanent_spell() {
        use crate::game::artifacts::{ObjectPredicate, TargetRequirement, fixture_catalog_v6};
        use crate::game::effects::{resolve_next_instruction, validate_resolution_targets};
        use crate::game::layers::{current_characteristics, validate_journal};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let a = SeatId(0);
        let permanent = "20000000-0000-0000-0000-000000000461";
        let color_spell = "20000000-0000-0000-0000-000000000462";
        let mut artifact = test_card(permanent, vec![CardType::Artifact], Some(ManaCost {
            generic: 1, colored: [0, 0, 0, 1, 0, 0],
        }), vec![]);
        let permanent_ability = format!("{permanent}:spell");
        artifact.abilities = vec![fixture_ability(
            permanent_ability.clone(), AbilityKind::Spell, vec![], vec![],
        )];
        let mut changer = test_card(color_spell, vec![CardType::Instant], Some(ManaCost {
            generic: 1, colored: [0; 6],
        }), vec![]);
        let changer_ability = format!("{color_spell}:spell");
        changer.abilities = vec![fixture_ability(
            changer_ability.clone(), AbilityKind::Spell,
            vec![TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Stack, Zone::Battlefield], ..Default::default()
            }}],
            vec![Operation::SetTargetZoneColor { target: 0, colors: vec![ManaColor::Blue] }],
        )];
        let catalog = fixture_catalog_v6(vec![artifact, changer]).unwrap();
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "exact-spell-color".into(), seed: 4, first_player: a, config: GameConfig::default(),
            players: ["A", "B"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: [permanent, color_spell].into_iter().map(|definition| FixtureCard {
                definition: definition.into(), owner: a, controller: a, zone: Zone::Hand,
                tapped: false, commander: false,
            }).collect(),
        }).unwrap();
        let put_spell = |state: &mut State, id: &str, ability, targets| {
            let object = state.objects_in(a, Zone::Hand).iter()
                .find_map(|id_in_hand| state.card(*id_in_hand).filter(|card| card.definition == id))
                .unwrap().reference();
            let source = state.move_object(object, Zone::Stack, Some(a)).unwrap();
            let (stack_id, _) = insert_stack(state, StackObject {
                controller: a, kind: StackKind::Spell, source: Some(source),
                program: ProgramRef { card: id.into(), ability }, targets,
            }, TriggerContext::None, None, None, None).unwrap();
            (source, stack_id)
        };
        let (colored_spell, old_id) =
            put_spell(&mut state, permanent, Some(permanent_ability), Vec::new());
        let (_, _) = put_spell(&mut state, color_spell, Some(changer_ability), vec![Target::Stack { stack: old_id }]);
        let mut entry = stack(&state).last().unwrap().clone();
        let mut wrong = entry.clone();
        wrong.object.targets = vec![Target::Object { object: colored_spell }];
        assert!(!validate_resolution_targets(&state, &catalog, &wrong).unwrap());
        assert!(validate_resolution_targets(&state, &catalog, &entry).unwrap());
        entry.targets_checked = true;
        resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        let colors = |state: &State, object| current_characteristics(state, &catalog, object)
            .unwrap().unwrap().colors;
        assert_eq!(colors(&state, colored_spell), vec![ManaColor::Blue]);
        validate_journal(&state, &catalog).unwrap();

        let lacer = stack(&state).last().unwrap().clone();
        let retire = |state: &mut State, entry: &StackEntry, zone: Zone| {
            let proposal = events::ZoneProposal::for_object(state, entry.object.source.unwrap(), zone, None).unwrap();
            let arrival = events::move_stack_spell_zone(state, &catalog, entry, proposal).unwrap();
            let retired = state.scheduler.stack.pop().unwrap();
            assert_eq!(retired.id, entry.id);
            arrival.object
        };
        retire(&mut state, &lacer, Zone::Graveyard);
        assert_eq!(colors(&state, colored_spell), vec![ManaColor::Blue]);
        let copy_id = copy_stack_item(&catalog, &mut state, old_id, a, None).unwrap().unwrap();
        let copy = stack(&state).last().unwrap().clone();
        assert_eq!(copy.id, copy_id);
        assert_eq!(colors(&state, copy.object.source.unwrap()), vec![ManaColor::Red]);
        let copy_token = retire(&mut state, &copy, Zone::Battlefield);
        assert_eq!(colors(&state, copy_token), vec![ManaColor::Red]);
        let original = stack(&state).last().unwrap().clone();
        let arrived = retire(&mut state, &original, Zone::Battlefield);
        assert_eq!(colors(&state, arrived), vec![ManaColor::Blue]);
        validate_journal(&state, &catalog).unwrap();
        assert!(state.object(colored_spell).is_err());
        let proposal = events::ZoneProposal::for_object(&state, arrived, Zone::Graveyard, None).unwrap();
        let departed = events::move_zone(&mut state, &catalog, proposal).unwrap().object;
        assert_eq!(colors(&state, departed), vec![ManaColor::Red]);
        assert!(state.continuous_effects.is_empty());
    }

    #[test]
    fn place_conspire_copies_creates_one_non_recursive_copy_per_paid_instance() {
        use crate::game::artifacts::cost::{ConspireCostSpec, ConspirePayment, CostSpec};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef};

        let spell_id = "00000000-0000-0000-0000-000000000401";
        let conspire_spec = CostSpec {
            conspire: vec![ConspireCostSpec {
                instance_id: "front:conspire:1".into(),
            }],
            ..CostSpec::default()
        };
        let spell_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: spell_id.into(),
            name: "Conspire Copy Fixture".into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![crate::game::artifacts::ManaColor::Red],
            color_identity: vec![crate::game::artifacts::ManaColor::Red],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 1, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{spell_id}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: vec![Operation::Draw { amount: 1 }],
                costs: Some(conspire_spec),
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: crate::game::artifacts::CardProvenance {
                oracle_source_hash: "3".repeat(64),
                rulings_source_hash: "3".repeat(64),
                card_program_fingerprint: "3".repeat(64),
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![spell_def]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "conspire-copy-test".into(),
                seed: 9,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 20,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 20,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: spell_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let hand_card = state.card(state.objects_in(SeatId(0), Zone::Hand)[0]).unwrap().reference();
        let stack_card = state
            .move_object(hand_card, Zone::Stack, Some(SeatId(0)))
            .unwrap();
        let fake_cre = |id: u64| ObjectRef {
            id: crate::game::state::ObjectId(id),
            incarnation: 1,
        };
        let make_receipt = |paid: Vec<ConspirePayment>| PaidCostReceipt {
            payer: SeatId(0),
            announced_source: ObjectRef {
                id: stack_card.id,
                incarnation: stack_card.incarnation - 1,
            },
            ability: format!("{spell_id}:spell"),
            declaration: CostDeclaration {
                conspire_paid: paid,
                ..CostDeclaration::default()
            },
            mana_spent: [1, 0, 0, 1, 0, 0],
            spent_sources: Vec::new(),
            default_destination: Some(Zone::Graveyard),
            intrinsic_counter_prohibition: false,
            objects: Vec::new(),
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        };

        // Unpaid spell produces zero copies.
        let (unpaid_id, _) = insert_stack(
            &mut state,
            StackObject {
                controller: SeatId(0),
                kind: StackKind::Spell,
                source: Some(stack_card),
                program: ProgramRef {
                    card: spell_id.into(),
                    ability: Some(format!("{spell_id}:spell")),
                },
                targets: Vec::new(),
            },
            TriggerContext::None,
            None,
            None,
            Some(make_receipt(Vec::new())),
        )
        .unwrap();
        place_conspire_copies(&catalog, &mut state, unpaid_id).unwrap();
        assert_eq!(stack(&state).len(), 1);

        // Paid spell produces exactly one copy with `is_copy: true` and `paid_cost: None`.
        let (paid_id, _) = insert_stack(
            &mut state,
            StackObject {
                controller: SeatId(0),
                kind: StackKind::Spell,
                source: Some(stack_card),
                program: ProgramRef {
                    card: spell_id.into(),
                    ability: Some(format!("{spell_id}:spell")),
                },
                targets: Vec::new(),
            },
            TriggerContext::None,
            None,
            None,
            Some(make_receipt(vec![ConspirePayment {
                instance_id: "front:conspire:1".into(),
                creatures: [fake_cre(10), fake_cre(11)],
            }])),
        )
        .unwrap();
        place_conspire_copies(&catalog, &mut state, paid_id).unwrap();
        assert_eq!(stack(&state).len(), 3);
        let copy = stack(&state).last().unwrap();
        assert!(copy.is_copy);
        assert!(copy.paid_cost.is_none());
        assert!(copy.action_announcement.is_none());

        // Calling place_conspire_copies on the copy itself creates zero additional copies.
        let copy_id = copy.id;
        place_conspire_copies(&catalog, &mut state, copy_id).unwrap();
        assert_eq!(stack(&state).len(), 3);
    }

    #[test]
    fn place_replicate_copies_handles_zero_one_two_and_prevents_recursion() {
        use crate::game::artifacts::cost::{
            CostSlotId, CostSpec, DeclaredAddon, RepeatableAddon, ReplicateCostSpec,
        };
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef};

        let spell_id = "00000000-0000-0000-0000-000000000402";
        let replicate_spec = CostSpec {
            addons: vec![RepeatableAddon {
                slot: CostSlotId(0),
                mana: ManaCost {
                    generic: 0,
                    colored: [0, 1, 0, 0, 0, 0],
                },
            }],
            replicate: Some(ReplicateCostSpec {
                instance_id: "front:replicate:line:1".into(),
                slot: CostSlotId(0),
            }),
            ..CostSpec::default()
        };
        let spell_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: spell_id.into(),
            name: "Replicate Copy Fixture".into(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![crate::game::artifacts::ManaColor::Blue],
            color_identity: vec![crate::game::artifacts::ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{spell_id}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: vec![Operation::Draw { amount: 1 }],
                costs: Some(replicate_spec),
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: crate::game::artifacts::CardProvenance {
                oracle_source_hash: "4".repeat(64),
                rulings_source_hash: "4".repeat(64),
                card_program_fingerprint: "4".repeat(64),
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![spell_def]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "replicate-copy-test".into(),
                seed: 11,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 20,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 20,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: spell_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let hand_card = state
            .card(state.objects_in(SeatId(0), Zone::Hand)[0])
            .unwrap()
            .reference();
        let stack_card = state
            .move_object(hand_card, Zone::Stack, Some(SeatId(0)))
            .unwrap();
        let make_receipt = |repetitions: u32| PaidCostReceipt {
            payer: SeatId(0),
            announced_source: ObjectRef {
                id: stack_card.id,
                incarnation: stack_card.incarnation - 1,
            },
            ability: format!("{spell_id}:spell"),
            declaration: CostDeclaration {
                addons: vec![DeclaredAddon {
                    slot: CostSlotId(0),
                    repetitions,
                }],
                ..CostDeclaration::default()
            },
            mana_spent: [0, 2 + repetitions, 0, 0, 0, 0],
            spent_sources: Vec::new(),
            default_destination: Some(Zone::Graveyard),
            intrinsic_counter_prohibition: false,
            objects: Vec::new(),
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        };
        let push_spell = |state: &mut State, repetitions: u32| {
            let (id, _) = insert_stack(
                state,
                StackObject {
                    controller: SeatId(0),
                    kind: StackKind::Spell,
                    source: Some(stack_card),
                    program: ProgramRef {
                        card: spell_id.into(),
                        ability: Some(format!("{spell_id}:spell")),
                    },
                    targets: Vec::new(),
                },
                TriggerContext::None,
                None,
                None,
                Some(make_receipt(repetitions)),
            )
            .unwrap();
            id
        };

        // K = 0: zero copies placed.
        let id_0 = push_spell(&mut state, 0);
        place_replicate_copies(&catalog, &mut state, id_0).unwrap();
        assert_eq!(stack(&state).len(), 1);

        // K = 1: one real copy placed with `is_copy: true` and `paid_cost: None`.
        let id_1 = push_spell(&mut state, 1);
        place_replicate_copies(&catalog, &mut state, id_1).unwrap();
        assert_eq!(stack(&state).len(), 3);
        let copy_1 = stack(&state).last().unwrap();
        assert!(copy_1.is_copy);
        assert!(copy_1.paid_cost.is_none());
        assert!(copy_1.action_announcement.is_none());

        // K = 2: two real copies placed; copies themselves never recurse.
        let id_2 = push_spell(&mut state, 2);
        place_replicate_copies(&catalog, &mut state, id_2).unwrap();
        assert_eq!(stack(&state).len(), 6);
        let copy_2a_id = stack(&state)[4].id;
        let copy_2b = &stack(&state)[5];
        assert!(stack(&state)[4].is_copy && stack(&state)[4].paid_cost.is_none());
        assert!(copy_2b.is_copy && copy_2b.paid_cost.is_none());
        place_replicate_copies(&catalog, &mut state, copy_2a_id).unwrap();
        assert_eq!(stack(&state).len(), 6);
    }

    #[test]
    fn place_casualty_copies_creates_one_non_recursive_copy_per_paid_instance() {
        use crate::game::artifacts::cost::{CasualtyCostSpec, CasualtyPayment, CostSpec};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef};

        let spell_id = "00000000-0000-0000-0000-000000000402";
        let casualty_spec = CostSpec {
            casualty: vec![CasualtyCostSpec {
                instance_id: "front:casualty:line:1".into(),
                minimum_power: 1,
            }],
            ..CostSpec::default()
        };
        let spell_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: spell_id.into(),
            name: "Casualty Copy Fixture".into(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![crate::game::artifacts::ManaColor::Blue],
            color_identity: vec![crate::game::artifacts::ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{spell_id}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: vec![Operation::Draw { amount: 1 }],
                costs: Some(casualty_spec),
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: crate::game::artifacts::CardProvenance {
                oracle_source_hash: "4".repeat(64),
                rulings_source_hash: "4".repeat(64),
                card_program_fingerprint: "4".repeat(64),
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![spell_def]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "casualty-copy-test".into(),
                seed: 11,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 20,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 20,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: spell_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let hand_card = state
            .card(state.objects_in(SeatId(0), Zone::Hand)[0])
            .unwrap()
            .reference();
        let stack_card = state
            .move_object(hand_card, Zone::Stack, Some(SeatId(0)))
            .unwrap();
        let fake_cre = ObjectRef {
            id: crate::game::state::ObjectId(20),
            incarnation: 1,
        };
        let make_receipt = |paid: Vec<CasualtyPayment>| PaidCostReceipt {
            payer: SeatId(0),
            announced_source: ObjectRef {
                id: stack_card.id,
                incarnation: stack_card.incarnation - 1,
            },
            ability: format!("{spell_id}:spell"),
            declaration: CostDeclaration {
                casualty_paid: paid,
                ..CostDeclaration::default()
            },
            mana_spent: [1, 1, 0, 0, 0, 0],
            spent_sources: Vec::new(),
            default_destination: Some(Zone::Graveyard),
            intrinsic_counter_prohibition: false,
            objects: Vec::new(),
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        };

        // Declined casualty produces zero copies.
        let (unpaid_id, _) = insert_stack(
            &mut state,
            StackObject {
                controller: SeatId(0),
                kind: StackKind::Spell,
                source: Some(stack_card),
                program: ProgramRef {
                    card: spell_id.into(),
                    ability: Some(format!("{spell_id}:spell")),
                },
                targets: Vec::new(),
            },
            TriggerContext::None,
            None,
            None,
            Some(make_receipt(Vec::new())),
        )
        .unwrap();
        place_casualty_copies(&catalog, &mut state, unpaid_id).unwrap();
        assert_eq!(stack(&state).len(), 1);

        // Paid casualty produces exactly one copy with `is_copy: true` and `paid_cost: None`.
        let (paid_id, _) = insert_stack(
            &mut state,
            StackObject {
                controller: SeatId(0),
                kind: StackKind::Spell,
                source: Some(stack_card),
                program: ProgramRef {
                    card: spell_id.into(),
                    ability: Some(format!("{spell_id}:spell")),
                },
                targets: Vec::new(),
            },
            TriggerContext::None,
            None,
            None,
            Some(make_receipt(vec![CasualtyPayment {
                instance_id: "front:casualty:line:1".into(),
                creature: fake_cre,
            }])),
        )
        .unwrap();
        place_casualty_copies(&catalog, &mut state, paid_id).unwrap();
        assert_eq!(stack(&state).len(), 3);
        let copy = stack(&state).last().unwrap();
        assert!(copy.is_copy);
        assert!(copy.paid_cost.is_none());
        assert!(copy.action_announcement.is_none());

        // Calling place_casualty_copies on the copy itself creates zero additional copies.
        let copy_id = copy.id;
        place_casualty_copies(&catalog, &mut state, copy_id).unwrap();
        assert_eq!(stack(&state).len(), 3);
    }
}

#[cfg(test)]
mod restored_top_level_tests {
    use super::*;
    use super::super::Step;
    use crate::game::artifacts::*;
    use crate::game::effects;
    use crate::game::events::*;
    use crate::game::scheduler::*;
    use crate::game::state::*;
    use crate::game::wire::*;

#[test]
fn source_transform_guard_resolves_copy_then_skips_the_original_trigger() {
    use crate::game::artifacts::{
        CardFaceDefinition, CardLayout, TriggerEvent, fixture_ability, fixture_card_provenance,
        fixture_catalog_v6,
    };
    use crate::game::combat::{AttackAssignment, AttackDeclaration, AttackRecipient, DeclaredAttack};
    use crate::game::effects::{EffectProgress, InstructionOutcome};
    use crate::game::layers::current_characteristics;
    use crate::game::state::{FaceState, Fixture, FixtureCard, FixturePlayer, GameConfig, Zone};

    let a = SeatId(0);
    let b = SeatId(1);
    let card = "80d318f0-f857-4c0f-84cb-066362610aa2";
    let ability = format!("{card}:attack");
    let definition = CardDefinition {
        layout: CardLayout::Transform,
        secondary_face: Some(CardFaceDefinition {
            face_id: "other".into(),
            name: "Other Spirit".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            subtypes: vec!["spirit".into()],
            power: Some(3),
            toughness: Some(3),
            loyalty: None,
            defense: None,
            keywords: vec![],
            colors: vec![],
            mana_cost: None,
            aura_enchant: None,
            saga_final_chapter: None,
            abilities: vec![],
        }),
        snow: false,
        world: false,
        id: card.into(),
        name: "Guarded Spirit".into(),
        card_types: vec![CardType::Creature],
        legendary: false,
        basic: false,
        token: false,
        subtypes: vec!["spirit".into()],
        power: Some(2),
        toughness: Some(2),
        keywords: vec![],
        colors: vec![],
        color_identity: vec![],
        mana_cost: Some(ManaCost { generic: 3, colored: [0; 6] }),
        aura_enchant: None,
        abilities: vec![
            fixture_ability(format!("{card}:spell"), AbilityKind::Spell, vec![], vec![]),
            fixture_ability(ability.clone(), AbilityKind::Triggered { event: TriggerEvent::SelfAttacked },
                vec![], vec![Operation::Transform { target: None }]),
        ],
        source: fixture_card_provenance(),
        saga_final_chapter: None,
    };
    let catalog = fixture_catalog_v6(vec![definition]).unwrap();
    let mut state = State::from_fixture(&catalog, Fixture {
        game_id: "source-transform-copy".into(),
        seed: 18,
        first_player: a,
        config: GameConfig::default(),
        players: vec![FixturePlayer { label: "A".into(), life: 40 }, FixturePlayer { label: "B".into(), life: 40 }],
        cards: vec![FixtureCard { definition: card.into(), owner: a, controller: a,
            zone: Zone::Battlefield, tapped: false, commander: false }],
    }).unwrap();
    state.scheduler.turn.number = 1;
    state.scheduler.turn.active = a;
    state.scheduler.turn.step = Step::DeclareAttackers;
    let source = state.battlefield().next().unwrap().reference();
    let facts = current_characteristics(&state, &catalog, source).unwrap().unwrap();
    events::publish_attack_declaration(&mut state, &catalog, AttackDeclaration {
        active: a,
        members: vec![DeclaredAttack { had_counter: false, attached_attack_sources: vec![], facts,
            recipient: AttackRecipient::Player(b), commander: None, token: None,
            equipment: vec![], saddled: false }],
    }, vec![AttackAssignment { attacker: source, defender: b, permanent: None }]).unwrap();
    let TriggerProgress::Ready(mut ready) = events::next_triggers(&mut state, &[a, b]).unwrap() else {
        panic!("one trigger should require no ordering choice");
    };
    assert_eq!(ready.len(), 1);
    let triggered = ready.pop().unwrap();
    assert_eq!(triggered.ability, ability);
    let cause = triggered.cause;
    place_trigger(&catalog, &mut state, triggered, None).unwrap();
    let mut original = stack(&state).last().unwrap().clone();
    let copy_id = copy_stack_item(&catalog, &mut state, original.id, b, None).unwrap().unwrap();
    let mut copy = stack(&state).last().unwrap().clone();
    assert_eq!(copy.id, copy_id);
    validate_stack_receipt(&catalog, &state, &copy, catalog.ability(&ability).unwrap()).unwrap();
    assert_eq!(original_source_transform_cause(&state, &copy).unwrap(), cause);
    copy.targets_checked = true;
    original.targets_checked = true;

    let saved = serde_json::to_vec(&copy).unwrap();
    let restored: StackEntry = serde_json::from_slice(&saved).unwrap();
    assert_eq!(original_source_transform_cause(&state, &restored).unwrap(), cause);
    assert!(matches!(effects::resolve_next_instruction(&mut state, &catalog, &restored).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)));
    assert_eq!(state.face_state(source), Some(FaceState::Back));
    assert!(matches!(effects::resolve_next_instruction(&mut state, &catalog, &original).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Skipped)));
    assert_eq!(state.face_state(source), Some(FaceState::Back));

    let mut stale = restored;
    stale.id = StackId(copy_id.0 + 1);
    assert!(original_source_transform_cause(&state, &stale).is_err());
}


#[test]
fn changed_target_chain_rejects_noops_and_reordered_replay() {
    let a = Target::Player { seat: SeatId(0) };
    let b = Target::Player { seat: SeatId(1) };
    let c = Target::Player { seat: SeatId(2) };
    assert_eq!(changed_target(a, a, a), None);
    assert_eq!(changed_target(b, c, a), None);
    assert_eq!(changed_target(b, c, changed_target(a, b, a).unwrap()), Some(c));
}

}
