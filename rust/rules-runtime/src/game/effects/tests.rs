#[allow(unused_imports)] use crate::game::ext_prelude::*;
use crate::game::Game;
use crate::game::artifacts::allocated_damage::AllocatedDamageExt;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationCost, ActivationResult, ActivationSpec,
    ActivationTiming, CardDefinition, CardProvenance, CardType, Catalog, CounterKind, Keyword,
    ManaColor, ManaCost, ManaOutput, ObjectPredicate, Operation, TargetRequirement,
    TokenDefinition, fixture_catalog_with_tokens,
};
use crate::game::effects::{self, EffectProgress, InstructionOutcome};
use crate::game::events::{
    self, DamageModifierEffect, DamageScope, DamageTarget, EventKind, NewDamageModifier,
    PreventionAmount,
};
use crate::game::layers::{self, Modifier};
use crate::game::scheduler::{
    self, ProgramRef, SchedulerEvent, StackEntry, StackKind, StackObject,
};
use crate::game::state::{
    Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, StackId, State, Zone,
};
use crate::game::wire::{
    Action, ChoiceInput, ChoiceValue, Command, ErrorCode, Selection, Target, Transition, Viewer,
};
use std::sync::Arc;

const CASTER: SeatId = SeatId(0);
const OPPONENT: SeatId = SeatId(1);
const SPELL: &str = "10000000-0000-0000-0000-000000000001";
const CREATURE: &str = "10000000-0000-0000-0000-000000000002";
const MOUNTAIN: &str = "10000000-0000-0000-0000-000000000003";
const ABILITY_SUFFIX: &str = ":spell";
const REAL_UNSUMMON: &str = "837182db-1bf3-4a2c-bd01-1af9d9873561";
const REAL_ISLAND: &str = "b2c6aa39-2d2a-459c-a555-fb48ba993373";
const REAL_ISAMARU: &str = "cfb756dd-6fe1-430a-8f04-8b10cac62a86";
const REAL_BOLT: &str = "4457ed35-7c10-48c8-9776-456485fdf070";
const REAL_MOUNTAIN: &str = "a3fb7228-e76b-4e96-a40e-20b5fed75685";

fn fixture_definition(
    id: &str,
    card_type: CardType,
    targets: Vec<TargetRequirement>,
    instructions: Vec<Operation>,
) -> CardDefinition {
    let is_creature = card_type == CardType::Creature;
    let pin = "1".repeat(64);
    CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        snow: false,
        world: false,
        id: id.into(),
        name: if is_creature {
            "Fixture creature"
        } else {
            "Fixture spell"
        }
        .into(),
        card_types: vec![card_type],
        legendary: false,
        basic: false,
        token: false,
        subtypes: vec![],
        power: is_creature.then_some(2),
        toughness: is_creature.then_some(2),
        keywords: vec![],
        colors: vec![ManaColor::Red],
        color_identity: vec![ManaColor::Red],
        mana_cost: Some(ManaCost {
            generic: 0,
            colored: [0, 0, 0, 1, 0, 0],
        }),
        aura_enchant: None,
        abilities: vec![AbilityDefinition {
            id: format!("{id}{ABILITY_SUFFIX}"),
            kind: AbilityKind::Spell,
            targets,
            instructions,
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }],
        source: CardProvenance {
            oracle_source_hash: pin.clone(),
            rulings_source_hash: pin.clone(),
            card_program_fingerprint: pin,
            commander_legal: true,
        },
            saga_final_chapter: None,
    }
}

fn load_catalog(spell: CardDefinition, creature: CardDefinition) -> Result<Catalog, String> {
    fixture_catalog_with_tokens(vec![spell, creature], vec![]).map_err(|error| error.to_string())
}

fn fixture_card(definition: &str, owner: SeatId, controller: SeatId, zone: Zone) -> FixtureCard {
    FixtureCard {
        definition: definition.into(),
        owner,
        controller,
        zone,
        tapped: false,
        commander: false,
    }
}

fn fixture(cards: Vec<FixtureCard>) -> Fixture {
    Fixture {
        game_id: "fixture-effect-execution".into(),
        seed: 7,
        first_player: CASTER,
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
        cards,
    }
}

fn fixture_state(catalog: &Catalog, cards: Vec<FixtureCard>) -> State {
    State::from_fixture(catalog, fixture(cards)).unwrap()
}

fn begin_fixture_resolution(state: &mut State, targets: Vec<Target>) -> StackEntry {
    let id = state.objects_in(CASTER, Zone::Hand)[0];
    let source = state.card(id).unwrap().reference();
    let stack_source = state
        .move_object(source, Zone::Stack, Some(CASTER))
        .unwrap();
    StackEntry {
        id: StackId(1),
        note: None,
        public_announcement: None,
        paid_cost: None,
        previous_effect_result: None,
        action_announcement: None,
        counter_target_snapshot: None,
        is_copy: false,
        ward_payment: None,
        trigger_context: Default::default(),
        trigger_source_damage: None,
        triggered_modes: Vec::new(),
        triggered_target_groups: Vec::new(),
        triggered_damage_shares: Vec::new(),
        trigger_declaration: None,
        trigger_occurrence: None,
        object: StackObject {
            controller: CASTER,
            kind: StackKind::Spell,
            source: Some(stack_source),
            program: ProgramRef {
                card: SPELL.into(),
                ability: Some(format!("{SPELL}{ABILITY_SUFFIX}")),
            },
            targets,
        },
        instruction: 0,
        targets_checked: true,
        reflexive_body: Vec::new(),
        reflexive_paid_x: None,
    }
}

fn stack_fixture_for_published_hit(state:&mut State)->StackEntry {
    let order=scheduler::apnap_order(state);
    let events::TriggerProgress::Ready(triggers)=events::next_triggers(state,&order).unwrap()
    else {panic!("expected one committed-hit trigger");};
    let [observed]=triggers.as_slice() else {panic!("one committed-hit trigger");};
    StackEntry {
        id:StackId(1),note:None,public_announcement:None,paid_cost:None,previous_effect_result:None,
        action_announcement:None,counter_target_snapshot:None,is_copy:false,ward_payment:None,
        trigger_context:observed.context,trigger_source_damage:observed.source_damage,
        triggered_modes:vec![],triggered_target_groups:vec![],triggered_damage_shares:vec![],
        trigger_declaration:None,trigger_occurrence:Some(events::TriggerReceiptId {
            id:observed.id,cause:observed.cause,discovery:observed.discovery,
        }),
        object:StackObject {
            controller:observed.controller,kind:StackKind::TriggeredAbility,
            source:observed.source,program:ProgramRef {card:observed.card.clone(), ability:Some(observed.ability.clone())},
            targets:vec![],
        },instruction:0,targets_checked:true,reflexive_body:vec![],reflexive_paid_x:None,
    }
}

#[test]
fn committed_permanent_hit_returns_only_the_original_live_incarnation() {
    use crate::game::artifacts::{DamageDealtFilter,TriggerEvent,fixture_ability,fixture_catalog_v6};
    use crate::game::events::{DamageProposal,DamageProgress,DamageSource,DamageKeywords,SourceColors};
    let mut watcher=fixture_definition(SPELL,CardType::Enchantment,vec![],vec![]);
    watcher.abilities.push(fixture_ability(format!("{SPELL}:hit"),AbilityKind::Triggered {
        event:TriggerEvent::DamageDealtFiltered {
            filter:DamageDealtFilter::permanent_damage_to_controller(),batch:false,limit:None,intervening:None,
        },
    },vec![],vec![Operation::MoveEventCardToOwnerZone {
        destination:Zone::Hand,position:None,require_zone_change_counter:true,
    }]));
    let dealer=fixture_definition(CREATURE,CardType::Creature,vec![],vec![]);
    let catalog=fixture_catalog_v6(vec![watcher,dealer]).unwrap();
    let mut state=fixture_state(&catalog,vec![fixture_card(SPELL,CASTER,CASTER,Zone::Battlefield),
        fixture_card(CREATURE,OPPONENT,OPPONENT,Zone::Battlefield)]);
    let object=state.card(state.objects_in(OPPONENT,Zone::Battlefield)[0]).unwrap().reference();
    let DamageProgress::Complete(draft)=events::prepare_damage_with_catalog(&state,&catalog,vec![DamageProposal {
        source:DamageSource {object:Some(object),controller:OPPONENT,keywords:DamageKeywords::default(),
            colors:SourceColors::default(),protection_creature:Some(true)},
        target:DamageTarget::Player(CASTER),amount:1,combat:false,
    }]).unwrap() else {panic!("expected damage to commit");};
    events::commit_damage_with_catalog(&mut state,&catalog,draft).unwrap();
    let entry=stack_fixture_for_published_hit(&mut state);
    let mut reentered=state.clone();
    let discarded=reentered.move_object(object,Zone::Graveyard,None).unwrap();
    let replacement=reentered.move_object(discarded,Zone::Battlefield,Some(OPPONENT)).unwrap();
    effects::resolve_next_instruction(&mut reentered,&catalog,&entry).unwrap();
    assert!(reentered.object(replacement).is_ok());
    assert!(reentered.objects_in(OPPONENT,Zone::Hand).is_empty());
    let restored:StackEntry=serde_json::from_slice(&serde_json::to_vec(&entry).unwrap()).unwrap();
    let mut replay=state.clone();
    effects::resolve_next_instruction(&mut state,&catalog,&entry).unwrap();
    effects::resolve_next_instruction(&mut replay,&catalog,&restored).unwrap();
    assert_eq!(state.objects_in(OPPONENT,Zone::Hand).len(),1);
    assert_eq!(serde_json::to_vec(&state).unwrap(),serde_json::to_vec(&replay).unwrap());
}

#[test]
fn committed_self_combat_hit_acquires_only_the_damaged_players_current_artifacts() {
    use crate::game::artifacts::{DamageDealtFilter,TriggerEvent,fixture_ability,fixture_catalog_v6};
    use crate::game::artifacts::object_predicate::ControllerSeatBinding;
    use crate::game::events::{DamageProposal,DamageProgress,DamageSource,DamageKeywords,SourceColors};
    let mut dealer=fixture_definition(CREATURE,CardType::Creature,vec![],vec![]);
    dealer.abilities.push(fixture_ability(format!("{CREATURE}:hit"),AbilityKind::Triggered {
        event:TriggerEvent::DamageDealtFiltered {
            filter:DamageDealtFilter::self_combat_damage_to_player(),batch:false,limit:None,intervening:None,
        },
    },vec![],vec![Operation::GainControlSet {
        predicate:ObjectPredicate {zones:vec![Zone::Battlefield],types_all:vec![CardType::Artifact],
            controller_seat:Some(ControllerSeatBinding::ContextPlayer),..Default::default()},
        duration:layers::Duration::ZoneObject,untap:false,haste:false,untap_before_control:false,
    }]));
    let artifact=fixture_definition(MOUNTAIN,CardType::Artifact,vec![],vec![]);
    let catalog=fixture_catalog_v6(vec![dealer,artifact]).unwrap();
    let mut state=fixture_state(&catalog,vec![fixture_card(CREATURE,CASTER,CASTER,Zone::Battlefield),
        fixture_card(MOUNTAIN,OPPONENT,OPPONENT,Zone::Battlefield),
        fixture_card(CREATURE,OPPONENT,OPPONENT,Zone::Battlefield)]);
    let initial_opposing=state.objects_in(OPPONENT,Zone::Battlefield).to_vec();
    let object=state.card(state.objects_in(CASTER,Zone::Battlefield)[0]).unwrap().reference();
    let DamageProgress::Complete(draft)=events::prepare_damage_with_catalog(&state,&catalog,vec![DamageProposal {
        source:DamageSource {object:Some(object),controller:CASTER,keywords:DamageKeywords::default(),
            colors:SourceColors::default(),protection_creature:Some(true)},
        target:DamageTarget::Player(OPPONENT),amount:1,combat:true,
    }]).unwrap() else {panic!("expected combat hit");};
    events::commit_damage_with_catalog(&mut state,&catalog,draft).unwrap();
    let entry=stack_fixture_for_published_hit(&mut state);
    let mut forged=entry.clone();
    forged.trigger_occurrence.as_mut().unwrap().cause=events::EventId(0);
    let snapshot=serde_json::to_vec(&state).unwrap();
    assert!(effects::resolve_next_instruction(&mut state,&catalog,&forged).is_err());
    assert_eq!(serde_json::to_vec(&state).unwrap(),snapshot);
    effects::resolve_next_instruction(&mut state,&catalog,&entry).unwrap();
    for id in initial_opposing {
        let card=state.card(id).unwrap();
        assert_eq!(card.controller,if card.definition==MOUNTAIN {CASTER}else{OPPONENT});
    }
}

fn commit_fixture_combat_step(
    state:&mut State,catalog:&Catalog,active:SeatId,proposals:Vec<events::DamageProposal>,
)->events::EventId {
    use crate::game::combat::CombatEvent;
    events::enable_event_time(state).unwrap();
    state.scheduler.turn.active=active;
    state.scheduler.turn.number=1;
    state.scheduler.turn.step=scheduler::Step::CombatDamage;
    state.begin_player_turn(active).unwrap();
    events::emit(state,EventKind::Scheduler(SchedulerEvent::TurnBegan {active,number:1})).unwrap();
    let events::DamageProgress::Complete(draft)=events::prepare_damage_with_catalog(state,catalog,proposals).unwrap()
    else {panic!("fixture's combat needs no replacement choice");};
    let damage=events::commit_combat_damage(state,catalog,draft).unwrap();
    let terminal=events::emit(state,EventKind::Combat(CombatEvent::DamageCommitted {
        turn:1,step:1,first_strike:false,damage,
    })).unwrap();
    events::publish_combat_damage_observers(state,catalog,terminal).unwrap();
    terminal
}

#[test]
fn controlled_combat_hit_taps_that_players_lands_then_untaps_the_controllers() {
    use crate::game::artifacts::{TriggerEvent,fixture_ability,fixture_catalog_v6,fixture_forest};
    use crate::game::events::{Timing,Subscription,SourceRoster,Cardinality};
    let mut card=fixture_definition(SPELL,CardType::Enchantment,vec![],vec![]);
    card.abilities.push(fixture_ability(format!("{SPELL}:hit"),AbilityKind::Triggered {
        event:TriggerEvent::Subscription(Subscription {
            source:SourceRoster::Battlefield,cardinality:Cardinality::OneOrMore,
            timing:Timing::ControlledCombatDamageToPlayer{excluded_subtype:None,required_subtype:None},
            limit:None,intervening:None,
        }),
    },vec![],Operation::combat_hit_land_tap_body().into()));
    let bear=fixture_definition(CREATURE,CardType::Creature,vec![],vec![]);
    let catalog=fixture_catalog_v6(vec![card,bear,fixture_forest(MOUNTAIN)]).unwrap();
    let mut own_land=fixture_card(MOUNTAIN,CASTER,CASTER,Zone::Battlefield);
    own_land.tapped=true;
    let mut state=fixture_state(&catalog,vec![
        fixture_card(SPELL,CASTER,CASTER,Zone::Battlefield),
        fixture_card(CREATURE,CASTER,CASTER,Zone::Battlefield),
        fixture_card(CREATURE,CASTER,CASTER,Zone::Battlefield),
        own_land,fixture_card(MOUNTAIN,OPPONENT,OPPONENT,Zone::Battlefield),
    ]);
    let own_land=state.battlefield().find(|c|c.controller==CASTER&&c.definition==MOUNTAIN).unwrap().reference();
    let hit_land=state.battlefield().find(|c|c.controller==OPPONENT&&c.definition==MOUNTAIN).unwrap().reference();
    let hits=state.battlefield().filter(|c|c.definition==CREATURE).map(|c|
        events::DamageProposal {
            source:events::damage_source_for_object(&state,&catalog,c.reference()).unwrap().unwrap(),
            target:DamageTarget::Player(OPPONENT),amount:1,combat:true,
        }).collect();
    commit_fixture_combat_step(&mut state,&catalog,CASTER,hits);
    let mut entry=stack_fixture_for_published_hit(&mut state);
    assert!(!events::has_waiting_triggers(&state));
    let mut forged=entry.clone();
    let events::TriggerContext::CombatHits{event,..}=entry.trigger_context else {panic!("grouped hit");};
    forged.trigger_context=events::TriggerContext::CombatHits{event,recipient:CASTER};
    assert!(effects::resolve_next_instruction(&mut state,&catalog,&forged).is_err());
    effects::resolve_next_instruction(&mut state,&catalog,&entry).unwrap();
    assert!(state.object(hit_land).unwrap().tapped);
    assert!(state.object(own_land).unwrap().tapped);
    entry.instruction=1;
    effects::resolve_next_instruction(&mut state,&catalog,&entry).unwrap();
    assert!(state.object(hit_land).unwrap().tapped);
    assert!(!state.object(own_land).unwrap().tapped);
}

#[test]
fn receiving_combat_life_uses_one_committed_total_and_original_attacker() {
    use crate::game::artifacts::{TriggerEvent,fixture_ability,fixture_catalog_v6};
    use crate::game::events::{Timing,Subscription,SourceRoster,Cardinality};
    let mut defender=fixture_definition(SPELL,CardType::Creature,vec![],vec![]);
    defender.abilities.push(fixture_ability(format!("{SPELL}:hit"),AbilityKind::Triggered {
        event:TriggerEvent::Subscription(Subscription {
            source:SourceRoster::Battlefield,cardinality:Cardinality::OneOrMore,
            timing:Timing::SourceReceivesCombatDamage,limit:None,intervening:None,
        }),
    },vec![],vec![Operation::ReceivedCombatLife {controller_gains:true},
        Operation::ReceivedCombatLife {controller_gains:false}]));
    let bear=fixture_definition(CREATURE,CardType::Creature,vec![],vec![]);
    let catalog=fixture_catalog_v6(vec![defender,bear]).unwrap();
    let mut state=fixture_state(&catalog,vec![
        fixture_card(SPELL,CASTER,CASTER,Zone::Battlefield),
        fixture_card(CREATURE,OPPONENT,OPPONENT,Zone::Battlefield),
        fixture_card(CREATURE,OPPONENT,OPPONENT,Zone::Battlefield),
    ]);
    let subject=state.battlefield().find(|c|c.definition==SPELL).unwrap().reference();
    let hits=state.battlefield().filter(|c|c.definition==CREATURE).enumerate().map(|(i,c)|
        events::DamageProposal {
            source:events::damage_source_for_object(&state,&catalog,c.reference()).unwrap().unwrap(),
            target:DamageTarget::Object(subject),amount:(i as u32)+2,combat:true,
        }).collect();
    commit_fixture_combat_step(&mut state,&catalog,OPPONENT,hits);
    let mut entry=stack_fixture_for_published_hit(&mut state);
    assert!(!events::has_waiting_triggers(&state));
    state.move_object(subject,Zone::Graveyard,None).unwrap();
    effects::resolve_next_instruction(&mut state,&catalog,&entry).unwrap();
    assert_eq!(state.player(CASTER).unwrap().life,45);
    assert_eq!(state.player(OPPONENT).unwrap().life,40);
    entry.instruction=1;
    effects::resolve_next_instruction(&mut state,&catalog,&entry).unwrap();
    assert_eq!(state.player(OPPONENT).unwrap().life,35);
}

#[test]
fn commander_hit_repeats_from_the_dealer_to_each_other_opponent() {
    use crate::game::artifacts::{DamageDealtFilter,TriggerEvent,fixture_ability,fixture_catalog_v6};
    let third=SeatId(2);
    let mut watcher=fixture_definition(SPELL,CardType::Enchantment,vec![],vec![]);
    watcher.abilities.push(fixture_ability(format!("{SPELL}:hit"),AbilityKind::Triggered {
        event:TriggerEvent::DamageDealtFiltered {
            filter:DamageDealtFilter::controlled_commander_hits_opponent(),batch:false,limit:None,intervening:None,
        },
    },vec![],vec![Operation::RepeatCombatDamageToOtherOpponents]));
    let mut leader=fixture_definition(CREATURE,CardType::Creature,vec![],vec![]);
    leader.legendary=true;
    let catalog=fixture_catalog_v6(vec![watcher,leader]).unwrap();
    let mut commander=fixture_card(CREATURE,CASTER,CASTER,Zone::Battlefield);
    commander.commander=true;
    let mut start=fixture(vec![fixture_card(SPELL,CASTER,CASTER,Zone::Battlefield),
        commander,fixture_card(CREATURE,CASTER,CASTER,Zone::Battlefield)]);
    start.players.push(FixturePlayer{label:"C".into(),life:40});
    let mut state=State::from_fixture(&catalog,start).unwrap();
    let creature=|state:&State,is_commander|state.battlefield().find_map(|card| {
        if card.definition!=CREATURE {return None;}
        let facts=events::damage_source_for_object(state,&catalog,card.reference()).unwrap().unwrap();
        (facts.keywords.commander.is_some()==is_commander).then_some(facts)
    }).unwrap();
    let attack=|state:&mut State, is_commander|{
        let source=creature(state,is_commander);
        let events::DamageProgress::Complete(draft)=events::prepare_damage_with_catalog(state,&catalog,vec![
            events::DamageProposal {source,target:DamageTarget::Player(OPPONENT),amount:2,combat:true},
        ]).unwrap() else {panic!("unanswered combat");};
        events::commit_damage_with_catalog(state,&catalog,draft).unwrap();
    };
    attack(&mut state,false);
    assert!(!events::has_waiting_triggers(&state));
    attack(&mut state,true);
    let entry=stack_fixture_for_published_hit(&mut state);
    let dealer=creature(&state,true).object.unwrap();
    state.scheduler.stack.push(entry.clone());
    layers::add_until_end_of_turn(&mut state,&catalog,dealer,Modifier {
        keywords:vec![Keyword::Lifelink],..Default::default()
    }).unwrap();
    let move_out=events::ZoneProposal::for_object(&state,dealer,Zone::Graveyard,None).unwrap();
    let events::ZoneProgress::Complete(draft)=events::prepare_zone_change(&state,&catalog,vec![move_out]).unwrap()
    else {panic!("fixture commander departure has no move replacement");};
    events::commit_zone_change_with_demands(&mut state,&catalog,draft,std::collections::BTreeMap::new()).unwrap();
    effects::resolve_next_instruction(&mut state,&catalog,&entry).unwrap();
    assert_eq!(state.player(OPPONENT).unwrap().life,36);
    assert_eq!(state.player(third).unwrap().life,38);
    assert_eq!(state.player(CASTER).unwrap().life,42);
    assert!(events::journal(&state).iter().any(|row|matches!(row.kind,
        EventKind::Damage{source,target:DamageTarget::Player(seat),dealt:2,combat:false,..}
        if seat==third && source.object==Some(dealer) && source.keywords.lifelink
    )));
}

#[test]
fn player_draw_and_loss_skip_after_response_without_losing_the_creature_clause() {
    use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId};
    use crate::game::artifacts::fixture_catalog_v6;
    use crate::game::artifacts::instruction::CreatureClauseAction;
    use crate::game::artifacts::quantity::AmountExpr;
    use crate::game::artifacts::recipient::{CompanionGain, LifeBatch, RecipientRef};

    let mut spell = fixture_definition(SPELL, CardType::Sorcery, vec![], vec![
        Operation::DrawFor { amount: 2, recipient: RecipientRef::AnnouncedTarget { slot: 0 } },
        Operation::LifeBatch { batch: LifeBatch {
            amount: AmountExpr::Fixed(2), losers: RecipientRef::AnnouncedTarget { slot: 0 },
            gain: CompanionGain::None,
        }},
        Operation::ApplyCreatureClause { group: 1, action: CreatureClauseAction::PlacePlusOneCounters { amount: 1 } },
    ]);
    spell.abilities[0].target_groups = vec![
        TargetGroup::new(TargetGroupId(0), TargetRequirement::Player, TargetCount::Fixed(1)),
        TargetGroup::new(TargetGroupId(1), TargetRequirement::Creature, TargetCount::up_to(1)),
    ];
    let mut malformed = spell.clone();
    malformed.abilities[0].target_groups[0].count = TargetCount::up_to(1);
    assert!(fixture_catalog_v6(vec![malformed]).is_err());
    let creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
    for protected in [false, true] {
        let mut state = fixture_state(&catalog, vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield),
            fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Library),
            fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Library),
        ]);
        let target = state.battlefield().next().unwrap().reference();
        let mut entry = begin_fixture_resolution(&mut state, vec![
            Target::Player { seat: OPPONENT }, Target::Object { object: target },
        ]);
        entry.triggered_target_groups = [0, 1].map(|id| DeclaredTargetGroup {
            group: TargetGroupId(id), count: 1, controllers: vec![],
        }).to_vec();
        state.player_mut(OPPONENT).unwrap().hexproof_until_end_of_turn = protected;
        assert!(effects::validate_resolution_targets(&state, &catalog, &entry).unwrap());
        for index in 0..3 {
            entry.instruction = index;
            let result = effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
            assert!(matches!(result, EffectProgress::Complete(_)));
        }
        assert_eq!(state.player(OPPONENT).unwrap().life, if protected { 40 } else { 38 });
        assert_eq!(state.objects_in(OPPONENT, Zone::Hand).len(), if protected { 0 } else { 2 });
        assert_eq!(state.object(target).unwrap().counters.get("+1/+1"), Some(&1));
    }
}

#[test]
fn counters_use_the_paid_x_when_the_spell_tax_group_is_empty() {
    use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetGroup, TargetGroupId};
    use crate::game::artifacts::cost::{CostDeclaration, CostSpec, PaidCostReceipt};
    use crate::game::artifacts::fixture_catalog_v6;
    use crate::game::artifacts::quantity::{
        AmountExpr, BoundAmountRef, EffectiveStat, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
    };
    let mut spell = fixture_definition(SPELL, CardType::Instant, vec![], vec![
        Operation::AddCountersAmount {
            target: 0, kind: CounterKind::PlusOnePlusOne, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
        },
        Operation::CounterUnlessPaidAmount {
            target: 1, result: None, amount: AmountExpr::PublicQuery {
                read: ObjectRead::Current, quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield, reduction: QueryReduction::Maximum(EffectiveStat::Power),
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                        controller: crate::game::artifacts::ControllerRelation::ContextController,
                        ..Default::default()
                    },
                }
            },
        }
    ]);
    spell.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });
    spell.abilities[0].target_groups = TargetGroup::creature_and_optional_counter_spell().to_vec();
    let mut wrong = spell.clone();
    wrong.abilities[0].target_groups[1].requirement = TargetRequirement::Player;
    assert!(fixture_catalog_v6(vec![wrong]).is_err());
    let creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
    let mut state = fixture_state(&catalog, vec![
        fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
        fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield),
    ]);
    let announced_source = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
    let object = state.battlefield().next().unwrap().reference();
    let mut entry = begin_fixture_resolution(&mut state, vec![Target::Object { object }]);
    entry.paid_cost = Some(PaidCostReceipt {
        payer: CASTER, announced_source, ability: format!("{SPELL}{ABILITY_SUFFIX}"),
        declaration: CostDeclaration {
            announced_x: Some(3),
            target_groups: [1, 0].into_iter().enumerate().map(|(id, count)| DeclaredTargetGroup {
                group: TargetGroupId(id as u16), count, controllers: vec![],
            }).collect(),
            ..Default::default()
        },
        mana_spent: [0, 0, 0, 1, 0, 3], spent_sources: vec![], default_destination: None,
        intrinsic_counter_prohibition: false, objects: vec![], source_damage: None,
        source_payment: None, counter: None, activation_price: None, granted_play: None,
    });
    assert!(matches!(effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)));
    entry.instruction = 1;
    let mut forged = entry.clone();
    forged.paid_cost.as_mut().unwrap().declaration.target_groups[1].count = 1;
    assert!(effects::resolve_next_instruction(&mut state, &catalog, &forged).is_err());
    assert!(matches!(effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Skipped)));
    assert_eq!(state.object(object).unwrap().counters.get("+1/+1"), Some(&3));
}

#[test]
fn scaled_counter_roles_keep_their_amounts_when_one_target_leaves() {
    use crate::game::artifacts::action_targets::{DeclaredTargetGroup, TargetGroup, TargetGroupId};
    use crate::game::artifacts::fixture_catalog_v6;

    let mut spell = fixture_definition(SPELL, CardType::Sorcery, vec![],
        vec![Operation::PlaceScaledCountersOnThreeCreatures]);
    spell.abilities[0].target_groups = TargetGroup::three_distinct_creature_roles().to_vec();
    let mut malformed = spell.clone();
    malformed.abilities[0].target_groups[2].globally_distinct = false;
    assert!(fixture_catalog_v6(vec![malformed]).is_err());
    let creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
    let mut state = fixture_state(&catalog, vec![
        fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
        fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield),
        fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield),
        fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Battlefield),
    ]);
    let chosen: Vec<_> = state.battlefield().map(|object| object.reference()).collect();
    let mut entry = begin_fixture_resolution(&mut state,
        chosen.iter().copied().map(|object| Target::Object { object }).collect());
    entry.triggered_target_groups = [0, 1, 2].map(|id| DeclaredTargetGroup {
        group: TargetGroupId(id), count: 1, controllers: vec![],
    }).to_vec();
    state.move_object(chosen[1], Zone::Hand, None).unwrap();
    let mut forged = entry.clone();
    forged.object.targets[1] = entry.object.targets[0];
    assert!(effects::resolve_next_instruction(&mut state, &catalog, &forged).is_err());
    assert!(matches!(effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)));
    assert_eq!(state.object(chosen[0]).unwrap().counters.get("+1/+1"), Some(&1));
    assert_eq!(state.object(chosen[2]).unwrap().counters.get("+1/+1"), Some(&3));
}

#[test]
fn effect_moves_a_controlled_creature_to_its_owners_hand_and_invalidates_the_old_target() {
    let spell = fixture_definition(
        SPELL,
        CardType::Instant,
        vec![TargetRequirement::Creature],
        vec![Operation::ReturnToHand { target: 0 }],
    );
    let creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    let catalog = load_catalog(spell, creature).unwrap();
    let mut state = fixture_state(
        &catalog,
        vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, OPPONENT, CASTER, Zone::Battlefield),
        ],
    );
    let id = state.objects_in(CASTER, Zone::Battlefield)[0];
    let target = state.card(id).unwrap().reference();
    let entry = begin_fixture_resolution(&mut state, vec![Target::Object { object: target }]);

    assert!(effects::validate_resolution_targets(&state, &catalog, &entry).unwrap());
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    let returned = state.card(id).unwrap();
    assert_eq!(returned.zone, Zone::Hand);
    assert_eq!(returned.owner, OPPONENT);
    assert_eq!(returned.controller, OPPONENT);
    assert_ne!(returned.reference(), target);
    assert!(state.objects_in(OPPONENT, Zone::Hand).contains(&id));
    assert!(matches!(
        events::journal(&state).last().map(|event| &event.kind),
        Some(EventKind::ZoneChanged { .. })
    ));

    state
        .move_object(returned.reference(), Zone::Battlefield, Some(CASTER))
        .unwrap();
    let before = serde_json::to_value(state.snapshot(catalog.fingerprint())).unwrap();
    assert!(!effects::validate_resolution_targets(&state, &catalog, &entry).unwrap());
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Skipped)
    ));
    assert_eq!(
        serde_json::to_value(state.snapshot(catalog.fingerprint())).unwrap(),
        before
    );
}

#[test]
fn live_draw_limit_counts_successes_without_attempting_to_draw_from_empty_library() {
    use crate::game::artifacts::{EntryRule, fixture_ability, fixture_catalog_v6};
    use crate::game::effects::stateful_tests::{cast, pass_round};
    for (opponents_only, controller, expected) in [
        (false, CASTER, 1),
        (true, OPPONENT, 1),
        (true, CASTER, 2),
    ] {
        let mut spell = fixture_definition(SPELL, CardType::Sorcery, vec![], vec![Operation::Draw { amount: 2 }]);
        spell.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        let mut source = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
        source.abilities.push(fixture_ability(
            format!("{CREATURE}:draw-limit"),
            AbilityKind::Entry { rule: EntryRule::DrawLimit { opponents_only } },
            vec![], vec![],
        ));
        let catalog = Arc::new(fixture_catalog_v6(vec![spell, source]).unwrap());
        let mut cards = vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, controller, controller, Zone::Battlefield),
        ];
        cards.extend((0..expected).map(|_| fixture_card(CREATURE, CASTER, CASTER, Zone::Library)));
        let mut game = Game::from_checked_fixture(catalog.clone(), fixture(cards)).unwrap();
        let spell = game.state.card(game.state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        cast(&mut game, CASTER, spell, None);
        pass_round(&mut game);
        let game = Game::restore(catalog, game.snapshot()).unwrap();
        assert_eq!(game.state.objects_in(CASTER, Zone::Hand).len(), expected);
        assert!(!game.state.player(CASTER).unwrap().attempted_empty_draw);
        assert_eq!(events::journal(&game.state).iter().filter(|row| matches!(row.kind,
            EventKind::CardDrawn { seat: CASTER, .. }
        )).count(), expected);
    }
}

#[test]
fn hand_discard_graveyard_exile_accepts_zero_or_cards_from_different_graveyards() {
    use crate::game::artifacts::{ActivationAccess, fixture_ability, fixture_catalog_v6};
    use crate::game::artifacts::action_targets::TargetGroup;
    use crate::game::effects::stateful_tests::{command, pass_round, rejected};

    let mut creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    let mut ability = fixture_ability(
        format!("{CREATURE}:ability:ab1"),
        AbilityKind::Activated { activation: ActivationSpec {
            access: ActivationAccess::HandOwner, timing: ActivationTiming::Priority,
            cost: ActivationCost { mana:ManaCost { generic:0, colored:[0;6] }, tap_source:false,
                untap_source:false, sacrifice_source:false, exile_source:false, discard_source:true,
                life_payment:0, energy_payment:0, loyalty_delta:None, crew_power:None,
                selected_cost:None, station:None },
            result: ActivationResult::Stack, spend_restriction:None, requirements:Default::default(),
        }},
        vec![], vec![Operation::ExileTargets { targets:vec![0,1] }],
    );
    ability.target_groups = vec![TargetGroup::discard_source_graveyard_exile()];
    creature.abilities.push(ability);
    let filler = fixture_definition(SPELL, CardType::Creature, vec![], vec![]);
    let catalog = Arc::new(fixture_catalog_v6(vec![creature, filler]).unwrap());
    for select in [false, true] {
        let mut game = Game::from_checked_fixture(catalog.clone(), fixture(vec![
            fixture_card(CREATURE, CASTER, CASTER, Zone::Hand),
            fixture_card(SPELL, CASTER, CASTER, Zone::Graveyard),
            fixture_card(SPELL, OPPONENT, OPPONENT, Zone::Graveyard),
            fixture_card(SPELL, OPPONENT, OPPONENT, Zone::Graveyard),
        ])).unwrap();
        let hand = game.state.card(game.state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let decision = game.observe(Viewer::Seat(CASTER)).unwrap().decision.unwrap();
        let is_source = |action: &Action| matches!(action, Action::Activate { source, .. } if *source == hand);
        let offer = decision.offers.iter().find(|offer| is_source(&offer.action)).unwrap();
        let slot = offer.choices.iter().find(|slot| slot.options.iter().any(|choice| {
            matches!(choice, ChoiceValue::Target { target: Target::Object { .. } })
        })).unwrap();
        assert_eq!((slot.min,slot.max), (0,2));
        let cards:Vec<_> = [CASTER,OPPONENT].into_iter().map(|seat|
            game.state.card(game.state.objects_in(seat, Zone::Graveyard)[0]).unwrap().reference()
        ).collect();
        let values = |selected: &[ObjectRef]| ChoiceInput {
            slot:slot.id.clone(),
            values:selected.iter().map(|&object| ChoiceValue::Target { target:Target::Object { object } }).collect(),
        };
        let extra = game.state.card(game.state.objects_in(OPPONENT, Zone::Graveyard)[1]).unwrap().reference();
        let bad = command(&game, CASTER, is_source, Selection {
            choices:vec![values(&[cards[0], cards[1], extra])],
        });
        assert_eq!(rejected(&mut game, &bad).code, ErrorCode::InvalidSelection);
        let choices = if select { vec![values(&cards)] } else { vec![] };
        let action = command(&game, CASTER, is_source, Selection { choices });
        game.submit(&action).unwrap();
        assert_eq!(game.state.card(hand.id).unwrap().zone, Zone::Graveyard);
        let mut reopened = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        pass_round(&mut reopened);
        let expected = if select { Zone::Exile } else { Zone::Graveyard };
        assert!(cards.iter().all(|object| reopened.state.card(object.id).unwrap().zone == expected));
        assert_eq!(reopened.state.card(extra.id).unwrap().zone, Zone::Graveyard);
    }
}

#[test]
fn targeted_x_draw_uses_the_paid_declaration_and_only_the_announced_player() {
    use crate::game::artifacts::cost::{CostDeclaration, CostSpec, PaidCostReceipt};
    use crate::game::artifacts::fixture_catalog_v6;
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};

    let mut spell = fixture_definition(
        SPELL,
        CardType::Sorcery,
        vec![TargetRequirement::Player],
        vec![Operation::DrawForAmount {
            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            target: 0,
        }],
    );
    assert!(fixture_catalog_v6(vec![spell.clone()]).is_err());
    spell.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });
    let mut invalid = spell.clone();
    invalid.abilities[0].targets[0] = TargetRequirement::Creature;
    assert!(fixture_catalog_v6(vec![invalid]).is_err());
    let creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
    for x in [0, 2] {
        let mut state = fixture_state(&catalog, vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Library),
            fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Library),
        ]);
        let announced_source = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let mut entry = begin_fixture_resolution(&mut state, vec![Target::Player { seat: OPPONENT }]);
        assert!(effects::resolve_next_instruction(&mut state, &catalog, &entry).is_err());
        assert!(state.objects_in(OPPONENT, Zone::Hand).is_empty());
        entry.paid_cost = Some(PaidCostReceipt {
            payer: CASTER,
            announced_source,
            ability: format!("{SPELL}{ABILITY_SUFFIX}"),
            declaration: CostDeclaration { announced_x: Some(x), ..Default::default() },
            mana_spent: [0, 0, 0, 1, 0, x],
            spent_sources: vec![],
            default_destination: None,
            intrinsic_counter_prohibition: false,
            objects: vec![],
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        });
        assert!(matches!(
            effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(_)
        ));
        assert_eq!(state.objects_in(OPPONENT, Zone::Hand).len(), x as usize);
        assert!(state.objects_in(CASTER, Zone::Hand).is_empty());
        assert_eq!(events::journal(&state).iter().filter(|event|
            matches!(event.kind, EventKind::CardDrawn { seat: OPPONENT, .. })).count(), x as usize);
    }
}

#[test]
fn public_graveyard_exile_reads_the_committed_creature_or_noncreature() {
    use crate::game::artifacts::fixture_catalog_v6;
    use crate::game::artifacts::instruction_path::EffectCondition;

    let spell = fixture_definition(
        SPELL, CardType::Instant,
        vec![TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard], ..Default::default()
        }}],
        vec![Operation::Sequence { body: vec![
            Operation::Exile { target: 0 },
            Operation::Conditional {
                condition: EffectCondition::PriorZoneCardType {
                    slot: 0, origin: Zone::Graveyard, card_type: CardType::Creature,
                },
                then_body: vec![Operation::GainLife { amount: 3 }],
                else_body: vec![Operation::Draw { amount: 1 }],
            },
        ]}],
    );
    let mut wrong = spell.clone();
    wrong.abilities[0].targets[0] = TargetRequirement::Creature;
    assert!(fixture_catalog_v6(vec![wrong]).is_err());
    let catalog = fixture_catalog_v6(vec![
        spell,
        fixture_definition(CREATURE, CardType::Creature, vec![], vec![]),
        fixture_definition(MOUNTAIN, CardType::Artifact, vec![], vec![]),
    ]).unwrap();
    for (definition, creature) in [(CREATURE, true), (MOUNTAIN, false)] {
        let mut state = fixture_state(&catalog, vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(definition, OPPONENT, OPPONENT, Zone::Graveyard),
            fixture_card(CREATURE, CASTER, CASTER, Zone::Library),
        ]);
        let id = state.objects_in(OPPONENT, Zone::Graveyard)[0];
        let object = state.card(id).unwrap().reference();
        let entry = begin_fixture_resolution(&mut state, vec![Target::Object { object }]);
        let before = state.player(CASTER).unwrap().life;
        assert!(effects::validate_resolution_targets(&state, &catalog, &entry).unwrap());
        assert!(matches!(effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)));
        assert!(state.objects_in(OPPONENT, Zone::Exile).contains(&id));
        assert_eq!(state.player(CASTER).unwrap().life, before + if creature { 3 } else { 0 });
        assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), usize::from(!creature));
    }
}

#[test]
fn counterspell_permanent_clause_rejects_an_independently_illegal_permanent() {
    use crate::game::artifacts::fixture_catalog_v6;
    use crate::game::artifacts::instruction::CounterTargetDestination;

    for protected in [false, true] {
        let spell = fixture_definition(
            SPELL, CardType::Instant,
            vec![TargetRequirement::StackSpell { exclude_self: true, predicate: None }, TargetRequirement::Creature],
            vec![
                Operation::CounterStackTarget { target: 0, destination: CounterTargetDestination::Graveyard },
                Operation::ReturnToHand { target: 1 },
            ],
        );
        let mut creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
        if protected {
            creature.keywords.push(Keyword::Hexproof);
        }
        let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
        let mut state = fixture_state(&catalog, vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Battlefield),
        ]);
        let object = state.battlefield().next().unwrap().reference();
        let mut entry = begin_fixture_resolution(&mut state, vec![
            Target::Stack { stack: StackId(7) }, Target::Object { object },
        ]);
        entry.instruction = 1;
        assert!(matches!(
            (protected, effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap()),
            (false, EffectProgress::Complete(InstructionOutcome::Applied))
                | (true, EffectProgress::Complete(InstructionOutcome::Skipped))
        ));
        assert_eq!(state.objects_in(OPPONENT, Zone::Hand).contains(&object.id), !protected);
    }
}

#[test]
fn announced_x_damage_and_draw_keep_separate_targets_after_response() {
    use crate::game::artifacts::cost::{CostDeclaration, CostSpec, PaidCostReceipt};
    use crate::game::artifacts::fixture_catalog_v6;
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};

    let x = AmountExpr::Captured(BoundAmountRef::AnnouncedX);
    let mut spell = fixture_definition(
        SPELL,
        CardType::Instant,
        vec![TargetRequirement::AnyTarget, TargetRequirement::Player],
        vec![
            Operation::DamageAmount { amount: x.clone(), target: 0 },
            Operation::DrawForAmount { amount: x, target: 1 },
        ],
    );
    assert!(fixture_catalog_v6(vec![spell.clone()]).is_err());
    spell.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });
    let mut wrong = spell.clone();
    wrong.abilities[0].targets[1] = TargetRequirement::Creature;
    assert!(fixture_catalog_v6(vec![wrong]).is_err());
    let creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();

    for depart in [false, true] {
        let mut state = fixture_state(&catalog, vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield),
            fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Library),
            fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Library),
        ]);
        let announced_source = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let object = state.battlefield().next().unwrap().reference();
        let mut entry = begin_fixture_resolution(&mut state, vec![
            Target::Object { object }, Target::Player { seat: OPPONENT },
        ]);
        entry.paid_cost = Some(PaidCostReceipt {
            payer: CASTER,
            announced_source,
            ability: format!("{SPELL}{ABILITY_SUFFIX}"),
            declaration: CostDeclaration { announced_x: Some(2), ..Default::default() },
            mana_spent: [0, 0, 0, 1, 0, 2],
            spent_sources: vec![],
            default_destination: None,
            intrinsic_counter_prohibition: false,
            objects: vec![],
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        });
        if depart {
            state.move_object(object, Zone::Hand, None).unwrap();
        }
        assert!(effects::validate_resolution_targets(&state, &catalog, &entry).unwrap());
        let life = state.player(OPPONENT).unwrap().life;
        assert!(matches!(
            (depart, effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap()),
            (false, EffectProgress::Complete(InstructionOutcome::Applied))
                | (true, EffectProgress::Complete(InstructionOutcome::Skipped))
        ));
        if !depart {
            assert_eq!(state.object(object).unwrap().marked_damage, 2);
        }
        entry.instruction += 1;
        assert!(matches!(
            effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.objects_in(OPPONENT, Zone::Hand).len(), 2);
        assert_eq!(state.player(OPPONENT).unwrap().life, life);
    }
}

#[test]
fn returned_creature_controller_draw_is_not_redirected_to_its_owner() {
    use crate::game::artifacts::{RecipientRef, fixture_catalog_v6};
    let mut spell = fixture_definition(SPELL, CardType::Instant, vec![TargetRequirement::Creature],
        vec![Operation::ReturnToHand { target: 0 },
             Operation::DrawFor { amount: 1, recipient: RecipientRef::TargetController { slot: 0 } }]);
    let creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    let catalog = fixture_catalog_v6(vec![spell.clone(), creature]).unwrap();
    spell.abilities[0].instructions.swap(0, 1);
    assert!(fixture_catalog_v6(vec![spell]).is_err());
    let mut state = fixture_state(&catalog, vec![
        fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
        fixture_card(CREATURE, CASTER, OPPONENT, Zone::Battlefield),
        fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Library),
    ]);
    let object = state.battlefield().next().unwrap().reference();
    let mut entry = begin_fixture_resolution(&mut state, vec![Target::Object { object }]);
    effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
    assert!(state.object(object).is_err());
    entry.instruction += 1;
    effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
    assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), 1);
    assert_eq!(state.objects_in(OPPONENT, Zone::Hand).len(), 1);
    assert!(!state.player(CASTER).unwrap().attempted_empty_draw);
}

#[test]
fn ordered_fixed_draw_and_gain_life_commit_only_the_selected_instruction() {
    let spell = fixture_definition(
        SPELL,
        CardType::Sorcery,
        vec![],
        vec![
            Operation::Draw { amount: 2 },
            Operation::GainLife { amount: 3 },
        ],
    );
    let creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    let catalog = load_catalog(spell, creature).unwrap();
    let mut state = fixture_state(
        &catalog,
        vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, CASTER, CASTER, Zone::Library),
        ],
    );
    let mut entry = begin_fixture_resolution(&mut state, vec![]);

    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    assert_eq!(state.player(CASTER).unwrap().life, 40);
    assert!(state.player(CASTER).unwrap().attempted_empty_draw);
    assert_eq!(state.objects_in(CASTER, Zone::Hand).len(), 1);
    let draw = events::journal(&state).last().unwrap();
    assert!(matches!(
        draw.kind,
        EventKind::CardDrawn { seat: CASTER, .. }
    ));

    entry.instruction += 1;
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    assert_eq!(state.player(CASTER).unwrap().life, 43);
    assert_eq!(state.player(OPPONENT).unwrap().life, 40);

    entry.instruction += 1;
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Exhausted)
    ));
}

#[test]
fn resolved_counter_placement_discovers_one_trigger_for_the_placing_controller() {
    use crate::game::artifacts::{TriggerEvent, fixture_ability, fixture_catalog_v6};
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing};

    let spell = fixture_definition(
        SPELL,
        CardType::Sorcery,
        vec![TargetRequirement::Creature],
        vec![Operation::AddCounters { target: 0, kind: CounterKind::PlusOnePlusOne, count: 2 }],
    );
    let mut host = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    host.abilities.push(fixture_ability(
        format!("{CREATURE}:trigger"),
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::CounterPlaced {
                    subject: SubjectRelation::Source,
                    predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                    counter: Some("+1/+1".into()),
                    per_counter: false,
                    threshold: None,
                    actor_controller: true,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        },
        vec![],
        vec![Operation::Draw { amount: 1 }],
    ));
    let catalog = fixture_catalog_v6(vec![spell, host]).unwrap();
    for owner in [CASTER, OPPONENT] {
        let mut state = fixture_state(&catalog, vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, owner, owner, Zone::Battlefield),
        ]);
        let object = state.battlefield().next().unwrap().reference();
        let entry = begin_fixture_resolution(&mut state, vec![Target::Object { object }]);
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        let waiting = events::waiting_triggers_for_source(&state, object);
        assert_eq!(waiting.len(), usize::from(owner == CASTER));
        assert!(events::journal(&state).iter().any(|row| matches!(
            row.kind,
            EventKind::CounterPlaced { subject, actor: Some(CASTER), amount: 2, .. }
                if subject == object
        )));
    }
}

#[test]
fn counters_destroy_and_exile_use_distinct_rules_on_the_same_target() {
    let spell = fixture_definition(
        SPELL,
        CardType::Instant,
        vec![TargetRequirement::Creature],
        vec![
            Operation::AddCounters {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            },
            Operation::Destroy { target: 0 },
            Operation::Exile { target: 0 },
        ],
    );
    let mut creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    creature.keywords.push(Keyword::Indestructible);
    creature.legendary = true;
    let catalog = load_catalog(spell, creature).unwrap();
    let mut commander = fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Battlefield);
    commander.commander = true;
    let mut state = fixture_state(
        &catalog,
        vec![fixture_card(SPELL, CASTER, CASTER, Zone::Hand), commander],
    );
    let id = state.objects_in(OPPONENT, Zone::Battlefield)[0];
    let target = state.card(id).unwrap().reference();
    let mut entry = begin_fixture_resolution(&mut state, vec![Target::Object { object: target }]);

    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    assert_eq!(
        state.object(target).unwrap().counters.get("+1/+1"),
        Some(&1)
    );
    assert!(
        matches!(events::journal(&state).last().unwrap().kind, EventKind::CounterPlaced { subject, amount: 1, .. } if subject == target)
    );

    entry.instruction += 1;
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Skipped)
    ));
    assert_eq!(state.object(target).unwrap().zone, Zone::Battlefield);

    entry.instruction += 1;
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    let exiled = state.card(id).unwrap();
    assert_eq!(exiled.zone, Zone::Exile);
    assert!(exiled.commander_zone_pending);
    assert!(exiled.counters.is_empty());
    assert_ne!(exiled.reference(), target);
}

#[test]
fn malformed_effect_operands_fail_catalog_admission() {
    let bad_target = fixture_definition(
        SPELL,
        CardType::Instant,
        vec![TargetRequirement::Creature],
        vec![Operation::AddCounters {
            target: 1,
            kind: CounterKind::PlusOnePlusOne,
            count: 1,
        }],
    );
    let oversized = fixture_definition(
        SPELL,
        CardType::Instant,
        vec![],
        vec![Operation::GainLife { amount: u32::MAX }],
    );
    let empty_modifier = fixture_definition(
        SPELL,
        CardType::Instant,
        vec![TargetRequirement::Creature],
        vec![Operation::ModifyTarget {
            target: 0,
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 0,
                toughness: 0,
                keywords: vec![],
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
            condition: None,
        }],
    );
    let non_token_definition = fixture_definition(
        SPELL,
        CardType::Instant,
        vec![],
        vec![Operation::CreateToken {
            token: CREATURE.into(),
            count: 1,
            recipient: None,
            tapped: false,
            attacking: false,
            cleanup: None,
        }],
    );
    let mut creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    creature.keywords.push(Keyword::Indestructible);
    assert!(
        load_catalog(bad_target, creature.clone())
            .unwrap_err()
            .contains("missing target slot")
    );
    assert!(
        load_catalog(oversized, creature.clone())
            .unwrap_err()
            .contains("signed life range")
    );
    assert!(
        load_catalog(empty_modifier, creature.clone())
            .unwrap_err()
            .contains("invalid temporary target modifier")
    );
    assert!(
        load_catalog(non_token_definition, creature)
            .unwrap_err()
            .contains("exact derivative closure missing")
    );
}

fn choose_replacement(id: &str) -> Selection {
    Selection {
        choices: vec![ChoiceInput {
            slot: "replacement".into(),
            values: vec![ChoiceValue::Option { id: id.into() }],
        }],
    }
}

fn issue_command(
    game: &Game,
    pilot: SeatId,
    matches_action: impl Fn(&Action) -> bool,
    selection: Selection,
) -> Command {
    let decision = game.observe(Viewer::Seat(pilot)).unwrap().decision.unwrap();
    let offer = decision
        .offers
        .iter()
        .find(|offer| matches_action(&offer.action))
        .unwrap();
    Command {
        pilot,
        expected_revision: decision.revision,
        decision_id: decision.id,
        offer_id: offer.id,
        selection,
    }
}

#[test]
fn competing_damage_replacements_resume_twice_and_only_commit_the_completed_proposal() {
    let mut bolt = fixture_definition(
        SPELL,
        CardType::Instant,
        vec![TargetRequirement::AnyTarget],
        vec![Operation::Damage {
            amount: 3,
            target: 0,
        }],
    );
    bolt.name = "Lightning Bolt".into();
    let mut mountain = fixture_definition(MOUNTAIN, CardType::Land, vec![], vec![]);
    mountain.name = "Mountain".into();
    mountain.basic = true;
    mountain.subtypes = vec!["Mountain".into()];
    mountain.mana_cost = None;
    mountain.colors.clear();
    mountain.subtypes = vec!["mountain".into()];
    mountain.abilities[0].kind = AbilityKind::Activated {
        activation: ActivationSpec {
            access: Default::default(),
            spend_restriction: None,
            requirements: Default::default(),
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
            result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 1, 0, 0])),
        },
    };

    let catalog = Arc::new(load_catalog(bolt, mountain).unwrap());
    let mut game = Game::from_checked_fixture(
        catalog.clone(),
        fixture(vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(MOUNTAIN, CASTER, CASTER, Zone::Battlefield),
        ]),
    )
    .unwrap();
    let modifiers = [
        ("Double", DamageModifierEffect::Multiply { factor: 2 }),
        (
            "Prevent one",
            DamageModifierEffect::Prevent {
                amount: PreventionAmount::Shield { remaining: 1 },
                aftermath: None,
            },
        ),
        ("Triple", DamageModifierEffect::Multiply { factor: 3 }),
    ];
    for (label, effect) in modifiers {
        events::register_damage_modifier(
            &mut game.state,
            NewDamageModifier {
                scope: DamageScope::Target(DamageTarget::Player(OPPONENT)),
                scope_filter: None,
                effect,
                label: label.into(),
                expires_after_turn: None,
                combat: None,
                application_group: None,
                source: None,
                aftermath_token: None,
            },
        )
        .unwrap();
    }

    let mana = issue_command(
        &game,
        CASTER,
        |action| matches!(action, Action::Activate { .. }),
        Selection::default(),
    );
    game.submit(&mana).unwrap();
    let target = ChoiceValue::Target {
        target: Target::Player { seat: OPPONENT },
    };
    let cast = issue_command(
        &game,
        CASTER,
        |action| matches!(action, Action::Cast { .. }),
        Selection {
            choices: vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![target],
            }],
        },
    );
    game.submit(&cast).unwrap();
    for pilot in [CASTER, OPPONENT] {
        let pass = issue_command(
            &game,
            pilot,
            |action| *action == Action::Pass,
            Selection::default(),
        );
        game.submit(&pass).unwrap();
    }

    let first = game
        .observe(Viewer::Seat(OPPONENT))
        .unwrap()
        .decision
        .unwrap();
    assert_eq!(first.offers[0].choices[0].options.len(), 3);
    assert_eq!(game.state.player(OPPONENT).unwrap().life, 40);
    let before = serde_json::to_vec(&game.snapshot()).unwrap();
    let checkpoint = serde_json::from_slice(&before).unwrap();
    let mut game = Game::restore(catalog.clone(), checkpoint).unwrap();
    assert_eq!(
        game.observe(Viewer::Seat(OPPONENT))
            .unwrap()
            .decision
            .unwrap(),
        first
    );

    let rejected = issue_command(
        &game,
        OPPONENT,
        |action| *action == Action::Choose,
        choose_replacement("replacement:99"),
    );
    assert_eq!(
        game.submit(&rejected).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), before);

    let double = issue_command(
        &game,
        OPPONENT,
        |action| *action == Action::Choose,
        choose_replacement("replacement:0"),
    );
    game.submit(&double).unwrap();
    let second = game
        .observe(Viewer::Seat(OPPONENT))
        .unwrap()
        .decision
        .unwrap();
    assert_ne!(first.id, second.id);
    assert_eq!(second.offers[0].choices[0].options.len(), 2);
    assert_eq!(game.state.player(OPPONENT).unwrap().life, 40);

    let shield = issue_command(
        &game,
        OPPONENT,
        |action| *action == Action::Choose,
        choose_replacement("replacement:0"),
    );
    let accepted = game.submit(&shield).unwrap();
    assert_eq!(game.state.player(OPPONENT).unwrap().life, 25);
    let damage_seen = accepted.events.iter().filter(|event| {
        matches!(
            event.kind,
            EventKind::Damage {
                target: DamageTarget::Player(OPPONENT),
                attempted: 3,
                dealt: 15,
                ..
            }
        )
    });
    assert_eq!(damage_seen.count(), 1);
    assert!(crate::game::scheduler::stack(&game.state).is_empty());
    assert_eq!(game.state.objects_in(CASTER, Zone::Graveyard).len(), 1);

    let after = serde_json::to_vec(&game.snapshot()).unwrap();
    assert_eq!(
        game.submit(&shield).unwrap_err().code,
        ErrorCode::StaleRevision
    );
    assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), after);
}

fn cast_on_a_controlled_commander(
    catalog: Arc<Catalog>,
    spell: &str,
    mana_source: &str,
) -> (Game, ObjectRef, Transition) {
    let mut commander = fixture_card(REAL_ISAMARU, OPPONENT, CASTER, Zone::Battlefield);
    commander.commander = true;
    let mut game = Game::from_checked_fixture(
        catalog,
        fixture(vec![
            fixture_card(spell, CASTER, CASTER, Zone::Hand),
            fixture_card(mana_source, CASTER, CASTER, Zone::Battlefield),
            commander,
        ]),
    )
    .unwrap();
    let object = game
        .state
        .objects_in(CASTER, Zone::Battlefield)
        .iter()
        .filter_map(|id| game.state.card(*id))
        .find(|card| card.commander.is_some())
        .unwrap()
        .reference();
    let mana = issue_command(
        &game,
        CASTER,
        |action| matches!(action, Action::Activate { .. }),
        Selection::default(),
    );
    game.submit(&mana).unwrap();
    let cast = issue_command(
        &game,
        CASTER,
        |action| matches!(action, Action::Cast { .. }),
        Selection {
            choices: vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object },
                }],
            }],
        },
    );
    game.submit(&cast).unwrap();
    let pass = issue_command(
        &game,
        CASTER,
        |action| *action == Action::Pass,
        Selection::default(),
    );
    game.submit(&pass).unwrap();
    let pass = issue_command(
        &game,
        OPPONENT,
        |action| *action == Action::Pass,
        Selection::default(),
    );
    let resolution = game.submit(&pass).unwrap();
    (game, object, resolution)
}

#[test]
#[ignore = "requires the real compiled artifact specified by NP_NATIVE_CERT_PACK"]
fn real_unsummon_commander_replacement_round_trips_both_destinations() {
    let path = std::env::var_os("NP_NATIVE_CERT_PACK").expect("set NP_NATIVE_CERT_PACK");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());
    let (mut paused, target, first_pass) =
        cast_on_a_controlled_commander(catalog.clone(), REAL_UNSUMMON, REAL_ISLAND);
    let old = paused.state.object(target).unwrap();
    assert_eq!(old.zone, Zone::Battlefield);
    assert_eq!(old.owner, OPPONENT);
    assert_eq!(old.controller, CASTER);
    let designation = old.commander.unwrap();
    let [entry] = scheduler::stack(&paused.state) else {
        panic!("Unsummon must still be resolving");
    };
    let stack_id = entry.id;
    assert!(entry.targets_checked);
    assert_eq!(entry.instruction, 0);
    assert!(!first_pass.events.iter().any(|event| {
        matches!(event.kind, EventKind::ZoneChanged { from: Some(from), .. } if from == target)
            || matches!(event.kind, EventKind::Scheduler(SchedulerEvent::StackResolved { stack }) if stack == stack_id)
    }));

    assert_eq!(paused.decision_owner(), Some(OPPONENT));
    for viewer in [Viewer::Seat(CASTER), Viewer::Spectator] {
        assert!(paused.observe(viewer).unwrap().decision.is_none());
    }
    let decision = paused
        .observe(Viewer::Seat(OPPONENT))
        .unwrap()
        .decision
        .unwrap();
    assert_eq!(decision.offers.len(), 1);
    let offer = &decision.offers[0];
    assert_eq!(offer.action, Action::Choose);
    assert_eq!(offer.choices.len(), 1);
    let slot = &offer.choices[0];
    assert_eq!(slot.id, "replacement");
    assert_eq!(
        slot.options,
        [
            ChoiceValue::Option {
                id: "normal".into()
            },
            ChoiceValue::Option {
                id: "command".into()
            },
        ]
    );

    let checkpoint = serde_json::to_vec(&paused.snapshot()).unwrap();
    let mut foreign = issue_command(
        &paused,
        OPPONENT,
        |action| *action == Action::Choose,
        choose_replacement("command"),
    );
    foreign.pilot = CASTER;
    assert_eq!(
        paused.submit(&foreign).unwrap_err().code,
        ErrorCode::ForeignPilot
    );
    let malformed = issue_command(
        &paused,
        OPPONENT,
        |action| *action == Action::Choose,
        choose_replacement("remain"),
    );
    assert_eq!(
        paused.submit(&malformed).unwrap_err().code,
        ErrorCode::InvalidSelection
    );
    assert_eq!(serde_json::to_vec(&paused.snapshot()).unwrap(), checkpoint);

    for (choice, destination) in [("normal", Zone::Hand), ("command", Zone::Command)] {
        let mut restored = Game::restore(
            catalog.clone(),
            serde_json::from_slice(&checkpoint).unwrap(),
        )
        .unwrap();
        assert_eq!(
            restored
                .observe(Viewer::Seat(OPPONENT))
                .unwrap()
                .decision
                .unwrap(),
            decision
        );
        let reply = issue_command(
            &restored,
            OPPONENT,
            |action| *action == Action::Choose,
            choose_replacement(choice),
        );
        let result = restored.submit(&reply).unwrap();
        let moved = restored.state.card(target.id).unwrap();
        assert_eq!(moved.zone, destination);
        assert_eq!(moved.controller, OPPONENT);
        assert_eq!(moved.commander, Some(designation));
        assert!(!moved.commander_zone_pending);
        assert_eq!(moved.incarnation, target.incarnation + 1);
        assert!(
            restored
                .state
                .objects_in(OPPONENT, destination)
                .contains(&target.id)
        );
        assert!(scheduler::stack(&restored.state).is_empty());

        let expected_to = (destination == Zone::Command).then_some(moved.reference());
        let moves: Vec<_> = result
            .events
            .iter()
            .enumerate()
            .filter_map(|(index, event)| match event.kind {
                EventKind::ZoneChanged {
                    from: Some(from),
                    origin,
                    to,
                    destination: actual,
                    ..
                } if from == target => Some((index, origin, to, actual)),
                _ => None,
            })
            .collect();
        assert_eq!(moves.len(), 1);
        assert_eq!(
            (moves[0].1, moves[0].2, moves[0].3),
            (Zone::Battlefield, expected_to, destination)
        );
        let resolutions: Vec<_> = result.events.iter().enumerate().filter_map(|(index, event)| {
            matches!(event.kind, EventKind::Scheduler(SchedulerEvent::StackResolved { stack }) if stack == stack_id).then_some(index)
        }).collect();
        assert_eq!(resolutions.len(), 1);
        assert!(moves[0].0 < resolutions[0]);
        assert_eq!(
            restored
                .state
                .objects_in(CASTER, Zone::Graveyard)
                .iter()
                .filter(|id| restored
                    .state
                    .card(**id)
                    .is_some_and(|card| card.definition == REAL_UNSUMMON))
                .count(),
            1
        );
        let after = serde_json::to_vec(&restored.snapshot()).unwrap();
        assert_eq!(
            restored.submit(&reply).unwrap_err().code,
            ErrorCode::StaleRevision
        );
        assert_eq!(serde_json::to_vec(&restored.snapshot()).unwrap(), after);
    }

    let (mut killed, target, resolution) =
        cast_on_a_controlled_commander(catalog, REAL_BOLT, REAL_MOUNTAIN);
    let in_graveyard = killed.state.card(target.id).unwrap();
    assert_eq!(in_graveyard.zone, Zone::Graveyard);
    assert!(in_graveyard.commander_zone_pending);
    assert!(resolution.events.iter().any(|event| {
        matches!(event.kind, EventKind::ZoneChanged { from: Some(from), origin: Zone::Battlefield, destination: Zone::Graveyard, .. } if from == target)
    }));
    let remain = issue_command(
        &killed,
        OPPONENT,
        |action| matches!(action, Action::CommanderZone { .. }),
        Selection {
            choices: vec![ChoiceInput {
                slot: "commander_zone".into(),
                values: vec![ChoiceValue::Option {
                    id: "remain".into(),
                }],
            }],
        },
    );
    killed.submit(&remain).unwrap();
    let retained = killed.state.card(target.id).unwrap();
    assert_eq!(retained.zone, Zone::Graveyard);
    assert!(!retained.commander_zone_pending);
}

#[test]
fn one_resolution_keeps_its_target_after_granting_opposing_hexproof() {
    let battlefield = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        ..ObjectPredicate::default()
    };
    let qualifying = ObjectPredicate {
        types_all: vec![CardType::Creature, CardType::Artifact],
        ..battlefield.clone()
    };
    let keyword = |keyword| Operation::ModifyTarget {
        target: 0,
        modifier: Modifier {
            granted_abilities: Vec::new(),
            power: 0,
            toughness: 0,
            keywords: vec![keyword],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        },
        condition: None,
    };
    let spell = fixture_definition(
        SPELL,
        CardType::Instant,
        vec![TargetRequirement::Object {
            predicate: battlefield,
        }],
        vec![
            keyword(Keyword::Hexproof),
            keyword(Keyword::Indestructible),
            Operation::ModifyTarget {
                target: 0,
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 2,
                    toughness: 2,
                    keywords: vec![],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
                condition: Some(qualifying),
            },
        ],
    );
    for artifact in [false, true] {
        let mut creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
        if artifact {
            creature.card_types.push(CardType::Artifact);
        }
        let catalog = load_catalog(spell.clone(), creature).unwrap();
        let mut state = fixture_state(
            &catalog,
            vec![
                fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
                fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Battlefield),
            ],
        );
        let receiver = state
            .card(state.objects_in(OPPONENT, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        state.add_counters(receiver, "+1/+1", 1).unwrap();
        let mut entry =
            begin_fixture_resolution(&mut state, vec![Target::Object { object: receiver }]);
        assert!(effects::validate_resolution_targets(&state, &catalog, &entry).unwrap());

        assert!(matches!(
            effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        // A new resolution preflight would refuse this target, but the current
        // instruction sequence already checked legality at its start.
        assert!(!effects::validate_resolution_targets(&state, &catalog, &entry).unwrap());
        entry.instruction += 1;
        assert!(matches!(
            effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        entry.instruction += 1;
        let expected = if artifact {
            InstructionOutcome::Applied
        } else {
            InstructionOutcome::Skipped
        };
        assert!(
            matches!(effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(outcome) if outcome == expected)
        );
        let facts = layers::current_characteristics(&state, &catalog, receiver)
            .unwrap()
            .unwrap();
        assert!(facts.has_keyword(Keyword::Hexproof));
        assert!(facts.has_keyword(Keyword::Indestructible));
        let expected_power = if artifact { 5 } else { 3 };
        assert_eq!(
            (facts.power, facts.toughness),
            (Some(expected_power), Some(expected_power))
        );
    }
}

#[test]
fn populate_chooses_a_controlled_creature_token_and_grants_noncopiable_haste() {
    use crate::game::artifacts::{
        TokenCreationReplacementRule, TokenReplacementController, TokenReplacementEffect,
        TokenReplacementFilter, TriggerEvent, fixture_ability, fixture_catalog_v6_with_tokens,
    };
    use crate::game::artifacts::instruction::DelayedFixedObjectAction;
    use crate::game::artifacts::trigger::PlayerRelation;
    use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
    use crate::game::scheduler::{PublicStackAnnouncement, StackDisclosureBasis, Step};
    let parent = format!("{SPELL}:spell");
    let token_id = format!("token:{parent}:0");
    let creator = fixture_definition(SPELL, CardType::Sorcery, vec![], vec![Operation::CreateToken {
        token: token_id.clone(), count: 1, recipient: None, tapped: false, attacking: false, cleanup: None,
    }]);
    let token = TokenDefinition {
        instruction_path: None, id: token_id.clone(), parent_card: SPELL.into(), parent_ability: parent,
        definition_sha256: String::new(), name: "Drake Token".into(), card_types: vec![CardType::Creature],
        subtypes: vec!["drake".into()], colors: vec![ManaColor::Blue], power: Some(2), toughness: Some(2),
        keywords: vec![Keyword::Flying], abilities: vec![], legendary: false,
    };
    let mut enchantment = fixture_definition(CREATURE, CardType::Enchantment, vec![], vec![]);
    let mut trigger = enchantment.abilities[0].clone();
    trigger.id = format!("{CREATURE}:populate");
    trigger.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
        limit: None, intervening: None,
        timing: Timing::Step { step: Step::BeginningCombat,
            player: StepPlayer::Controller(PlayerRelation::Controller), only_first_postcombat_main: false },
    }) };
    trigger.instructions = vec![Operation::PopulateWithHasteAndCleanup];
    let companion = format!("{}:delayed:0", trigger.id);
    enchantment.abilities.push(trigger);
    enchantment.abilities.push(fixture_ability(companion.clone(),
        AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary }, vec![],
        vec![Operation::ApplyDelayedReferredObject {
            action: DelayedFixedObjectAction::SacrificeCreatedTokenGroup,
        }],
    ));
    enchantment.abilities.push(fixture_ability(format!("{CREATURE}:multiply"),
        AbilityKind::TokenCreationReplacement { rule: TokenCreationReplacementRule {
            filter: TokenReplacementFilter {
                controller: TokenReplacementController::SourceController,
                types_all: vec![CardType::Creature], subtypes_all: Vec::new(), effect_generated: true,
            },
            effect: TokenReplacementEffect::MultiplyQuantity { multiplier: 2 },
        }}, vec![], vec![],
    ));
    let catalog = fixture_catalog_v6_with_tokens(vec![creator, enchantment], vec![token]).unwrap();
    let mut state = fixture_state(&catalog, vec![fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield),
        fixture_card(SPELL, CASTER, CASTER, Zone::Hand)]);
    let source = state.battlefield().next().unwrap().reference();
    let first = state.create_token(token_id.clone(), CASTER).unwrap();
    let second = state.create_token(token_id.clone(), CASTER).unwrap();
    let opposing = state.create_token(token_id, OPPONENT).unwrap();
    let mut entry = begin_fixture_resolution(&mut state, vec![]);
    entry.object.source = Some(source);
    entry.object.kind = StackKind::TriggeredAbility;
    entry.object.program.card = CREATURE.into();
    entry.object.program.ability = Some(format!("{CREATURE}:populate"));
    events::enable_event_time(&mut state).unwrap();
    state.scheduler.turn.number = 1;
    events::emit(&mut state, EventKind::Scheduler(SchedulerEvent::TurnBegan {
        active: CASTER, number: 1,
    })).unwrap();
    state.scheduler.turn.step = Step::BeginningCombat;
    state.scheduler.step_occurrence += 1;
    let combat = events::emit(&mut state, EventKind::Scheduler(SchedulerEvent::StepBegan {
        active: CASTER, step: Step::BeginningCombat,
    })).unwrap();
    entry.trigger_context = events::TriggerContext::ActualStep {
        event: combat, turn: 1, source_owner: CASTER,
    };
    entry.public_announcement = Some(events::emit(&mut state, EventKind::Scheduler(SchedulerEvent::StackAdded {
        stack: entry.id, controller: CASTER,
        disclosure: Some(PublicStackAnnouncement {
            declared_modes: Vec::new(),
            source, program: entry.object.program.clone(), basis: StackDisclosureBasis::PublicSource,
        }),
    })).unwrap());
    assert!(matches!(effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Pending(_)));
    let make_copy = |state: &mut State, object| effects::tokens::copy_populate_choice(
        state, &catalog, &entry, &Operation::PopulateWithHasteAndCleanup, object,
    );
    assert!(make_copy(&mut state, opposing).is_err());
    assert!(matches!(make_copy(&mut state, first).unwrap(),
        np_rules_effects_permanents::EffectProgress::Complete(np_rules_effects_permanents::InstructionOutcome::Applied)));
    let mut copies = state.battlefield().filter(|card| card.kind.is_token() && card.controller == CASTER)
        .map(|card| card.reference()).filter(|object| *object != first && *object != second)
        .collect::<Vec<_>>();
    copies.sort_unstable();
    assert_eq!(copies.len(), 2);
    for copy in &copies {
        assert!(layers::current_characteristics(&state, &catalog, *copy).unwrap().unwrap()
            .has_keyword(Keyword::Haste));
        assert!(!layers::copy_values_from_object(&state, &catalog, *copy).unwrap().unwrap()
            .keywords.unwrap_or_default().contains(&Keyword::Haste));
    }
    assert!(!layers::current_characteristics(&state, &catalog, first).unwrap().unwrap().has_keyword(Keyword::Haste));
    assert!(events::journal(&state).iter().all(|row| !matches!(row.kind, EventKind::DelayedTriggerFired { .. })));

    state.scheduler.turn.step = Step::End;
    state.scheduler.step_occurrence += 1;
    let boundary = events::publish_step(&mut state, &catalog, 1, CASTER, Step::End).unwrap();
    let mut fired = events::journal(&state).iter().filter_map(|row| match &row.kind {
        EventKind::DelayedTriggerFired {
            controller: CASTER, boundary: Some(actual), referred, ..
        } if *actual == boundary => Some(referred.clone()),
        _ => None,
    });
    let mut referred = fired.next().expect("one delayed sacrifice for the complete group");
    referred.sort_unstable();
    assert_eq!(referred, copies);
    assert!(fired.next().is_none());
}

#[test]
fn loaded_derived_tokens_create_distinct_nonphysical_objects() {
    let parent_ability = format!("{SPELL}{ABILITY_SUFFIX}");
    let token_id = format!("token:{parent_ability}:0");
    let spell = fixture_definition(
        SPELL,
        CardType::Sorcery,
        vec![],
        vec![Operation::CreateToken {
            token: token_id.clone(),
            count: 2,
            recipient: None,
            tapped: false,
            attacking: false,
            cleanup: None,
        }],
    );
    let token = TokenDefinition {
        instruction_path: None,
        id: token_id.clone(),
        parent_card: SPELL.into(),
        parent_ability,
        definition_sha256: String::new(),
        name: "Drake Token".into(),
        card_types: vec![CardType::Creature],
        subtypes: vec!["drake".into()],
        colors: vec![ManaColor::Blue],
        power: Some(2),
        toughness: Some(2),
        keywords: vec![Keyword::Flying],
        abilities: vec![],
        legendary: false,
    };
    let catalog = fixture_catalog_with_tokens(vec![spell], vec![token]).unwrap();
    let physical = fixture(vec![fixture_card(&token_id, CASTER, CASTER, Zone::Hand)]);
    assert!(State::from_fixture(&catalog, physical).is_err());
    let mut state = fixture_state(
        &catalog,
        vec![fixture_card(SPELL, CASTER, CASTER, Zone::Hand)],
    );
    let entry = begin_fixture_resolution(&mut state, vec![]);
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    let [left, right] = state.objects_in(CASTER, Zone::Battlefield) else {
        panic!("one creation must add two actual battlefield objects");
    };
    assert_ne!(left, right);
    for &id in [left, right] {
        let token = state.card(id).unwrap();
        assert_eq!(token.definition, token_id);
        assert!(token.physical.is_none());
        let stats = layers::current_characteristics(&state, &catalog, token.reference())
            .unwrap()
            .unwrap();
        assert_eq!((stats.power, stats.toughness), (Some(2), Some(2)));
        assert_eq!(stats.colors, [ManaColor::Blue]);
        assert!(stats.has_keyword(Keyword::Flying));
    }
    assert_eq!(
        events::journal(&state)
            .iter()
            .filter(|event| matches!(
                event.kind,
                EventKind::ZoneChanged {
                    origin: Zone::Outside,
                    destination: Zone::Battlefield,
                    ..
                }
            ))
            .count(),
        2
    );
}

#[test]
#[ignore = "requires the compiled M2 mechanics pack in NP_NATIVE_GAME_PACK_V2"]
fn real_expedite_draws_once_only_if_its_required_target_is_legal() {
    const EXPEDITE: &str = "3501a839-eef5-44e4-8637-b5754780454e";
    const BEARS: &str = "14c8f55d-d177-4c25-a931-ebeb9e6062a0";
    let path = std::env::var_os("NP_NATIVE_GAME_PACK_V2").expect("set NP_NATIVE_GAME_PACK_V2");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(path).unwrap()).unwrap());

    fn target_choice(object: ObjectRef) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object },
                }],
            }],
        }
    }

    fn pass(game: &mut Game, seat: SeatId) -> Transition {
        let command = issue_command(
            game,
            seat,
            |action| *action == Action::Pass,
            Selection::default(),
        );
        game.submit(&command).unwrap()
    }

    for counter_target in [false, true] {
        let mut game = Game::from_checked_fixture(
            catalog.clone(),
            fixture(vec![
                fixture_card(EXPEDITE, CASTER, CASTER, Zone::Hand),
                fixture_card(REAL_MOUNTAIN, CASTER, CASTER, Zone::Battlefield),
                fixture_card(BEARS, CASTER, CASTER, Zone::Library),
                fixture_card(BEARS, OPPONENT, OPPONENT, Zone::Battlefield),
                fixture_card(REAL_BOLT, OPPONENT, OPPONENT, Zone::Hand),
                fixture_card(REAL_MOUNTAIN, OPPONENT, OPPONENT, Zone::Battlefield),
            ]),
        )
        .unwrap();
        let receiver = game
            .state
            .objects_in(OPPONENT, Zone::Battlefield)
            .iter()
            .filter_map(|id| game.state.card(*id))
            .find(|card| card.definition == BEARS)
            .unwrap()
            .reference();
        let pay = issue_command(
            &game,
            CASTER,
            |action| matches!(action, Action::Activate { .. }),
            Selection::default(),
        );
        game.submit(&pay).unwrap();
        let cast = issue_command(
            &game,
            CASTER,
            |action| matches!(action, Action::Cast { .. }),
            target_choice(receiver),
        );
        game.submit(&cast).unwrap();
        let expedite = scheduler::stack(&game.state)[0].id;
        pass(&mut game, CASTER);

        if counter_target {
            let pay = issue_command(
                &game,
                OPPONENT,
                |action| matches!(action, Action::Activate { .. }),
                Selection::default(),
            );
            game.submit(&pay).unwrap();
            let answer = issue_command(
                &game,
                OPPONENT,
                |action| matches!(action, Action::Cast { .. }),
                target_choice(receiver),
            );
            game.submit(&answer).unwrap();
            pass(&mut game, OPPONENT);
            let bolt = pass(&mut game, CASTER);
            assert!(bolt.events.iter().any(|event| matches!(event.kind, EventKind::Damage { target: DamageTarget::Object(target), dealt: 3, .. } if target == receiver)));
            assert_eq!(game.state.card(receiver.id).unwrap().zone, Zone::Graveyard);
            pass(&mut game, CASTER);
        }
        let resolution = pass(&mut game, OPPONENT);
        let draws = resolution
            .events
            .iter()
            .filter(|event| matches!(event.kind, EventKind::CardDrawn { seat: CASTER, .. }))
            .count();
        let fizzle = resolution.events.iter().any(|event| matches!(event.kind, EventKind::Scheduler(SchedulerEvent::StackFizzled{stack}) if stack == expedite));
        assert_eq!(draws, usize::from(!counter_target));
        assert_eq!(fizzle, counter_target);
        assert_eq!(
            game.state.objects_in(CASTER, Zone::Library).len(),
            usize::from(counter_target)
        );
        if !counter_target {
            let facts = layers::current_characteristics(&game.state, &catalog, receiver)
                .unwrap()
                .unwrap();
            assert!(facts.has_keyword(Keyword::Haste));
        }
        assert!(scheduler::stack(&game.state).is_empty());
    }
}

#[test]
#[ignore = "requires the unchanged real development roster in NP_NATIVE_DEVELOPMENT_PACK_V2"]
fn real_self_entry_damage_uses_live_or_departure_source_and_never_damages_a_stale_target() {
    const KAVU: &str = "b215196a-3716-451f-bdbd-d16c05ace5b4";
    const ARCHER: &str = "3792763c-7aa0-4055-b8a1-3257e0443ef1";
    const BEARS: &str = "14c8f55d-d177-4c25-a931-ebeb9e6062a0";
    const HEROISM: &str = "a167d593-cded-43e1-b9bb-2287dbd0cbec";
    const MURDER: &str = "938b4e2c-88d9-4637-bc00-e228920c9a78";
    const PLAINS: &str = "bc71ebf6-2056-41f7-be35-b2e5c34afa99";
    const SWAMP: &str = "56719f6a-1a6c-4c0a-8d21-18f7d7350b68";

    fn card_ref(game: &Game, seat: SeatId, zone: Zone, definition: &str) -> ObjectRef {
        game.state
            .objects_in(seat, zone)
            .iter()
            .filter_map(|id| game.state.card(*id))
            .find(|card| card.definition == definition)
            .unwrap()
            .reference()
    }

    fn choose_target(target: Target) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target { target }],
            }],
        }
    }

    fn tap_lands(game: &mut Game, seat: SeatId, count: usize) {
        let lands: Vec<_> = game
            .state
            .objects_in(seat, Zone::Battlefield)
            .iter()
            .filter_map(|id| game.state.card(*id))
            .filter(|card| {
                !card.tapped && [REAL_MOUNTAIN, PLAINS, SWAMP].contains(&card.definition.as_str())
            })
            .map(|card| card.reference())
            .take(count)
            .collect();
        assert_eq!(lands.len(), count);
        for land in lands {
            let command = issue_command(
                game,
                seat,
                |action| matches!(action, Action::Activate { source, .. } if source == &land),
                Selection::default(),
            );
            game.submit(&command).unwrap();
        }
    }

    fn cast(game: &mut Game, seat: SeatId, definition: &str, target: Option<Target>) {
        let casting = card_ref(game, seat, Zone::Hand, definition);
        let command = issue_command(
            game,
            seat,
            |action| matches!(action, Action::Cast { source, .. } if source == &casting),
            target.map_or_else(Selection::default, choose_target),
        );
        game.submit(&command).unwrap();
    }

    fn pass(game: &mut Game, seat: SeatId) -> Transition {
        let command = issue_command(
            game,
            seat,
            |action| *action == Action::Pass,
            Selection::default(),
        );
        game.submit(&command).unwrap()
    }

    fn pass_round(game: &mut Game, first: SeatId) -> Transition {
        pass(game, first);
        pass(game, if first == CASTER { OPPONENT } else { CASTER })
    }

    #[derive(Clone, Copy, PartialEq)]
    enum Scenario {
        Live,
        Departed,
        StaleTarget,
        Archer,
    }

    let pack = std::env::var_os("NP_NATIVE_DEVELOPMENT_PACK_V2")
        .expect("set NP_NATIVE_DEVELOPMENT_PACK_V2");
    let catalog = Arc::new(Catalog::from_json(&std::fs::read(pack).unwrap()).unwrap());
    assert_eq!(catalog.decks().len(), 8);
    assert_eq!(catalog.cards().filter(|card| !card.token).count(), 259);
    for case in [
        Scenario::Live,
        Scenario::Departed,
        Scenario::StaleTarget,
        Scenario::Archer,
    ] {
        let (definition, amount, mana) = if case == Scenario::Archer {
            (ARCHER, 1, SWAMP)
        } else {
            (KAVU, 4, REAL_MOUNTAIN)
        };
        let mut cards = vec![
            fixture_card(definition, CASTER, CASTER, Zone::Hand),
            fixture_card(BEARS, OPPONENT, OPPONENT, Zone::Battlefield),
            fixture_card(REAL_MOUNTAIN, OPPONENT, OPPONENT, Zone::Battlefield),
        ];
        cards.extend(
            [mana, REAL_MOUNTAIN, REAL_MOUNTAIN, REAL_MOUNTAIN]
                .map(|land| fixture_card(land, CASTER, CASTER, Zone::Battlefield)),
        );
        if case == Scenario::Departed {
            cards.extend([
                fixture_card(HEROISM, CASTER, CASTER, Zone::Hand),
                fixture_card(PLAINS, CASTER, CASTER, Zone::Battlefield),
                fixture_card(REAL_MOUNTAIN, CASTER, CASTER, Zone::Battlefield),
                fixture_card(MURDER, OPPONENT, OPPONENT, Zone::Hand),
                fixture_card(SWAMP, OPPONENT, OPPONENT, Zone::Battlefield),
                fixture_card(SWAMP, OPPONENT, OPPONENT, Zone::Battlefield),
            ]);
        }
        if case == Scenario::StaleTarget {
            cards.push(fixture_card(REAL_BOLT, OPPONENT, OPPONENT, Zone::Hand));
        }
        let mut game = Game::from_checked_fixture(catalog.clone(), fixture(cards)).unwrap();
        let bears = card_ref(&game, OPPONENT, Zone::Battlefield, BEARS);
        tap_lands(&mut game, CASTER, 4);
        cast(&mut game, CASTER, definition, None);
        let arrival = pass_round(&mut game, CASTER);
        let source = card_ref(&game, CASTER, Zone::Battlefield, definition);
        let discovered = arrival
            .events
            .iter()
            .find(|event| {
                matches!(&event.kind, EventKind::TriggerDiscovered { occurrence }
                if occurrence.source == Some(source) && occurrence.card == definition)
            })
            .unwrap();
        assert!(arrival.events.iter().any(|event| Some(event.id) == discovered.cause
            && matches!(event.kind, EventKind::ZoneChanged { to: Some(entered), destination: Zone::Battlefield, .. } if entered == source)));
        assert!(
            !arrival
                .events
                .iter()
                .any(|event| matches!(event.kind, EventKind::Damage { .. }))
        );

        let decision = |action: &Action| matches!(action, Action::ChooseTriggerTargets { .. });
        let player = Target::Player { seat: OPPONENT };
        if case != Scenario::Archer {
            let bad = issue_command(&game, CASTER, decision, choose_target(player));
            let before = serde_json::to_vec(&game.snapshot()).unwrap();
            assert_eq!(
                game.submit(&bad).unwrap_err().code,
                ErrorCode::InvalidSelection
            );
            assert_eq!(serde_json::to_vec(&game.snapshot()).unwrap(), before);
        }
        let (selected, recipient) = if case == Scenario::Archer {
            (player, DamageTarget::Player(OPPONENT))
        } else {
            (
                Target::Object { object: bears },
                DamageTarget::Object(bears),
            )
        };
        let confirm = issue_command(&game, CASTER, decision, choose_target(selected));
        game.submit(&confirm).unwrap();
        let stack_id = scheduler::stack(&game.state)[0].id;
        if case == Scenario::Departed {
            tap_lands(&mut game, CASTER, 2);
            cast(
                &mut game,
                CASTER,
                HEROISM,
                Some(Target::Object { object: source }),
            );
            pass_round(&mut game, CASTER);
            assert!(
                layers::current_characteristics(&game.state, &catalog, source)
                    .unwrap()
                    .unwrap()
                    .has_keyword(Keyword::Lifelink)
            );
            pass(&mut game, CASTER);
            tap_lands(&mut game, OPPONENT, 3);
            cast(
                &mut game,
                OPPONENT,
                MURDER,
                Some(Target::Object { object: source }),
            );
            pass_round(&mut game, OPPONENT);
            assert_eq!(game.state.card(source.id).unwrap().zone, Zone::Graveyard);
            let saved = serde_json::to_vec(&game.snapshot()).unwrap();
            game = Game::restore(catalog.clone(), serde_json::from_slice(&saved).unwrap()).unwrap();
            assert!(game.state.object(source).is_err());
        } else if case == Scenario::StaleTarget {
            pass(&mut game, CASTER);
            tap_lands(&mut game, OPPONENT, 1);
            cast(
                &mut game,
                OPPONENT,
                REAL_BOLT,
                Some(Target::Object { object: bears }),
            );
            pass_round(&mut game, OPPONENT);
            assert!(game.state.object(bears).is_err());
        }

        let resolution = pass_round(&mut game, CASTER);
        if case == Scenario::StaleTarget {
            assert!(resolution.events.iter().any(|event|
                matches!(event.kind, EventKind::Scheduler(SchedulerEvent::StackFizzled { stack }) if stack == stack_id)));
            assert!(
                !resolution
                    .events
                    .iter()
                    .any(|event| matches!(event.kind, EventKind::Damage { .. }))
            );
            continue;
        }
        let mut issued = resolution
            .events
            .iter()
            .filter_map(|event| match event.kind {
                EventKind::Damage {
                    source,
                    target,
                    dealt,
                    combat: false,
                    ..
                } if target == recipient => Some((event, source, dealt)),
                _ => None,
            });
        let (damage, facts, dealt) = issued.next().expect("one actual damage result");
        assert!(issued.next().is_none());
        assert_eq!(damage.cause, Some(discovered.id));
        assert_eq!(dealt, amount);
        assert_eq!(facts.object, Some(source));
        assert_eq!(facts.controller, CASTER);
        assert_eq!(
            facts.colors,
            events::SourceColors::from_colors(&[if case == Scenario::Archer {
                ManaColor::Black
            } else {
                ManaColor::Red
            }])
        );
        assert_eq!(facts.keywords.lifelink, case == Scenario::Departed);
        assert_eq!(
            game.state.player(CASTER).unwrap().life,
            if case == Scenario::Departed { 44 } else { 40 }
        );
        assert_eq!(
            game.state.player(OPPONENT).unwrap().life,
            if case == Scenario::Archer { 39 } else { 40 }
        );
    }
}

#[test]
fn unadmitted_activation_timing_stays_outside_damage_admission() {
    let mut creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    creature.abilities.push(AbilityDefinition {
        id: format!("{CREATURE}:ability:damage"),
        kind: AbilityKind::Activated {
            activation: ActivationSpec {
                access: Default::default(),
                spend_restriction: None,
                requirements: Default::default(),
                timing: ActivationTiming::Sorcery,
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: 0,
                        colored: [0; 6],
                    },
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: true,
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
            },
        },
        targets: vec![TargetRequirement::AnyTarget],
        instructions: vec![Operation::Damage {
            amount: 1,
            target: 0,
        }],
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    });
    let error = fixture_catalog_with_tokens(vec![creature], vec![])
        .unwrap_err()
        .to_string();
    assert!(error.contains("damage.nonspell_source"), "{error}");
    assert!(error.contains("sealed self-entry trigger"), "{error}");
}

#[test]
fn registered_delays_anchor_firings_and_preserve_their_exact_waiting_incarnation() {
    use crate::game::artifacts::TriggerEvent;
    use crate::game::events::{DelayClock, DelayRepetition, DelayedRegistration, TriggerSpec};
    use crate::game::scheduler::Step;

    let mut card = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    let ability = format!("{CREATURE}:trigger");
    card.abilities.push(AbilityDefinition {
        id: ability.clone(),
        kind: AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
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
    });
    let catalog = crate::game::artifacts::fixture_catalog_v6(vec![card]).unwrap();
    let mut state = fixture_state(
        &catalog,
        vec![
            fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield),
            fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Battlefield),
        ],
    );
    let source = state.card(state.objects_in(CASTER, Zone::Battlefield)[0]).unwrap().reference();
    let referred = state.card(state.objects_in(OPPONENT, Zone::Battlefield)[0]).unwrap().reference();
    events::enable_event_time(&mut state).unwrap();
    state.scheduler.turn.number = 1;
    state.scheduler.turn.step = Step::Opening;
    state.scheduler.step_occurrence = 0;
    events::emit(
        &mut state,
        EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::TurnBegan {
            active: CASTER,
            number: 1,
        }),
    )
    .unwrap();
    state.scheduler.turn.step = Step::PrecombatMain;
    state.scheduler.step_occurrence = 1;
    let created = events::publish_step(&mut state, &catalog, 1, CASTER, Step::PrecombatMain).unwrap();
    let spec = TriggerSpec {
        source: Some(source),
        controller: CASTER,
        card: CREATURE.into(),
        ability,
    };
    let clock = DelayClock::EndStep { turn: 1 };
    let repeated = events::schedule_registered_trigger(
        &mut state,
        &catalog,
        clock,
        spec.clone(),
        created,
        DelayedRegistration {
            repetition: DelayRepetition::EachBoundary,
            expires_turn: Some(2),
            referred: vec![referred],
        },
    ).unwrap();
    let one_shot = events::schedule_registered_trigger(
        &mut state,
        &catalog,
        clock,
        spec.clone(),
        created,
        DelayedRegistration {
            repetition: DelayRepetition::Once,
            expires_turn: Some(2),
            referred: vec![referred],
        },
    ).unwrap();
    let waiting = serde_json::to_vec(&state).unwrap();
    assert!(events::schedule_registered_trigger(
        &mut state,
        &catalog,
        clock,
        spec,
        created,
        DelayedRegistration {
            repetition: DelayRepetition::Once,
            expires_turn: Some(2),
            referred: vec![referred, referred],
        },
    ).is_err());
    assert_eq!(serde_json::to_vec(&state).unwrap(), waiting);
    events::advance_delays(&mut state, clock).unwrap();
    assert_eq!(serde_json::to_vec(&state).unwrap(), waiting);
    let mut state: State = serde_json::from_slice(&waiting).unwrap();
    state.events.validate().unwrap();
    state.events.validate_catalog(&catalog).unwrap();

    let advance = |state: &mut State, number, step| {
        if state.scheduler.turn.number != number {
            state.scheduler.turn.number = number;
            events::emit(
                state,
                EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::TurnBegan {
                    active: CASTER,
                    number,
                }),
            )
            .unwrap();
        }
        state.scheduler.turn.step = step;
        state.scheduler.step_occurrence += 1;
        events::publish_step(state, &catalog, number, CASTER, step).unwrap()
    };
    let first_end = advance(&mut state, 1, Step::End);
    let departure = events::ZoneProposal::for_object(&state, referred, Zone::Graveyard, None).unwrap();
    let graveyard = events::move_zone(&mut state, &catalog, departure).unwrap();
    assert_ne!(referred, graveyard.object);
    assert!(state.object(referred).is_err());
    let second_end = advance(&mut state, 2, Step::End);
    advance(&mut state, 2, Step::Cleanup);
    advance(&mut state, 3, Step::End);
    let fires: Vec<_> = events::journal(&state)
        .iter()
        .filter_map(|event| match &event.kind {
            EventKind::DelayedTriggerFired { trigger, boundary, referred: saved, .. } => {
                assert_eq!(event.cause, Some(created));
                assert_eq!(saved, &[referred]);
                Some((*trigger, *boundary))
            }
            _ => None,
        })
        .collect();
    assert_eq!(fires, [(repeated, Some(first_end)), (one_shot, Some(first_end)), (repeated, Some(second_end))]);
    state.events.validate().unwrap();
    state.events.validate_catalog(&catalog).unwrap();
    events::validate_turn_occurrences(&state).unwrap();
    assert_eq!(serde_json::from_slice::<State>(&serde_json::to_vec(&state).unwrap()).unwrap(), state);
}

fn begin_triggered_resolution(
    state: &State,
    source: ObjectRef,
    card: &str,
    ability: &str,
    targets: Vec<Target>,
) -> StackEntry {
    StackEntry {
        id: StackId(1),
        note: None,
        public_announcement: None,
        paid_cost: None,
        previous_effect_result: None,
        action_announcement: None,
        counter_target_snapshot: None,
        is_copy: false,
        ward_payment: None,
        trigger_context: Default::default(),
        trigger_source_damage: None,
        triggered_modes: Vec::new(),
        triggered_target_groups: Vec::new(),
        triggered_damage_shares: Vec::new(),
        trigger_declaration: None,
        trigger_occurrence: None,
        object: StackObject {
            controller: state.object(source).map_or(CASTER, |card| card.controller),
            kind: StackKind::TriggeredAbility,
            source: Some(source),
            program: ProgramRef {
                card: card.into(),
                ability: Some(ability.into()),
            },
            targets,
        },
        instruction: 0,
        targets_checked: true,
        reflexive_body: Vec::new(),
        reflexive_paid_x: None,
    }
}

#[test]
fn predefined_tokens_cover_treasure_gold_food_clue_map_blood_junk_and_powerstone() {
    use crate::game::artifacts::library::LibraryInstruction;
    use crate::game::artifacts::token::{
        PREDEFINED_TOKENS, PredefinedTokenKind, predefined_token_by_profile,
    };
    use crate::game::artifacts::{
        ActivationAccess, ControllerRelation, ManaColorDomain, fixture_catalog_v6_with_tokens,
    };

    let parent_ability = format!("{SPELL}{ABILITY_SUFFIX}");
    let any_color = || {
        ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(vec![
            ManaColor::White,
            ManaColor::Blue,
            ManaColor::Black,
            ManaColor::Red,
            ManaColor::Green,
        ])))
    };
    let build_token = |index: usize,
                       profile: &str,
                       name: &str,
                       targets: Vec<TargetRequirement>,
                       instructions: Vec<Operation>,
                       result: ActivationResult| {
        let spec = predefined_token_by_profile(profile).unwrap();
        let token_id = format!("token:{parent_ability}:{index}");
        TokenDefinition {
            instruction_path: None,
            id: token_id.clone(),
            parent_card: SPELL.into(),
            parent_ability: parent_ability.clone(),
            definition_sha256: String::new(),
            name: name.into(),
            card_types: spec.card_types.to_vec(),
            subtypes: vec![spec.subtype.into()],
            colors: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            abilities: vec![AbilityDefinition {
                id: format!("{token_id}:{}", spec.ability_suffix),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: spec.timing,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: spec.generic,
                                colored: [0; 6],
                            },
                            tap_source: spec.tap_source,
                            untap_source: false,
                            sacrifice_source: true,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result,
                        spend_restriction: None,
                        requirements: Default::default(),
                    },
                },
                targets,
                instructions,
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
                legendary: false,
        }
    };

    // Admitted predefined token profiles validate for v5+ and reject v4.
    let treasure = build_token(
        0,
        "tap_sac_any_color_mana_v1",
        "Treasure",
        Vec::new(),
        Vec::new(),
        any_color(),
    );
    let gold = build_token(
        3,
        "sac_any_color_mana_v1",
        "Gold",
        Vec::new(),
        Vec::new(),
        any_color(),
    );
    let food = build_token(
        1,
        "two_tap_sac_gain_three_life_v1",
        "Food",
        Vec::new(),
        vec![Operation::GainLife { amount: 3 }],
        ActivationResult::Stack,
    );
    let clue = build_token(
        2,
        "two_sac_draw_card_v1",
        "Clue",
        Vec::new(),
        vec![Operation::Draw { amount: 1 }],
        ActivationResult::Stack,
    );
    let map = build_token(
        4,
        "one_tap_sac_explore_controlled_creature_v1",
        "Map",
        vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_any: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        }],
        vec![Operation::Library {
            instruction: LibraryInstruction::Explore { target: Some(0) },
        }],
        ActivationResult::Stack,
    );

    for token in [&treasure, &gold, &food, &clue, &map] {
        assert!(!token.validate_for_pack(4), "{} must fail v4", token.name);
        assert!(token.validate_for_pack(5), "{} must pass v5", token.name);
        assert!(token.validate_for_pack(6), "{} must pass v6", token.name);
        let mut wrong_type = token.clone();
        wrong_type.card_types = vec![CardType::Enchantment];
        assert!(!wrong_type.validate_for_pack(6));
    }

    // Blood and Junk use stack abilities. The subtype-less mana life rider has its own kind.
    for profile in [
        "one_tap_sac_discard_draw_card_v1",
        "tap_sac_exile_top_play_this_turn_v1",
    ] {
        let spec = predefined_token_by_profile(profile).unwrap();
        assert_eq!(spec.min_version, 6);
        assert!(matches!(spec.kind, PredefinedTokenKind::StackAbility));
    }
    let life_mana = predefined_token_by_profile("tap_sac_red_or_green_gain_two_life_v1").unwrap();
    assert_eq!(life_mana.min_version, 6);
    assert_eq!(life_mana.kind, PredefinedTokenKind::SacrificeChoiceManaLife);
    let lotus_profile = predefined_token_by_profile("tap_sac_three_of_one_color_v1").unwrap();
    assert_eq!(lotus_profile.min_version, 6);
    assert_eq!(lotus_profile.kind, PredefinedTokenKind::FixedSingleColorMana);
    assert!(!lotus_profile.error.is_empty());
    let mut lotus = build_token(
        10, lotus_profile.profile, "Lotus", vec![], vec![],
        crate::game::artifacts::exact_three_of_one_color(),
    );
    lotus.subtypes.clear();
    assert!(lotus.validate_for_pack(6));
    assert!(!lotus.validate_for_pack(5));
    let AbilityKind::Activated { activation } = &mut lotus.abilities[0].kind else { unreachable!() };
    activation.result = ActivationResult::Mana(ManaOutput::MultipleOfOneColor {
        amount: 2, domain: ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()),
    });
    assert!(!lotus.validate_for_pack(6));
    assert!(PREDEFINED_TOKENS.len() >= 8);

    // Materialize Treasure, Food, and Clue in a v6 catalog and resolve CreateToken.
    let spell = fixture_definition(
        SPELL,
        CardType::Sorcery,
        Vec::new(),
        vec![
            Operation::CreateToken {
                token: treasure.id.clone(),
                count: 1,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            },
            Operation::CreateToken {
                token: food.id.clone(),
                count: 1,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            },
            Operation::CreateToken {
                token: clue.id.clone(),
                count: 1,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            },
        ],
    );
    let catalog = fixture_catalog_v6_with_tokens(vec![spell], vec![treasure, food, clue]).unwrap();
    let mut state = fixture_state(
        &catalog,
        vec![fixture_card(SPELL, CASTER, CASTER, Zone::Hand)],
    );
    let mut entry = begin_fixture_resolution(&mut state, Vec::new());
    for step in 0..3 {
        entry.instruction = step;
        assert!(matches!(
            effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
    }
    let created: Vec<&str> = state
        .objects_in(CASTER, Zone::Battlefield)
        .iter()
        .map(|&id| {
            catalog
                .card(&state.card(id).unwrap().definition)
                .unwrap()
                .subtypes[0]
                .as_str()
        })
        .collect();
    assert_eq!(created, vec!["treasure", "food", "clue"]);
}

#[test]
fn indestructible_tapped_token_resolves_and_activates_with_restricted_receipt() {
    use crate::game::artifacts::{ActivationAccess, ManaSpendRestriction, fixture_catalog_v6_with_tokens};
    use crate::game::events::{commit_mana_production, prepare_mana_production, ManaProductionProposal};
    use std::collections::BTreeSet;

    let parent = format!("{SPELL}{ABILITY_SUFFIX}");
    let token_id = format!("token:{parent}:0");
    let mana_ability = format!("{token_id}:mana:0");
    let restriction = ManaSpendRestriction::NonartifactSpellProhibited;
    let bundle = [0,0,0,0,0,1];
    let definition = TokenDefinition {
        id:token_id.clone(), parent_card:SPELL.into(), parent_ability:parent,
        instruction_path:None, definition_sha256:String::new(), name:"Restricted Artifact Token".into(),
        card_types:vec![CardType::Artifact], legendary:false, subtypes:vec!["vibranium".into()],
        colors:vec![], power:None, toughness:None, keywords:vec![Keyword::Indestructible],
        abilities:vec![crate::game::artifacts::fixture_ability(mana_ability.clone(), AbilityKind::Activated {
            activation:ActivationSpec {
                access:ActivationAccess::BattlefieldController, timing:ActivationTiming::Priority,
                cost:ActivationCost {
                    mana:ManaCost{generic:0,colored:[0;6]},
                    tap_source:true, untap_source:false, sacrifice_source:false,
                    exile_source:false, discard_source:false, life_payment:0,
                    energy_payment:0, loyalty_delta:None, crew_power:None,
                    selected_cost:None, station:None,
                },
                result:ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
                spend_restriction:Some(restriction.clone()), requirements:Default::default(),
            },
        },vec![],vec![])],
    };
    let mut malformed=definition.clone();
    malformed.keywords.clear();
    assert!(!malformed.validate_for_pack(6));
    let spell=fixture_definition(SPELL,CardType::Sorcery,vec![],vec![Operation::CreateToken {
        token:token_id, count:1, recipient:None, tapped:true, attacking:false, cleanup:None,
    }]);
    let catalog=fixture_catalog_v6_with_tokens(vec![spell],vec![definition]).unwrap();
    let mut state=fixture_state(&catalog,vec![fixture_card(SPELL,CASTER,CASTER,Zone::Hand)]);
    let entry=begin_fixture_resolution(&mut state,vec![]);
    assert!(matches!(effects::resolve_next_instruction(&mut state,&catalog,&entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)));
    let id=state.objects_in(CASTER,Zone::Battlefield)[0];
    let token=state.card(id).unwrap().reference();
    assert!(state.object(token).unwrap().tapped);
    assert!(layers::current_characteristics(&state,&catalog,token).unwrap().unwrap()
        .has_keyword(Keyword::Indestructible));
    let proposal=ManaProductionProposal {
        actor:CASTER, source:token, ability:mana_ability, paid_tap:true,
        replaced_bundle:bundle, input_spent:None, restriction:Some(restriction.clone()),
    };
    assert!(prepare_mana_production(&state,&catalog,&proposal,&BTreeSet::new()).is_err());
    state.set_tapped(token,false).unwrap();
    let effect=prepare_mana_production(&state,&catalog,&proposal,&BTreeSet::new()).unwrap();
    let mut replay=state.clone();
    let receipt=commit_mana_production(&mut state,&catalog,effect.clone()).unwrap();
    assert_eq!(commit_mana_production(&mut replay,&catalog,effect).unwrap(),receipt);
    assert_eq!(receipt.lots[0].restriction,Some(restriction));
    assert_eq!(receipt.lots[0].provider,token);
    assert_eq!(receipt.lots[0].bundle,bundle);
    assert!(state.object(token).unwrap().tapped);
    assert_eq!(serde_json::to_vec(&state).unwrap(),serde_json::to_vec(&replay).unwrap());
}

#[test]
fn damage_life_floor_caps_result_without_preventing_dealt_damage() {
    use crate::game::artifacts::{fixture_ability, fixture_catalog_v6};
    use crate::game::events::{DamageKeywords, DamageProgress, DamageProposal, DamageSource, LifeReplacementRule, SourceColors};

    let mut source = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    source.abilities.push(fixture_ability(
        format!("{CREATURE}:floor"), AbilityKind::LifeReplacement {
            rule: LifeReplacementRule::ControllerDamageLifeFloor,
        }, vec![], vec![],
    ));
    let catalog = fixture_catalog_v6(vec![source]).unwrap();
    let mut state = fixture_state(&catalog, vec![fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield)]);
    state.player_mut(CASTER).unwrap().life = 3;
    let propose = |controller, target, amount, lifelink| DamageProposal {
        source: DamageSource {
            object: None, controller, colors: SourceColors::default(), protection_creature: None,
            keywords: DamageKeywords { lifelink, prevention_prohibited: true, ..Default::default() },
        },
        target: DamageTarget::Player(target), amount, combat: false,
    };
    let damage = vec![
        propose(OPPONENT, CASTER, 2, false),
        propose(OPPONENT, CASTER, 4, false),
        propose(CASTER, OPPONENT, 1, true),
    ];
    let apply = |state: &mut State| {
        let DamageProgress::Complete(draft) =
            events::prepare_damage_with_catalog(state, &catalog, damage.clone()).unwrap()
        else { panic!("life floor is a result replacement, not a damage prevention choice"); };
        events::commit_damage_with_catalog(state, &catalog, draft).unwrap();
    };
    let mut replay = state.clone();
    apply(&mut state);
    apply(&mut replay);
    assert_eq!(serde_json::to_vec(&state).unwrap(), serde_json::to_vec(&replay).unwrap());
    assert_eq!(state.player(CASTER).unwrap().life, 1);
    let dealt: Vec<_> = events::journal(&state).iter().filter_map(|row| match row.kind {
        EventKind::Damage { target: DamageTarget::Player(CASTER), dealt, .. } => Some(dealt),
        _ => None,
    }).collect();
    let loss: Vec<_> = events::journal(&state).iter().filter_map(|row| match row.kind {
        EventKind::LifeLost { seat: CASTER, amount, .. } => Some(amount),
        _ => None,
    }).collect();
    assert_eq!(dealt, [2, 4]);
    assert_eq!(loss, [2, 1]);
    events::lose_life(&mut state, &catalog, CASTER, 2, None, None).unwrap();
    assert_eq!(state.player(CASTER).unwrap().life, -1);
    apply(&mut state);
    assert_eq!(state.player(CASTER).unwrap().life, -6);
}

#[test]
fn intrinsic_color_definitions_apply_across_the_printed_face_zones() {
    use crate::game::artifacts::{CharacteristicDefinition, fixture_ability, fixture_catalog_v6};
    for all_colors in [false, true] {
        let mut card = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
        card.abilities.push(fixture_ability(
            format!("{CREATURE}:colors"), AbilityKind::CharacteristicDefinition {
                definition: if all_colors { CharacteristicDefinition::AllColors }
                    else { CharacteristicDefinition::Colorless },
            },
            vec![], vec![],
        ));
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let mut state = fixture_state(&catalog, vec![fixture_card(CREATURE, CASTER, CASTER, Zone::Hand)]);
        let mut reference = state.card(state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        for zone in [Zone::Hand, Zone::Stack, Zone::Battlefield, Zone::Graveyard, Zone::Exile] {
            if state.object(reference).unwrap().zone != zone {
                let controller = matches!(zone, Zone::Stack | Zone::Battlefield).then_some(CASTER);
                reference = state.move_object(reference, zone, controller).unwrap();
            }
            let facts = layers::current_characteristics(&state,&catalog,reference).unwrap().unwrap();
            assert_eq!(facts.colors.len(), if all_colors { 5 } else { 0 });
            assert!(facts.has_type(CardType::Creature));
        }
    }
}

#[test]
fn unified_characteristic_colors_follow_active_faces_and_hide_under_manifest() {
    use crate::game::artifacts::{CardFaceDefinition, CardLayout, CharacteristicDefinition,
        fixture_ability, fixture_catalog_v6};
    use crate::game::state::{FaceDownForm, FaceState};

    let mut card = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    card.layout = CardLayout::Transform;
    card.abilities.push(fixture_ability(
        format!("{CREATURE}:static:front:n1"), AbilityKind::CharacteristicDefinition {
            definition: CharacteristicDefinition::AllColors,
        }, vec![], vec![],
    ));
    card.secondary_face = Some(CardFaceDefinition {
        face_id: "back".into(), name: "Back Face".into(), card_types: vec![CardType::Creature],
        legendary: false, basic: false, snow: false, world: false, subtypes: vec![],
        power: Some(2), toughness: Some(2), loyalty: None, defense: None,
        keywords: vec![], colors: vec![], mana_cost: None, aura_enchant: None,
        saga_final_chapter: None,
        abilities: vec![fixture_ability(
            format!("{CREATURE}:static:back:n1"),
            AbilityKind::CharacteristicDefinition { definition: CharacteristicDefinition::Colorless },
            vec![], vec![],
        )],
    });
    let mut duplicate = card.clone();
    duplicate.abilities.push(fixture_ability(
        format!("{CREATURE}:static:front:n2"),
        AbilityKind::CharacteristicDefinition { definition: CharacteristicDefinition::Colorless },
        vec![], vec![],
    ));
    assert!(fixture_catalog_v6(vec![duplicate]).is_err());

    let catalog = fixture_catalog_v6(vec![card]).unwrap();
    let mut state = fixture_state(&catalog, vec![
        fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield),
        fixture_card(CREATURE, CASTER, CASTER, Zone::Library),
    ]);
    let object = state.battlefield().next().unwrap().reference();
    assert_eq!(layers::current_characteristics(&state, &catalog, object).unwrap().unwrap().colors.len(), 5);
    assert_eq!(state.transform_object(&catalog, object).unwrap(), FaceState::Back);
    assert!(layers::current_characteristics(&state, &catalog, object).unwrap().unwrap().colors.is_empty());
    assert_eq!(state.transform_object(&catalog, object).unwrap(), FaceState::Front);
    assert_eq!(layers::current_characteristics(&state, &catalog, object).unwrap().unwrap().colors.len(), 5);

    let library = state.top_of_library(CASTER).unwrap();
    let manifest = events::enter_face_down(&mut state, &catalog, CASTER, library, FaceDownForm::Manifest, None)
        .unwrap().arrival.object;
    let facts = layers::current_characteristics(&state, &catalog, manifest).unwrap().unwrap();
    assert!(facts.colors.is_empty());
    assert!(facts.has_type(CardType::Creature));
}

#[test]
fn destroy_creatures_then_prohibit_only_the_resolvers_lands_next_untap() {
    use crate::game::artifacts::{fixture_catalog_v6, RecipientRef};
    use crate::game::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
    let spell = fixture_definition(SPELL, CardType::Sorcery, vec![], vec![
        Operation::DestructionBatch { batch: DestructionBatch {
            recipients: RecipientRef::Battlefield { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
            } },
            regeneration: RegenerationPolicy::Allowed,
        } },
        Operation::ProhibitControllerLandsNextUntap,
    ]);
    let creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
    let mut state = fixture_state(&catalog, vec![
        fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
        fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Battlefield),
    ]);
    let mut entry = begin_fixture_resolution(&mut state, vec![]);
    effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
    assert!(state.objects_in(OPPONENT, Zone::Battlefield).is_empty());
    assert!(!state.player(CASTER).unwrap().lands_prohibited_next_untap);
    entry.instruction = 1;
    effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
    assert!(state.player(CASTER).unwrap().lands_prohibited_next_untap);
    assert!(!state.player(OPPONENT).unwrap().lands_prohibited_next_untap);
}

#[test]
fn allocated_damage_split_and_multikicker_doses_validate_strictly() {
    use crate::game::artifacts::action_targets::{
        DamageShare, DeclaredTargetGroup, TargetCount, TargetGroup, TargetGroupId,
    };
    use crate::game::artifacts::allocated_damage::AllocatedDamage;
    use crate::game::artifacts::cost::{CostDeclaration, CostSlotId, DeclaredAddon};
    use crate::game::artifacts::fixture_catalog_v6;
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};

    let group_id = TargetGroupId(0);
    let split = AllocatedDamage::Split {
        group: group_id,
        total: 3,
    };
    let declaration = CostDeclaration {
        target_groups: vec![DeclaredTargetGroup {
            group: group_id,
            count: 2,
            controllers: Vec::new(),
        }],
        damage_shares: vec![
            DamageShare {
                group: group_id,
                occurrence: 0,
                amount: 2,
            },
            DamageShare {
                group: group_id,
                occurrence: 1,
                amount: 1,
            },
        ],
        ..CostDeclaration::default()
    };
    assert_eq!(split.doses(&declaration, 2, |_| Ok(0)).unwrap(), vec![2, 1]);
    assert!(split.doses(&declaration, 1, |_| Ok(0)).is_err());

    let kicker = AllocatedDamage::MultiKickerEach {
        group: group_id,
        kicker_slot: CostSlotId(0),
        amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
    };
    let kicker_decl = CostDeclaration {
        target_groups: vec![DeclaredTargetGroup {
            group: group_id,
            count: 3,
            controllers: Vec::new(),
        }],
        addons: vec![DeclaredAddon {
            slot: CostSlotId(0),
            repetitions: 2,
        }],
        ..CostDeclaration::default()
    };
    assert_eq!(
        kicker.doses(&kicker_decl, 3, |_| Ok(4)).unwrap(),
        vec![4, 4, 4]
    );
    let bad_shares = CostDeclaration {
        damage_shares: vec![DamageShare {
            group: group_id,
            occurrence: 0,
            amount: 4,
        }],
        ..kicker_decl
    };
    assert!(kicker.doses(&bad_shares, 3, |_| Ok(4)).is_err());

    // Admission accepts a properly shaped v6 split allocated-damage spell.
    let mut spell = fixture_definition(
        SPELL,
        CardType::Instant,
        Vec::new(),
        vec![Operation::AllocatedDamage { allocation: split }],
    );
    spell.abilities[0].target_groups = vec![TargetGroup {
        division: Some(3),
        ..TargetGroup::new(
            group_id,
            TargetRequirement::AnyTarget,
            TargetCount::Range {
                minimum: 1,
                maximum: 3,
            },
        )
    }];
    assert!(fixture_catalog_v6(vec![spell]).is_ok());
}

#[test]
fn optional_mana_payment_anchors_and_maps_answers_cleanly() {
    use super::optional::{
        OptionalAnswer, answer_from_mana, prepare_optional_mana, validate_optional_mana,
    };
    use crate::game::actions::ResolutionPaymentAnswer;

    let price = ManaCost {
        generic: 2,
        colored: [0; 6],
    };
    let other_price = ManaCost {
        generic: 3,
        colored: [0; 6],
    };
    let mut entry = StackEntry {
        id: StackId(7),
        note: None,
        public_announcement: None,
        paid_cost: None,
        previous_effect_result: None,
        action_announcement: None,
        counter_target_snapshot: None,
        is_copy: false,
        ward_payment: None,
        trigger_context: Default::default(),
        trigger_source_damage: None,
        triggered_modes: Vec::new(),
        triggered_target_groups: Vec::new(),
        triggered_damage_shares: Vec::new(),
        trigger_declaration: None,
        trigger_occurrence: None,
        object: StackObject {
            controller: CASTER,
            kind: StackKind::Spell,
            source: None,
            program: ProgramRef {
                card: SPELL.into(),
                ability: Some(format!("{SPELL}{ABILITY_SUFFIX}")),
            },
            targets: Vec::new(),
        },
        instruction: 0,
        targets_checked: true,
        reflexive_body: Vec::new(),
        reflexive_paid_x: None,
    };
    let target_spell = Some(StackId(5));
    let request = prepare_optional_mana(&entry, OPPONENT, &price, target_spell).unwrap();
    validate_optional_mana(&entry, &request, OPPONENT, &price, target_spell, "mismatch").unwrap();
    assert!(
        validate_optional_mana(&entry, &request, CASTER, &price, target_spell, "payer").is_err()
    );
    assert!(
        validate_optional_mana(
            &entry,
            &request,
            OPPONENT,
            &other_price,
            target_spell,
            "price",
        )
        .is_err()
    );
    assert!(validate_optional_mana(&entry, &request, OPPONENT, &price, None, "target").is_err());
    assert!(prepare_optional_mana(&entry, OPPONENT, &price, Some(entry.id)).is_err());

    entry.targets_checked = false;
    assert!(prepare_optional_mana(&entry, OPPONENT, &price, target_spell).is_err());

    assert_eq!(
        answer_from_mana(&np_rules_effects_core::host::ResolutionPaymentAnswer::Paid([0; 6])),
        OptionalAnswer::Apply
    );
    assert_eq!(
        answer_from_mana(&np_rules_effects_core::host::ResolutionPaymentAnswer::Declined),
        OptionalAnswer::Decline
    );
}

fn entry_token_producer(id: &str, token: &str) -> CardDefinition {
    let mut producer = fixture_definition(id, CardType::Creature, vec![], vec![]);
    producer.abilities.push(crate::game::artifacts::fixture_ability(
        format!("{id}:trigger:token"),
        AbilityKind::Triggered { event: crate::game::artifacts::TriggerEvent::SelfEnteredBattlefield },
        vec![],
        vec![Operation::CreateToken {
            token: token.into(), count: 1, recipient: None,
            tapped: false, attacking: false, cleanup: None,
        }],
    ));
    producer
}

#[test]
fn battlefield_counter_sweep_removes_token_counters_before_exile() {
    use crate::game::artifacts::fixture_catalog_v6_with_tokens;
    use crate::game::artifacts::instruction::{
        PublicZoneRelationAxis, PublicZoneSeatScope, PublicZoneSelection,
    };
    let battlefield = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        ..ObjectPredicate::default()
    };
    let spell = fixture_definition(SPELL, CardType::Sorcery, vec![], vec![Operation::Sequence {
        body: vec![
            Operation::RemoveAllCounters { predicate: battlefield.clone(), counter: None },
            Operation::MovePublicZoneSet { selection: PublicZoneSelection::Filtered {
                origin: Zone::Battlefield,
                destination: Zone::Exile,
                axis: PublicZoneRelationAxis::Controller,
                scope: PublicZoneSeatScope::Any,
                exclude_source: false,
                predicate: ObjectPredicate { token: Some(true), ..battlefield },
                battlefield_controller: None,
                battlefield_tapped: false,
            }},
        ],
    }]);
    let parent_ability = format!("{CREATURE}:trigger:token");
    let token_id = format!("token:{parent_ability}:0");
    let producer = entry_token_producer(CREATURE, &token_id);
    let token_definition = TokenDefinition {
        instruction_path: None, id: token_id.clone(), parent_card: CREATURE.into(),
        parent_ability, definition_sha256: String::new(), name: "Drake Token".into(),
        card_types: vec![CardType::Creature], subtypes: vec!["drake".into()],
        colors: vec![ManaColor::Blue], power: Some(2), toughness: Some(2),
        keywords: vec![], abilities: vec![], legendary: false,
    };
    let catalog = fixture_catalog_v6_with_tokens(vec![spell, producer], vec![token_definition]).unwrap();
    let mut state = fixture_state(&catalog, vec![
        fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
        fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield),
        fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Graveyard),
    ]);
    let token = state.create_token(token_id, OPPONENT).unwrap();
    let permanent = state.card(state.objects_in(CASTER, Zone::Battlefield)[0]).unwrap().reference();
    let graveyard = state.card(state.objects_in(OPPONENT, Zone::Graveyard)[0]).unwrap().reference();
    state.add_counters(token, "fate", 1).unwrap();
    state.add_counters(permanent, "age", 2).unwrap();
    let entry = begin_fixture_resolution(&mut state, vec![]);
    effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
    assert_eq!(state.counter_count(permanent, "age").unwrap(), 0);
    assert_eq!(state.object(permanent).unwrap().zone, Zone::Battlefield);
    assert_eq!(state.object(graveyard).unwrap().zone, Zone::Graveyard);
    let journal = events::journal(&state);
    let removal = journal.iter().position(|event| matches!(&event.kind,
        EventKind::CounterRemoved { subject, counter, amount: 1, .. }
            if *subject == token && counter == "fate"
    )).unwrap();
    let exile = journal.iter().position(|event| matches!(event.kind,
        EventKind::ZoneChanged { from: Some(subject), destination: Zone::Exile, .. }
            if subject == token
    )).unwrap();
    assert!(removal < exile);
}

#[test]
fn post_creation_names_include_the_new_token_and_exclude_opponents_and_nontokens() {
    use crate::game::artifacts::fixture_catalog_v6_with_tokens;
    use crate::game::artifacts::quantity::{AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction};
    let make_token = |parent: &str, parent_ability: String, name: &str, power| {
        TokenDefinition {
            id: format!("token:{parent_ability}:0"), parent_card: parent.into(), parent_ability,
            instruction_path: None, definition_sha256: String::new(), name: name.into(),
            card_types: vec![CardType::Artifact, CardType::Creature], subtypes: vec!["construct".into()],
            colors: vec![], power: Some(power), toughness: Some(power), keywords: vec![],
            abilities: vec![], legendary: false,
        }
    };
    let created = make_token(SPELL, format!("{SPELL}{ABILITY_SUFFIX}"), "Gremlin", 0);
    let prior = make_token(CREATURE, format!("{CREATURE}:trigger:token"), "Servo", 1);
    let spell = fixture_definition(SPELL, CardType::Sorcery, vec![],
        vec![Operation::CreateTokenThenCounters {
            token: created.clone(),
            amount: AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: ObjectPredicate { zones: vec![Zone::Battlefield],
                        controller: crate::game::artifacts::ControllerRelation::ContextController,
                        types_all: vec![CardType::Artifact], token: Some(true),
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::DistinctPublicNames,
                },
                read: ObjectRead::Current,
            },
        }],
    );
    let producer = entry_token_producer(CREATURE, &prior.id);
    let physical = fixture_definition(MOUNTAIN, CardType::Artifact, vec![], vec![]);
    let catalog = fixture_catalog_v6_with_tokens(vec![spell, producer, physical],
        vec![created.clone(), prior.clone()]).unwrap();
    for (controlled, expected) in [(false, 1), (true, 2)] {
        let mut state = fixture_state(&catalog, vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(MOUNTAIN, CASTER, CASTER, Zone::Battlefield),
        ]);
        for _ in 0..2 {
            state.create_token(prior.id.clone(), if controlled { CASTER } else { OPPONENT }).unwrap();
        }
        let entry = begin_fixture_resolution(&mut state, vec![]);
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        let token = state.battlefield().find(|card| card.definition == created.id).unwrap().reference();
        assert_eq!(state.counter_count(token, "+1/+1").unwrap(), expected);
        let journal = events::journal(&state);
        let creation = journal.iter().position(|row| matches!(&row.kind,
            EventKind::TokensCreated { objects, .. } if objects == &[token]
        )).unwrap();
        let placement = journal.iter().position(|row| matches!(&row.kind,
            EventKind::CounterPlaced { subject, amount, .. } if *subject == token && *amount == expected
        )).unwrap();
        assert!(creation < placement);
    }
}

#[test]
fn all_colors_token_reads_the_committed_spell_even_after_it_leaves_the_stack() {
    use crate::game::artifacts::{TriggerEvent, fixture_catalog_v6_with_tokens, library::LibraryInstruction};
    use crate::game::events::{TriggerContext, TriggerId, TriggerReceiptId};
    let parent = format!("{CREATURE}:trigger");
    let token_id = format!("token:{parent}:1");
    let token = TokenDefinition {
        id: token_id.clone(), parent_card: CREATURE.into(), parent_ability: parent.clone(),
        instruction_path: None, definition_sha256: String::new(), name: "Angel Token".into(),
        card_types: vec![CardType::Creature], subtypes: vec!["angel".into()],
        colors: vec![ManaColor::White], power: Some(4), toughness: Some(4),
        keywords: vec![Keyword::Flying, Keyword::Vigilance], abilities: vec![], legendary: false,
    };
    let mut observer = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    let mut trigger = observer.abilities[0].clone();
    trigger.id = parent.clone();
    trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SpellCast {
        predicate: ObjectPredicate { zones: vec![Zone::Stack],
            controller: crate::game::artifacts::ControllerRelation::ContextController,
            minimum_color_count: Some(2), ..ObjectPredicate::default()
        },
    }};
    trigger.instructions = vec![
        Operation::Library { instruction: LibraryInstruction::Scry { count: 1 }},
        Operation::CreateTokenIfCastSpellAllColors { token: token_id.clone() },
    ];
    observer.abilities.push(trigger);
    for expected in [false, true] {
        let mut spell = fixture_definition(
            SPELL, CardType::Sorcery, vec![], vec![Operation::GainLife { amount: 1 }],
        );
        spell.colors = vec![ManaColor::White, ManaColor::Blue, ManaColor::Black, ManaColor::Red];
        if expected { spell.colors.push(ManaColor::Green); }
        spell.color_identity = spell.colors.clone();
        let catalog = fixture_catalog_v6_with_tokens(vec![spell, observer.clone()], vec![token.clone()]).unwrap();
        let mut state = fixture_state(&catalog, vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield),
        ]);
        let mut entry = begin_fixture_resolution(&mut state, vec![]);
        let spell = entry.object.source.unwrap();
        let facts = layers::current_characteristics(&state, &catalog, spell).unwrap().unwrap();
        let cause = events::emit(&mut state, EventKind::SpellCast {
            seat: CASTER, source: spell, origin: Zone::Hand, ability: format!("{SPELL}{ABILITY_SUFFIX}"),
            targets: vec![], spent: [0; 6], spent_sources: vec![], kicker_paid: false,
            warped: false, evoked: false, offering: None, announced_x: None, addons: vec![], default_destination: None, facts: Some(facts),
        }).unwrap();
        state.move_object(spell, Zone::Graveyard, None).unwrap();
        let observer = state.card(state.objects_in(CASTER, Zone::Battlefield)[0]).unwrap().reference();
        entry.object.kind = StackKind::TriggeredAbility;
        entry.object.source = Some(observer);
        entry.object.program = ProgramRef { card: CREATURE.into(), ability: Some(parent.clone()) };
        entry.trigger_context = TriggerContext::Cast { spell, caster: CASTER };
        entry.trigger_occurrence = Some(TriggerReceiptId { id: TriggerId(1), cause, discovery: None });
        // An empty library finishes the scry without a prompt.
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        entry.instruction = 1;
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        assert_eq!(state.battlefield().any(|card| card.definition == token_id), expected);
    }
}

#[test]
fn targeted_counter_removal_preserves_other_objects_and_counter_types() {
    for named in [true, false] {
        let spell = fixture_definition(
            SPELL, CardType::Sorcery, vec![TargetRequirement::Creature],
            vec![Operation::RemoveAllTargetCounters {
                target: 0,
                counter: named.then_some(CounterKind::MinusOneMinusOne),
            }],
        );
        let creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![spell, creature]).unwrap();
        let mut state = fixture_state(&catalog, vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield),
            fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Battlefield),
        ]);
        let chosen = state.card(state.objects_in(CASTER, Zone::Battlefield)[0]).unwrap().reference();
        let other = state.card(state.objects_in(OPPONENT, Zone::Battlefield)[0]).unwrap().reference();
        state.add_counters(chosen, "-1/-1", 1).unwrap();
        state.add_counters(chosen, "fate", 2).unwrap();
        state.add_counters(other, "-1/-1", 1).unwrap();
        let entry = begin_fixture_resolution(&mut state, vec![Target::Object { object: chosen }]);
        assert!(matches!(effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)));
        assert_eq!(state.counter_count(chosen, "-1/-1").unwrap(), 0);
        assert_eq!(state.counter_count(chosen, "fate").unwrap(), if named { 2 } else { 0 });
        assert_eq!(state.counter_count(other, "-1/-1").unwrap(), 1);
    }
}

#[test]
fn remove_all_counters_untap_source_and_self_declaration_restriction_execute_in_v6() {
    use crate::game::artifacts::{TriggerEvent, fixture_catalog_v6};
    use crate::game::combat::declaration_rules::DeclarationRestriction;

    let battlefield_creature = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    };
    let spell = fixture_definition(
        SPELL,
        CardType::Sorcery,
        Vec::new(),
        vec![
            Operation::RemoveAllCounters {
                predicate: battlefield_creature.clone(),
                counter: Some(CounterKind::Fate),
            },
            Operation::RemoveAllCounters {
                predicate: battlefield_creature,
                counter: None,
            },
        ],
    );
    let mut creature = fixture_definition(CREATURE, CardType::Creature, Vec::new(), Vec::new());
    let untap_ability = format!("{CREATURE}:untap");
    let restrict_ability = format!("{CREATURE}:restrict");
    creature.abilities.extend([
        AbilityDefinition {
            id: untap_ability.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            targets: Vec::new(),
            instructions: vec![Operation::UntapSource],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        },
        AbilityDefinition {
            id: restrict_ability.clone(),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            targets: Vec::new(),
            instructions: vec![Operation::GrantSelfDeclarationRestriction {
                restriction: DeclarationRestriction::CantBeBlocked,
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        },
    ]);
    let catalog = fixture_catalog_v6(vec![spell, creature]).unwrap();
    let mut state = fixture_state(
        &catalog,
        vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield),
        ],
    );
    let target = state
        .card(state.objects_in(CASTER, Zone::Battlefield)[0])
        .unwrap()
        .reference();
    state.add_counters(target, "fate", 2).unwrap();
    state.add_counters(target, "+1/+1", 3).unwrap();

    let mut spell_entry = begin_fixture_resolution(&mut state, Vec::new());
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &spell_entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    assert_eq!(state.counter_count(target, "fate").unwrap(), 0);
    assert_eq!(state.counter_count(target, "+1/+1").unwrap(), 3);

    spell_entry.instruction += 1;
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &spell_entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    assert!(state.object(target).unwrap().counters.is_empty());

    // UntapSource untaps tapped source and skips when already untapped.
    state.set_tapped(target, true).unwrap();
    let untap_entry = begin_triggered_resolution(&state, target, CREATURE, &untap_ability, vec![]);
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &untap_entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    assert!(!state.object(target).unwrap().tapped);
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &untap_entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Skipped)
    ));

    // GrantSelfDeclarationRestriction applies CantBeBlocked until end of turn.
    let restrict_entry =
        begin_triggered_resolution(&state, target, CREATURE, &restrict_ability, vec![]);
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &restrict_entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    let facts = layers::current_characteristics(&state, &catalog, target)
        .unwrap()
        .unwrap();
    assert!(
        facts
            .declaration_rules
            .contains(&DeclarationRestriction::CantBeBlocked)
    );
}

#[test]
fn explore_on_empty_library_places_plus_one_counter_without_prompting() {
    use crate::game::artifacts::{TriggerEvent, fixture_catalog_v6};

    let mut creature = fixture_definition(CREATURE, CardType::Creature, Vec::new(), Vec::new());
    let explore_ability = format!("{CREATURE}:explore");
    creature.abilities.push(AbilityDefinition {
        id: explore_ability.clone(),
        kind: AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        targets: Vec::new(),
        instructions: vec![Operation::Explore],
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    });
    let catalog = fixture_catalog_v6(vec![creature]).unwrap();
    let mut state = fixture_state(
        &catalog,
        vec![fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield)],
    );
    assert!(state.objects_in(CASTER, Zone::Library).is_empty());
    let source = state
        .card(state.objects_in(CASTER, Zone::Battlefield)[0])
        .unwrap()
        .reference();
    let entry = begin_triggered_resolution(&state, source, CREATURE, &explore_ability, Vec::new());
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    assert_eq!(state.counter_count(source, "+1/+1").unwrap(), 1);
    assert_eq!(events::journal(&state).iter().filter(|event| matches!(
        event.kind,
        events::EventKind::LibraryAction {
            actor: CASTER, owner: CASTER,
            action: events::LibraryActionKind::Explore {
                subject, creature: true, departed: false,
                revealed_land: false,
                revealed_nonland: false, graveyard: false, counter_placed: true,
            }
        } if subject == source
    )).count(), 1);
    assert!(!events::journal(&state).iter().any(|event| matches!(
        event.kind, events::EventKind::SelectedLibraryRevealed { .. }
    )));
}

#[test]
fn discard_actor_tracks_hand_to_graveyard_and_rejects_other_zone_moves() {
    let spell = fixture_definition(
        SPELL,
        CardType::Instant,
        Vec::new(),
        vec![Operation::GainLife { amount: 1 }],
    );
    let creature = fixture_definition(CREATURE, CardType::Creature, Vec::new(), Vec::new());
    let catalog = load_catalog(spell, creature).unwrap();
    let state = fixture_state(
        &catalog,
        vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield),
        ],
    );
    let in_hand = state
        .card(state.objects_in(CASTER, Zone::Hand)[0])
        .unwrap()
        .reference();
    let on_board = state
        .card(state.objects_in(CASTER, Zone::Battlefield)[0])
        .unwrap()
        .reference();

    let plain = events::ZoneProposal::for_object(&state, in_hand, Zone::Graveyard, None).unwrap();
    assert_eq!(plain.discard_actor, None);
    assert!(!plain.is_opponent_discard());
    assert!(serde_json::to_value(plain).unwrap().get("discard_actor").is_none());

    let forced = plain.with_discard_actor(OPPONENT).unwrap();
    assert_eq!(forced.discard_actor, Some(OPPONENT));
    assert!(forced.is_opponent_discard());
    let round: events::ZoneProposal =
        serde_json::from_value(serde_json::to_value(forced).unwrap()).unwrap();
    assert_eq!(round, forced);

    let self_discard = plain.with_discard_actor(CASTER).unwrap();
    assert!(!self_discard.is_opponent_discard());

    let wrong_dest = events::ZoneProposal::for_object(&state, in_hand, Zone::Exile, None).unwrap();
    assert!(wrong_dest.with_discard_actor(OPPONENT).is_err());
    let wrong_origin =
        events::ZoneProposal::for_object(&state, on_board, Zone::Graveyard, None).unwrap();
    assert!(wrong_origin.with_discard_actor(OPPONENT).is_err());
}

#[test]
fn investigate_sequential_creates_clues_and_publishes_distinct_events() {
    use crate::game::artifacts::instruction::InvestigateCount;
    use crate::game::artifacts::quantity::AmountExpr;
    use crate::game::artifacts::token::predefined_token_by_profile;
    use crate::game::artifacts::{ActivationAccess, fixture_catalog_v6_with_tokens};
    use crate::game::events::EventKind;

    let parent_ability = format!("{SPELL}{ABILITY_SUFFIX}");
    let spec = predefined_token_by_profile("two_sac_draw_card_v1").expect("clue spec");
    let make_clue = |index: usize| {
        let token_id = format!("token:{parent_ability}:{index}");
        TokenDefinition {
            instruction_path: None,
            id: token_id.clone(),
            parent_card: SPELL.into(),
            parent_ability: parent_ability.clone(),
            definition_sha256: String::new(),
            name: "Clue".into(),
            card_types: spec.card_types.to_vec(),
            subtypes: vec![spec.subtype.into()],
            colors: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            abilities: vec![AbilityDefinition {
                id: format!("{token_id}:{}", spec.ability_suffix),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: spec.timing,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: spec.generic,
                                colored: [0; 6],
                            },
                            tap_source: spec.tap_source,
                            untap_source: false,
                            sacrifice_source: true,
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
                        requirements: Default::default(),
                    },
                },
                targets: Vec::new(),
                instructions: vec![Operation::Draw { amount: 1 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            legendary: false,
        }
    };
    let clue_0 = make_clue(0);
    let clue_1 = make_clue(1);
    let spell = fixture_definition(
        SPELL,
        CardType::Sorcery,
        Vec::new(),
        vec![
            Operation::InvestigateSequential {
                clue_token: clue_0.id.clone(),
                count: InvestigateCount::Amount {
                    expr: AmountExpr::Fixed(3),
                },
            },
            Operation::InvestigateSequential {
                clue_token: clue_1.id.clone(),
                count: InvestigateCount::OpponentsWithLargerHands,
            },
        ],
    );
    let catalog = fixture_catalog_v6_with_tokens(vec![spell], vec![clue_0, clue_1]).unwrap();
    let mut state = fixture_state(
        &catalog,
        vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(SPELL, OPPONENT, OPPONENT, Zone::Hand),
            fixture_card(SPELL, OPPONENT, OPPONENT, Zone::Hand),
        ],
    );
    let mut entry = begin_fixture_resolution(&mut state, Vec::new());

    // Fixed count = 3: 3 Clue tokens and 3 distinct TokensCreated events.
    entry.instruction = 0;
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    assert_eq!(state.objects_in(CASTER, Zone::Battlefield).len(), 3);
    let created_events: Vec<_> = events::journal(&state)
        .iter()
        .filter(|ev| matches!(ev.kind, EventKind::TokensCreated { .. }))
        .collect();
    assert_eq!(created_events.len(), 3);
    for ev in &created_events {
        match &ev.kind {
            EventKind::TokensCreated { objects, .. } => assert_eq!(objects.len(), 1),
            _ => unreachable!(),
        }
    }

    // OpponentsWithLargerHands: OPPONENT has 2 cards in hand, CASTER has 0 -> 1 more Clue & event.
    entry.instruction = 1;
    assert!(matches!(
        effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)
    ));
    assert_eq!(state.objects_in(CASTER, Zone::Battlefield).len(), 4);
    let created_events_after = events::journal(&state)
        .iter()
        .filter(|ev| matches!(ev.kind, EventKind::TokensCreated { .. }))
        .count();
    assert_eq!(created_events_after, 4);
}

#[test]
fn spell_protection_grant_resolves_with_draw_and_expires_at_cleanup() {
    use crate::game::artifacts::fixture_catalog_v6;
    use crate::game::artifacts::protection::ProtectionQuality;
    use crate::game::effects::stateful_tests::{cast, command, pass_round, rejected, target};

    let protection = Operation::ModifyTarget {
        target: 0,
        modifier: Modifier {
            power: 0,
            toughness: 0,
            keywords: Vec::new(),
            remove_keywords: Vec::new(),
            protection: vec![ProtectionQuality::Artifact],
            granted_abilities: Vec::new(),
        },
        condition: None,
    };
    let mut spell = fixture_definition(
        SPELL,
        CardType::Instant,
        vec![TargetRequirement::Creature],
        vec![Operation::Sequence {
            body: vec![protection, Operation::Draw { amount: 1 }],
        }],
    );
    spell.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
    let creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    let catalog = Arc::new(fixture_catalog_v6(vec![spell, creature]).unwrap());
    let mut game = Game::from_checked_fixture(catalog.clone(), fixture(vec![
        fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
        fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Battlefield),
        fixture_card(CREATURE, CASTER, CASTER, Zone::Library),
    ])).unwrap();
    let reference = |game: &Game, seat, zone| {
        game.state.card(game.state.objects_in(seat, zone)[0]).unwrap().reference()
    };
    let source = reference(&game, CASTER, Zone::Hand);
    let subject = reference(&game, OPPONENT, Zone::Battlefield);
    let invalid = command(
        &game,
        CASTER,
        |action| matches!(action, Action::Cast { source: live, .. } if *live == source),
        target(Target::Player { seat: OPPONENT }),
    );
    assert_eq!(rejected(&mut game, &invalid).code, ErrorCode::InvalidSelection);

    cast(&mut game, CASTER, source, Some(Target::Object { object: subject }));
    pass_round(&mut game);
    let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
    assert_eq!(game.state.objects_in(CASTER, Zone::Hand).len(), 1);
    let protection = |game: &Game| {
        layers::current_characteristics(&game.state, &catalog, subject)
            .unwrap().unwrap().protection
    };
    assert_eq!(protection(&game), [ProtectionQuality::Artifact]);
    layers::expire_end_of_turn(&mut game.state);
    assert!(protection(&game).is_empty());
}

#[test]
fn named_transform_trigger_resolves_its_secondary_program_through_restore() {
    use crate::game::artifacts::{CardFaceDefinition, CardLayout, TriggerEvent, fixture_ability, fixture_catalog_v6};
    use crate::game::effects::stateful_tests::{command, pass_round};
    use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
    use crate::game::state::FaceState;

    let activate_id = format!("{CREATURE}:transform");
    let back_activate_id = format!("{CREATURE}:transform:back");
    let trigger_id = format!("{CREATURE}:trigger:back");
    let front_trigger_id = format!("{CREATURE}:trigger:front");
    let mut creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    creature.name = "Day Example // Night Example".into();
    creature.layout = CardLayout::Transform;
    let transform = |id| fixture_ability(id,
        AbilityKind::Activated { activation: ActivationSpec {
            access: Default::default(),
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                mana: ManaCost { generic: 0, colored: [0; 6] },
                tap_source: false, untap_source: false, sacrifice_source: false,
                exile_source: false, discard_source: false, life_payment: 0, energy_payment: 0,
                loyalty_delta: None, crew_power: None, selected_cost: None, station: None,
            },
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: Default::default(),
        }}, vec![], vec![Operation::Transform { target: None }]);
    creature.abilities.push(transform(activate_id.clone()));
    let sub = |timing| Subscription {
        source: SourceRoster::Battlefield, timing, cardinality: Cardinality::EachMember,
        limit: None, intervening: None,
    };
    creature.abilities.push(fixture_ability(front_trigger_id.clone(), AbilityKind::Triggered {
        event: TriggerEvent::Subscriptions(vec![
            sub(Timing::Zone {
                transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                token: None, mana_value_at_most: None, equipped: None,
            }),
            sub(Timing::SourceTransformedInto { name: "Day Example".into() }),
        ]),
    }, vec![], vec![Operation::Draw { amount: 1 }]));
    creature.secondary_face = Some(CardFaceDefinition {
        face_id: "Night Example".into(), name: "Night Example".into(),
        card_types: vec![CardType::Creature], legendary: false, basic: false,
        snow: false, world: false, subtypes: vec![], power: Some(3), toughness: Some(3),
        loyalty: None, defense: None, keywords: vec![], colors: vec![ManaColor::Red],
        mana_cost: None, aura_enchant: None, saga_final_chapter: None,
        abilities: vec![fixture_ability(trigger_id.clone(),
            AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::SourceTransformedInto { name: "Night Example".into() },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }) }, vec![], vec![Operation::Draw { amount: 1 }]), transform(back_activate_id.clone())],
    });
    let mut wrong_title = creature.clone();
    wrong_title.name = "Day Example // Alternate Back".into();
    assert!(fixture_catalog_v6(vec![wrong_title]).is_err());
    let mut wrong = creature.clone();
    let ability = &mut wrong.secondary_face.as_mut().unwrap().abilities[0];
    let AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) } = &mut ability.kind
        else { panic!("test needs the secondary transform trigger") };
    subscription.timing = Timing::SourceTransformedInto { name: "Day Example".into() };
    assert!(fixture_catalog_v6(vec![wrong]).is_err());

    let catalog = Arc::new(fixture_catalog_v6(vec![creature]).unwrap());
    let mut game = Game::from_checked_fixture(catalog.clone(), fixture(vec![
        fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield),
        fixture_card(CREATURE, CASTER, CASTER, Zone::Library),
        fixture_card(CREATURE, CASTER, CASTER, Zone::Library),
        fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Battlefield),
    ])).unwrap();
    let source = game.state.card(game.state.objects_in(CASTER, Zone::Battlefield)[0]).unwrap().reference();
    let activate = |game: &mut Game, id: &str| {
        let activate = command(game, CASTER, |action| matches!(action,
            Action::Activate { source: object, ability } if *object == source && ability == id),
            Selection { choices: vec![] });
        game.submit(&activate).unwrap();
    };
    activate(&mut game, &activate_id);
    pass_round(&mut game);
    let [trigger] = scheduler::stack(&game.state) else { panic!("expected one secondary trigger") };
    assert_eq!(trigger.object.source, Some(source));
    assert_eq!(trigger.object.program.ability.as_deref(), Some(trigger_id.as_str()));
    let cause = trigger.trigger_occurrence.unwrap().cause;
    assert!(matches!(
        events::event_at(&game.state, cause).map(|row| &row.kind),
        Some(EventKind::PermanentTransformed { before, after, .. })
            if before.reference == source && after.reference == source && after.name == "Night Example"
    ));

    let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
    pass_round(&mut game);
    pass_round(&mut restored);
    assert_eq!(game.snapshot(), restored.snapshot());
    assert_eq!(game.state.objects_in(CASTER, Zone::Hand).len(), 1);
    assert!(scheduler::stack(&game.state).is_empty());

    activate(&mut game, &back_activate_id);
    pass_round(&mut game);
    let [trigger] = scheduler::stack(&game.state) else { panic!("expected one primary trigger") };
    assert_eq!(trigger.object.source, Some(source));
    assert_eq!(trigger.object.program.ability.as_deref(), Some(front_trigger_id.as_str()));
    let cause = trigger.trigger_occurrence.unwrap().cause;
    assert!(matches!(
        events::event_at(&game.state, cause).map(|row| &row.kind),
        Some(EventKind::PermanentTransformed { before, after, from_face: FaceState::Back,
            to_face: FaceState::Front }) if before.reference == source
                && after.reference == source && after.name == "Day Example // Night Example"
    ));
    let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
    pass_round(&mut game);
    pass_round(&mut restored);
    assert_eq!(game.snapshot(), restored.snapshot());
    assert_eq!(game.state.objects_in(CASTER, Zone::Hand).len(), 2);
    assert!(scheduler::stack(&game.state).is_empty());
}

#[test]
fn animation_state_trigger_keeps_its_source_guard_after_the_opposing_creature_leaves() {
    use crate::game::artifacts::{TriggerEvent, fixture_ability, fixture_catalog_v6};
    use crate::game::artifacts::object_predicate::{ControllerRelation, PowerBound};
    use crate::game::artifacts::quantity::{ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction};
    use crate::game::effects::stateful_tests::pass_round;
    use crate::game::events::{Cardinality, InterveningCondition, SourceRoster, Subscription, Timing};

    let mut enchantment = fixture_definition(SPELL, CardType::Enchantment, vec![], vec![]);
    enchantment.abilities.push(fixture_ability(format!("{SPELL}:state"),
        AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember, limit: None,
            timing: Timing::StateCondition { condition: PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source, minimum: 1,
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield, reduction: QueryReduction::Count,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                        controller: ControllerRelation::Opponent, power: Some(PowerBound::AtLeast(4)),
                        ..ObjectPredicate::default()
                    },
                },
            }},
            intervening: Some(InterveningCondition::Public {
                condition: PublicCondition::ObjectMatches {
                    subject: ConditionSubject::Source,
                    predicate: ObjectPredicate { zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Enchantment], ..Default::default() },
                },
            }),
        }) }, vec![], vec![Operation::ModifySourceCharacteristics {
            protection_color: None,
            base_power: Some(4), base_toughness: Some(4), card_types: Some(vec![CardType::Creature]),
            colors: None, subtypes: Some(vec!["beast".into()]), keywords: vec![], retain_types: false,
            retain_creature_subtypes: false, remove_all_abilities: false, persistent: true,
        }]));
    let mut creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    creature.power = Some(4);
    creature.toughness = Some(4);
    let catalog = Arc::new(fixture_catalog_v6(vec![enchantment, creature]).unwrap());

    let game = |owner| Game::from_checked_fixture(catalog.clone(), fixture(vec![
        fixture_card(SPELL, CASTER, CASTER, Zone::Battlefield),
        fixture_card(CREATURE, owner, owner, Zone::Battlefield),
    ])).unwrap();
    assert!(scheduler::stack(&game(CASTER).state).is_empty());
    let mut game = game(OPPONENT);
    assert_eq!(scheduler::stack(&game.state).len(), 1);
    let source = game.state.card(game.state.objects_in(CASTER, Zone::Battlefield)[0]).unwrap().reference();
    let opponent = game.state.card(game.state.objects_in(OPPONENT, Zone::Battlefield)[0]).unwrap().reference();
    let proposal = events::ZoneProposal::for_object(&game.state, opponent, Zone::Graveyard, None).unwrap();
    events::move_zone(&mut game.state, &catalog, proposal).unwrap();
    pass_round(&mut game);
    let facts = layers::current_characteristics(&game.state, &catalog, source).unwrap().unwrap();
    assert_eq!(facts.types, [CardType::Creature]);
    assert_eq!(facts.power, Some(4));
    assert!(scheduler::stack(&game.state).is_empty());
}

#[test]
fn opposing_discard_life_loss_uses_the_causing_actor_after_restore() {
    use crate::game::artifacts::{RecipientRef, TriggerEvent, fixture_ability, fixture_catalog_v6};
    use crate::game::artifacts::quantity::AmountExpr;
    use crate::game::artifacts::recipient::{CompanionGain, LifeBatch};
    use crate::game::effects::stateful_tests::{cast, pass_round};

    let mut reaction = fixture_definition(CREATURE, CardType::Sorcery, vec![],
        vec![Operation::Draw { amount: 1 }]);
    reaction.abilities.push(fixture_ability(format!("{CREATURE}:discard"),
        AbilityKind::Triggered { event: TriggerEvent::SelfDiscardedByOpponentEffect },
        vec![], vec![Operation::LifeBatch { batch: LifeBatch {
            amount: AmountExpr::Fixed(5), losers: RecipientRef::ContextPlayer, gain: CompanionGain::None,
        }}]));
    let mut spell = fixture_definition(SPELL, CardType::Sorcery, vec![],
        vec![Operation::DiscardHands { players: RecipientRef::AllPlayers, random_count: None }]);
    spell.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
    let catalog = Arc::new(fixture_catalog_v6(vec![spell, reaction]).unwrap());
    let mut game = Game::from_checked_fixture(catalog.clone(), fixture(vec![
        fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
        fixture_card(CREATURE, CASTER, CASTER, Zone::Hand),
        fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Hand),
    ])).unwrap();
    let spell = game.state.card(game.state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
    cast(&mut game, CASTER, spell, None);
    pass_round(&mut game);
    let [trigger] = scheduler::stack(&game.state) else { panic!("expected one opponent-effect discard trigger") };
    assert_eq!(trigger.object.controller, OPPONENT);
    let cause = trigger.trigger_occurrence.unwrap().cause;
    assert!(matches!(events::event_at(&game.state, cause).map(|row| &row.kind),
        Some(EventKind::EffectDiscarded { actor: CASTER, owner: OPPONENT, .. })));
    let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
    pass_round(&mut game);
    pass_round(&mut restored);
    assert_eq!(game.snapshot(), restored.snapshot());
    assert_eq!(game.state.player(CASTER).unwrap().life, 35);
    assert_eq!(game.state.player(OPPONENT).unwrap().life, 40);
}

#[test]
fn renown_resolution_publishes_one_status_receipt_and_queues_the_source_observer() {
    use crate::game::artifacts::{TriggerEvent, fixture_ability, fixture_catalog_v6};
    use crate::game::effects::stateful_tests::{cast, pass_round};
    use crate::game::events::{Cardinality, SourceRoster, Subscription, Timing};

    let mut creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
    creature.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
    creature.abilities.push(fixture_ability(format!("{CREATURE}:entry"),
        AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
        vec![], vec![Operation::Renown { amount: 1 }],
    ));
    creature.abilities.push(fixture_ability(format!("{CREATURE}:renowned"),
        AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, timing: Timing::Renowned { self_only: true },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }) }, vec![], vec![Operation::Draw { amount: 1 }],
    ));
    let catalog = Arc::new(fixture_catalog_v6(vec![creature]).unwrap());
    let mut game = Game::from_checked_fixture(catalog.clone(), fixture(vec![
        fixture_card(CREATURE, CASTER, CASTER, Zone::Hand),
        fixture_card(CREATURE, CASTER, CASTER, Zone::Library),
        fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Battlefield),
    ])).unwrap();
    let hand = game.state.card(game.state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
    cast(&mut game, CASTER, hand, None);
    pass_round(&mut game);
    pass_round(&mut game);
    let permanent = game.state.card(game.state.objects_in(CASTER, Zone::Battlefield)[0]).unwrap().reference();
    assert!(game.state.is_renowned(permanent));
    assert_eq!(game.state.counter_count(permanent, "+1/+1").unwrap(), 1);
    let [trigger] = scheduler::stack(&game.state) else { panic!("expected only the self-renown observer") };
    assert_eq!(trigger.object.source, Some(permanent));
    let cause = trigger.trigger_occurrence.unwrap().cause;
    assert!(matches!(events::event_at(&game.state, cause).map(|row| &row.kind),
        Some(EventKind::BecameRenowned { permanent: facts }) if facts.reference == permanent));
    let mut duplicate = game.state.clone();
    assert!(events::publish_renown(&mut duplicate, &catalog, permanent, None).is_err());
    let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
    pass_round(&mut game);
    pass_round(&mut restored);
    assert_eq!(game.snapshot(), restored.snapshot());
    assert_eq!(game.state.objects_in(CASTER, Zone::Hand).len(), 1);
}

#[cfg(test)]
mod ward_continuations {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::continuous::{
        ContinuousModifier, GrantedAbility, QualifiedContinuousModifier, RecipientBinding,
        WardSacrificeScope,
    };
    use crate::game::artifacts::fixture_catalog_v6;
    use crate::game::effects::stateful_tests::{cast, command, pass, pass_round, rejected};

    const BOUNCE: &str = "60000000-0000-0000-0000-000000000041";
    const LAND: &str = "60000000-0000-0000-0000-000000000042";

    fn ward_game(grants: Vec<GrantedAbility>) -> (Arc<Catalog>, Game, ObjectRef, ObjectRef) {
        ward_game_with_cards(grants, Vec::new())
    }

    fn ward_game_with_cards(
        grants: Vec<GrantedAbility>, extra: Vec<FixtureCard>,
    ) -> (Arc<Catalog>, Game, ObjectRef, ObjectRef) {
        let mut warded = fixture_definition(CREATURE, CardType::Creature, Vec::new(), Vec::new());
        warded.abilities.push(crate::game::artifacts::fixture_ability(
            format!("{CREATURE}:printed-ward"),
            AbilityKind::QualifiedContinuous {
                modifier: QualifiedContinuousModifier {
                    base: ContinuousModifier {
                        recipients: RecipientBinding::SourceObject {
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                ..Default::default()
                            },
                        },
                        modifier: Modifier {
                            granted_abilities: Vec::new(),
                            power: 0, toughness: 0, keywords: Vec::new(),
                            remove_keywords: Vec::new(), protection: Vec::new(),
                        },
                    },
                    condition: None, quantity: None,
                    recipient_quantity: None, exclude_recipient_from_quantity: false,
                    form: None, form_changes: Vec::new(), protection: Vec::new(),
                    declaration_rules: Vec::new(), hexproof_from: Vec::new(),
                    hexproof_from_qualities: Vec::new(), granted_abilities: grants,
                    all_creature_types: false, control_change: None,
                    leveler_bands: None, station_symbols: None,
                },
            },
            Vec::new(),
            Vec::new(),
        ));
        let mut incoming = fixture_definition(SPELL, CardType::Instant,
            vec![TargetRequirement::Creature], vec![Operation::Damage { target: 0, amount: 1 }]);
        let mut bounce = fixture_definition(BOUNCE, CardType::Instant,
            vec![TargetRequirement::Creature], vec![Operation::ReturnToHand { target: 0 }]);
        for definition in [&mut incoming, &mut bounce] {
            definition.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        }
        let mut land = fixture_definition(LAND, CardType::Land, Vec::new(), Vec::new());
        land.name = "Mountain fixture".into();
        land.basic = true;
        land.subtypes = vec!["mountain".into()];
        land.colors.clear();
        land.mana_cost = None;
        land.abilities = vec![crate::game::artifacts::fixture_ability(
            format!("{LAND}:mana"),
            AbilityKind::Activated {
                activation: ActivationSpec {
                    access: Default::default(),
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost { generic: 0, colored: [0; 6] },
                        tap_source: true,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        energy_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 1, 0, 0])),
                    spend_restriction: None,
                    requirements: Default::default(),
                },
            },
            Vec::new(),
            Vec::new(),
        )];
        let catalog = Arc::new(fixture_catalog_v6(vec![incoming, warded, bounce, land]).unwrap());
        let mut cards = vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(BOUNCE, CASTER, CASTER, Zone::Hand),
            fixture_card(BOUNCE, OPPONENT, OPPONENT, Zone::Hand),
            fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Battlefield),
            fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield),
            fixture_card(LAND, CASTER, CASTER, Zone::Battlefield),
        ];
        cards.extend(extra);
        let game = Game::from_checked_fixture(catalog.clone(), fixture(cards)).unwrap();
        let source = object(&game, CASTER, Zone::Hand, SPELL);
        let ward = object(&game, OPPONENT, Zone::Battlefield, CREATURE);
        (catalog, game, source, ward)
    }

    fn object(game: &Game, seat: SeatId, zone: Zone, definition: &str) -> ObjectRef {
        game.state.objects_in(seat, zone).iter().find_map(|&id| {
            let card = game.state.card(id)?;
            (card.definition == definition).then(|| card.reference())
        }).unwrap()
    }

    fn answer(game: &Game, value: &str, payment: Option<(&str, ObjectRef)>) -> Command {
        let mut selection = Selection {
            choices: vec![ChoiceInput {
                slot: "ward_payment".into(),
                values: vec![ChoiceValue::Option { id: value.into() }],
            }],
        };
        if let Some((slot, object)) = payment {
            selection.choices.push(ChoiceInput {
                slot: slot.into(), values: vec![ChoiceValue::CostObject { object }],
            });
        }
        command(game, CASTER, |action| *action == Action::Choose, selection)
    }

    fn ward_offer(game: &Game) -> crate::game::wire::Offer {
        let decision = game.observe(Viewer::Seat(CASTER)).unwrap().decision.unwrap();
        decision.offers.into_iter().find(|offer| {
            matches!(offer.action, Action::Choose)
                && offer.choices.iter().any(|slot| slot.id == "ward_payment")
        }).unwrap()
    }

    fn offered_answer(game: &Game, value: &str, payment: Option<(&str, ObjectRef)>) -> Command {
        let command = answer(game, value, payment);
        let offer = ward_offer(game);
        for choice in &command.selection.choices {
            let slot = offer.choices.iter().find(|slot| slot.id == choice.slot).unwrap();
            assert!(choice.values.iter().all(|value| slot.accepts(value)));
        }
        command
    }

    #[test]
    fn evidence_ward_revalidates_distinct_own_graveyard_cards_and_total_on_restore() {
        let mut cards = vec![fixture_card(CREATURE, OPPONENT, OPPONENT, Zone::Graveyard)];
        cards.extend((0..4).map(|_| fixture_card(CREATURE, CASTER, CASTER, Zone::Graveyard)));
        let (catalog, mut game, source, ward) =
            ward_game_with_cards(vec![GrantedAbility::WardCollectEvidence { minimum:4 }], cards);
        cast(&mut game, CASTER, source, Some(Target::Object { object: ward }));
        pass_round(&mut game);
        let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        let own:Vec<_> = game.state.objects_in(CASTER, Zone::Graveyard).iter()
            .map(|&id| game.state.card(id).unwrap().reference()).collect();
        let foreign = object(&game, OPPONENT, Zone::Graveyard, CREATURE);
        let selection = |game: &Game, evidence: &[ObjectRef]| {
            let mut payment = answer(game, "pay", None);
            payment.selection.choices.push(ChoiceInput {
                slot:"ward_evidence".into(),
                values:evidence.iter().map(|&object| ChoiceValue::CostObject { object }).collect(),
            });
            payment
        };
        for invalid in [vec![own[0]], vec![own[0];4], vec![own[0],own[1],own[2],foreign]] {
            let command = selection(&game, &invalid);
            assert_eq!(rejected(&mut game, &command).code, ErrorCode::InvalidSelection);
        }
        game.submit(&selection(&game, &own)).unwrap();
        assert!(own.iter().all(|object| game.state.card(object.id).unwrap().zone == Zone::Exile));
        assert_eq!(game.state.card(foreign.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(scheduler::stack(&game.state).len(), 1);
        Game::restore(catalog, game.snapshot()).unwrap();
    }

    #[test]
    fn alternative_ward_keeps_discard_and_mana_payments_exclusive() {
        for pay_mana in [false, true] {
            let (catalog, mut game, source, ward) = ward_game_with_cards(
                vec![GrantedAbility::WardDiscardOrGeneric { generic:2 }],
                vec![fixture_card(LAND, CASTER, CASTER, Zone::Battlefield)],
            );
            if pay_mana {
                let lands:Vec<_> = game.state.objects_in(CASTER, Zone::Battlefield).iter()
                    .filter_map(|&id| game.state.card(id).filter(|card| card.definition == LAND))
                    .map(|card| card.reference()).collect();
                for land in lands {
                    let command = command(&game, CASTER, |action| {
                        matches!(action, Action::Activate { source, .. } if *source == land)
                    }, Selection::default());
                    game.submit(&command).unwrap();
                }
            }
            cast(&mut game, CASTER, source, Some(Target::Object { object: ward }));
            pass_round(&mut game);
            let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            let card = object(&game, CASTER, Zone::Hand, BOUNCE);
            let offer = ward_offer(&game);
            let discard = offer.choices.iter().find(|slot| slot.id == "ward_discard").unwrap();
            assert_eq!((discard.min, discard.max), (0, 1));
            assert!(discard.accepts(&ChoiceValue::CostObject { object: card }));
            if pay_mana {
                let mixed = offered_answer(&game, "pay_mana", Some(("ward_discard", card)));
                let error = rejected(&mut game, &mixed);
                assert_eq!(error.code, ErrorCode::InvalidSelection);
                assert_eq!(error.detail, "Ward mana payment cannot also choose a discard");
            }
            let missing_discard = offered_answer(&game, "pay_discard", None);
            let error = rejected(&mut game, &missing_discard);
            assert_eq!(error.code, ErrorCode::InvalidSelection);
            assert_eq!(error.detail, "Select distinct cards from hand to discard for Ward");

            let command = if pay_mana {
                offered_answer(&game, "pay_mana", None)
            } else {
                offered_answer(&game, "pay_discard", Some(("ward_discard", card)))
            };
            game.submit(&command).unwrap();
            assert_eq!(scheduler::stack(&game.state).len(), 1);
            assert_eq!(game.state.card(card.id).unwrap().zone, if pay_mana { Zone::Hand } else { Zone::Graveyard });
            assert_eq!(game.state.player(CASTER).unwrap().mana, [0; 6]);
            Game::restore(catalog, game.snapshot()).unwrap();
        }
    }

    #[test]
    fn random_discard_ward_quotes_only_the_answer_and_replays_the_paid_card() {
        let (catalog, mut game, source, ward) = ward_game_with_cards(
            vec![GrantedAbility::WardDiscardRandom],
            vec![fixture_card(BOUNCE, CASTER, CASTER, Zone::Hand)],
        );
        cast(&mut game, CASTER, source, Some(Target::Object { object: ward }));
        pass_round(&mut game);
        let snapshot = game.snapshot();
        let mut replay = Game::restore(catalog, snapshot.clone()).unwrap();
        let offer = ward_offer(&game);
        assert_eq!(offer.choices.len(), 1);
        assert_eq!(offer.choices[0].id, "ward_payment");
        let card = object(&game, CASTER, Zone::Hand, BOUNCE);
        // A malformed payment must reach the engine's rejection path.
        let forged = answer(&game, "pay", Some(("ward_discard", card)));
        assert_eq!(rejected(&mut game, &forged).code, ErrorCode::InvalidSelection);
        assert_eq!(game.snapshot(), snapshot);
        let payment = offered_answer(&game, "pay", None);
        game.submit(&payment).unwrap();
        replay.submit(&payment).unwrap();
        assert_eq!(game.snapshot(), replay.snapshot());
        assert_eq!(game.state.objects_in(CASTER, Zone::Graveyard).len(), 1);
        assert_eq!(scheduler::stack(&game.state).len(), 1);
    }

    #[test]
    fn announced_discard_ward_survives_its_source_and_decline_counters_without_targeting() {
        let (catalog, mut game, source, ward) = ward_game(vec![GrantedAbility::WardDiscardOne]);
        cast(&mut game, CASTER, source, Some(Target::Object { object: ward }));
        let initial = scheduler::stack(&game.state)[0].id;
        let trigger = scheduler::stack(&game.state)[1].id;
        assert!(scheduler::stack(&game.state)[1].object.targets.is_empty());
        assert_eq!(scheduler::stack(&game.state)[1].object.controller, OPPONENT);
        assert!(game.observe(Viewer::Seat(CASTER)).unwrap().stack.iter().any(|item| {
            item.id == trigger && item.name.as_deref() == Some("Ward")
        }));
        // The nonactive player can respond. Their own spell doesn't trigger their Ward.
        pass(&mut game);
        let response = object(&game, OPPONENT, Zone::Hand, BOUNCE);
        cast(&mut game, OPPONENT, response, Some(Target::Object { object: ward }));
        assert_eq!(scheduler::stack(&game.state).len(), 3);
        pass_round(&mut game);
        assert!(game.state.object(ward).is_err());
        assert_eq!(scheduler::stack(&game.state).last().unwrap().id, trigger);
        pass_round(&mut game);
        assert_eq!(game.decision_owner(), Some(CASTER));
        assert!(game.observe(Viewer::Seat(OPPONENT)).unwrap().decision.is_none());

        // Restore and submit the same recorded answer independently.
        let snapshot = game.snapshot();
        let mut replay = Game::restore(catalog.clone(), snapshot.clone()).unwrap();
        let original = serde_json::to_string(&snapshot).unwrap();
        let forged = original.replacen(
            r#""ward_payment":{"kind":"discard","count":1}"#,
            r#""ward_payment":{"kind":"discard","count":2}"#, 1,
        );
        assert_ne!(original, forged);
        assert!(Game::restore(catalog.clone(), serde_json::from_str(&forged).unwrap()).is_err());

        let mut forged_result = serde_json::to_value(&snapshot).unwrap();
        forged_result["state"]["scheduler"]["stack"][1]["previous_effect_result"] =
            serde_json::json!({
                "stack": trigger,
                "actor": OPPONENT,
                "authored": {"root":0,"children":[]},
                "result":{"owner_library_shuffle":{"departure":1,"shuffle":2}}
            });
        let forged_result = serde_json::from_value(forged_result).unwrap();
        let error = match Game::restore(catalog.clone(), forged_result) {
            Ok(_) => panic!("Ward accepted an ordinary instruction result"),
            Err(error) => error,
        };
        assert_eq!(error.code, ErrorCode::InvalidState);
        assert_eq!(error.detail, "Scheduler-owned stack entry cannot retain an instruction result");

        let card = object(&game, CASTER, Zone::Hand, BOUNCE);
        let mixed = offered_answer(&game, "decline", Some(("ward_discard", card)));
        let error = rejected(&mut game, &mixed);
        assert_eq!(error.code, ErrorCode::InvalidSelection);
        assert_eq!(error.detail, "Declining Ward cannot submit a payment");

        let answer = offered_answer(&game, "decline", None);
        game.submit(&answer).unwrap();
        replay.submit(&answer).unwrap();
        assert_eq!(game.snapshot(), replay.snapshot());
        assert!(scheduler::stack(&game.state).is_empty());
        let journal = events::journal(&game.state);
        assert!(journal.iter().any(|row| matches!(
            row.kind, EventKind::Scheduler(SchedulerEvent::StackCountered { stack, by })
                if (stack, by) == (initial, trigger)
        )));
        assert_eq!(journal.iter().filter(|row| matches!(
            row.kind, EventKind::Scheduler(SchedulerEvent::WardAnswered {
                ward, against, payer: CASTER, paid: false
            }) if (ward, against) == (trigger, initial)
        )).count(), 1);
        Game::restore(catalog, game.snapshot()).unwrap();
    }

    #[test]
    fn ward_private_payment_rejects_foreign_cards_and_wrong_sacrifice_types() {
        for (grant, slot, eligible_zone, eligible_def, forged) in [
            (GrantedAbility::WardDiscardOne, "ward_discard", Zone::Hand, BOUNCE, (OPPONENT, Zone::Hand, BOUNCE)),
            (GrantedAbility::WardSacrifice { scope: WardSacrificeScope::Creature },
                "ward_sacrifice", Zone::Battlefield, CREATURE, (CASTER, Zone::Battlefield, LAND)),
        ] {
            let (catalog, mut game, source, ward) = ward_game(vec![grant]);
            cast(&mut game, CASTER, source, Some(Target::Object { object: ward }));
            pass_round(&mut game);
            let payment = object(&game, CASTER, eligible_zone, eligible_def);
            let wrong = object(&game, forged.0, forged.1, forged.2);
            let bad = answer(&game, "pay", Some((slot, wrong)));
            assert_eq!(rejected(&mut game, &bad).code, ErrorCode::InvalidSelection);
            let bad = answer(&game, "pay", Some(("unoffered", payment)));
            assert_eq!(rejected(&mut game, &bad).code, ErrorCode::InvalidSelection);
            let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            let valid = answer(&game, "pay", Some((slot, payment)));
            game.submit(&valid).unwrap();
            assert_eq!(game.state.card(payment.id).unwrap().zone, Zone::Graveyard);
            assert_eq!(scheduler::stack(&game.state).len(), 1);
            assert!(events::journal(&game.state).iter().any(|row| matches!(
                row.kind, EventKind::Scheduler(SchedulerEvent::WardAnswered { payer: CASTER, paid: true, .. })
            )));
            pass_round(&mut game);
            assert!(scheduler::stack(&game.state).is_empty());
            assert!(events::journal(&game.state).iter().any(|row| matches!(
                row.kind, EventKind::Damage { target: DamageTarget::Object(object), dealt: 1, .. }
                    if object == ward
            )));
            Game::restore(catalog, game.snapshot()).unwrap();
        }
    }

    #[test]
    fn distinct_ward_instances_enter_the_same_trigger_order_decision() {
        let (catalog, mut game, source, ward) = ward_game(vec![
            GrantedAbility::WardDiscardOne,
            GrantedAbility::WardDiscardOne,
        ]);
        cast(&mut game, CASTER, source, Some(Target::Object { object: ward }));
        assert_eq!(game.decision_owner(), Some(OPPONENT));
        let view = game.observe(Viewer::Seat(OPPONENT)).unwrap();
        let decision = view.decision.as_ref().unwrap();
        let order = decision.offers.iter().flat_map(|offer| &offer.choices)
            .find(|slot| slot.id == "trigger_order").unwrap();
        assert_eq!(order.options.len(), 2);
        let mut order_values = order.options.clone();
        order_values.reverse();
        let command = command(&game, OPPONENT, |action| *action == Action::Choose,
            Selection {
                choices: vec![ChoiceInput { slot: "trigger_order".into(), values: order_values }],
            });
        let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
        restored.submit(&command).unwrap();
        assert_eq!(scheduler::stack(&restored.state).len(), 3);
        assert!(scheduler::stack(&restored.state)[1..].iter().all(|entry| {
            entry.object.source == Some(ward)
                && entry.object.targets.is_empty()
                && entry.ward_payment.is_some()
        }));
    }
}

#[cfg(test)]
mod search_continuations {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::fixture_catalog_v6;
    use crate::game::artifacts::library::LibraryInstruction;
    use crate::game::artifacts::private_selection::{
        LibraryCardFilter, LibrarySearchDestination, LibrarySelection,
    };
    use crate::game::artifacts::quantity::AmountExpr;
    use crate::game::effects::stateful_tests::{cast, command, pass_round, rejected};

    fn basic_land(id: &str, subtype: &str, color: ManaColor) -> CardDefinition {
        let mut land = fixture_definition(id, CardType::Land, vec![], vec![]);
        land.basic = true;
        land.subtypes = vec![subtype.into()];
        land.colors.clear();
        land.color_identity = vec![color];
        land.mana_cost = None;
        let mut bundle = [0; 6];
        bundle[color.index()] = 1;
        land.abilities[0].id = format!("{id}:static:front:intrinsic-mana-{subtype}");
        land.abilities[0].kind = AbilityKind::Activated {
            activation: ActivationSpec {
                access: Default::default(),
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost { generic: 0, colored: [0; 6] },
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
                result: ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
                spend_restriction: None,
                requirements: Default::default(),
            },
        };
        land
    }

    fn activate_fetch(game: &mut Game) {
        let fetch = game.state.battlefield()
            .find(|card| card.definition == SPELL).unwrap().reference();
        let activation = command(
            game, CASTER,
            |action| matches!(action, Action::Activate { source, .. } if *source == fetch),
            Selection::default(),
        );
        game.submit(&activation).unwrap();
    }

    fn pending(search: LibrarySelection, owner: SeatId, count: usize) -> (Arc<Catalog>, Game) {
        let target = (owner != CASTER).then_some(Target::Player { seat: owner });
        let mut tutor = fixture_definition(
            SPELL, CardType::Instant, target.map(|_| TargetRequirement::Player).into_iter().collect(),
            vec![Operation::Library { instruction: LibraryInstruction::Selection { selection: search } }],
        );
        tutor.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        let creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
        let catalog = Arc::new(fixture_catalog_v6(vec![tutor, creature]).unwrap());
        let mut cards = vec![fixture_card(SPELL, CASTER, CASTER, Zone::Hand)];
        cards.extend((0..count).map(|_| fixture_card(CREATURE, owner, owner, Zone::Library)));
        let mut game = Game::from_checked_fixture(catalog.clone(), fixture(cards)).unwrap();
        let source = game.state.card(game.state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        cast(&mut game, CASTER, source, target);
        pass_round(&mut game);
        assert_eq!(game.decision_owner(), Some(owner));
        let other = if owner == CASTER { OPPONENT } else { CASTER };
        assert!(game.observe(Viewer::Seat(other)).unwrap().decision.is_none());
        (catalog, game)
    }

    fn choose(game: &Game, actor: SeatId, cards: &[ObjectRef]) -> Command {
        command(game, actor, |action| *action == Action::Choose, Selection {
            choices: vec![ChoiceInput {
                slot: "selection_cards".into(),
                values: cards.iter().map(|&object| ChoiceValue::Target {
                    target: Target::Object { object },
                }).collect(),
            }],
        })
    }

    fn filter() -> LibraryCardFilter {
        LibraryCardFilter { types_all: vec![CardType::Creature], ..Default::default() }
    }

    #[test]
    fn ordered_search_restores_shuffles_once_and_hides_submitted_order() {
        for n in [0, 1, 3] {
            let (catalog, game) = pending(LibrarySelection::SearchLibrary {
                filter: filter(), max_count: u16::MAX, max_count_expr: None,
                destination: LibrarySearchDestination::LibraryTop,
                reveal: true, ordered: true, exile_free_cast_this_turn: false,
            }, CASTER, n);
            let mut order = game.state.library_objects(CASTER).unwrap();
            order.sort_unstable();
            order.truncate(2);
            let public = order.clone();
            order.reverse();
            let answer = choose(&game, CASTER, &order);
            let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            restored.submit(&answer).unwrap();
            let after = Game::restore(catalog.clone(), restored.snapshot()).unwrap();
            assert_eq!(after.state.scry_candidates(CASTER, order.len()).unwrap(), order);
            assert!(order.iter().all(|&card| after.state.library_known_to(CASTER, card)
                && !after.state.library_known_to(OPPONENT, card)));
            let mut reveals = vec![];
            let mut shuffles = 0;
            for event in events::events_after(&after.state, events::EventId(0)) {
                match &event.kind {
                    EventKind::SelectedLibraryRevealed { owner, contents } if *owner == CASTER => {
                        assert_eq!(shuffles, 0);
                        reveals.extend(contents.iter().map(|face| face.object));
                    }
                    EventKind::LibraryShuffled { owner } if *owner == CASTER => shuffles += 1,
                    _ => {}
                }
            }
            assert_eq!(reveals, public);
            assert_eq!(shuffles, 1);
        }
    }

    #[test]
    fn dynamic_search_restore_rejects_modified_bound_and_excess_choice() {
        let (catalog, mut game) = pending(LibrarySelection::SearchLibrary {
            filter: filter(), max_count: u16::MAX, max_count_expr: Some(AmountExpr::Fixed(1)),
            destination: LibrarySearchDestination::Hand,
            reveal: true, ordered: false, exile_free_cast_this_turn: false,
        }, CASTER, 2);
        let cards = game.state.library_objects(CASTER).unwrap();
        let too_many = choose(&game, CASTER, &cards);
        assert_eq!(rejected(&mut game, &too_many).code, ErrorCode::InvalidSelection);
        let held = game.snapshot();
        let mut restored = Game::restore(catalog.clone(), held.clone()).unwrap();
        let answer = choose(&restored, CASTER, &cards[..1]);
        restored.submit(&answer).unwrap();
        assert_eq!(restored.state.objects_in(CASTER, Zone::Hand).len(), 1);
        let raw = serde_json::to_string(&held).unwrap();
        let changed = raw.replace(r#""resolved_max_count":1"#, r#""resolved_max_count":2"#);
        assert_ne!(raw, changed);
        assert!(Game::restore(catalog, serde_json::from_str(&changed).unwrap()).is_err());
    }

    #[test]
    fn targeted_top_search_is_mandatory_private_and_shuffles_below_the_choice() {
        let selection = LibrarySelection::SearchTargetedLibrary {
            filter: LibraryCardFilter::default(),
            min_count: 1, max_count: 1, destination: LibrarySearchDestination::LibraryTop,
            reveal: false, library_player_slot: Some(0), name_target_slot: None,
            actor_is_library_player: true,
        };
        let mut invalid = selection.clone();
        if let LibrarySelection::SearchTargetedLibrary { actor_is_library_player, .. } = &mut invalid {
            *actor_is_library_player = false;
        }
        assert!(invalid.validate().is_err());

        let (catalog, game) = pending(selection, OPPONENT, 3);
        let cards = game.state.library_objects(OPPONENT).unwrap();
        let chosen = *cards.iter().find(|&&card| {
            card != game.state.scry_candidates(OPPONENT, 1).unwrap()[0]
        }).unwrap();
        let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        let empty = choose(&restored, OPPONENT, &[]);
        assert_eq!(rejected(&mut restored, &empty).code, ErrorCode::InvalidSelection);
        let answer = choose(&restored, OPPONENT, &[chosen]);
        restored.submit(&answer).unwrap();
        let result = Game::restore(catalog, restored.snapshot()).unwrap();
        assert_eq!(result.state.scry_candidates(OPPONENT, 1).unwrap(), [chosen]);
        assert!(result.state.library_known_to(OPPONENT, chosen));
        assert!(!result.state.library_known_to(CASTER, chosen));
        let mut shuffles = Vec::new();
        for event in events::journal(&result.state) {
            match &event.kind {
                EventKind::LibraryShuffled { owner } => shuffles.push(*owner),
                EventKind::SelectedLibraryRevealed { .. } => panic!("private search revealed a card"),
                _ => {}
            }
        }
        assert_eq!(shuffles, [OPPONENT]);
    }

    #[test]
    fn paid_sacrifice_search_reads_predeparture_value_and_applies_entry_counter() {
        use crate::game::artifacts::LibrarySearchRule;
        use crate::game::artifacts::cost::{CostSpec, ObjectCost};
        const LEGAL: &str = "68100000-0000-0000-0000-000000000001";
        const WRONG: &str = "68100000-0000-0000-0000-000000000002";
        let definition = |id, generic| {
            let mut card = fixture_definition(id, CardType::Creature, vec![], vec![]);
            card.mana_cost = Some(ManaCost { generic, colored: [0; 6] });
            card
        };
        let paid = definition(CREATURE, 2);
        let legal = definition(LEGAL, 3);
        let wrong = definition(WRONG, 4);
        let mut spell = fixture_definition(
            SPELL, CardType::Sorcery, vec![],
            vec![Operation::Library { instruction: LibraryInstruction::Selection {
                selection: LibrarySearchRule::PaidCreatureNextManaValueWithCounter.selection(),
            }}],
        );
        spell.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        assert!(fixture_catalog_v6(vec![spell.clone()]).is_err());
        spell.abilities[0].costs = Some(CostSpec {
            objects: vec![ObjectCost::Sacrifice { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: crate::game::artifacts::ControllerRelation::ContextController,
                types_any: vec![CardType::Creature],
                ..Default::default()
            }}],
            ..Default::default()
        });
        let catalog = Arc::new(fixture_catalog_v6(vec![spell, paid, legal, wrong]).unwrap());
        let mut game = Game::from_checked_fixture(catalog.clone(), fixture(vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield),
            fixture_card(LEGAL, CASTER, CASTER, Zone::Library),
            fixture_card(WRONG, CASTER, CASTER, Zone::Library),
        ])).unwrap();
        let source = game.state.card(game.state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let payment = game.state.card(game.state.objects_in(CASTER, Zone::Battlefield)[0]).unwrap().reference();
        let cast = command(&game, CASTER, |action| matches!(action, Action::Cast { source:s, .. } if *s == source),
            Selection { choices: vec![ChoiceInput {
                slot:"cost_0".into(), values:vec![ChoiceValue::CostObject { object:payment }],
            }] });
        game.submit(&cast).unwrap();
        assert_eq!(game.state.card(payment.id).unwrap().zone, Zone::Graveyard);
        pass_round(&mut game);
        let domain = game.state.library_objects(CASTER).unwrap();
        let library_card = |id| *domain.iter().find(|card| game.state.object(**card).unwrap().definition == id).unwrap();
        let wrong = library_card(WRONG);
        let legal = library_card(LEGAL);
        let mut restored = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        let rejected_choice = choose(&restored, CASTER, &[wrong]);
        assert_eq!(rejected(&mut restored, &rejected_choice).code, ErrorCode::InvalidSelection);
        let chosen = choose(&restored, CASTER, &[legal]);
        restored.submit(&chosen).unwrap();
        let result = Game::restore(catalog, restored.snapshot()).unwrap();
        let arrival = result.state.card(legal.id).unwrap();
        assert_eq!(arrival.zone, Zone::Battlefield);
        assert_eq!(arrival.counters.get("+1/+1"), Some(&1));
        assert_eq!(result.state.card(wrong.id).unwrap().zone, Zone::Library);
    }

    #[test]
    fn sacrificed_source_fetch_counts_lands_after_the_new_entry_and_shuffle() {
        use crate::game::artifacts::LibrarySearchRule;
        const BASIC: &str = "68100000-0000-0000-0000-000000000003";
        let basic = basic_land(BASIC, "forest", ManaColor::Green);
        let mut fetch = fixture_definition(SPELL, CardType::Land, vec![],
            vec![Operation::Library { instruction: LibraryInstruction::Selection {
                selection: LibrarySearchRule::BasicLandTappedThenUntapIfFour.selection(),
            }}]);
        fetch.mana_cost = None;
        fetch.abilities[0].kind = AbilityKind::Activated { activation: ActivationSpec {
            access: Default::default(), timing: ActivationTiming::Priority,
            cost: ActivationCost { mana: ManaCost { generic:0, colored:[0;6] }, tap_source:true,
                untap_source:false, sacrifice_source:true, exile_source:false, discard_source:false,
                life_payment:0, loyalty_delta:None, crew_power:None, energy_payment:0,
                selected_cost:None, station:None },
            result: ActivationResult::Stack, spend_restriction: None, requirements:Default::default(),
        }};
        let catalog = Arc::new(fixture_catalog_v6(vec![fetch, basic]).unwrap());
        for (controlled, tapped) in [(2, true), (3, false)] {
            let mut cards = vec![fixture_card(SPELL, CASTER, CASTER, Zone::Battlefield),
                fixture_card(BASIC, CASTER, CASTER, Zone::Library)];
            cards.extend((0..controlled).map(|_| fixture_card(BASIC, CASTER, CASTER, Zone::Battlefield)));
            let mut game = Game::from_checked_fixture(catalog.clone(), fixture(cards)).unwrap();
            activate_fetch(&mut game);
            pass_round(&mut game);
            let found = game.state.library_objects(CASTER).unwrap()[0];
            let answer = choose(&game, CASTER, &[found]);
            game.submit(&answer).unwrap();
            let actual = game.state.card(found.id).unwrap();
            assert_eq!((actual.zone, actual.tapped), (Zone::Battlefield,tapped));
            let shuffle = events::journal(&game.state).iter().find(|row|
                matches!(row.kind, EventKind::LibraryShuffled { owner: CASTER })).unwrap().id;
            let untap = events::journal(&game.state).iter().find(|row|
                matches!(&row.kind, EventKind::TapChanged { before, .. } if before.reference == actual.reference()));
            assert_eq!(untap.is_some(), !tapped);
            assert!(untap.is_none_or(|row| row.id > shuffle));
        }
    }

    #[test]
    fn private_land_cohort_distinguishes_two_roles_from_one_shared_type() {
        use crate::game::artifacts::LibrarySearchRule;
        const FOREST_A: &str = "68100000-0000-0000-0000-000000000011";
        const FOREST_B: &str = "68100000-0000-0000-0000-000000000012";
        const PLAINS: &str = "68100000-0000-0000-0000-000000000013";
        for (rule, accepts_shared) in [
            (LibrarySearchRule::PairedForestAndPlains, false),
            (LibrarySearchRule::TwoBasicLandsWithSharedType, true),
        ] {
            let mut fetch = fixture_definition(SPELL, CardType::Land, vec![],
                vec![Operation::Library { instruction: LibraryInstruction::Selection {
                    selection: rule.selection(),
                }}]);
            fetch.mana_cost = None;
            fetch.abilities[0].kind = AbilityKind::Activated { activation: ActivationSpec {
                access: Default::default(), timing: ActivationTiming::Priority,
                cost: ActivationCost { mana: ManaCost { generic:0, colored:[0;6] }, tap_source:true,
                    untap_source:false, sacrifice_source:true, exile_source:false, discard_source:false,
                    life_payment:0, loyalty_delta:None, crew_power:None, energy_payment:0,
                    selected_cost:None, station:None },
                result: ActivationResult::Stack, spend_restriction: None, requirements:Default::default(),
            }};
            let catalog = Arc::new(fixture_catalog_v6(vec![
                fetch,
                basic_land(FOREST_A, "forest", ManaColor::Green),
                basic_land(FOREST_B, "forest", ManaColor::Green),
                basic_land(PLAINS, "plains", ManaColor::White),
            ]).unwrap());
            let mut cards = vec![fixture_card(SPELL, CASTER, CASTER, Zone::Battlefield)];
            cards.extend([FOREST_A,FOREST_B,PLAINS].map(|name| fixture_card(name, CASTER, CASTER, Zone::Library)));
            let mut game = Game::from_checked_fixture(catalog.clone(), fixture(cards)).unwrap();
            activate_fetch(&mut game);
            pass_round(&mut game);
            let cards = game.state.library_objects(CASTER).unwrap();
            let find = |id| *cards.iter().find(|card| game.state.object(**card).unwrap().definition == id).unwrap();
            let [forest, other, plains] = [FOREST_A, FOREST_B, PLAINS].map(find);
            let (valid, invalid) = if accepts_shared { (other, plains) } else { (plains, other) };
            let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            let answer = choose(&game, CASTER, &[forest, invalid]);
            assert_eq!(rejected(&mut game, &answer).code, ErrorCode::InvalidSelection);
            let answer = choose(&game, CASTER, &[forest, valid]);
            game.submit(&answer).unwrap();
            for found in [forest,valid] {
                let arrival = game.state.card(found.id).unwrap();
                assert_eq!((arrival.zone, arrival.tapped), (Zone::Battlefield,true));
            }
            assert_eq!(game.state.card(invalid.id).unwrap().zone, Zone::Library);
            Game::restore(catalog, game.snapshot()).unwrap();
        }
    }

    #[test]
    fn six_mana_value_search_rejects_overbound_cohort_after_self_death() {
        use crate::game::artifacts::{LibrarySearchRule, TriggerEvent};
        use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
        const CHEAP: &str = "68100000-0000-0000-0000-000000000021";
        const EXPENSIVE: &str = "68100000-0000-0000-0000-000000000022";
        let mut trigger = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
        let predicate = ObjectPredicate { zones:vec![Zone::Battlefield], types_all:vec![CardType::Creature], ..Default::default() };
        trigger.abilities.push(crate::game::artifacts::fixture_ability(
            format!("{CREATURE}:death-search"), AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                limit: None, intervening: None,
                timing: Timing::Zone {
                    transition: ZoneTiming::Dies, subject: SubjectRelation::Source,
                    predicate, token:None, mana_value_at_most: None, equipped: None,
                },
            }) },
            vec![], vec![Operation::Library { instruction: LibraryInstruction::Selection {
                selection: LibrarySearchRule::CreatureCohortManaValueAtMostSix.selection(),
            }}],
        ));
        let mut damage = fixture_definition(SPELL, CardType::Instant,
            vec![TargetRequirement::Creature], vec![Operation::Damage { target:0, amount:2 }]);
        damage.mana_cost = Some(ManaCost { generic:0, colored:[0;6] });
        let other = |id,generic| {
            let mut card = fixture_definition(id, CardType::Creature, vec![], vec![]);
            card.mana_cost = Some(ManaCost { generic, colored:[0;6] });
            card
        };
        let catalog = Arc::new(fixture_catalog_v6(vec![trigger, damage, other(CHEAP,2), other(EXPENSIVE,4)]).unwrap());
        let mut game = Game::from_checked_fixture(catalog.clone(), fixture(vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, CASTER, CASTER, Zone::Battlefield),
            fixture_card(CHEAP, CASTER, CASTER, Zone::Library),
            fixture_card(EXPENSIVE, CASTER, CASTER, Zone::Library),
            fixture_card(EXPENSIVE, CASTER, CASTER, Zone::Library),
        ])).unwrap();
        let source = game.state.card(game.state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        let subject = game.state.card(game.state.objects_in(CASTER, Zone::Battlefield)[0]).unwrap().reference();
        cast(&mut game, CASTER, source, Some(Target::Object { object:subject }));
        pass_round(&mut game);
        assert_eq!(game.state.card(subject.id).unwrap().zone, Zone::Graveyard);
        pass_round(&mut game);
        let cards = game.state.library_objects(CASTER).unwrap();
        let (expensive, cheap): (Vec<_>,Vec<_>) = cards.iter().copied()
            .partition(|&card| game.state.object(card).unwrap().definition == EXPENSIVE);
        let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        let answer = choose(&game, CASTER, &expensive);
        assert_eq!(rejected(&mut game, &answer).code, ErrorCode::InvalidSelection);
        let answer = choose(&game, CASTER, &[expensive[0],cheap[0]]);
        game.submit(&answer).unwrap();
        assert_eq!(game.state.objects_in(CASTER, Zone::Battlefield).len(), 2);
        Game::restore(catalog, game.snapshot()).unwrap();
    }

    #[test]
    fn unrestricted_search_discards_from_the_new_hand_before_shuffling() {
        use crate::game::artifacts::{LibrarySearchRule, RecipientRef};
        let search = Operation::Library { instruction: LibraryInstruction::Selection {
            selection: LibrarySearchRule::UnrestrictedFindBeforeRandomDiscard.selection(),
        }};
        let mut spell = fixture_definition(SPELL, CardType::Sorcery, vec![], vec![
            search, Operation::DiscardHands { players: RecipientRef::Controller, random_count: Some(1) },
            Operation::Library { instruction: LibraryInstruction::Shuffle },
        ]);
        spell.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        let creature = fixture_definition(CREATURE, CardType::Creature, vec![], vec![]);
        let mut reordered = spell.clone();
        reordered.abilities[0].instructions.swap(1, 2);
        assert!(fixture_catalog_v6(vec![reordered, creature.clone()]).is_err());
        let catalog = Arc::new(fixture_catalog_v6(vec![spell, creature]).unwrap());
        let mut game = Game::from_checked_fixture(catalog.clone(), fixture(vec![
            fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
            fixture_card(CREATURE, CASTER, CASTER, Zone::Library),
            fixture_card(CREATURE, CASTER, CASTER, Zone::Library),
        ])).unwrap();
        let spell = game.state.card(game.state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
        cast(&mut game, CASTER, spell, None);
        pass_round(&mut game);
        let mut game = Game::restore(catalog, game.snapshot()).unwrap();
        let empty = choose(&game, CASTER, &[]);
        assert_eq!(rejected(&mut game, &empty).code, ErrorCode::InvalidSelection);
        let found = game.state.library_objects(CASTER).unwrap()[0];
        let answer = choose(&game, CASTER, &[found]);
        game.submit(&answer).unwrap();
        assert_eq!(game.state.card(found.id).unwrap().zone, Zone::Graveyard);
        let journal = events::journal(&game.state);
        let discard = journal.iter().find(|row| matches!(row.kind,
            EventKind::EffectDiscarded { owner: CASTER, .. })).unwrap();
        let shuffles: Vec<_> = journal.iter().filter(|row| matches!(row.kind,
            EventKind::LibraryShuffled { owner: CASTER })).collect();
        assert_eq!(shuffles.len(), 1);
        assert!(shuffles[0].id > discard.id);
    }

    #[test]
    fn public_search_filters_read_the_live_land_count_and_new_ring_bearer() {
        use crate::game::artifacts::LibrarySearchRule;
        const MATCHING: &str = "68100000-0000-0000-0000-000000000031";
        const EXCLUDED: &str = "68100000-0000-0000-0000-000000000032";
        for ring in [false,true] {
            let rule = if ring {
                LibrarySearchRule::ColorSharedWithLegendaryCreature
            } else {
                LibrarySearchRule::ManaValueByControlledLands
            };
            let mut body = Vec::new();
            if ring { body.push(Operation::TemptWithTheRing); }
            body.push(Operation::Library { instruction: LibraryInstruction::Selection { selection: rule.selection() } });
            let mut spell = fixture_definition(SPELL, CardType::Sorcery, vec![], body);
            spell.mana_cost = Some(ManaCost { generic:0, colored:[0;6] });
            let card = |id, generic, color: ManaColor| {
                let mut definition = fixture_definition(id, CardType::Creature, vec![], vec![]);
                let mut colored = [0; 6];
                colored[color.index()] = 1;
                definition.mana_cost = Some(ManaCost { generic, colored });
                definition.colors = vec![color];
                definition.color_identity = vec![color];
                definition
            };
            let catalog = Arc::new(fixture_catalog_v6(vec![
                spell,
                card(CREATURE, 0, ManaColor::Blue),
                basic_land(MOUNTAIN, "mountain", ManaColor::Red),
                card(MATCHING, 0, ManaColor::Blue),
                card(EXCLUDED, 1, ManaColor::Red),
            ]).unwrap());
            let activator = if ring { CREATURE } else { MOUNTAIN };
            let mut game = Game::from_checked_fixture(catalog.clone(), fixture(vec![
                fixture_card(SPELL, CASTER, CASTER, Zone::Hand),
                fixture_card(activator, CASTER, CASTER, Zone::Battlefield),
                fixture_card(EXCLUDED, CASTER, CASTER, Zone::Library),
                fixture_card(MATCHING, CASTER, CASTER, Zone::Library),
            ])).unwrap();
            let source = game.state.card(game.state.objects_in(CASTER, Zone::Hand)[0]).unwrap().reference();
            cast(&mut game, CASTER, source, None);
            pass_round(&mut game);
            let bearer = if ring {
                let bearer = game.state.card(game.state.objects_in(CASTER, Zone::Battlefield)[0]).unwrap().reference();
                assert!(!layers::current_characteristics(&game.state, &catalog, bearer)
                    .unwrap().unwrap().legendary);
                let choice = command(&game, CASTER, |action| *action == Action::Choose,
                    Selection { choices: vec![ChoiceInput {
                        slot:"ring_bearer".into(), values:vec![ChoiceValue::Target { target:Target::Object { object:bearer } }],
                    }] });
                game.submit(&choice).unwrap();
                assert!(layers::current_characteristics(&game.state, &catalog, bearer)
                    .unwrap().unwrap().legendary);
                let copy = layers::copy_values_from_object(&game.state, &catalog, bearer).unwrap().unwrap();
                assert!(!copy.supertypes.unwrap().iter().any(|name| name.eq_ignore_ascii_case("legendary")));
                Some(bearer)
            } else {
                None
            };

            let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            let options = game.state.library_objects(CASTER).unwrap();
            let find = |id| *options.iter().find(|card| game.state.object(**card).unwrap().definition == id).unwrap();
            let [matching, excluded] = [MATCHING, EXCLUDED].map(find);
            let bad = choose(&game, CASTER, &[excluded]);
            assert_eq!(rejected(&mut game, &bad).code, ErrorCode::InvalidSelection);
            let answer = choose(&game, CASTER, &[matching]);
            game.submit(&answer).unwrap();
            assert_eq!(game.state.card(matching.id).unwrap().zone, Zone::Hand);
            assert_eq!(game.state.card(excluded.id).unwrap().zone, Zone::Library);
            let mut game = Game::restore(catalog.clone(), game.snapshot()).unwrap();
            if let Some(bearer) = bearer {
                game.state.change_control(bearer, OPPONENT).unwrap();
                assert!(!layers::current_characteristics(&game.state, &catalog, bearer)
                    .unwrap().unwrap().legendary);
            }
        }
    }

    #[test]
    fn targeted_search_restores_the_target_as_chooser_and_entry_controller() {
        for select in [false, true] {
            let (catalog, game) = pending(LibrarySelection::SearchTargetedLibrary {
                filter: filter(), min_count: 0, max_count: 1,
                destination: LibrarySearchDestination::BattlefieldTapped,
                reveal: false, library_player_slot: Some(0), name_target_slot: None,
                actor_is_library_player: true,
            }, OPPONENT, 1);
            let cards = game.state.library_objects(OPPONENT).unwrap();
            let answer = choose(&game, OPPONENT, if select { &cards } else { &[] });
            let mut restored = Game::restore(catalog, game.snapshot()).unwrap();
            restored.submit(&answer).unwrap();
            let card = restored.state.card(cards[0].id).unwrap();
            if select {
                assert_eq!(card.zone, Zone::Battlefield);
                assert!(card.tapped);
                assert_eq!(card.controller, OPPONENT);
            } else {
                assert_eq!(card.zone, Zone::Library);
            }
            let shuffled: Vec<_> = events::events_after(&restored.state, events::EventId(0))
                .iter().filter_map(|event| match &event.kind {
                    EventKind::LibraryShuffled { owner } => Some(*owner),
                    _ => None,
                }).collect();
            assert_eq!(shuffled, [OPPONENT]);
        }
    }
}
