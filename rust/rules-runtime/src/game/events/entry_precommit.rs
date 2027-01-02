//! Thin shim forwarding to np_rules_events_zones::events::entry_precommit.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;
#[allow(unused_imports)]
use np_rules_state_data::events::entry_precommit::{EntryCounters, EntryPlan};
use np_rules_state_data::events::zone::ZoneDeparture;
#[allow(unused_imports)]
use super::{
    CommittedTapCause, DamageContinuation, DamageModifier, DamageProposal,
    DamageSource, DamageTarget, DepartureCause, DepartureDemand, DepartureReceipt, DrawFacts,
    DrawMode, Event, EventError, EventId, EventKind, LibraryActionKind, ModifierId,
    NewDamageModifier, PaidDepartureKind, Subscription, Timing, Trigger, TriggerContext,
    TriggerId, TriggerReceiptId, TriggerSpec, ZoneArrival, ZoneContinuation, ZoneDraft,
    ZoneOptions, ZoneProgress, ZoneProposal,
};
#[allow(unused_imports)]
use crate::game::artifacts::{
    AbilityDefinition, AbilityId, CardDefinition, CardId, CardType, Catalog, CounterKind,
    ManaBundle, ManaColor, ManaCost, ManaRetention, ManaSpendRestriction, ObjectPredicate,
};
#[allow(unused_imports)]
use crate::game::combat::{AttackDeclaration, AttackRecipient, DeclaredBlockPair};
#[allow(unused_imports)]
use crate::game::layers::CharacteristicFacts;
#[allow(unused_imports)]
use crate::game::scheduler::{StackEntry, Step};
#[allow(unused_imports)]
use crate::game::state::{Card, ManaPool, ManaSourceLot, ObjectRef, RoomDoor, SeatId, StackId, State, Zone};
#[allow(unused_imports)]
use std::collections::{BTreeMap, BTreeSet};

pub use np_rules_events_zones::events::entry_precommit::PaidEntryHasteExt;
pub mod mana_spend {
    pub use np_rules_events_zones::events::entry_precommit::mana_spend::*;
}
#[cfg(test)]
mod external_tap_state;
pub use np_rules_events_zones::events::entry_precommit::{ENTRY_COLORS, EntryResult, EntryPlanExt};
pub(super) use np_rules_events_zones::events::entry_precommit::merge_entry_counters;
pub(super) use np_rules_events_zones::events::entry_precommit::modify_entry_counter_amount;
pub(super) use np_rules_events_zones::events::entry_precommit::offered_entry_colors;
pub(super) use np_rules_events_zones::events::entry_precommit::apply_choose_color_excluding;
pub(crate) use np_rules_events_zones::events::entry_precommit::validate_read_ahead_choice;

pub(super) fn prepare_entry_plan(
    state: &State,
    catalog: &Catalog,
    proposal: &ZoneProposal,
    before: &ZoneDeparture,
) -> Result<Option<EntryPlan>, EventError>  {
    np_rules_events_zones::events::entry_precommit::prepare_entry_plan(&super::host_zones::RuntimeEventsZonesHost, state, catalog, proposal, before)
}
pub(super) fn prepare_entry_plan_for_face(
    state: &State,
    catalog: &Catalog,
    proposal: &ZoneProposal,
    before: &ZoneDeparture,
    transformed: bool,
    declared_back_land: bool,
    counterless_stun_return: bool,
    distinct_land_entry: bool,
    throne_entry: bool,
    face_down: bool,
    enchantment_return: bool,
    fixed_entry_counter: Option<crate::game::artifacts::instruction::LinkedEntryCounter>,
    reanimated_form: Option<crate::game::artifacts::instruction::ReanimatedForm>,
) -> Result<Option<EntryPlan>, EventError>  {
    np_rules_events_zones::events::entry_precommit::prepare_entry_plan_for_face(&super::host_zones::RuntimeEventsZonesHost, state, catalog, proposal, before, transformed, declared_back_land, counterless_stun_return, distinct_land_entry, throne_entry, face_down, enchantment_return, fixed_entry_counter, reanimated_form)
}
pub(super) fn chosen_subtype_counter_sources(
    state: &State,
    catalog: &Catalog,
    excluded: &[ObjectRef],
) -> Result<Vec<(SeatId, String)>, EventError>  {
    np_rules_events_zones::events::entry_precommit::chosen_subtype_counter_sources(&super::host_zones::RuntimeEventsZonesHost, state, catalog, excluded)
}
pub(super) fn chosen_subtype_entry_counters(
    state: &State,
    catalog: &Catalog,
    subject: ObjectRef,
    sources: &[(SeatId, String)],
) -> Result<Option<EntryCounters>, EventError>  {
    np_rules_events_zones::events::entry_precommit::chosen_subtype_entry_counters(&super::host_zones::RuntimeEventsZonesHost, state, catalog, subject, sources)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use super::super::zone::{ZoneChoiceKind, ZoneDeparture, ZoneProposal, ZoneSelection};
    use crate::game::artifacts::cost::{KickerEntryCounterSpec, KickerEntryCounterSpecExt, PaidCostReceipt};
    use crate::game::artifacts::entry::{
        BasicLandType, CounterReplacementCondition, DevourMultiplier, DevourQuality,
        EntryCounterEffectScope, EntryCounterRelation, EntryCounterTargetKind, EntryRule,
        ExternalEntryCounterAmount, ExternalEntryRelation, LandCountMetric,
        compute_dynamic_entry_amount, kicker_entry_keyword_counter,
    };
    use crate::game::artifacts::quantity::{
        AmountExpr, BoundAmountRef, ObjectRead, QueryDomain, TurnMetric, ZoneScope,
    };
    use crate::game::artifacts::{
        AbilityDefinition, AbilityId, AbilityKind, CardDefinition, CardType, Catalog, CounterKind,
        Keyword, ManaColor,
    };
    use crate::game::scheduler::{SchedulerEvent, StackKind, stack};
    use crate::game::state::{ObjectId, SiegeMode};
    use np_rules_events_zones::events::entry_precommit::{
        TributeActorStep, add_distinct_land_counters, apply_battlefield_external_entry_tapped,
        push_planned_counter, resolve_amplify_counters, resolve_amplify_entry_counters,
        resolve_devour_counters, validate_discard_origin,
    };
    fn measured_entry_count(
        state: &State,
        catalog: &Catalog,
        definition: &CardDefinition,
        proposal: &ZoneProposal,
        before: &ZoneDeparture,
        controller: SeatId,
        measure: crate::game::artifacts::entry::EntryCounterMeasure,
    ) -> Result<u32, EventError> {
        np_rules_events_zones::events::entry_precommit::measured_entry_count(
            &super::super::host_zones::RuntimeEventsZonesHost,
            state,
            catalog,
            definition,
            proposal,
            before,
            controller,
            measure,
        )
    }
    fn resolve_devour_entry_counters(
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
        entering: ObjectRef,
        quality: DevourQuality,
        multiplier: DevourMultiplier,
        requested: Option<&[ObjectRef]>,
    ) -> Result<u32, EventError> {
        np_rules_events_zones::events::entry_precommit::resolve_devour_entry_counters(
            &super::super::host_zones::RuntimeEventsZonesHost,
            state,
            catalog,
            controller,
            entering,
            quality,
            multiplier,
            requested,
        )
    }
    fn apply_battlefield_external_entry_counters(
        state: &State,
        catalog: &Catalog,
        controller: SeatId,
        entering: ObjectRef,
        definition: &CardDefinition,
        plan: &mut EntryPlan,
    ) -> Result<(), EventError> {
        np_rules_events_zones::events::entry_precommit::apply_battlefield_external_entry_counters(
            &super::super::host_zones::RuntimeEventsZonesHost,
            state,
            catalog,
            controller,
            entering,
            definition,
            plan,
        )
    }
    use np_rules_state_data::events::entry_precommit::{
        KeywordCounterOption, LifeOption, ReadAheadOption, TributeOption,
    };

    fn sample_proposal(
        owner: SeatId,
        origin: Zone,
        destination: Zone,
        discard_actor: Option<SeatId>,
    ) -> ZoneProposal {
        ZoneProposal {
            object: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            origin,
            owner,
            destination,
            controller: None,
            discard_actor,
        }
    }

    fn sample_departure(
        owner: SeatId,
        origin: Zone,
        discard_actor: Option<SeatId>,
    ) -> ZoneDeparture {
        ZoneDeparture {
            object: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            origin,
            definition: "test-card".into(),
            owner,
            controller: owner,
            physical: None,
            commander: None,
            discard_actor,
        }
    }

    fn sample_plan(controller: SeatId) -> EntryPlan {
        EntryPlan {
            subject: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            controller,
            tapped: false,
            prepared: false,
        mana_paid_haste: None,
            counters: None,
            keyword_counter: None,
            keyword_choice: None,
            optional_counters: None,
            riot: None,
        granted_riot: Vec::new(),
            tribute: None,
            read_ahead: None,
            life: None,
            color: None,
            excluded_color: None,
            creature_type: None,
            player: None,
            opponent: None,
            siege_mode: None,
            reveal_hand: None,
            extended: true,
        }
    }

    #[test]
    fn discard_origin_validation_agrees_with_zone_discard_actor() {
        let [a, b] = [SeatId(0), SeatId(1)];
        let missing_msg = "missing discard_actor";

        let hand_none_prop = sample_proposal(a, Zone::Hand, Zone::Battlefield, None);
        let hand_none_dep = sample_departure(a, Zone::Hand, None);
        assert!(matches!(
            validate_discard_origin(&hand_none_prop, &hand_none_dep, missing_msg),
            Err(EventError::Unsupported(_))
        ));

        let hand_mismatch_prop = sample_proposal(a, Zone::Hand, Zone::Battlefield, Some(a));
        let hand_mismatch_dep = sample_departure(a, Zone::Hand, Some(b));
        assert!(matches!(
            validate_discard_origin(&hand_mismatch_prop, &hand_mismatch_dep, missing_msg),
            Err(EventError::Invalid(_))
        ));

        let wrong_owner_prop = sample_proposal(b, Zone::Hand, Zone::Battlefield, Some(b));
        assert!(matches!(
            validate_discard_origin(&wrong_owner_prop, &hand_mismatch_dep, missing_msg),
            Err(EventError::Invalid(_))
        ));

        let opp_prop = sample_proposal(a, Zone::Hand, Zone::Battlefield, None);
        let opp_dep = sample_departure(a, Zone::Hand, Some(b));
        assert_eq!(
            validate_discard_origin(&opp_prop, &opp_dep, missing_msg).unwrap(),
            Some(b)
        );
        assert!(opp_dep.is_opponent_discard());

        let self_dep = sample_departure(a, Zone::Hand, Some(a));
        assert!(!self_dep.is_opponent_discard());
        assert_eq!(
            validate_discard_origin(&hand_none_prop, &self_dep, missing_msg).unwrap(),
            Some(a)
        );

        let stack_prop = sample_proposal(a, Zone::Stack, Zone::Battlefield, None);
        let stack_dep = sample_departure(a, Zone::Stack, None);
        assert_eq!(
            validate_discard_origin(&stack_prop, &stack_dep, missing_msg).unwrap(),
            None
        );
    }

    #[test]
    fn merge_counter_slot_combines_same_kind_and_rejects_third_kind() {
        let mut plan = sample_plan(SeatId(0));
        push_planned_counter(
            &mut plan,
            EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: 1,
            },
        )
        .unwrap();
        push_planned_counter(
            &mut plan,
            EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: 2,
            },
        )
        .unwrap();
        assert_eq!(
            plan.counters,
            Some(EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: 3,
            })
        );
        push_planned_counter(
            &mut plan,
            EntryCounters {
                kind: CounterKind::Loyalty,
                amount: 4,
            },
        )
        .unwrap();
        assert_eq!(
            plan.keyword_counter,
            Some(EntryCounters {
                kind: CounterKind::Loyalty,
                amount: 4,
            })
        );
        assert!(matches!(
            push_planned_counter(
                &mut plan,
                EntryCounters {
                    kind: CounterKind::Charge,
                    amount: 1,
                },
            ),
            Err(EventError::Unsupported(_))
        ));
    }

    #[test]
    fn shockland_life_choice_and_choose_color_enforced() {
        let mut shock = sample_plan(SeatId(0));
        shock.life = Some(LifeOption {
            ability: "shock".into(),
            amount: 2,
            before: 1,
        });
        // Insufficient life hides the pay-life option and enters tapped.
        assert_eq!(shock.choices(0).count(), 0);
        assert!(shock.result([]).unwrap().tapped);
        assert_eq!(shock.result([]).unwrap().life_paid, 0);

        shock.life.as_mut().unwrap().before = 2;
        assert_eq!(shock.choices(0).count(), 1);
        let paid = shock.result([ZoneSelection::PayLife]).unwrap();
        assert!(!paid.tapped);
        assert_eq!(paid.life_paid, 2);
        let tapped = shock.result([ZoneSelection::EnterTapped]).unwrap();
        assert!(tapped.tapped);
        assert_eq!(tapped.life_paid, 0);
        // Prior life already spent in the same batch hides the second shock payment.
        assert_eq!(shock.choices(1).count(), 0);

        let mut colored = sample_plan(SeatId(0));
        colored.color = Some("choose_color".into());
        assert!(colored.result([]).is_err());
        assert!(
            colored
                .result([ZoneSelection::ChooseColor {
                    color: ManaColor::Colorless
                }])
                .is_err()
        );
        assert_eq!(
            colored
                .result([ZoneSelection::ChooseColor {
                    color: ManaColor::Green
                }])
                .unwrap()
                .color,
            Some(ManaColor::Green)
        );
    }

    #[test]
    fn distinct_land_counters_add_both_kinds_before_replacements() {
        let mut def = creature_def("test", vec![]);
        let mut plan = sample_plan(SeatId(0));
        plan.counters = Some(EntryCounters { kind: CounterKind::PlusOnePlusOne, amount: 1 });
        def.subtypes.push("Spacecraft".into());
        add_distinct_land_counters(&mut plan, &def, 3).unwrap();
        assert_eq!(plan.counters.unwrap().amount, 4);
        let charge = plan.keyword_counter.unwrap();
        assert_eq!((charge.kind, charge.amount), (CounterKind::Charge, 3));
        def.card_types = vec![CardType::Artifact];
        let mut zero = sample_plan(SeatId(0));
        add_distinct_land_counters(&mut zero, &def, 0).unwrap();
        assert!(zero.counters.is_none() && zero.keyword_counter.is_none());
        def.subtypes.clear();
        assert!(add_distinct_land_counters(&mut zero, &def, 1).is_err());
    }

    #[test]
    fn entry_counter_modifier_math_matches_cr614_and_fails_closed() {
        assert_eq!(modify_entry_counter_amount(0, 2, 1, false).unwrap(), 0);
        assert_eq!(modify_entry_counter_amount(1, 1, 1, false).unwrap(), 2);
        assert_eq!(modify_entry_counter_amount(3, 2, 0, false).unwrap(), 6);
        assert_eq!(modify_entry_counter_amount(3, 1, 0, true).unwrap(), 1);
        assert_eq!(modify_entry_counter_amount(1, 1, 0, true).unwrap(), 0);
        assert_eq!(modify_entry_counter_amount(1, 1, -1, false).unwrap(), 0);
        assert!(modify_entry_counter_amount(u32::MAX, 2, 0, false).is_err());
        assert!(modify_entry_counter_amount(2, 2, 0, true).is_err());
    }

    fn creature_def(id: &str, abilities: Vec<AbilityDefinition>) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: "Wave3 Creature".into(),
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
            abilities,
            source: crate::game::artifacts::fixture_card_provenance(),
            saga_final_chapter: None,
        }
    }

    fn test_state_players(catalog: &Catalog, count: usize) -> State {
        let players = (0..count)
            .map(|idx| crate::game::state::FixturePlayer {
                label: format!("P{idx}"),
                life: 40,
            })
            .collect();
        State::from_fixture(
            catalog,
            crate::game::state::Fixture {
                game_id: "entry-wave3-test".into(),
                seed: 1,
                first_player: SeatId(0),
                config: crate::game::state::GameConfig::default(),
                players,
                cards: Vec::new(),
            },
        )
        .unwrap()
    }

    fn emit_spell_stack(
        state: &mut State,
        controller: SeatId,
        card_id: &str,
        ability_id: &str,
        obj: ObjectRef,
        mana_spent: [u32; 6],
        paid_addons: Vec<crate::game::artifacts::cost::DeclaredAddon>,
        event_addons: Vec<crate::game::artifacts::cost::DeclaredAddon>,
    ) {
        let announced = ObjectRef {
            id: obj.id,
            incarnation: obj.incarnation - 1,
        };
        let cast_event = super::super::emit(
            state,
            EventKind::SpellCast {
                seat: controller,
                source: obj,
                origin: Zone::Hand,
                ability: ability_id.into(),
                targets: Vec::new(),
                spent: mana_spent,
                spent_sources: Vec::new(),
                kicker_paid: false,
                warped: false,
                evoked: false,
                offering: None,
                announced_x: None,
                addons: event_addons,
                default_destination: None,
                facts: None,
            },
        )
        .unwrap();
        let paid = PaidCostReceipt {
            payer: controller,
            announced_source: announced,
            ability: ability_id.into(),
            declaration: crate::game::artifacts::cost::CostDeclaration {
                addons: paid_addons,
                ..Default::default()
            },
            mana_spent,
            spent_sources: Vec::new(),
            default_destination: None,
            intrinsic_counter_prohibition: false,
            objects: Vec::new(),
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        };
        state.scheduler.stack.push(crate::game::scheduler::StackEntry {
            id: crate::game::state::StackId(1),
            trigger_context: super::super::TriggerContext::None,
            trigger_source_damage: None,
            trigger_occurrence: None,
            public_announcement: None,
            paid_cost: Some(paid),
            action_announcement: Some(cast_event),
            note: None,
            previous_effect_result: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            ward_payment: None,
            counter_target_snapshot: None,
            is_copy: false,
            object: crate::game::scheduler::StackObject {
                controller,
                kind: StackKind::Spell,
                source: Some(obj),
                program: crate::game::scheduler::ProgramRef {
                    card: card_id.into(),
                    ability: Some(ability_id.into()),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        });
    }

    #[test]
    fn paid_creature_mana_changes_entry_only_for_a_committed_cast_and_matching_production() {
        use crate::game::artifacts::activation::CreatureCastManaRider;
        use crate::game::artifacts::ManaSpendRestriction;
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SpentManaPortion};
        let id="00000000-0000-0000-0000-000000000938";
        let spell_id=format!("{id}:spell");
        let producer_id="00000000-0000-0000-0000-000000000939";
        let mana_id=format!("{producer_id}:mana");
        let player=SeatId(0);
        let mana=[0,0,0,0,2,0];
        let restriction=ManaSpendRestriction::CreatureCastRider(CreatureCastManaRider::EntryPlusOneCounter);
        use crate::game::artifacts::{ActivationAccess,ActivationCost,ActivationResult,ActivationSpec,ActivationTiming,ManaCost,ManaOutput};
        let catalog=crate::game::artifacts::fixture_catalog_v6(vec![
            creature_def(id,vec![
                crate::game::artifacts::fixture_ability(spell_id.clone(),AbilityKind::Spell,vec![],vec![]),
            ]),
            creature_def(producer_id,vec![
                crate::game::artifacts::fixture_ability(format!("{producer_id}:spell"),AbilityKind::Spell,vec![],vec![]),
                crate::game::artifacts::fixture_ability(mana_id.clone(),AbilityKind::Activated { activation:ActivationSpec {
                    access:ActivationAccess::BattlefieldController,timing:ActivationTiming::Priority,
                    cost:ActivationCost { mana:ManaCost {generic:0,colored:[0;6]},tap_source:true,untap_source:false,
                        sacrifice_source:false,exile_source:false,discard_source:false,life_payment:0,energy_payment:0,
                        loyalty_delta:None,crew_power:None,selected_cost:None,station:None },
                    result:ActivationResult::Mana(ManaOutput::FixedBundle(mana)),
                    spend_restriction:Some(restriction.clone()), requirements:Default::default(),
                }},vec![],vec![]),
            ]),
        ]).unwrap();
        let mut state=State::from_fixture(&catalog,Fixture {
            game_id:"paid-entry-mana".into(),seed:1,first_player:player,config:GameConfig::default(),
            players: vec![FixturePlayer {label:"A".into(),life:40}, FixturePlayer {label:"B".into(),life:40}],
            cards:vec![FixtureCard {definition:id.into(),owner:player,controller:player,
                zone:Zone::Hand,tapped:false,commander:false},
                FixtureCard {definition:producer_id.into(),owner:player,controller:player,
                    zone:Zone::Battlefield,tapped:false,commander:false}],
        }).unwrap();
        super::super::enable_event_time(&mut state).unwrap();
        let producer=state.battlefield().next().unwrap().reference();
        let proposal=super::super::ManaProductionProposal {
            actor:player,source:producer,ability:mana_id,paid_tap:true,
            replaced_bundle:mana,input_spent:None,restriction:Some(restriction),
        };
        let prepared=super::super::prepare_mana_production(&state,&catalog,&proposal,&Default::default()).unwrap();
        let production=super::super::commit_mana_production(&mut state,&catalog,prepared).unwrap();
        let hand=state.card(state.objects_in(player,Zone::Hand)[0]).unwrap().reference();
        let source=state.move_object(hand,Zone::Stack,Some(player)).unwrap();
        let portion=SpentManaPortion { source:producer,production_event:Some(production.base),amounts:mana };
        emit_spell_stack(&mut state,player,id,&spell_id,source,mana,vec![],vec![]);
        let facts=crate::game::layers::current_characteristics(&state,&catalog,source).unwrap();
        let receipt=super::super::emit(&mut state,EventKind::SpellCast {
            seat:player,source,origin:Zone::Hand,ability:spell_id,
            targets:vec![],spent:mana,spent_sources:vec![portion.clone()],
            kicker_paid:false,warped:false,evoked:false,offering:None,announced_x:None,
            addons:vec![],default_destination:None,facts,
        }).unwrap();
        let entry=state.scheduler.stack.last_mut().unwrap();
        entry.action_announcement=Some(receipt);
        entry.paid_cost.as_mut().unwrap().spent_sources=vec![portion];
        let proposal=super::super::ZoneProposal::for_object(&state,source,Zone::Battlefield,Some(player)).unwrap();
        let super::super::ZoneProgress::Complete(draft)=
            super::super::prepare_zone_change(&state,&catalog,vec![proposal.clone()]).unwrap()
        else { panic!("ordinary creature entry has no decision") };
        let mut malformed=state.clone();
        malformed.scheduler.stack.last_mut().unwrap().paid_cost.as_mut().unwrap().spent_sources[0].source=source;
        assert!(super::super::prepare_zone_change(&malformed,&catalog,vec![proposal]).is_err());
        let arrivals=super::super::commit_zone_change(&mut state,&catalog,draft).unwrap();
        assert_eq!(state.counter_kind_count(arrivals[0].object,CounterKind::PlusOnePlusOne).unwrap(),1);
    }

    #[test]
    fn bloodthirst_reads_turn_damage_and_fails_closed_without_event_time() {
        let card_id = "00000000-0000-0000-0000-000000000001";
        let def = creature_def(
            card_id,
            vec![
                crate::game::artifacts::fixture_ability(
                    format!("{card_id}:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                ),
                crate::game::artifacts::fixture_ability(
                    format!("{card_id}:entry"),
                    AbilityKind::Entry {
                        rule: EntryRule::Bloodthirst { amount: 2 },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
        );
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![def]).unwrap();
        let mut state = test_state_players(&catalog, 2);
        let prop = sample_proposal(SeatId(0), Zone::Stack, Zone::Battlefield, None);
        let mut dep = sample_departure(SeatId(0), Zone::Stack, None);
        dep.definition = card_id.into();

        assert!(matches!(
            prepare_entry_plan(&state, &catalog, &prop, &dep),
            Err(EventError::Unsupported(_))
        ));

        super::super::enable_event_time(&mut state).unwrap();
        let no_damage = prepare_entry_plan(&state, &catalog, &prop, &dep)
            .unwrap()
            .unwrap();
        assert_eq!(no_damage.counters, None);

        super::super::emit(
            &mut state,
            EventKind::Damage {
                source: super::super::DamageSource {
                    object: None,
                    controller: SeatId(0),
                    keywords: Default::default(),
                    colors: Default::default(),
                    protection_creature: None,
                },
                target: super::super::DamageTarget::Player(SeatId(1)),
                attempted: 1,
                dealt: 1,
                combat: false,
                assigned_target: None,
                combat_source: None,
                affected: None,
                equipment: Vec::new(),
            },
        )
        .unwrap();
        let damaged = prepare_entry_plan(&state, &catalog, &prop, &dep)
            .unwrap()
            .unwrap();
        assert_eq!(
            damaged.counters,
            Some(EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: 2,
            })
        );
    }

    #[test]
    fn sunburst_counts_distinct_colored_mana_and_non_stack_yields_zero() {
        let card_id = "00000000-0000-0000-0000-000000000002";
        let spell_id = format!("{card_id}:spell");
        let def = creature_def(
            card_id,
            vec![
                crate::game::artifacts::fixture_ability(
                    spell_id.clone(),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                ),
                crate::game::artifacts::fixture_ability(
                    format!("{card_id}:entry"),
                    AbilityKind::Entry {
                        rule: EntryRule::Sunburst {
                            counter: CounterKind::Charge,
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
        );
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![def]).unwrap();
        let mut state = test_state_players(&catalog, 2);

        let hand_prop = sample_proposal(SeatId(0), Zone::Hand, Zone::Battlefield, None);
        let mut hand_dep = sample_departure(SeatId(0), Zone::Hand, None);
        hand_dep.definition = card_id.into();
        let non_stack = prepare_entry_plan(&state, &catalog, &hand_prop, &hand_dep)
            .unwrap()
            .unwrap();
        assert_eq!(non_stack.counters, None);

        let stack_prop = sample_proposal(SeatId(0), Zone::Stack, Zone::Battlefield, None);
        let mut stack_dep = sample_departure(SeatId(0), Zone::Stack, None);
        stack_dep.definition = card_id.into();
        // Two white, one red, one colorless -> 2 distinct WUBRG colors.
        emit_spell_stack(
            &mut state,
            SeatId(0),
            card_id,
            &spell_id,
            stack_prop.object,
            [2, 0, 0, 1, 0, 1],
            Vec::new(),
            Vec::new(),
        );
        use crate::game::artifacts::entry::EntryCounterMeasure::*;
        for (measure, expected) in [(ManaSpent, 4), (TwicePaidColors, 4), (PaidColors, 2)] {
            assert_eq!(measured_entry_count(&state, &catalog, catalog.card(card_id).unwrap(),
                &stack_prop, &stack_dep, SeatId(0), measure).unwrap(), expected);
        }
        let plan = prepare_entry_plan(&state, &catalog, &stack_prop, &stack_dep)
            .unwrap()
            .unwrap();
        assert_eq!(
            plan.counters,
            Some(EntryCounters {
                kind: CounterKind::Charge,
                amount: 2,
            })
        );
    }

    #[test]
    fn measured_entry_counts_use_current_controllers_and_separate_colors() {
        use crate::game::artifacts::entry::EntryCounterMeasure::*;
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
        use crate::game::artifacts::fixture_ability;
        let c = "00000000-0000-0000-0000-000000000311";
        let other = "00000000-0000-0000-0000-000000000312";
        let creature = |id: &str| creature_def(id, vec![
            fixture_ability(format!("{id}:spell"), AbilityKind::Spell, vec![], vec![]),
        ]);
        let mut first = creature(c);
        first.colors = vec![ManaColor::Red, ManaColor::Green];
        first.color_identity = first.colors.clone();
        let mut big = creature(other);
        big.power = Some(8);
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![first,big]).unwrap();
        let card = |id: &str, actor, zone| FixtureCard {
            definition: id.into(), owner: actor, controller: actor, zone, tapped: false, commander: false,
        };
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "measured-entry".into(), seed: 7, first_player: a, config: GameConfig::default(),
            players: vec![FixturePlayer { label:"A".into(), life:21 }, FixturePlayer { label:"B".into(), life:32 }],
            cards: vec![card(c,a,Zone::Hand), card(c,a,Zone::Battlefield), card(other,a,Zone::Graveyard),
                card(other,b,Zone::Battlefield), card(c,b,Zone::Battlefield)],
        }).unwrap();
        let existing = state.card(state.objects_in(a,Zone::Battlefield)[0]).unwrap().reference();
        state.add_counters(existing, "+1/+1", 3).unwrap();
        let source = state.card(state.objects_in(a,Zone::Hand)[0]).unwrap().reference();
        let proposal = ZoneProposal::for_object(&state,source,Zone::Battlefield,Some(a)).unwrap();
        let before = ZoneDeparture::from_card(state.object(source).unwrap(),None);
        for (measure, expected) in [
            (GreatestControlledPower,5), (GreatestControlledOrGraveyardPower,8),
            (ControlledToughness,5), (ControlledPlusOneCounters,3),
            (GreatestCreatureCount,2), (RedAndGreenCreatures,2),
            (ControllerLife,21), (ManaSpent,0), (TwicePaidColors,0),
        ] {
            assert_eq!(measured_entry_count(&state,&catalog,catalog.card(c).unwrap(),
                &proposal,&before,a,measure).unwrap(),expected);
        }
    }

    #[test]
    fn multikicker_uses_verified_addon_repetitions_and_rejects_mismatch() {
        let card_id = "00000000-0000-0000-0000-000000000003";
        let spell_id = format!("{card_id}:spell");
        let slot = crate::game::artifacts::cost::CostSlotId(0);
        let mut spell = crate::game::artifacts::fixture_ability(
            spell_id.clone(),
            AbilityKind::Spell,
            Vec::new(),
            Vec::new(),
        );
        spell.costs = Some(crate::game::artifacts::cost::CostSpec {
            objects: Vec::new(),
            x_units: 0,
            kicker: None,
            addons: vec![crate::game::artifacts::cost::RepeatableAddon {
                slot,
                mana: crate::game::artifacts::ManaCost {
                    generic: 1,
                    colored: [0, 0, 0, 0, 1, 0],
                },
            }],
            payment_modifiers: Vec::new(),
            extended_mana: None,
            ..Default::default()
        });
        let def = creature_def(
            card_id,
            vec![
                spell,
                crate::game::artifacts::fixture_ability(
                    format!("{card_id}:entry"),
                    AbilityKind::Entry {
                        rule: EntryRule::IfMultikickedCounters {
                            counter: CounterKind::PlusOnePlusOne,
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
        );
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![def]).unwrap();
        let mut state = test_state_players(&catalog, 2);

        let hand_prop = sample_proposal(SeatId(0), Zone::Hand, Zone::Battlefield, None);
        let mut hand_dep = sample_departure(SeatId(0), Zone::Hand, None);
        hand_dep.definition = card_id.into();
        let non_stack = prepare_entry_plan(&state, &catalog, &hand_prop, &hand_dep)
            .unwrap()
            .unwrap();
        assert_eq!(non_stack.counters, None);

        let stack_prop = sample_proposal(SeatId(0), Zone::Stack, Zone::Battlefield, None);
        let mut stack_dep = sample_departure(SeatId(0), Zone::Stack, None);
        stack_dep.definition = card_id.into();
        let declared = vec![crate::game::artifacts::cost::DeclaredAddon {
            slot,
            repetitions: 3,
        }];
        emit_spell_stack(
            &mut state,
            SeatId(0),
            card_id,
            &spell_id,
            stack_prop.object,
            [0, 0, 0, 0, 3, 3],
            declared.clone(),
            declared,
        );
        let plan = prepare_entry_plan(&state, &catalog, &stack_prop, &stack_dep)
            .unwrap()
            .unwrap();
        assert_eq!(
            plan.counters,
            Some(EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: 3,
            })
        );

        state.scheduler.stack.clear();
        emit_spell_stack(
            &mut state,
            SeatId(0),
            card_id,
            &spell_id,
            stack_prop.object,
            [0, 0, 0, 0, 3, 3],
            vec![crate::game::artifacts::cost::DeclaredAddon {
                slot,
                repetitions: 3,
            }],
            vec![crate::game::artifacts::cost::DeclaredAddon {
                slot,
                repetitions: 1,
            }],
        );
        assert!(matches!(
            prepare_entry_plan(&state, &catalog, &stack_prop, &stack_dep),
            Err(EventError::Invalid(_))
        ));
    }

    #[test]
    fn granted_riot_keeps_separate_providers_and_rejects_missing_choices() {
        use crate::game::artifacts::{ContinuousModifier, ControllerRelation, ObjectPredicate,
            RecipientBinding, fixture_ability, fixture_catalog_v6};
        use crate::game::state::{FixtureCard, ObjectKind};
        let id = "00000000-0000-0000-0000-000000000041";
        let source_id = "00000000-0000-0000-0000-000000000042";
        let mut source = creature_def(source_id, vec![fixture_ability(
            format!("{source_id}:spell"), AbilityKind::Spell, vec![], vec![],
        )]);
        source.abilities.push(fixture_ability(format!("{source_id}:static"),
            AbilityKind::Continuous { modifier: ContinuousModifier {
                recipients: RecipientBinding::Battlefield { predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature], token: Some(false), ..Default::default()
                }},
                modifier: crate::game::layers::Modifier { keywords: vec![Keyword::Riot], ..Default::default() }
            }}, vec![], vec![]));
        let target = creature_def(id, vec![fixture_ability(format!("{id}:spell"),
            AbilityKind::Spell, vec![], vec![])]);
        let catalog = fixture_catalog_v6(vec![source, target]).unwrap();
        let mut state = test_state_players(&catalog, 2);
        let seat = SeatId(0);
        let make = |definition: &str, zone| FixtureCard {
            definition: definition.into(), zone, controller: seat, owner: seat, tapped: false, commander: false,
        };
        let first = state.insert_card(make(source_id, Zone::Battlefield), ObjectKind::Card).unwrap();
        let second = state.insert_card(make(source_id, Zone::Battlefield), ObjectKind::Card).unwrap();
        let subject = state.insert_card(make(id, Zone::Hand), ObjectKind::Card).unwrap();
        let proposal = ZoneProposal::for_object(&state, subject, Zone::Battlefield, Some(seat)).unwrap();
        let mut before = ZoneDeparture::from_card(state.object(subject).unwrap(), None);
        let plan = prepare_entry_plan(&state, &catalog, &proposal, &before).unwrap().unwrap();
        assert_eq!(plan.choices(0).count(), 2);
        assert!(plan.result([ZoneSelection::EnterWithCounters]).is_err());
        let both = plan.result([ZoneSelection::EnterWithCounters, ZoneSelection::EnterWithCounters]).unwrap();
        assert_eq!(both.counters.unwrap().amount, 2);
        let mixed = plan.result([ZoneSelection::EnterWithCounters,
            ZoneSelection::EnterWithKeyword { keyword: Keyword::Haste }]).unwrap();
        assert_eq!(mixed.counters.unwrap().amount, 1);
        assert_eq!(mixed.granted_keyword, Some(Keyword::Haste));
        let round: EntryPlan = serde_json::from_value(serde_json::to_value(&plan).unwrap()).unwrap();
        assert_eq!(round, plan);
        state.change_control(first, SeatId(1)).unwrap();
        assert_eq!(prepare_entry_plan(&state,&catalog,&proposal,&before).unwrap().unwrap().choices(0).count(), 1);
        before.physical = None;
        assert_eq!(prepare_entry_plan(&state,&catalog,&proposal,&before).unwrap().unwrap().choices(0).count(), 0);
        state.object_mut(second).unwrap().phased_out = true;
        let before = ZoneDeparture::from_card(state.object(subject).unwrap(), None);
        assert_eq!(prepare_entry_plan(&state,&catalog,&proposal,&before).unwrap().unwrap().choices(0).count(), 0);
    }

    #[test]
    fn keyword_counter_choice_restores_exact_option_and_quantity() {
        use crate::game::artifacts::instruction::CounterKeyword::{Flying, FirstStrike, Reach};
        let mut plan = sample_plan(SeatId(0));
        plan.keyword_choice = Some(KeywordCounterOption {
            ability: "entry".into(), options: [Flying, FirstStrike],
            amounts: [Some(EntryCounters { kind: CounterKind::Keyword(Flying), amount: 2 }), None],
        });
        let saved = serde_json::to_vec(&plan).unwrap();
        let restored: EntryPlan = serde_json::from_slice(&saved).unwrap();
        assert_eq!(restored, plan);
        let choose = |counter| ZoneSelection::EnterWithKeywordCounter { counter };
        assert!(restored.result([]).is_err());
        assert!(restored.result([choose(Reach)]).is_err());
        assert!(restored.result([choose(Flying), choose(FirstStrike)]).is_err());
        assert!(restored.result([choose(FirstStrike)]).unwrap().counters.is_none());
        let entry = restored.result([choose(Flying)]).unwrap();
        assert_eq!(entry.counters, Some(EntryCounters { kind: CounterKind::Keyword(Flying), amount: 2 }));
        assert_eq!(entry.granted_keyword, None);
    }

    #[test]
    fn wave3_choice_rules_fail_closed_and_tribute_routing_is_snapshot_compat() {
        let riot_id = "00000000-0000-0000-0000-000000000004";
        let opt_id = "00000000-0000-0000-0000-000000000005";
        let trib_id = "00000000-0000-0000-0000-000000000006";
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            creature_def(
                riot_id,
                vec![
                    crate::game::artifacts::fixture_ability(
                        format!("{riot_id}:spell"),
                        AbilityKind::Spell,
                        Vec::new(),
                        Vec::new(),
                    ),
                    crate::game::artifacts::fixture_ability(
                        format!("{riot_id}:entry"),
                        AbilityKind::Entry {
                            rule: EntryRule::Riot { amount: 1 },
                        },
                        Vec::new(),
                        Vec::new(),
                    ),
                ],
            ),
            creature_def(
                opt_id,
                vec![
                    crate::game::artifacts::fixture_ability(
                        format!("{opt_id}:spell"),
                        AbilityKind::Spell,
                        Vec::new(),
                        Vec::new(),
                    ),
                    crate::game::artifacts::fixture_ability(
                        format!("{opt_id}:entry"),
                        AbilityKind::Entry {
                            rule: EntryRule::OptionalCounters {
                                counter: CounterKind::PlusOnePlusOne,
                                amount: 2,
                            },
                        },
                        Vec::new(),
                        Vec::new(),
                    ),
                ],
            ),
            creature_def(
                trib_id,
                vec![
                    crate::game::artifacts::fixture_ability(
                        format!("{trib_id}:spell"),
                        AbilityKind::Spell,
                        Vec::new(),
                        Vec::new(),
                    ),
                    crate::game::artifacts::fixture_ability(
                        format!("{trib_id}:entry"),
                        AbilityKind::Entry {
                            rule: EntryRule::Tribute {
                                amount: 3,
                                link_id: "trib_1".into(),
                            },
                        },
                        Vec::new(),
                        Vec::new(),
                    ),
                ],
            ),
        ])
        .unwrap();
        let state = test_state_players(&catalog, 2);
        let prop = sample_proposal(SeatId(0), Zone::Stack, Zone::Battlefield, None);

        let mut riot_dep = sample_departure(SeatId(0), Zone::Stack, None);
        riot_dep.definition = riot_id.into();
        let riot_plan = prepare_entry_plan(&state, &catalog, &prop, &riot_dep)
            .unwrap()
            .unwrap();
        assert_eq!(riot_plan.choices(0).count(), 1);
        assert!(riot_plan.result([]).is_err());
        assert!(
            riot_plan
                .result([ZoneSelection::EnterWithKeyword {
                    keyword: Keyword::Flying,
                }])
                .is_err()
        );
        let riot_counter = riot_plan
            .result([ZoneSelection::EnterWithCounters])
            .unwrap();
        assert_eq!(
            riot_counter.counters,
            Some(EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: 1,
            })
        );
        assert_eq!(riot_counter.granted_keyword, None);
        let riot_haste = riot_plan
            .result([ZoneSelection::EnterWithKeyword {
                keyword: Keyword::Haste,
            }])
            .unwrap();
        assert_eq!(riot_haste.counters, None);
        assert_eq!(riot_haste.granted_keyword, Some(Keyword::Haste));

        let mut opt_dep = sample_departure(SeatId(0), Zone::Stack, None);
        opt_dep.definition = opt_id.into();
        let opt_plan = prepare_entry_plan(&state, &catalog, &prop, &opt_dep)
            .unwrap()
            .unwrap();
        assert_eq!(opt_plan.choices(0).count(), 1);
        assert!(opt_plan.result([]).is_err());
        assert_eq!(
            opt_plan
                .result([ZoneSelection::EnterWithCounters])
                .unwrap()
                .counters,
            Some(EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: 2,
            })
        );
        assert_eq!(
            opt_plan
                .result([ZoneSelection::DeclineEntryCounters])
                .unwrap()
                .counters,
            None
        );

        let mut trib_dep = sample_departure(SeatId(0), Zone::Stack, None);
        trib_dep.definition = trib_id.into();
        let trib_plan = prepare_entry_plan(&state, &catalog, &prop, &trib_dep)
            .unwrap()
            .unwrap();
        assert_eq!(trib_plan.choices(0).count(), 2);
        assert!(trib_plan.result([ZoneSelection::EnterWithCounters]).is_err());
        let paid_tribute = trib_plan
            .result([
                ZoneSelection::ChooseOpponent { seat: SeatId(1) },
                ZoneSelection::EnterWithCounters,
            ])
            .unwrap();
        assert_eq!(paid_tribute.opponent, Some(SeatId(1)));
        assert_eq!(
            paid_tribute.counters,
            Some(EntryCounters {
                kind: CounterKind::PlusOnePlusOne,
                amount: 3,
            })
        );
        let declined_tribute = trib_plan
            .result([
                ZoneSelection::ChooseOpponent { seat: SeatId(1) },
                ZoneSelection::DeclineEntryCounters,
            ])
            .unwrap();
        assert_eq!(declined_tribute.opponent, Some(SeatId(1)));
        assert_eq!(declined_tribute.counters, None);
        assert_eq!(paid_tribute.unpaid_tribute_link, None);
        assert_eq!(declined_tribute.unpaid_tribute_link.as_deref(), Some("trib_1"));

        // Snapshot compatibility: optional fields omitted when None.
        let legacy_plan = sample_plan(SeatId(0));
        let json = serde_json::to_value(&legacy_plan).unwrap();
        assert!(json.get("optional_counters").is_none());
        assert!(json.get("riot").is_none());
        assert!(json.get("tribute").is_none());
        let decoded: EntryPlan = serde_json::from_value(json).unwrap();
        assert_eq!(decoded, legacy_plan);

        // Two-step tribute actor routing: sole opponent auto-binds.
        let mut two_player = sample_plan(SeatId(0));
        two_player.tribute = Some(TributeOption {
            ability: "trib".into(),
            amount: 3,
            link_id: "trib_1".into(),
            candidates: vec![SeatId(1)],
        });
        assert_eq!(
            two_player.tribute_actor_step(None).unwrap(),
            Some(TributeActorStep::ChooseTribute { actor: SeatId(1) })
        );
        assert!(two_player.tribute_actor_step(Some(SeatId(2))).is_err());

        // 3P+: controller chooses opponent, then chosen opponent answers tribute.
        let mut three_player = sample_plan(SeatId(0));
        three_player.tribute = Some(TributeOption {
            ability: "trib".into(),
            amount: 3,
            link_id: "trib_1".into(),
            candidates: vec![SeatId(1), SeatId(2)],
        });
        assert_eq!(
            three_player.tribute_actor_step(None).unwrap(),
            Some(TributeActorStep::ChooseOpponent {
                actor: SeatId(0),
                candidates: vec![SeatId(1), SeatId(2)],
            })
        );
        assert_eq!(
            three_player.tribute_actor_step(Some(SeatId(2))).unwrap(),
            Some(TributeActorStep::ChooseTribute { actor: SeatId(2) })
        );
        assert!(three_player.tribute_actor_step(Some(SeatId(0))).is_err());
    }

    #[test]
    fn storm_entity_other_spells_cast_excludes_self_on_stack_entry() {
        use crate::game::artifacts::quantity::{QueryQuantity, QueryReduction};

        let all_id = "00000000-0000-0000-0000-000000000007";
        let ctrl_id = "00000000-0000-0000-0000-000000000008";
        let all_spell_id = format!("{all_id}:spell");
        let ctrl_spell_id = format!("{ctrl_id}:spell");
        let make_def = |id: &str, scope: ZoneScope| {
            creature_def(
                id,
                vec![
                    crate::game::artifacts::fixture_ability(
                        format!("{id}:spell"),
                        AbilityKind::Spell,
                        Vec::new(),
                        Vec::new(),
                    ),
                    crate::game::artifacts::fixture_ability(
                        format!("{id}:entry"),
                        AbilityKind::Entry {
                            rule: EntryRule::DynamicCounters {
                                counter: CounterKind::PlusOnePlusOne,
                                amount: AmountExpr::PublicQuery {
                                    quantity: QueryQuantity {
                                        domain: QueryDomain::TurnHistory(TurnMetric::SpellsCast {
                                            scope,
                                        }),
                                        predicate: crate::game::artifacts::ObjectPredicate::default(),
                                        reduction: QueryReduction::Count,
                                    },
                                    read: ObjectRead::Current,
                                },
                                coefficient: 1,
                                offset: 0,
                            },
                        },
                        Vec::new(),
                        Vec::new(),
                    ),
                ],
            )
        };
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            make_def(all_id, ZoneScope::AllPlayers),
            make_def(ctrl_id, ZoneScope::Controller),
        ])
        .unwrap();

        for use_event_time in [false, true] {
            let mut state = test_state_players(&catalog, 2);
            if use_event_time {
                super::super::enable_event_time(&mut state).unwrap();
            }
            let stack_prop = sample_proposal(SeatId(0), Zone::Stack, Zone::Battlefield, None);
            let mut all_stack_dep = sample_departure(SeatId(0), Zone::Stack, None);
            all_stack_dep.definition = all_id.into();

            // Only Storm Entity itself cast this turn -> 0 counters after self-exclusion.
            emit_spell_stack(
                &mut state,
                SeatId(0),
                all_id,
                &all_spell_id,
                stack_prop.object,
                [0; 6],
                Vec::new(),
                Vec::new(),
            );
            let solo_plan = prepare_entry_plan(&state, &catalog, &stack_prop, &all_stack_dep)
                .unwrap()
                .unwrap();
            assert_eq!(solo_plan.counters, None);

            // Emit one other spell cast by opponent (SeatId(1)).
            super::super::emit(
                &mut state,
                EventKind::SpellCast {
                    seat: SeatId(1),
                    source: ObjectRef {
                        id: ObjectId(99),
                        incarnation: 1,
                    },
                    origin: Zone::Hand,
                    ability: "other:spell".into(),
                    targets: Vec::new(),
                    spent: [0; 6],
                    spent_sources: Vec::new(),
                    kicker_paid: false,
                    warped: false,
                    evoked: false,
                    offering: None,
                    announced_x: None,
                    addons: Vec::new(),
                    default_destination: None,
                    facts: None,
                },
            )
            .unwrap();

            // Resolving from stack excludes self (2 total - 1 self = 1 counter).
            let stack_plan = prepare_entry_plan(&state, &catalog, &stack_prop, &all_stack_dep)
                .unwrap()
                .unwrap();
            assert_eq!(
                stack_plan.counters,
                Some(EntryCounters {
                    kind: CounterKind::PlusOnePlusOne,
                    amount: 1,
                })
            );

            // Entering from hand does not exclude self (2 total).
            let hand_prop = sample_proposal(SeatId(0), Zone::Hand, Zone::Battlefield, None);
            let mut hand_dep = sample_departure(SeatId(0), Zone::Hand, None);
            hand_dep.definition = all_id.into();
            let hand_plan = prepare_entry_plan(&state, &catalog, &hand_prop, &hand_dep)
                .unwrap()
                .unwrap();
            assert_eq!(
                hand_plan.counters,
                Some(EntryCounters {
                    kind: CounterKind::PlusOnePlusOne,
                    amount: 2,
                })
            );

            // Stack entry with no matching SpellCast event (e.g., copy) keeps all 2.
            let copy_obj = ObjectRef {
                id: ObjectId(2),
                incarnation: 1,
            };
            let mut copy_prop = sample_proposal(SeatId(0), Zone::Stack, Zone::Battlefield, None);
            copy_prop.object = copy_obj;
            let mut copy_dep = sample_departure(SeatId(0), Zone::Stack, None);
            copy_dep.object = copy_obj;
            copy_dep.definition = all_id.into();
            let copy_plan = prepare_entry_plan(&state, &catalog, &copy_prop, &copy_dep)
                .unwrap()
                .unwrap();
            assert_eq!(
                copy_plan.counters,
                Some(EntryCounters {
                    kind: CounterKind::PlusOnePlusOne,
                    amount: 2,
                })
            );

            // Controller-scoped query entering under opponent's control does not
            // subtract a SpellCast event cast by a different seat.
            state.scheduler.stack.clear();
            let ctrl_obj = ObjectRef {
                id: ObjectId(3),
                incarnation: 1,
            };
            emit_spell_stack(
                &mut state,
                SeatId(0),
                ctrl_id,
                &ctrl_spell_id,
                ctrl_obj,
                [0; 6],
                Vec::new(),
                Vec::new(),
            );
            let mut ctrl_prop = sample_proposal(SeatId(0), Zone::Stack, Zone::Battlefield, None);
            ctrl_prop.object = ctrl_obj;
            ctrl_prop.controller = Some(SeatId(1));
            let mut ctrl_dep = sample_departure(SeatId(0), Zone::Stack, None);
            ctrl_dep.object = ctrl_obj;
            ctrl_dep.definition = ctrl_id.into();
            let ctrl_plan = prepare_entry_plan(&state, &catalog, &ctrl_prop, &ctrl_dep)
                .unwrap()
                .unwrap();
            assert_eq!(
                ctrl_plan.counters,
                Some(EntryCounters {
                    kind: CounterKind::PlusOnePlusOne,
                    amount: 1,
                })
            );
        }
    }

    #[test]
    fn choose_color_excluding_validates_wubrg_and_excluded_color() {
        let unplanned = sample_plan(SeatId(0));
        assert!(matches!(
            apply_choose_color_excluding(&unplanned, None, ManaColor::Blue),
            Err(EventError::Invalid(_))
        ));

        let mut plan = sample_plan(SeatId(0));
        plan.color = Some("thriving".into());
        assert_eq!(
            apply_choose_color_excluding(&plan, None, ManaColor::Blue).unwrap(),
            ManaColor::Blue
        );
        assert!(matches!(
            apply_choose_color_excluding(&plan, None, ManaColor::Colorless),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            apply_choose_color_excluding(&plan, Some(ManaColor::Colorless), ManaColor::Blue),
            Err(EventError::Invalid(_))
        ));

        for excluded in ENTRY_COLORS {
            assert!(matches!(
                apply_choose_color_excluding(&plan, Some(excluded), excluded),
                Err(EventError::Invalid(_))
            ));
            assert!(matches!(
                apply_choose_color_excluding(&plan, Some(excluded), ManaColor::Colorless),
                Err(EventError::Invalid(_))
            ));
            for chosen in ENTRY_COLORS {
                if chosen != excluded {
                    assert_eq!(
                        apply_choose_color_excluding(&plan, Some(excluded), chosen).unwrap(),
                        chosen
                    );
                }
            }
        }
    }

    #[test]
    fn choose_color_excluding_plan_offers_four_colors_and_gates_pre_v6() {
        let thriving_id = "00000000-0000-0000-0000-000000000011";
        let thriving = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: thriving_id.into(),
            name: "Thriving Isle".into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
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
                crate::game::artifacts::fixture_ability(
                    format!("{thriving_id}:tapped"),
                    AbilityKind::Entry {
                        rule: EntryRule::Tapped,
                    },
                    Vec::new(),
                    Vec::new(),
                ),
                crate::game::artifacts::fixture_ability(
                    format!("{thriving_id}:color"),
                    AbilityKind::Entry {
                        rule: EntryRule::ChooseColorExcluding {
                            excluded: ManaColor::Blue,
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
                crate::game::artifacts::fixture_ability(
                    format!("{thriving_id}:mana"),
                    AbilityKind::Activated {
                        activation: crate::game::artifacts::ActivationSpec {
                            access: crate::game::artifacts::ActivationAccess::BattlefieldController,
                            timing: crate::game::artifacts::ActivationTiming::Priority,
                            cost: crate::game::artifacts::ActivationCost {
                                mana: crate::game::artifacts::ManaCost {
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
                            result: crate::game::artifacts::ActivationResult::Mana(
                                crate::game::artifacts::ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]),
                            ),
                            spend_restriction: None,
                            requirements: crate::game::artifacts::ActivationRequirements::default(),
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
            source: crate::game::artifacts::fixture_card_provenance(),
            saga_final_chapter: None,
        };
        // Pre-v6 catalogs reject ChooseColorExcluding.
        assert!(crate::game::artifacts::fixture_catalog(vec![thriving.clone()]).is_err());

        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![thriving]).unwrap();
        let state = test_state_players(&catalog, 2);
        let prop = sample_proposal(SeatId(0), Zone::Hand, Zone::Battlefield, None);
        let mut dep = sample_departure(SeatId(0), Zone::Hand, None);
        dep.definition = thriving_id.into();

        let plan = prepare_entry_plan(&state, &catalog, &prop, &dep)
            .unwrap()
            .unwrap();
        assert!(plan.tapped);
        assert!(plan.extended);
        assert_eq!(plan.excluded_color, Some(ManaColor::Blue));
        assert_eq!(
            plan.color_options().unwrap(),
            vec![
                ManaColor::White,
                ManaColor::Black,
                ManaColor::Red,
                ManaColor::Green,
            ]
        );
        // Emits the 4 non-excluded WUBRG colors via widened ZoneChoiceKind::EntryColor.
        let offered: Vec<_> = plan.choices(0).collect();
        assert_eq!(offered.len(), 1);
        assert!(matches!(
            &offered[0].1,
            ZoneChoiceKind::EntryColor { colors }
                if *colors == vec![
                    ManaColor::White,
                    ManaColor::Black,
                    ManaColor::Red,
                    ManaColor::Green,
                ]
        ));
        // Fails closed when missing, excluded, or colorless.
        assert!(matches!(plan.result([]), Err(EventError::Invalid(_))));
        assert!(matches!(
            plan.result([ZoneSelection::ChooseColor {
                color: ManaColor::Blue,
            }]),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            plan.result([ZoneSelection::ChooseColor {
                color: ManaColor::Colorless,
            }]),
            Err(EventError::Invalid(_))
        ));
        for chosen in [
            ManaColor::White,
            ManaColor::Black,
            ManaColor::Red,
            ManaColor::Green,
        ] {
            assert_eq!(
                plan.result([ZoneSelection::ChooseColor { color: chosen }])
                    .unwrap()
                    .color,
                Some(chosen)
            );
        }

        // Snapshot compatibility: excluded_color omitted when None.
        let legacy = sample_plan(SeatId(0));
        let json = serde_json::to_value(&legacy).unwrap();
        assert!(json.get("excluded_color").is_none());
        let decoded: EntryPlan = serde_json::from_value(json).unwrap();
        assert_eq!(decoded, legacy);
    }

    #[test]
    fn devour_precommit_fails_closed_validates_targets_and_gates_pre_v6() {
        let devour_id = "00000000-0000-0000-0000-000000000012";
        let creature_id = "00000000-0000-0000-0000-000000000013";
        let artifact_id = "00000000-0000-0000-0000-000000000014";
        let food_id = "00000000-0000-0000-0000-000000000015";
        let devour_def = creature_def(
            devour_id,
            vec![
                crate::game::artifacts::fixture_ability(
                    format!("{devour_id}:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                ),
                crate::game::artifacts::fixture_ability(
                    format!("{devour_id}:entry"),
                    AbilityKind::Entry {
                        rule: EntryRule::Devour {
                            quality: DevourQuality::Creature,
                            multiplier: DevourMultiplier::Fixed(2),
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
        );
        // Pre-v6 catalogs reject Devour.
        assert!(crate::game::artifacts::fixture_catalog(vec![devour_def.clone()]).is_err());

        let token_creature = creature_def(
            creature_id,
            vec![crate::game::artifacts::fixture_ability(
                format!("{creature_id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
        );
        let artifact = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: artifact_id.into(),
            name: "Plain Artifact".into(),
            card_types: vec![CardType::Artifact],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![crate::game::artifacts::fixture_ability(
                format!("{artifact_id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
            source: crate::game::artifacts::fixture_card_provenance(),
            saga_final_chapter: None,
        };
        let food = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: food_id.into(),
            name: "Food Artifact".into(),
            card_types: vec![CardType::Artifact],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["Food".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![crate::game::artifacts::fixture_ability(
                format!("{food_id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
            source: crate::game::artifacts::fixture_card_provenance(),
            saga_final_chapter: None,
        };

        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            devour_def,
            token_creature,
            artifact,
            food,
        ])
        .unwrap();
        let state = State::from_fixture(
            &catalog,
            crate::game::state::Fixture {
                game_id: "devour-precommit-test".into(),
                seed: 1,
                first_player: SeatId(0),
                config: crate::game::state::GameConfig::default(),
                players: vec![
                    crate::game::state::FixturePlayer {
                        label: "P0".into(),
                        life: 40,
                    },
                    crate::game::state::FixturePlayer {
                        label: "P1".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    crate::game::state::FixtureCard {
                        definition: creature_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    crate::game::state::FixtureCard {
                        definition: creature_id.into(),
                        owner: SeatId(1),
                        controller: SeatId(1),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    crate::game::state::FixtureCard {
                        definition: artifact_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    crate::game::state::FixtureCard {
                        definition: food_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    crate::game::state::FixtureCard {
                        definition: creature_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();

        let prop = sample_proposal(SeatId(0), Zone::Stack, Zone::Battlefield, None);
        let mut dep = sample_departure(SeatId(0), Zone::Stack, None);
        dep.definition = devour_id.into();
        // Unprovided sacrifice selection fails closed in prepare_entry_plan.
        assert!(matches!(
            prepare_entry_plan(&state, &catalog, &prop, &dep),
            Err(EventError::Unsupported(_))
        ));

        // Pure counter calculation (CR 702.82a).
        assert_eq!(
            resolve_devour_counters(DevourQuality::Creature, DevourMultiplier::Fixed(0), 3).unwrap(),
            0
        );
        assert_eq!(
            resolve_devour_counters(DevourQuality::Creature, DevourMultiplier::Fixed(2), 0).unwrap(),
            0
        );
        assert_eq!(
            resolve_devour_counters(DevourQuality::Creature, DevourMultiplier::Fixed(2), 3).unwrap(),
            6
        );
        assert_eq!(
            resolve_devour_counters(
                DevourQuality::Creature,
                DevourMultiplier::DevouredCount,
                0
            )
            .unwrap(),
            0
        );
        assert_eq!(
            resolve_devour_counters(
                DevourQuality::Creature,
                DevourMultiplier::DevouredCount,
                3
            )
            .unwrap(),
            9
        );
        assert!(matches!(
            resolve_devour_counters(
                DevourQuality::Artifact,
                DevourMultiplier::DevouredCount,
                2
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_devour_counters(
                DevourQuality::Creature,
                DevourMultiplier::DevouredCount,
                50_000
            ),
            Err(EventError::Dependency(_))
        ));
        assert!(matches!(
            resolve_devour_counters(
                DevourQuality::Creature,
                DevourMultiplier::Fixed(u32::MAX),
                0
            ),
            Err(EventError::Invalid(_))
        ));

        let ref_of = |owner: SeatId, zone: Zone, def_id: &str| {
            state
                .objects_in(owner, zone)
                .iter()
                .map(|&id| state.card(id).unwrap())
                .find(|card| card.definition == def_id)
                .unwrap()
                .reference()
        };
        let p0_creature = ref_of(SeatId(0), Zone::Battlefield, creature_id);
        let p1_creature = ref_of(SeatId(1), Zone::Battlefield, creature_id);
        let p0_artifact = ref_of(SeatId(0), Zone::Battlefield, artifact_id);
        let p0_food = ref_of(SeatId(0), Zone::Battlefield, food_id);
        let p0_hand_creature = ref_of(SeatId(0), Zone::Hand, creature_id);
        let entering = ObjectRef {
            id: ObjectId(999),
            incarnation: 1,
        };

        assert!(matches!(
            resolve_devour_entry_counters(
                &state,
                &catalog,
                SeatId(0),
                entering,
                DevourQuality::Creature,
                DevourMultiplier::Fixed(2),
                None
            ),
            Err(EventError::Unsupported(_))
        ));
        assert_eq!(
            resolve_devour_entry_counters(
                &state,
                &catalog,
                SeatId(0),
                entering,
                DevourQuality::Creature,
                DevourMultiplier::Fixed(2),
                Some(&[])
            )
            .unwrap(),
            0
        );
        assert_eq!(
            resolve_devour_entry_counters(
                &state,
                &catalog,
                SeatId(0),
                entering,
                DevourQuality::Creature,
                DevourMultiplier::Fixed(2),
                Some(&[p0_creature])
            )
            .unwrap(),
            2
        );
        assert_eq!(
            resolve_devour_entry_counters(
                &state,
                &catalog,
                SeatId(0),
                entering,
                DevourQuality::Food,
                DevourMultiplier::Fixed(3),
                Some(&[p0_food])
            )
            .unwrap(),
            3
        );
        assert!(matches!(
            resolve_devour_entry_counters(
                &state,
                &catalog,
                SeatId(0),
                entering,
                DevourQuality::Food,
                DevourMultiplier::Fixed(3),
                Some(&[p0_artifact])
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_devour_entry_counters(
                &state,
                &catalog,
                SeatId(0),
                entering,
                DevourQuality::Creature,
                DevourMultiplier::Fixed(2),
                Some(&[p0_creature, p0_creature])
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_devour_entry_counters(
                &state,
                &catalog,
                SeatId(0),
                p0_creature,
                DevourQuality::Creature,
                DevourMultiplier::Fixed(2),
                Some(&[p0_creature])
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_devour_entry_counters(
                &state,
                &catalog,
                SeatId(0),
                entering,
                DevourQuality::Creature,
                DevourMultiplier::Fixed(2),
                Some(&[p1_creature])
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_devour_entry_counters(
                &state,
                &catalog,
                SeatId(0),
                entering,
                DevourQuality::Creature,
                DevourMultiplier::Fixed(2),
                Some(&[p0_hand_creature])
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_devour_entry_counters(
                &state,
                &catalog,
                SeatId(0),
                entering,
                DevourQuality::Creature,
                DevourMultiplier::Fixed(2),
                Some(&[p0_artifact])
            ),
            Err(EventError::Invalid(_))
        ));
    }

    #[test]
    fn amplify_precommit_fails_closed_validates_reveals_and_gates_pre_v6() {
        let amplify_id = "00000000-0000-0000-0000-000000000016";
        let dragon_id = "00000000-0000-0000-0000-000000000017";
        let goblin_id = "00000000-0000-0000-0000-000000000018";
        let enchantment_id = "00000000-0000-0000-0000-000000000019";

        let mut amplify_def = creature_def(
            amplify_id,
            vec![
                crate::game::artifacts::fixture_ability(
                    format!("{amplify_id}:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                ),
                crate::game::artifacts::fixture_ability(
                    format!("{amplify_id}:entry"),
                    AbilityKind::Entry {
                        rule: EntryRule::Amplify { multiplier: 2 },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
        );
        amplify_def.subtypes = vec!["Dragon".into()];
        // Pre-v6 catalogs reject Amplify.
        assert!(crate::game::artifacts::fixture_catalog(vec![amplify_def.clone()]).is_err());

        let mut dragon = creature_def(
            dragon_id,
            vec![crate::game::artifacts::fixture_ability(
                format!("{dragon_id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
        );
        dragon.subtypes = vec!["dragon".into()];
        let mut goblin = creature_def(
            goblin_id,
            vec![crate::game::artifacts::fixture_ability(
                format!("{goblin_id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
        );
        goblin.subtypes = vec!["Goblin".into()];
        let non_creature_same_subtype = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: enchantment_id.into(),
            name: "Non-Creature Dragon Label".into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["Dragon".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![crate::game::artifacts::fixture_ability(
                format!("{enchantment_id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
            source: crate::game::artifacts::fixture_card_provenance(),
            saga_final_chapter: None,
        };

        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            amplify_def.clone(),
            dragon,
            goblin,
            non_creature_same_subtype,
        ])
        .unwrap();
        let state = State::from_fixture(
            &catalog,
            crate::game::state::Fixture {
                game_id: "amplify-precommit-test".into(),
                seed: 1,
                first_player: SeatId(0),
                config: crate::game::state::GameConfig::default(),
                players: vec![
                    crate::game::state::FixturePlayer {
                        label: "P0".into(),
                        life: 40,
                    },
                    crate::game::state::FixturePlayer {
                        label: "P1".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    crate::game::state::FixtureCard {
                        definition: dragon_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    crate::game::state::FixtureCard {
                        definition: goblin_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    crate::game::state::FixtureCard {
                        definition: enchantment_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    crate::game::state::FixtureCard {
                        definition: dragon_id.into(),
                        owner: SeatId(1),
                        controller: SeatId(1),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    crate::game::state::FixtureCard {
                        definition: dragon_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();

        let prop = sample_proposal(SeatId(0), Zone::Stack, Zone::Battlefield, None);
        let mut dep = sample_departure(SeatId(0), Zone::Stack, None);
        dep.definition = amplify_id.into();
        // Unprovided reveal selection fails closed in prepare_entry_plan.
        assert!(matches!(
            prepare_entry_plan(&state, &catalog, &prop, &dep),
            Err(EventError::Unsupported(_))
        ));

        // Pure counter calculation (CR 702.38a).
        assert_eq!(resolve_amplify_counters(0, 3).unwrap(), 0);
        assert_eq!(resolve_amplify_counters(2, 0).unwrap(), 0);
        assert_eq!(resolve_amplify_counters(2, 3).unwrap(), 6);
        assert!(matches!(
            resolve_amplify_counters(i32::MAX as u32, 2),
            Err(EventError::Dependency(_))
        ));
        assert!(matches!(
            resolve_amplify_counters(u32::MAX, 0),
            Err(EventError::Invalid(_))
        ));

        let ref_of = |owner: SeatId, zone: Zone, def_id: &str| {
            state
                .objects_in(owner, zone)
                .iter()
                .map(|&id| state.card(id).unwrap())
                .find(|card| card.definition == def_id)
                .unwrap()
                .reference()
        };
        let p0_hand_dragon = ref_of(SeatId(0), Zone::Hand, dragon_id);
        let p0_hand_goblin = ref_of(SeatId(0), Zone::Hand, goblin_id);
        let p0_hand_enchant = ref_of(SeatId(0), Zone::Hand, enchantment_id);
        let p1_hand_dragon = ref_of(SeatId(1), Zone::Hand, dragon_id);
        let p0_bf_dragon = ref_of(SeatId(0), Zone::Battlefield, dragon_id);
        let entering = ObjectRef {
            id: ObjectId(999),
            incarnation: 1,
        };

        assert!(matches!(
            resolve_amplify_entry_counters(
                &state,
                &catalog,
                &amplify_def,
                SeatId(0),
                entering,
                2,
                None
            ),
            Err(EventError::Unsupported(_))
        ));
        assert_eq!(
            resolve_amplify_entry_counters(
                &state,
                &catalog,
                &amplify_def,
                SeatId(0),
                entering,
                2,
                Some(&[])
            )
            .unwrap(),
            0
        );
        assert_eq!(
            resolve_amplify_entry_counters(
                &state,
                &catalog,
                &amplify_def,
                SeatId(0),
                entering,
                2,
                Some(&[p0_hand_dragon])
            )
            .unwrap(),
            2
        );
        assert!(matches!(
            resolve_amplify_entry_counters(
                &state,
                &catalog,
                &amplify_def,
                SeatId(0),
                entering,
                2,
                Some(&[p0_hand_dragon, p0_hand_dragon])
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_amplify_entry_counters(
                &state,
                &catalog,
                &amplify_def,
                SeatId(0),
                p0_hand_dragon,
                2,
                Some(&[p0_hand_dragon])
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_amplify_entry_counters(
                &state,
                &catalog,
                &amplify_def,
                SeatId(0),
                entering,
                2,
                Some(&[p0_hand_goblin])
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_amplify_entry_counters(
                &state,
                &catalog,
                &amplify_def,
                SeatId(0),
                entering,
                2,
                Some(&[p0_hand_enchant])
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_amplify_entry_counters(
                &state,
                &catalog,
                &amplify_def,
                SeatId(0),
                entering,
                2,
                Some(&[p1_hand_dragon])
            ),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            resolve_amplify_entry_counters(
                &state,
                &catalog,
                &amplify_def,
                SeatId(0),
                entering,
                2,
                Some(&[p0_bf_dragon])
            ),
            Err(EventError::Invalid(_))
        ));
    }

    #[test]
    fn read_ahead_chapter_choice_replaces_intrinsic_lore_and_validates_bounds() {
        let mut plan = sample_plan(SeatId(0));
        assert_eq!(plan.default_read_ahead_chapter().unwrap(), None);
        assert!(plan.resolve_read_ahead_entry(1).is_err());

        // Omit-when-None serde backward compatibility.
        let encoded = serde_json::to_value(&plan).unwrap();
        assert!(encoded.get("read_ahead").is_none());
        let decoded: EntryPlan = serde_json::from_value(encoded).unwrap();
        assert_eq!(decoded.read_ahead, None);

        // Intrinsic 1-lore counter (CR 714.3a) is replaced by chosen chapter (NOT summed).
        plan.counters = Some(EntryCounters {
            kind: CounterKind::Lore,
            amount: 1,
        });
        plan.read_ahead = Some(ReadAheadOption {
            provider: None,
            ability: AbilityId::from("static:front:read-ahead"),
            chapters: vec![1, 2, 3],
        });
        assert_eq!(plan.default_read_ahead_chapter().unwrap(), Some(1));

        for chosen in [1u8, 2, 3] {
            let first = plan.resolve_read_ahead_entry(chosen).unwrap();
            let replay = plan.resolve_read_ahead_entry(chosen).unwrap();
            assert_eq!(first, replay);
            assert_eq!(
                first.counters,
                Some(EntryCounters {
                    kind: CounterKind::Lore,
                    amount: u32::from(chosen),
                })
            );
        }

        // Out-of-range and malformed chapter choices fail closed.
        assert!(matches!(
            plan.resolve_read_ahead_entry(0),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            plan.resolve_read_ahead_entry(4),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            validate_read_ahead_choice(&[1, 3], 2),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            validate_read_ahead_choice(&[], 1),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            validate_read_ahead_choice(&[0, 1], 1),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            validate_read_ahead_choice(&[2, 2], 2),
            Err(EventError::Invalid(_))
        ));
        assert!(matches!(
            validate_read_ahead_choice(&[3, 2, 1], 2),
            Err(EventError::Invalid(_))
        ));

        // Conflicting non-lore counter slot fails closed instead of silently clobbering.
        let mut conflicting = plan.clone();
        conflicting.counters = Some(EntryCounters {
            kind: CounterKind::PlusOnePlusOne,
            amount: 1,
        });
        assert!(matches!(
            conflicting.resolve_read_ahead_entry(2),
            Err(EventError::Unsupported(_))
        ));
    }

    #[test]
    fn read_ahead_end_to_end_entry_choice_replaces_lore_and_gates_entry_turn_triggers() {
        let saga_id = "00000000-0000-0000-0000-000000000099";
        let ch1_id = format!("{saga_id}:ch:1");
        let ch2_id = format!("{saga_id}:ch:2");
        let ch3_id = format!("{saga_id}:ch:3");
        let saga_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: saga_id.into(),
            name: "Read Ahead Test Saga".into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["saga".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![
                crate::game::artifacts::fixture_ability(
                    format!("{saga_id}:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                ),
                crate::game::artifacts::fixture_ability(
                    format!("{saga_id}:entry:lore"),
                    AbilityKind::Entry {
                        rule: EntryRule::IntrinsicCounter {
                            counter: CounterKind::Lore,
                            amount: 1,
                            required_type: Some(
                                crate::game::artifacts::entry::IntrinsicCounterType::Saga,
                            ),
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
                crate::game::artifacts::fixture_ability(
                    format!("{saga_id}:entry:read_ahead"),
                    AbilityKind::Entry {
                        rule: EntryRule::ReadAhead {
                            chapters: vec![1, 2, 3],
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
                crate::game::artifacts::fixture_ability(
                    ch1_id.clone(),
                    AbilityKind::Triggered {
                        event: crate::game::artifacts::TriggerEvent::SagaChapter { chapter: 1 },
                    },
                    Vec::new(),
                    vec![crate::game::artifacts::Operation::Draw { amount: 1 }],
                ),
                crate::game::artifacts::fixture_ability(
                    ch2_id.clone(),
                    AbilityKind::Triggered {
                        event: crate::game::artifacts::TriggerEvent::SagaChapter { chapter: 2 },
                    },
                    Vec::new(),
                    vec![crate::game::artifacts::Operation::Draw { amount: 1 }],
                ),
                crate::game::artifacts::fixture_ability(
                    ch3_id.clone(),
                    AbilityKind::Triggered {
                        event: crate::game::artifacts::TriggerEvent::SagaChapter { chapter: 3 },
                    },
                    Vec::new(),
                    vec![crate::game::artifacts::Operation::Draw { amount: 1 }],
                ),
            ],
            source: crate::game::artifacts::fixture_card_provenance(),
            saga_final_chapter: Some(3),
        };
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![saga_def]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            crate::game::state::Fixture {
                game_id: "read-ahead-entry-test".into(),
                seed: 7,
                first_player: SeatId(0),
                config: crate::game::state::GameConfig::default(),
                players: vec![
                    crate::game::state::FixturePlayer {
                        label: "P0".into(),
                        life: 40,
                    },
                    crate::game::state::FixturePlayer {
                        label: "P1".into(),
                        life: 40,
                    },
                ],
                cards: vec![crate::game::state::FixtureCard {
                    definition: saga_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        state.scheduler.turn.number = 1;
        let saga_ref = state
            .card(state.objects_in(SeatId(0), Zone::Hand)[0])
            .unwrap()
            .reference();
        let proposal =
            ZoneProposal::for_object(&state, saga_ref, Zone::Battlefield, Some(SeatId(0))).unwrap();

        let crate::game::events::zone::ZoneProgress::Awaiting(held) =
            crate::game::events::zone::prepare_zone_change(&state, &catalog, vec![proposal]).unwrap()
        else {
            panic!("Read Ahead Saga entry must await chapter choice");
        };
        assert_eq!(
            held.choice().kind,
            ZoneChoiceKind::EntryReadAhead {
                chapters: vec![1, 2, 3],
            }
        );
        assert!(
            crate::game::events::zone::resume_zone_change(
                &state,
                &catalog,
                held.clone(),
                ZoneSelection::ChooseReadAheadChapter { chapter: 0 },
            )
            .is_err()
        );
        assert!(
            crate::game::events::zone::resume_zone_change(
                &state,
                &catalog,
                held.clone(),
                ZoneSelection::ChooseReadAheadChapter { chapter: 4 },
            )
            .is_err()
        );
        let crate::game::events::zone::ZoneProgress::Complete(draft) =
            crate::game::events::zone::resume_zone_change(
                &state,
                &catalog,
                held,
                ZoneSelection::ChooseReadAheadChapter { chapter: 2 },
            )
            .unwrap()
        else {
            panic!("valid Read Ahead chapter choice must complete entry draft");
        };
        let arrived = crate::game::events::zone::commit_zone_change(&mut state, &catalog, draft)
            .unwrap()
            .pop()
            .unwrap();
        let permanent = state.object(arrived.object).unwrap();
        assert_eq!(permanent.entered_on, state.turn_sequence());
        assert_eq!(permanent.counters.get("lore").copied(), Some(2));

        // CR 702.155a/b: only chapter 2 triggers on entry turn; skipped chapter 1 and unreached chapter 3 do not.
        let triggered: Vec<&str> = state
            .events
            .triggers
            .waiting()
            .filter(|trigger| trigger.source == Some(arrived.object))
            .map(|trigger| trigger.ability.as_str())
            .collect();
        assert_eq!(triggered, vec![ch2_id.as_str()]);

        // CR 702.155b: on entry turn, jumping 1 -> 3 triggers only 3; on next turn, 1 -> 3 triggers 2 and 3.
        let entry_turn = state.turn_sequence();
        assert!(!crate::game::scheduler::read_ahead_allows_chapter_trigger(
            true,
            Some(entry_turn),
            entry_turn,
            1,
            3,
            2,
        ));
        assert!(crate::game::scheduler::read_ahead_allows_chapter_trigger(
            true,
            Some(entry_turn),
            entry_turn,
            1,
            3,
            3,
        ));
        assert!(crate::game::scheduler::read_ahead_allows_chapter_trigger(
            true,
            Some(entry_turn),
            entry_turn + 1,
            1,
            3,
            2,
        ));
        assert!(crate::game::scheduler::read_ahead_allows_chapter_trigger(
            true,
            Some(entry_turn),
            entry_turn + 1,
            1,
            3,
            3,
        ));
    }

    #[test]
    fn external_entry_tapped_v2_and_subtype_count_match_cr_rules() {
        use crate::game::artifacts::entry::ExternalEntrySubjectQuery;
        use crate::game::artifacts::{
            ManaCost, fixture_ability, fixture_card_provenance, fixture_catalog_v6,
        };
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let spell = |id: &str| {
            fixture_ability(format!("{id}:spell"), AbilityKind::Spell, Vec::new(), Vec::new())
        };
        let thalia_id = "00000000-0000-0000-0000-000000000201";
        let plains_id = "00000000-0000-0000-0000-000000000202";
        let dual_id = "00000000-0000-0000-0000-000000000203";
        let giada_id = "00000000-0000-0000-0000-000000000204";
        let angel_id = "00000000-0000-0000-0000-000000000205";

        let thalia_def = CardDefinition {
            id: thalia_id.into(),
            name: "Thalia, Heretic Cathar".into(),
            card_types: vec![CardType::Creature],
            legendary: true,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["human".into(), "soldier".into()],
            power: Some(3),
            toughness: Some(2),
            keywords: Vec::new(),
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![
                spell(thalia_id),
                fixture_ability(
                    format!("{thalia_id}:tap_opp"),
                    AbilityKind::Entry {
                        rule: EntryRule::ExternalEntryTapped {
                            source_relation: ExternalEntryRelation::Opponents,
                            types_any: Vec::new(),
                            subject_queries: vec![
                                ExternalEntrySubjectQuery {
                                    types_all: vec!["creature".into()],
                                    excluded_supertypes: Vec::new(),
                                },
                                ExternalEntrySubjectQuery {
                                    types_all: vec!["land".into()],
                                    excluded_supertypes: vec!["basic".into()],
                                },
                            ],
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
            source: fixture_card_provenance(),
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
        };
        let basic_land = CardDefinition {
            id: plains_id.into(),
            name: "Plains".into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: true,
            subtypes: vec!["plains".into()],
            power: None,
            toughness: None,
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            abilities: vec![fixture_ability(
                format!("{plains_id}:mana"),
                AbilityKind::Activated {
                    activation: crate::game::artifacts::ActivationSpec {
                        access: crate::game::artifacts::ActivationAccess::BattlefieldController,
                        timing: crate::game::artifacts::ActivationTiming::Priority,
                        cost: crate::game::artifacts::ActivationCost {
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
                        result: crate::game::artifacts::ActivationResult::Mana(
                            crate::game::artifacts::ManaOutput::FixedBundle([1, 0, 0, 0, 0, 0]),
                        ),
                        spend_restriction: None,
                        requirements: crate::game::artifacts::ActivationRequirements::default(),
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
            ..thalia_def.clone()
        };
        let nonbasic_land = CardDefinition {
            id: dual_id.into(),
            name: "Command Tower".into(),
            basic: false,
            subtypes: Vec::new(),
            abilities: vec![fixture_ability(
                format!("{dual_id}:mana"),
                AbilityKind::Activated {
                    activation: crate::game::artifacts::ActivationSpec {
                        access: crate::game::artifacts::ActivationAccess::BattlefieldController,
                        timing: crate::game::artifacts::ActivationTiming::Priority,
                        cost: crate::game::artifacts::ActivationCost {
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
                        result: crate::game::artifacts::ActivationResult::Mana(
                            crate::game::artifacts::ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]),
                        ),
                        spend_restriction: None,
                        requirements: crate::game::artifacts::ActivationRequirements::default(),
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
            ..basic_land.clone()
        };
        let giada_def = CardDefinition {
            id: giada_id.into(),
            name: "Giada, Font of Hope".into(),
            subtypes: vec!["angel".into()],
            abilities: vec![
                spell(giada_id),
                fixture_ability(
                    format!("{giada_id}:entry_count"),
                    AbilityKind::Entry {
                        rule: EntryRule::ExternalEntryCounters {
                            amount_source:
                                ExternalEntryCounterAmount::ControlledSubtypeAlreadyPresent,
                            required_subtype: Some("angel".into()),
                            excluded_subtype: None,
                            add_mutant: false,
                            nontoken_only: false,
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
            ..thalia_def.clone()
        };
        let angel_def = CardDefinition {
            id: angel_id.into(),
            name: "Angel".into(),
            legendary: false,
            subtypes: vec!["angel".into()],
            abilities: vec![spell(angel_id)],
            ..thalia_def.clone()
        };
        let catalog = fixture_catalog_v6(vec![
            thalia_def,
            basic_land.clone(),
            nonbasic_land.clone(),
            giada_def,
            angel_def.clone(),
        ])
        .unwrap();
        let card = |def: &str, seat: SeatId, zone: Zone| FixtureCard {
            definition: def.into(),
            owner: seat,
            controller: seat,
            zone,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w7-016-entry-precommit".into(),
                seed: 9,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    card(thalia_id, SeatId(0), Zone::Battlefield),
                    card(giada_id, SeatId(0), Zone::Battlefield),
                    card(angel_id, SeatId(0), Zone::Battlefield),
                    card(angel_id, SeatId(0), Zone::Hand),
                    card(plains_id, SeatId(1), Zone::Hand),
                    card(dual_id, SeatId(1), Zone::Hand),
                    card(angel_id, SeatId(1), Zone::Hand),
                ],
            },
        )
        .unwrap();
        let p1_hand = state.objects_in(SeatId(1), Zone::Hand);
        let opp_basic = state.card(p1_hand[0]).unwrap().reference();
        let opp_nonbasic = state.card(p1_hand[1]).unwrap().reference();
        let opp_creature = state.card(p1_hand[2]).unwrap().reference();
        let mut p_basic = sample_plan(SeatId(1));
        apply_battlefield_external_entry_tapped(&state, &catalog, SeatId(1), opp_basic, &basic_land, &mut p_basic).unwrap();
        assert!(!p_basic.tapped);
        // The printed basic land has no tap replacement. Manifesting it gives
        // the external creature-entry replacement an anonymous creature.
        let masked = |reference| {
            let prior = ZoneDeparture::from_card(state.object(reference).unwrap(), None);
            let proposal = ZoneProposal::for_object(
                &state, reference, Zone::Battlefield, Some(prior.owner),
            ).unwrap();
            prepare_entry_plan_for_face(
                &state, &catalog, &proposal, &prior, false, false, false, false, false, true, false, None, None,
            ).unwrap().unwrap()
        };
        assert!(masked(opp_basic).tapped);
        let mut p_nonbasic = sample_plan(SeatId(1));
        apply_battlefield_external_entry_tapped(&state, &catalog, SeatId(1), opp_nonbasic, &nonbasic_land, &mut p_nonbasic).unwrap();
        assert!(p_nonbasic.tapped);
        let mut p_creature = sample_plan(SeatId(1));
        apply_battlefield_external_entry_tapped(&state, &catalog, SeatId(1), opp_creature, &angel_def, &mut p_creature).unwrap();
        assert!(p_creature.tapped);

        // Giada + 1 Angel already controlled -> entering Angel gets 2 +1/+1 counters (not 1).
        let entering_angel = state
            .card(state.objects_in(SeatId(0), Zone::Hand)[0])
            .unwrap()
            .reference();
        let mut p_angel = sample_plan(SeatId(0));
        apply_battlefield_external_entry_counters(&state, &catalog, SeatId(0), entering_angel, &angel_def, &mut p_angel).unwrap();
        assert_eq!(p_angel.counters.as_ref().map(|c| c.amount), Some(2));
        assert!(masked(entering_angel).counters.is_none());
    }
}
