//! Thin shim forwarding to `np_rules_host_events::facades::modifiers`.

use super::host_core::RuntimeEventsCoreHost;
use super::{DamageModifier, DamageProposal, DamageSource, DamageTarget, EventError, ModifierId, NewDamageModifier};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::damage_rules::PreventionProhibition;
use crate::game::state::{ObjectRef, SeatId, State};
use np_rules_host_events::facades::modifiers as f;

pub use np_rules_events_core::modifiers::{
    CATALOG_MODIFIER_ID, CatalogModifierExt, ChosenSourceMatcher, ChosenSourceRedirectionVersion,
    PROTECTION_MODIFIER_ID, SHIELD_COUNTER_MODIFIER_ID, ScopedPreventionRuleExt,
    SourceScopedShield, apply_prevention_prohibitions, apply_scoped_prevention_prohibitions,
    build_chosen_source_shield_modifier, prevention_prohibited_by_rules,
};
pub use np_rules_state_data::events::modifiers::{CatalogModifier, ScopedPreventionRule};

pub(super) fn gather(state: &State, catalog: &Catalog, proposals: &[DamageProposal], active: &[DamageModifier]) -> Result<Vec<CatalogModifier>, EventError> { f::gather(&RuntimeEventsCoreHost, state, catalog, proposals, active) }
pub(super) fn gather_with_counter_removals(state: &State, catalog: &Catalog, proposals: &[DamageProposal], active: &[DamageModifier]) -> Result<(Vec<CatalogModifier>, Vec<(ModifierId, np_rules_state_data::events::damage::CounterRemovalSpec)>), EventError> { f::gather_with_counter_removals(&RuntimeEventsCoreHost, state, catalog, proposals, active) }
pub(super) fn gather_prevention_prohibitions(state: &State, catalog: &Catalog) -> Result<Vec<(SeatId, PreventionProhibition)>, EventError> { f::gather_prevention_prohibitions(&RuntimeEventsCoreHost, state, catalog) }
pub(super) fn gather_scoped_prevention_prohibitions(state: &State, catalog: &Catalog, proposals: &[DamageProposal], active: &[DamageModifier]) -> Result<Vec<ScopedPreventionRule>, EventError> { f::gather_scoped_prevention_prohibitions(&RuntimeEventsCoreHost, state, catalog, proposals, active) }
pub(crate) fn register_chosen_source_shield(state: &mut State, chosen_source: ObjectRef, subject: Option<DamageTarget>, limit: Option<u32>, expires_after_turn: Option<u64>, label: String) -> Result<ModifierId, EventError> { f::register_chosen_source_shield(&RuntimeEventsCoreHost, state, chosen_source, subject, limit, expires_after_turn, label) }
pub(crate) fn register_chosen_source_redirection(state: &mut State, chosen_source: ObjectRef, subject: Option<DamageTarget>, destination: DamageTarget, chosen_source_redirection_version: Option<u32>, expires_after_turn: Option<u64>, label: String) -> Result<ModifierId, EventError> { f::register_chosen_source_redirection(&RuntimeEventsCoreHost, state, chosen_source, subject, destination, chosen_source_redirection_version, expires_after_turn, label) }
pub(crate) fn build_chosen_source_redirection_modifier(chosen_source: ObjectRef, subject: Option<DamageTarget>, destination: DamageTarget, chosen_source_redirection_version: Option<u32>, expires_after_turn: Option<u64>, label: String) -> Result<NewDamageModifier, EventError> { f::build_chosen_source_redirection_modifier(chosen_source, subject, destination, chosen_source_redirection_version, expires_after_turn, label) }

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use super::super::damage::CounterRemovalSpec;
    use super::super::{
        DamageModifier, DamageModifierEffect, DamageProposal, DamageScope, DamageSource,
        DamageTarget, EventError, EventKind, ModifierId, NewDamageModifier, PreventionAftermath,
        PreventionAmount,
    };
    use crate::game::artifacts::damage_rules::{
        DamagePreventionAftermath, DamageRecipientPredicate, DamageRuleContext, LinkedDamageFacts,
        LinkedPrevention, PreventionProhibition, PreventionProhibitionScope,
    };
    use crate::game::artifacts::{
        AbilityDefinition, AbilityId, AbilityKind, CardDefinition, CardType, Catalog,
        ControllerRelation, CounterKind, DamageRule, ManaColor, ObjectPredicate,
    };
    use crate::game::combat::CombatEvent;
    use crate::game::events::{DamageKeywords, SourceColors};
    use crate::game::state::{ObjectId, ObjectKind, ObjectRef, SeatId, State, Zone};
    use np_rules_events_core::modifiers::is_source_predicate_sealed;

    fn controller_creature_rule(combat_only: bool) -> PreventionProhibition {
        PreventionProhibition {
            source: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            combat_only,
        }
    }

    fn proposal(controller: SeatId, combat: bool) -> DamageProposal {
        DamageProposal {
            source: DamageSource {
                object: None,
                controller,
                keywords: DamageKeywords::default(),
                colors: SourceColors::default(),
                protection_creature: None,
            },
            target: DamageTarget::Player(SeatId(1)),
            amount: 3,
            combat,
        }
    }

    #[test]
    fn prevention_prohibition_respects_combat_controller_and_creature_flags() {
        let [a, b] = [SeatId(0), SeatId(1)];
        let combat_only = [(a, controller_creature_rule(true))];
        let mut p = proposal(a, true);
        apply_prevention_prohibitions(&mut p, true, &combat_only);
        assert!(p.source.keywords.prevention_prohibited);

        let mut noncombat = proposal(a, false);
        apply_prevention_prohibitions(&mut noncombat, true, &combat_only);
        assert!(!noncombat.source.keywords.prevention_prohibited);

        let mut noncreature = proposal(a, true);
        apply_prevention_prohibitions(&mut noncreature, false, &combat_only);
        assert!(!noncreature.source.keywords.prevention_prohibited);

        let mut foreign = proposal(b, true);
        apply_prevention_prohibitions(&mut foreign, true, &combat_only);
        assert!(!foreign.source.keywords.prevention_prohibited);

        let any_damage = [(a, controller_creature_rule(false))];
        apply_prevention_prohibitions(&mut noncombat, true, &any_damage);
        assert!(noncombat.source.keywords.prevention_prohibited);
    }

    #[test]
    fn catalog_modifier_matches_recipient_combat_and_qualified_source() {
        let [alice, bob] = [SeatId(0), SeatId(1)];
        let provider = ObjectRef {
            id: ObjectId(1),
            incarnation: 1,
        };
        let qualified = DamageSource {
            object: Some(ObjectRef {
                id: ObjectId(2),
                incarnation: 1,
            }),
            controller: alice,
            keywords: DamageKeywords::default(),
            colors: SourceColors::from_colors(&[ManaColor::Red]),
            protection_creature: Some(true),
        };
        let other = DamageSource {
            object: Some(ObjectRef {
                id: ObjectId(3),
                incarnation: 1,
            }),
            ..qualified
        };
        let entry = CatalogModifier {
            provider,
            ability: "ability:1".into(),
            controller: alice,
            modifier: DamageModifier {
                id: ModifierId(CATALOG_MODIFIER_ID),
                spec: NewDamageModifier {
                    scope: DamageScope::Any,
                    effect: DamageModifierEffect::Multiply { factor: 2 },
                    label: "Double combat damage to opponent permanents".into(),
                    expires_after_turn: None,
                    combat: None,
                    application_group: None,
                    source: None,
                    scope_filter: None,
                    aftermath_token: None,
                },
            },
            qualified_sources: vec![qualified],
            recipient: DamageRecipientPredicate::OpponentPermanent,
            attached_object: None,
            chosen_player: None,
            recipient_subtype: None,
            recipient_exclude_self: false,
            include_controller: false,
            linked: None,
            qualified_recipients: None,
            combat: Some(true),
            application_group: None,
        };
        assert!(entry.matches(qualified, true, None, bob, false, &[CardType::Creature]));
        assert!(!entry.matches(qualified, false, None, bob, false, &[CardType::Creature]));
        assert!(!entry.matches(qualified, true, None, bob, true, &[]));
        assert!(!entry.matches(qualified, true, None, alice, false, &[CardType::Creature]));
        assert!(!entry.matches(other, true, None, bob, false, &[CardType::Creature]));

        let mut linked = entry.clone();
        linked.attached_object = qualified.object;
        linked.linked = Some(LinkedPrevention::ToOrByAttached { combat_only: true });
        assert!(linked.matches(qualified, true, None, bob, true, &[]));
        assert!(linked.matches(other, true, qualified.object, alice, false, &[CardType::Creature]));
        assert!(!linked.matches(other, true, other.object, alice, false, &[CardType::Creature]));
        assert!(!linked.matches(qualified, false, None, bob, true, &[]));
        linked.linked = Some(LinkedPrevention::ByAttached { combat_only: false });
        assert!(!linked.matches(other, true, qualified.object, alice, false, &[CardType::Creature]));
        linked.attached_object = None;
        assert!(!linked.matches(DamageSource { object: None, ..qualified }, true, None, bob, true, &[]));
        linked.combat = None;
        linked.linked = Some(LinkedPrevention::NoncombatToControllerOrOtherPermanents);
        assert!(linked.matches(other, false, None, alice, true, &[]));
        assert!(!linked.matches(other, false, Some(provider), alice, false, &[CardType::Planeswalker]));
        assert!(!linked.matches(other, false, None, bob, true, &[]));
        linked.linked = Some(LinkedPrevention::BySelfToSnowCreature);
        let own = DamageSource { object: Some(provider), ..qualified };
        assert!(linked.matches_with_subtypes(own, false, other.object, bob, false, &[CardType::Creature], true, false, &[]));
        assert!(!linked.matches(own, false, other.object, bob, false, &[CardType::Creature]));
    }

    #[test]
    fn scoped_prevention_prohibitions_cover_all_five_scopes() {
        let [alice, bob] = [SeatId(0), SeatId(1)];
        let self_obj = ObjectRef {
            id: ObjectId(10),
            incarnation: 1,
        };
        let matched_source = DamageSource {
            object: Some(self_obj),
            controller: alice,
            keywords: DamageKeywords::default(),
            colors: SourceColors::from_colors(&[ManaColor::Red]),
            protection_creature: Some(true),
        };
        let other_source = DamageSource {
            object: Some(ObjectRef {
                id: ObjectId(11),
                incarnation: 1,
            }),
            controller: bob,
            keywords: DamageKeywords::default(),
            colors: SourceColors::default(),
            protection_creature: Some(false),
        };
        let p = |source, combat| DamageProposal {
            source,
            target: DamageTarget::Player(bob),
            amount: 3,
            combat,
        };

        let global = ScopedPreventionRule {
            controller: alice,
            provider: self_obj,
            scope: PreventionProhibitionScope::Global,
            combat_only: false,
            qualified_sources: vec![],
        };
        assert!(global.prohibits(&p(other_source, false), false));

        let all_combat = ScopedPreventionRule {
            controller: alice,
            provider: self_obj,
            scope: PreventionProhibitionScope::AllCombat,
            combat_only: true,
            qualified_sources: vec![],
        };
        assert!(all_combat.prohibits(&p(other_source, true), false));
        assert!(!all_combat.prohibits(&p(other_source, false), false));

        let self_rule = ScopedPreventionRule {
            controller: alice,
            provider: self_obj,
            scope: PreventionProhibitionScope::SelfSource,
            combat_only: false,
            qualified_sources: vec![],
        };
        assert!(self_rule.prohibits(&p(matched_source, false), true));
        assert!(!self_rule.prohibits(&p(other_source, false), true));

        let controller_creatures = ScopedPreventionRule {
            controller: alice,
            provider: self_obj,
            scope: PreventionProhibitionScope::ControllerCreatures,
            combat_only: true,
            qualified_sources: vec![],
        };
        assert!(controller_creatures.prohibits(&p(matched_source, true), true));
        assert!(!controller_creatures.prohibits(&p(matched_source, false), true));
        assert!(!controller_creatures.prohibits(&p(matched_source, true), false));
        assert!(!controller_creatures.prohibits(&p(other_source, true), true));

        let predicate_rule = ScopedPreventionRule {
            controller: alice,
            provider: self_obj,
            scope: PreventionProhibitionScope::Predicate,
            combat_only: false,
            qualified_sources: vec![matched_source],
        };
        assert!(predicate_rule.prohibits(&p(matched_source, false), true));
        assert!(!predicate_rule.prohibits(&p(other_source, true), true));
    }

    #[test]
    fn source_predicate_with_subtypes_all_is_not_sealed() {
        let mut predicate = ObjectPredicate::default();
        assert!(is_source_predicate_sealed(&predicate));

        predicate.subtypes_all = vec!["human".to_string(), "warrior".to_string()];
        assert!(!is_source_predicate_sealed(&predicate));
    }

    fn test_creature_def(
        id: &str,
        name: &str,
        abilities: Vec<AbilityDefinition>,
    ) -> CardDefinition {
        let mut all_abilities = vec![crate::game::artifacts::fixture_ability(
            format!("{id}:spell"),
            AbilityKind::Spell,
            Vec::new(),
            Vec::new(),
        )];
        all_abilities.extend(abilities);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: all_abilities,
            source: crate::game::artifacts::fixture_card_provenance(),
            saga_final_chapter: None,
        }
    }

    fn test_state_with_cards(
        catalog: &Catalog,
        cards: Vec<crate::game::state::FixtureCard>,
    ) -> State {
        State::from_fixture(
            catalog,
            crate::game::state::Fixture {
                game_id: "damage-modifiers-ext-test".into(),
                seed: 1,
                first_player: SeatId(0),
                config: crate::game::state::GameConfig::default(),
                players: vec![
                    crate::game::state::FixturePlayer {
                        label: "Alice".into(),
                        life: 20,
                    },
                    crate::game::state::FixturePlayer {
                        label: "Bob".into(),
                        life: 20,
                    },
                ],
                cards,
            },
        )
        .unwrap()
    }

    fn find_battlefield_ref(state: &State, def_id: &str) -> ObjectRef {
        state
            .battlefield()
            .find(|card| card.definition == def_id)
            .unwrap()
            .reference()
    }

    fn object_source(object: ObjectRef, controller: SeatId) -> DamageSource {
        DamageSource {
            object: Some(object),
            controller,
            keywords: DamageKeywords::default(),
            colors: SourceColors::default(),
            protection_creature: Some(true),
        }
    }

    fn set_combat_state(
        state: &mut State,
        attacking_player: SeatId,
        declaration: Option<super::super::EventId>,
        blockers_declared: Vec<SeatId>,
        attacks: Vec<(crate::game::combat::AttackAssignment, bool)>,
        blocks: Vec<(crate::game::combat::BlockAssignment, SeatId)>,
    ) {
        let attacks_json: Vec<_> = attacks
            .into_iter()
            .map(|(assignment, was_blocked)| {
                serde_json::json!({
                    "assignment": assignment,
                    "was_blocked": was_blocked,
                })
            })
            .collect();
        let blocks_json: Vec<_> = blocks
            .into_iter()
            .map(|(assignment, controller)| {
                serde_json::json!({
                    "assignment": assignment,
                    "controller": controller,
                })
            })
            .collect();
        state.combat = serde_json::from_value(serde_json::json!({
            "attacking_player": attacking_player,
            "declaration": declaration,
            "attackers_declared": true,
            "had_attackers": !attacks_json.is_empty(),
            "blockers_declared": blockers_declared,
            "attacks": attacks_json,
            "blocks": blocks_json,
            "ordinary_second_damage": [],
            "damage": null,
        }))
        .unwrap();
    }

    #[test]
    fn chosen_damage_type_uses_the_designating_source_and_exact_dealer() {
        use crate::game::artifacts::{EntryRule, fixture_ability, fixture_catalog_v6};
        use crate::game::events::{DamageProgress, commit_damage_with_catalog, prepare_damage_with_catalog};
        let (alice, bob) = (SeatId(0), SeatId(1));
        let source = "00000000-0000-0000-0000-000000000342";
        let chosen = "00000000-0000-0000-0000-000000000343";
        let other = "00000000-0000-0000-0000-000000000344";
        let chooser = test_creature_def(source, "Type chooser", vec![
            fixture_ability(format!("{source}:entry"), AbilityKind::Entry { rule: EntryRule::ChooseCreatureType { options: vec![], counter_per_controlled: None } }, vec![], vec![]),
            fixture_ability(format!("{source}:replace"), AbilityKind::DamageRule { rule: DamageRule::DoubleControlledChosenTypeDamage },
                vec![], vec![]),
        ]);
        let mut elf = test_creature_def(chosen, "Elf", vec![]);
        elf.subtypes = vec!["elf".into()];
        let mut goblin = test_creature_def(other, "Goblin", vec![]);
        goblin.subtypes = vec!["goblin".into()];
        let catalog = fixture_catalog_v6(vec![chooser, elf, goblin]).unwrap();
        let fixture = |id: &str, seat, zone| crate::game::state::FixtureCard {
            definition: id.into(), owner: seat, controller: seat, zone,
            tapped:false, commander:false,
        };
        let mut state = test_state_with_cards(&catalog, vec![
            fixture(source,alice,Zone::Hand), fixture(chosen,alice,Zone::Battlefield),
            fixture(other,alice,Zone::Battlefield), fixture(chosen,bob,Zone::Battlefield),
        ]);
        let hand = state.card(state.objects_in(alice, Zone::Hand)[0]).unwrap().reference();
        let chooser = state.move_object(hand, Zone::Battlefield, Some(alice)).unwrap();
        state.install_entry_creature_type(chooser, "Elf").unwrap();

        for (seat, definition, recipient, expected_life) in [
            (alice, chosen, bob, 18), (alice, other, bob, 19), (bob, chosen, alice, 19),
        ] {
            let dealer = state.battlefield().find(|card| card.controller == seat && card.definition == definition)
                .unwrap().reference();
            let proposal = DamageProposal { source: object_source(dealer, seat),
                target: DamageTarget::Player(recipient), amount: 1, combat: false };
            let DamageProgress::Complete(draft) = prepare_damage_with_catalog(&state,&catalog,vec![proposal]).unwrap()
                else { panic!("one matching double rule should resolve automatically") };
            let mut restored = state.clone();
            commit_damage_with_catalog(&mut restored,&catalog,draft).unwrap();
            assert_eq!(restored.player(recipient).unwrap().life, expected_life);
        }
    }

    #[test]
    fn provider_counter_bonus_and_first_strike_prevention_use_real_damage_events() {
        use crate::game::artifacts::{Keyword, fixture_ability, fixture_catalog_v6};
        use crate::game::events::{DamageProgress, commit_damage_with_catalog, prepare_damage_with_catalog};
        let (alice, bob) = (SeatId(0), SeatId(1));
        let fire_id = "00000000-0000-0000-0000-000000000337";
        let ward_id = "00000000-0000-0000-0000-000000000338";
        let striker_id = "00000000-0000-0000-0000-000000000339";
        let other_id = "00000000-0000-0000-0000-000000000340";
        let mut fire = test_creature_def(fire_id, "Fire source", vec![fixture_ability(
            format!("{fire_id}:rule"), AbilityKind::DamageRule {
                rule: DamageRule::AddProviderCounterToOpponentDamage { counter: CounterKind::Fire },
            }, vec![], vec![],
        )]);
        fire.card_types = vec![CardType::Enchantment];
        fire.power = None;
        fire.toughness = None;
        let ward = test_creature_def(ward_id, "Ward", vec![fixture_ability(
            format!("{ward_id}:rule"), AbilityKind::DamageRule { rule: DamageRule::PreventAll {
                source: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    keywords_all: vec![Keyword::FirstStrike], ..Default::default()
                },
                recipient: DamageRecipientPredicate::SelfSource, combat: None,
                source_controller_turn_only: false, application_group: None,
            }}, vec![], vec![],
        )]);
        let mut striker = test_creature_def(striker_id, "First striker", vec![]);
        striker.keywords = vec![Keyword::FirstStrike];
        let catalog = fixture_catalog_v6(vec![fire, ward, striker,
            test_creature_def(other_id, "Other", vec![])]).unwrap();
        let fixture = |id: &str, seat| crate::game::state::FixtureCard {
            definition: id.into(), owner:seat, controller:seat, zone:Zone::Battlefield,
            tapped:false, commander:false,
        };
        let mut state = test_state_with_cards(&catalog, vec![
            fixture(fire_id, alice), fixture(ward_id, alice), fixture(striker_id, bob), fixture(other_id, bob),
        ]);
        let fire = find_battlefield_ref(&state, fire_id);
        let ward = find_battlefield_ref(&state, ward_id);
        let striker = find_battlefield_ref(&state, striker_id);
        let other = find_battlefield_ref(&state, other_id);
        state.add_counters(fire, "fire", 3).unwrap();
        let run = |state: &State, source, target| {
            let mut branch = state.clone();
            let proposal = DamageProposal { source, target, amount: 1, combat: false };
            let DamageProgress::Complete(draft) = prepare_damage_with_catalog(&branch, &catalog, vec![proposal]).unwrap()
                else { panic!("this replacement set should resolve automatically") };
            commit_damage_with_catalog(&mut branch, &catalog, draft).unwrap();
            branch
        };
        let affected = run(&state, object_source(ward, alice), DamageTarget::Player(bob));
        assert_eq!(affected.player(bob).unwrap().life, 16);
        let unaffected = run(&state, object_source(striker, bob), DamageTarget::Player(alice));
        assert_eq!(unaffected.player(alice).unwrap().life, 19);
        assert_eq!(run(&state, object_source(striker, bob), DamageTarget::Object(ward))
            .object(ward).unwrap().marked_damage, 0);
        assert_eq!(run(&state, object_source(other, bob), DamageTarget::Object(ward))
            .object(ward).unwrap().marked_damage, 1);
    }

    #[test]
    fn combat_doubling_uses_the_exact_live_equipped_source_and_recipient() {
        use crate::game::events::{
            DamageProgress, commit_damage_with_catalog, prepare_damage_with_catalog,
        };

        let [alice, bob] = [SeatId(0), SeatId(1)];
        let equipment = "00000000-0000-0000-0000-000000000118";
        let wearer = "00000000-0000-0000-0000-000000000119";
        let other = "00000000-0000-0000-0000-000000000120";
        let replacement = |received: bool| DamageRule::Multiply {
            factor: 2,
            source: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                is_source_attached_object: (!received).then_some(true),
                exclude_attached_object: received,
                ..ObjectPredicate::default()
            },
            recipient: if received {
                DamageRecipientPredicate::SourceAttachedObjectOfType { card_type: CardType::Creature }
            } else { DamageRecipientPredicate::Any },
            combat: Some(true),
        };
        let rules = [false, true].into_iter().enumerate().map(|(i, received)| {
            crate::game::artifacts::fixture_ability(
                format!("{equipment}:static:{i}"),
                AbilityKind::DamageRule { rule: replacement(received) },
                vec![],
                vec![],
            )
        }).collect();
        let mut equipment_def = test_creature_def(equipment, "Equipment", rules);
        equipment_def.card_types = vec![CardType::Artifact];
        equipment_def.subtypes = vec!["Equipment".into()];
        equipment_def.power = None;
        equipment_def.toughness = None;
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            equipment_def,
            test_creature_def(wearer, "Wearer", vec![]),
            test_creature_def(other, "Other", vec![]),
        ]).unwrap();
        let fixture = |id: &str, seat| crate::game::state::FixtureCard {
            definition: id.into(),
            owner: seat,
            controller: seat,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let mut state = test_state_with_cards(&catalog, vec![
            fixture(equipment, alice), fixture(wearer, alice), fixture(other, bob),
        ]);
        let equipment = find_battlefield_ref(&state, equipment);
        let wearer = find_battlefield_ref(&state, wearer);
        let other = find_battlefield_ref(&state, other);
        state.attach_to_object(equipment, wearer).unwrap();
        for (source, target, combat, expected) in [
            (object_source(wearer, alice), wearer, true, 2),
            (object_source(wearer, alice), other, true, 2),
            (object_source(other, bob), wearer, true, 2),
            (object_source(other, bob), other, true, 1),
            (object_source(other, bob), wearer, false, 1),
        ] {
            let proposal = DamageProposal { source, target: DamageTarget::Object(target), amount: 1, combat };
            let DamageProgress::Complete(draft) =
                prepare_damage_with_catalog(&state, &catalog, vec![proposal]).unwrap()
            else {
                panic!("exact source/recipient roles admit at most one multiplier");
            };
            let mut branch = state.clone();
            commit_damage_with_catalog(&mut branch, &catalog, draft).unwrap();
            assert_eq!(branch.object(target).unwrap().marked_damage, expected);
        }
    }

    #[test]
    fn filtered_prevention_uses_exact_recipients_and_committed_amounts() {
        use crate::game::artifacts::{ControllerRelation, object_predicate::CombatStateFilter};
        use crate::game::combat::AttackAssignment;
        use crate::game::events::{
            DamageProgress, commit_damage_with_catalog, prepare_damage_with_catalog,
        };

        let [alice, bob] = [SeatId(0), SeatId(1)];
        let ward = "00000000-0000-0000-0000-000000000114";
        let soldier = "00000000-0000-0000-0000-000000000115";
        let other = "00000000-0000-0000-0000-000000000116";
        let enemy = "00000000-0000-0000-0000-000000000117";
        let fixture = |id: &str, seat| crate::game::state::FixtureCard {
            definition: id.into(),
            owner: seat,
            controller: seat,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        for (limit, protected_marked_damage) in [(None, 0), (Some(1), 1)] {
            let ability = crate::game::artifacts::fixture_ability(
                format!("{ward}:static"),
                AbilityKind::DamageRule { rule: DamageRule::PreventMatchingPermanent {
                    source: ObjectPredicate::default(),
                    recipient: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature],
                        subtypes_all: vec!["soldier".into()],
                        combat_state: Some(CombatStateFilter::Attacking),
                        exclude_source: true,
                        ..ObjectPredicate::default()
                    },
                    combat: Some(false),
                    amount: limit,
                }},
                vec![],
                vec![],
            );
            let mut ward_def = test_creature_def(ward, "Ward", vec![ability]);
            ward_def.subtypes = vec!["Soldier".into()];
            let mut soldier_def = test_creature_def(soldier, "Soldier", vec![]);
            soldier_def.subtypes = vec!["Soldier".into()];
            let mut enemy_def = test_creature_def(enemy, "Enemy Soldier", vec![]);
            enemy_def.subtypes = vec!["Soldier".into()];
            // These game-event tests inspect committed damage without an SBA pass.
            let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
                ward_def, soldier_def, test_creature_def(other, "Other", vec![]), enemy_def,
            ]).unwrap();
            let mut state = test_state_with_cards(&catalog, vec![
                fixture(ward, alice), fixture(soldier, alice), fixture(other, alice), fixture(enemy, bob),
            ]);
            let ward = find_battlefield_ref(&state, ward);
            let soldier = find_battlefield_ref(&state, soldier);
            let other = find_battlefield_ref(&state, other);
            let enemy = find_battlefield_ref(&state, enemy);
            let source = object_source(enemy, bob);
            let attack = |attacker| (AttackAssignment { attacker, defender: bob, permanent: None }, false);
            for (attacks, target, combat, expected) in [
                (vec![attack(soldier)], soldier, false, protected_marked_damage),
                (vec![], soldier, false, 2),
                (vec![attack(soldier)], soldier, true, 2),
                (vec![attack(ward)], ward, false, 2),
                (vec![attack(other)], other, false, 2),
                (vec![attack(soldier)], enemy, false, 2),
            ] {
                set_combat_state(&mut state, alice, None, vec![], attacks, vec![]);
                let proposal = DamageProposal { source, target: DamageTarget::Object(target), amount: 2, combat };
                let DamageProgress::Complete(draft) =
                    prepare_damage_with_catalog(&state, &catalog, vec![proposal]).unwrap()
                else {
                    panic!("one prevention rule cannot require ordering");
                };
                let mut branch = state.clone();
                commit_damage_with_catalog(&mut branch, &catalog, draft).unwrap();
                assert_eq!(branch.object(target).unwrap().marked_damage, expected);
            }
        }
    }

    #[test]
    fn attacking_prevention_tracks_current_combat_and_revalidates_damage() {
        use crate::game::combat::AttackAssignment;
        use crate::game::events::{
            DamageProgress, commit_damage_with_catalog, prepare_damage_with_catalog,
        };

        let [alice, bob] = [SeatId(0), SeatId(1)];
        let ward = "00000000-0000-0000-0000-000000000111";
        let attacker = "00000000-0000-0000-0000-000000000112";
        let enemy = "00000000-0000-0000-0000-000000000113";
        let make_card = |id: &str, seat| crate::game::state::FixtureCard {
            definition: id.into(),
            owner: seat,
            controller: seat,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        for (scope, artifact, combat, protected) in [
            (LinkedPrevention::ToControlledAttacker { combat_only: false }, false, false, true),
            (LinkedPrevention::ToControlledAttacker { combat_only: true }, false, false, false),
            (LinkedPrevention::ToControlledAttacker { combat_only: true }, false, true, true),
            (LinkedPrevention::CombatToControlledArtifactAttacker, false, true, false),
            (LinkedPrevention::CombatToControlledArtifactAttacker, true, false, false),
            (LinkedPrevention::CombatToControlledArtifactAttacker, true, true, true),
        ] {
            let mut creature = test_creature_def(attacker, "Attacker", vec![]);
            if artifact {
                creature.card_types.insert(0, CardType::Artifact);
            }
            let ability = crate::game::artifacts::fixture_ability(
                format!("{ward}:static"),
                AbilityKind::DamageRule { rule: DamageRule::PreventLinked { scope } },
                vec![],
                vec![],
            );
            let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
                test_creature_def(ward, "Ward", vec![ability]),
                creature,
                test_creature_def(enemy, "Opponent", vec![]),
            ]).unwrap();
            let mut state = test_state_with_cards(&catalog, vec![
                make_card(ward, alice), make_card(attacker, alice), make_card(enemy, bob),
            ]);
            let target = find_battlefield_ref(&state, attacker);
            let source = object_source(find_battlefield_ref(&state, enemy), bob);
            let proposal = DamageProposal { source, target: DamageTarget::Object(target), amount: 1, combat };
            let prepare = |state: &State, proposal| {
                let DamageProgress::Complete(draft) =
                    prepare_damage_with_catalog(state, &catalog, vec![proposal]).unwrap()
                else {
                    panic!("a single prevention effect needs no ordering decision")
                };
                draft
            };
            let idle = prepare(&state, proposal);
            let mut idle_branch = state.clone();
            commit_damage_with_catalog(&mut idle_branch, &catalog, idle.clone()).unwrap();
            assert_eq!(idle_branch.object(target).unwrap().marked_damage, 1);

            let attack = AttackAssignment { attacker: target, defender: bob, permanent: None };
            set_combat_state(&mut state, alice, None, vec![], vec![(attack, false)], vec![]);
            assert!(commit_damage_with_catalog(&mut state, &catalog, idle).is_err());
            assert_eq!(state.object(target).unwrap().marked_damage, 0);

            let live = prepare(&state, proposal);
            let mut branch = state.clone();
            commit_damage_with_catalog(&mut branch, &catalog, live.clone()).unwrap();
            assert_eq!(branch.object(target).unwrap().marked_damage, if protected { 0 } else { 1 });

            if protected {
                use crate::game::events::{
                    DamageContinuation, register_damage_modifier, validate_damage_continuation_with_catalog,
                };
                let mut pending = state.clone();
                register_damage_modifier(&mut pending, NewDamageModifier {
                    scope: DamageScope::Target(proposal.target),
                    effect: DamageModifierEffect::Add { amount: 1 },
                    label: "Increase damage".into(),
                    expires_after_turn: None,
                    combat: None,
                    application_group: None,
                    source: None,
                    scope_filter: None,
                    aftermath_token: None,
                }).unwrap();
                let DamageProgress::Awaiting(choice) =
                    prepare_damage_with_catalog(&pending, &catalog, vec![proposal]).unwrap()
                else {
                    panic!("the recipient orders the increase and prevention")
                };
                let encoded = serde_json::to_vec(&choice).unwrap();
                let restored: DamageContinuation = serde_json::from_slice(&encoded).unwrap();
                validate_damage_continuation_with_catalog(&pending, &catalog, &restored).unwrap();
                set_combat_state(&mut pending, alice, None, vec![], vec![], vec![]);
                assert!(validate_damage_continuation_with_catalog(&pending, &catalog, &restored).is_err());
            }

            let mut prohibited = proposal;
            prohibited.source.keywords.prevention_prohibited = true;
            let draft = prepare(&state, prohibited);
            let mut branch = state.clone();
            commit_damage_with_catalog(&mut branch, &catalog, draft).unwrap();
            assert_eq!(branch.object(target).unwrap().marked_damage, 1);

            set_combat_state(&mut state, alice, None, vec![], vec![], vec![]);
            assert!(commit_damage_with_catalog(&mut state, &catalog, live).is_err());
            assert_eq!(state.object(target).unwrap().marked_damage, 0);
        }
    }

    #[test]
    fn prevent_and_remove_counter_gates_on_live_counters_and_emits_spec() {
        let [alice, bob] = [SeatId(0), SeatId(1)];
        let phantom_id = "00000000-0000-0000-0000-000000000101";
        let fixed_id = "00000000-0000-0000-0000-000000000102";
        let attacker_id = "00000000-0000-0000-0000-000000000103";

        let phantom_def = test_creature_def(
            phantom_id,
            "Phantom Test",
            vec![crate::game::artifacts::fixture_ability(
                format!("{phantom_id}:static"),
                AbilityKind::DamageRule {
                    rule: DamageRule::PreventAndRemoveCounter {
                        source: ObjectPredicate::default(),
                        recipient: DamageRecipientPredicate::SelfSource,
                        combat: None,
                        counter_name: "+1/+1".into(),
                        amount: None,
                        require_counter: true,
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
        );
        let fixed_def = test_creature_def(
            fixed_id,
            "Fixed Counter Ward",
            vec![crate::game::artifacts::fixture_ability(
                format!("{fixed_id}:static"),
                AbilityKind::DamageRule {
                    rule: DamageRule::PreventAndRemoveCounter {
                        source: ObjectPredicate::default(),
                        recipient: DamageRecipientPredicate::SelfSource,
                        combat: Some(true),
                        counter_name: "+1/+1".into(),
                        amount: Some(3),
                        require_counter: false,
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
        );
        let attacker_def = test_creature_def(attacker_id, "Attacker", Vec::new());
        let catalog =
            crate::game::artifacts::fixture_catalog_v6(vec![phantom_def, fixed_def, attacker_def])
                .unwrap();

        let make_card = |def_id: &str, seat: SeatId| crate::game::state::FixtureCard {
            definition: def_id.into(),
            owner: seat,
            controller: seat,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let mut state = test_state_with_cards(
            &catalog,
            vec![
                make_card(phantom_id, alice),
                make_card(fixed_id, alice),
                make_card(attacker_id, bob),
            ],
        );
        let phantom = find_battlefield_ref(&state, phantom_id);
        let fixed = find_battlefield_ref(&state, fixed_id);
        let attacker = find_battlefield_ref(&state, attacker_id);
        let src = object_source(attacker, bob);
        let proposals = vec![
            DamageProposal {
                source: src,
                target: DamageTarget::Object(phantom),
                amount: 4,
                combat: true,
            },
            DamageProposal {
                source: src,
                target: DamageTarget::Object(fixed),
                amount: 4,
                combat: true,
            },
        ];

        // With 0 counters: require_counter=true skips phantom; require_counter=false keeps fixed.
        let (mods_zero, specs_zero) =
            gather_with_counter_removals(&state, &catalog, &proposals, &[]).unwrap();
        assert_eq!(mods_zero.len(), 1);
        assert_eq!(mods_zero[0].provider, fixed);
        assert_eq!(
            mods_zero[0].modifier.spec.effect,
            DamageModifierEffect::Prevent {
                amount: PreventionAmount::Fixed { amount: 3 },
                aftermath: None,
            }
        );
        assert_eq!(
            specs_zero,
            vec![(
                mods_zero[0].modifier.id,
                CounterRemovalSpec {
                    subject: fixed,
                    counter_name: "+1/+1".into(),
                    require_counter: false,
                    remaining: 0,
                },
            )]
        );
        assert!(gather(&state, &catalog, &proposals, &[]).is_err());

        // With 2 counters on phantom: emits PreventionAmount::All + matching CounterRemovalSpec.
        state
            .object_mut(phantom)
            .unwrap()
            .counters
            .insert("+1/+1".into(), 2);
        let (mods_live, specs_live) =
            gather_with_counter_removals(&state, &catalog, &proposals, &[]).unwrap();
        let phantom_mod = mods_live.iter().find(|m| m.provider == phantom).unwrap();
        assert_eq!(
            phantom_mod.modifier.spec.effect,
            DamageModifierEffect::Prevent {
                amount: PreventionAmount::All,
                aftermath: None,
            }
        );
        assert!(phantom_mod.matches(src, true, Some(phantom), alice, false, &[CardType::Creature]));
        assert!(!phantom_mod.matches(src, true, Some(fixed), alice, false, &[CardType::Creature]));
        assert!(specs_live.contains(&(
            phantom_mod.modifier.id,
            CounterRemovalSpec {
                subject: phantom,
                counter_name: "+1/+1".into(),
                require_counter: true,
                remaining: 2,
            },
        )));
    }

    #[test]
    fn redirect_to_source_gates_untapped_and_unblocked_and_redirects_to_provider() {
        use crate::game::combat::{AttackAssignment, BlockAssignment};

        let [alice, bob] = [SeatId(0), SeatId(1)];
        let redirector_id = "00000000-0000-0000-0000-000000000201";
        let attacker_id = "00000000-0000-0000-0000-000000000202";
        let blocker_id = "00000000-0000-0000-0000-000000000203";

        let redirector_def = test_creature_def(
            redirector_id,
            "Guardian Test",
            vec![crate::game::artifacts::fixture_ability(
                format!("{redirector_id}:static"),
                AbilityKind::DamageRule {
                    rule: DamageRule::RedirectToSource {
                        source: ObjectPredicate {
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                        recipient: DamageRecipientPredicate::Controller,
                        combat: Some(true),
                        redirector_untapped: true,
                        source_unblocked: true,
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
        );
        let attacker_def = test_creature_def(attacker_id, "Attacker", Vec::new());
        let blocker_def = test_creature_def(blocker_id, "Blocker", Vec::new());
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            redirector_def,
            attacker_def,
            blocker_def,
        ])
        .unwrap();

        let make_card = |def_id: &str, seat: SeatId, tapped: bool| crate::game::state::FixtureCard {
            definition: def_id.into(),
            owner: seat,
            controller: seat,
            zone: Zone::Battlefield,
            tapped,
            commander: false,
        };
        let mut state = test_state_with_cards(
            &catalog,
            vec![
                make_card(redirector_id, alice, false),
                make_card(attacker_id, bob, false),
                make_card(blocker_id, alice, false),
            ],
        );
        let redirector = find_battlefield_ref(&state, redirector_id);
        let attacker = find_battlefield_ref(&state, attacker_id);
        let blocker = find_battlefield_ref(&state, blocker_id);
        let src = object_source(attacker, bob);
        let proposals = vec![DamageProposal {
            source: src,
            target: DamageTarget::Player(alice),
            amount: 3,
            combat: true,
        }];

        // Non-attacking source: RedirectToSource emits modifier with empty qualified_sources.
        let mods_idle = gather(&state, &catalog, &proposals, &[]).unwrap();
        assert_eq!(mods_idle.len(), 1);
        assert_eq!(
            mods_idle[0].modifier.spec.effect,
            DamageModifierEffect::Redirect {
                target: DamageTarget::Object(redirector),
            }
        );
        assert!(mods_idle[0].qualified_sources.is_empty());

        let assignment = AttackAssignment {
            attacker,
            defender: alice,
            permanent: None,
        };
        // Blockers not declared yet -> not unblocked.
        set_combat_state(&mut state, bob, None, vec![], vec![(assignment, false)], vec![]);
        let mods_pre_block = gather(&state, &catalog, &proposals, &[]).unwrap();
        assert!(mods_pre_block[0].qualified_sources.is_empty());

        // Blockers declared and attacker unblocked -> source qualifies and matches controller.
        set_combat_state(
            &mut state,
            bob,
            None,
            vec![alice],
            vec![(assignment, false)],
            vec![],
        );
        let mods_unblocked = gather(&state, &catalog, &proposals, &[]).unwrap();
        assert_eq!(mods_unblocked[0].qualified_sources, vec![src]);
        assert!(mods_unblocked[0].matches(src, true, None, alice, true, &[]));
        assert!(!mods_unblocked[0].matches(src, false, None, alice, true, &[]));
        assert!(!mods_unblocked[0].matches(src, true, None, bob, true, &[]));

        // Tapped redirector fails redirector_untapped gate.
        state.object_mut(redirector).unwrap().tapped = true;
        let mods_tapped = gather(&state, &catalog, &proposals, &[]).unwrap();
        assert!(mods_tapped.is_empty());
        state.object_mut(redirector).unwrap().tapped = false;

        // Currently blocked attacker does not qualify.
        let block = BlockAssignment { blocker, attacker };
        set_combat_state(
            &mut state,
            bob,
            None,
            vec![alice],
            vec![(assignment, true)],
            vec![(block, alice)],
        );
        let mods_blocked = gather(&state, &catalog, &proposals, &[]).unwrap();
        assert!(mods_blocked[0].qualified_sources.is_empty());

        // Departed blocker recorded in BlockersDeclared still counts as blocked (CR 509.1h).
        let decl = super::super::emit(
            &mut state,
            EventKind::Combat(CombatEvent::AttackersDeclared {
                player: bob,
                attackers: vec![assignment],
                declaration: None,
            }),
        )
        .unwrap();
        set_combat_state(
            &mut state,
            bob,
            Some(decl),
            vec![alice],
            vec![(assignment, false)],
            vec![],
        );
        super::super::emit(
            &mut state,
            EventKind::Combat(CombatEvent::BlockersDeclared {
                player: alice,
                blockers: vec![block],
                automatic: false,
            }),
        )
        .unwrap();
        let mods_departed_blocker = gather(&state, &catalog, &proposals, &[]).unwrap();
        assert!(mods_departed_blocker[0].qualified_sources.is_empty());
    }

    #[test]
    fn source_scoped_single_instance_shield_consumes_once_and_respects_source_and_prohibition() {
        let [alice, bob] = [SeatId(0), SeatId(1)];
        let chosen_id = "00000000-0000-0000-0000-000000000301";
        let other_id = "00000000-0000-0000-0000-000000000302";
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            test_creature_def(chosen_id, "Chosen Source", Vec::new()),
            test_creature_def(other_id, "Other Source", Vec::new()),
        ])
        .unwrap();
        let make_card = |def_id: &str, seat: SeatId| crate::game::state::FixtureCard {
            definition: def_id.into(),
            owner: seat,
            controller: seat,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let state = test_state_with_cards(
            &catalog,
            vec![make_card(chosen_id, bob), make_card(other_id, bob)],
        );
        let chosen = find_battlefield_ref(&state, chosen_id);
        let other = find_battlefield_ref(&state, other_id);

        let mut shield = SourceScopedShield {
            matcher: ChosenSourceMatcher::Object(chosen),
            target: Some(DamageTarget::Player(alice)),
            limit: Some(3),
            consumed: false,
            expires_after_turn: Some(5),
        };

        // Wrong source does not consume shield.
        let mut wrong_source = DamageProposal {
            source: object_source(other, bob),
            target: DamageTarget::Player(alice),
            amount: 4,
            combat: false,
        };
        assert_eq!(
            shield
                .try_consume_instance(&super::super::host_core::RuntimeEventsCoreHost, &state, &catalog, &mut wrong_source, 1)
                .unwrap(),
            0
        );
        assert_eq!(wrong_source.amount, 4);
        assert!(!shield.consumed);

        // Wrong target does not consume shield.
        let mut wrong_target = DamageProposal {
            source: object_source(chosen, bob),
            target: DamageTarget::Player(bob),
            amount: 4,
            combat: false,
        };
        assert_eq!(
            shield
                .try_consume_instance(&super::super::host_core::RuntimeEventsCoreHost, &state, &catalog, &mut wrong_target, 1)
                .unwrap(),
            0
        );
        assert!(!shield.consumed);

        // Prevention prohibited (CR 615.12) leaves shield unused.
        let mut prohibited = DamageProposal {
            source: DamageSource {
                keywords: DamageKeywords {
                    prevention_prohibited: true,
                    ..DamageKeywords::default()
                },
                ..object_source(chosen, bob)
            },
            target: DamageTarget::Player(alice),
            amount: 4,
            combat: false,
        };
        assert_eq!(
            shield
                .try_consume_instance(&super::super::host_core::RuntimeEventsCoreHost, &state, &catalog, &mut prohibited, 1)
                .unwrap(),
            0
        );
        assert_eq!(prohibited.amount, 4);
        assert!(!shield.consumed);

        // First matching instance consumes shield up to limit.
        let mut first = DamageProposal {
            source: object_source(chosen, bob),
            target: DamageTarget::Player(alice),
            amount: 5,
            combat: false,
        };
        assert_eq!(
            shield
                .try_consume_instance(&super::super::host_core::RuntimeEventsCoreHost, &state, &catalog, &mut first, 1)
                .unwrap(),
            3
        );
        assert_eq!(first.amount, 2);
        assert!(shield.consumed);

        // Subsequent matching instance is not prevented.
        let mut second = DamageProposal {
            source: object_source(chosen, bob),
            target: DamageTarget::Player(alice),
            amount: 5,
            combat: false,
        };
        assert_eq!(
            shield
                .try_consume_instance(&super::super::host_core::RuntimeEventsCoreHost, &state, &catalog, &mut second, 1)
                .unwrap(),
            0
        );
        assert_eq!(second.amount, 5);

        // Predicate matcher works with ObjectPredicate.
        let mut predicate_shield = SourceScopedShield {
            matcher: ChosenSourceMatcher::Predicate {
                controller: alice,
                provider: None,
                predicate: ObjectPredicate {
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            },
            target: None,
            limit: None,
            consumed: false,
            expires_after_turn: None,
        };
        let mut pred_proposal = DamageProposal {
            source: object_source(other, bob),
            target: DamageTarget::Player(alice),
            amount: 7,
            combat: true,
        };
        assert_eq!(
            predicate_shield
                .try_consume_instance(&super::super::host_core::RuntimeEventsCoreHost, &state, &catalog, &mut pred_proposal, 1)
                .unwrap(),
            7
        );
        assert_eq!(pred_proposal.amount, 0);
        assert!(predicate_shield.consumed);
        assert!(
            predicate_shield
                .to_damage_modifier_spec("Predicate shield".into())
                .is_err()
        );
    }

    #[test]
    fn chosen_source_shield_and_redirection_builders_validate_and_register() {
        let [alice, bob] = [SeatId(0), SeatId(1)];
        let chosen_id = "00000000-0000-0000-0000-000000000401";
        let dest_id = "00000000-0000-0000-0000-000000000402";
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            test_creature_def(chosen_id, "Chosen Source", Vec::new()),
            test_creature_def(dest_id, "Redirect Target", Vec::new()),
        ])
        .unwrap();
        let make_card = |def_id: &str, seat: SeatId| crate::game::state::FixtureCard {
            definition: def_id.into(),
            owner: seat,
            controller: seat,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let mut state = test_state_with_cards(
            &catalog,
            vec![make_card(chosen_id, bob), make_card(dest_id, alice)],
        );
        let chosen = find_battlefield_ref(&state, chosen_id);
        let dest = find_battlefield_ref(&state, dest_id);

        // Shield rejects limit == Some(0).
        assert!(
            build_chosen_source_shield_modifier(
                chosen,
                Some(DamageTarget::Player(alice)),
                Some(0),
                None,
                "Invalid shield".into(),
            )
            .is_err()
        );

        let shield_spec = build_chosen_source_shield_modifier(
            chosen,
            Some(DamageTarget::Player(alice)),
            Some(4),
            Some(2),
            "Prevent next 4 from chosen source".into(),
        )
        .unwrap();
        assert_eq!(shield_spec.scope, DamageScope::Target(DamageTarget::Player(alice)));
        assert_eq!(shield_spec.source, Some(chosen));
        assert_eq!(
            shield_spec.effect,
            DamageModifierEffect::Prevent {
                amount: PreventionAmount::NextInstance { limit: Some(4) },
                aftermath: None,
            }
        );
        let _shield_id = register_chosen_source_shield(
            &mut state,
            chosen,
            None,
            None,
            Some(2),
            "Prevent next damage from chosen source".into(),
        )
        .unwrap();

        // Redirection validates version 1/2 and rejects unsupported versions.
        assert!(
            build_chosen_source_redirection_modifier(
                chosen,
                Some(DamageTarget::Player(alice)),
                DamageTarget::Object(dest),
                Some(3),
                None,
                "Invalid version".into(),
            )
            .is_err()
        );

        for version in [None, Some(1), Some(2)] {
            let redirect_spec = build_chosen_source_redirection_modifier(
                chosen,
                Some(DamageTarget::Player(alice)),
                DamageTarget::Object(dest),
                version,
                Some(3),
                "Redirect chosen source damage".into(),
            )
            .unwrap();
            assert_eq!(
                redirect_spec.scope,
                DamageScope::Target(DamageTarget::Player(alice))
            );
            assert_eq!(redirect_spec.source, Some(chosen));
            assert_eq!(
                redirect_spec.effect,
                DamageModifierEffect::Redirect {
                    target: DamageTarget::Object(dest),
                }
            );
        }

        let _redirect_id = register_chosen_source_redirection(
            &mut state,
            chosen,
            None,
            DamageTarget::Object(dest),
            Some(2),
            Some(3),
            "Redirect chosen source damage (v2)".into(),
        )
        .unwrap();
    }
}
