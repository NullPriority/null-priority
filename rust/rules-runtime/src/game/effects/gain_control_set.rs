//! CR 613.1b Layer 2 mass permanent control-changing effects (`Operation::GainControlSet`).
//!
//! Reuses `gain_control::ControlEffect` and `gain_control::synchronize_control_effects`
//! for Layer 2 custody/timestamp ordering, CR 506.4 combat removal, CR 613.7
//! acquisition timestamps, and CR 800.4a origin custody. Snapshots qualifying
//! battlefield permanents once at resolution time (CR 611.2c) via
//! `layers::select_battlefield`, untaps through `events::commit_ordinary_taps`,
//! and grants until-end-of-turn Layer 6 haste through `layers::add_until_end_of_turn_set`.

use crate::game::SeatId;
use super::{
    EffectProgress, bindings, cause, completed, effect_error, gain_control, invalid_artifact,
};
use crate::game::artifacts::{Catalog, Keyword, ObjectPredicate};
use crate::game::events::{self, CommittedTapCause};
use crate::game::layers::{self, Duration, MatchContext, Modifier};
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, State, Zone};
use crate::game::wire::Error;

/// Fail-closed validation for `Operation::GainControlSet` operands.
pub(crate) fn validate_gain_control_set_operand(
    predicate: &ObjectPredicate,
    duration: Duration,
    untap: bool,
    untap_before_control: bool,
) -> Result<(), Error> {
    predicate.validate()?;
    if !matches!(duration, Duration::UntilEndOfTurn | Duration::ZoneObject) {
        return Err(invalid_artifact(
            "gain_control_set duration must be until_end_of_turn or zone_object",
        ));
    }
    if predicate.zones != [Zone::Battlefield] {
        return Err(invalid_artifact(
            "gain_control_set predicate zones must be [battlefield]",
        ));
    }
    if predicate.include_phased_out {
        return Err(invalid_artifact(
            "gain_control_set does not admit include_phased_out predicates",
        ));
    }
    if !untap && untap_before_control {
        return Err(invalid_artifact(
            "gain_control_set untap_before_control requires untap=true",
        ));
    }
    Ok(())
}

fn live_battlefield_refs(state: &State, targets: &[ObjectRef], only_tapped: bool) -> Vec<ObjectRef> {
    targets
        .iter()
        .copied()
        .filter(|&target| {
            state.object(target).is_ok_and(|card| {
                card.zone == Zone::Battlefield
                    && !card.phased_out
                    && card.reference() == target
                    && (!only_tapped || card.tapped)
            })
        })
        .collect()
}

fn untap_refs(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    targets: &[ObjectRef],
) -> Result<bool, Error> {
    let to_untap = live_battlefield_refs(state, targets, true);
    if to_untap.is_empty() {
        return Ok(false);
    }
    let emitted =
        events::commit_ordinary_taps(state, catalog, &to_untap, false, CommittedTapCause::Effect)
            .map_err(|error| effect_error(entry, error))?;
    Ok(!emitted.is_empty())
}

/// Execute `Operation::GainControlSet`.
#[allow(clippy::too_many_arguments)]
pub(super) fn execute(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &ObjectPredicate,
    duration: Duration,
    untap: bool,
    haste: bool,
    untap_before_control: bool,
) -> Result<EffectProgress, Error> {
    execute_control_set(state, catalog, entry, predicate, duration, untap, haste, untap_before_control, false, None)
}

pub(super) fn restore_to_owners(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    required_type: Option<crate::game::artifacts::CardType>,
    nontoken_only: bool,
) -> Result<EffectProgress, Error> {
    let permanents = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: required_type.into_iter().collect(),
        token: nontoken_only.then_some(false),
        ..ObjectPredicate::default()
    };
    execute_control_set(state, catalog, entry, &permanents, Duration::ZoneObject, false, false, false, true, None)
}

pub(super) fn give_other_controlled_permanents(
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    let Some(crate::game::wire::Target::Player { seat }) = bindings::current_bound_target(state, entry, 0)?
    else { return Ok(completed(false)); };
    if seat == entry.object.controller {
        return Err(invalid_artifact("control transfer requires an opponent"));
    }
    let permanents = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: crate::game::artifacts::ControllerRelation::ContextController,
        exclude_source: true,
        ..ObjectPredicate::default()
    };
    execute_control_set(state, catalog, entry, &permanents,
        Duration::ZoneObject, false, false, false, false, Some(seat))
}

#[allow(clippy::too_many_arguments)]
fn execute_control_set(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    predicate: &ObjectPredicate,
    duration: Duration,
    untap: bool,
    haste: bool,
    untap_before_control: bool,
    to_owners: bool,
    chosen_recipient: Option<SeatId>,
) -> Result<EffectProgress, Error> {
    validate_gain_control_set_operand(predicate, duration, untap, untap_before_control)?;

    let controller = entry.object.controller;
    // CR 800.4b: an effect cannot give control to a player who has left the game.
    if !to_owners && !state.player(chosen_recipient.unwrap_or(controller)).is_ok_and(|player| player.in_game) {
        return Ok(completed(false));
    }

    let source = bindings::live_battlefield_source(state, entry);
    let mut predicate = predicate.clone();
    let selector_controller = if predicate.controller_seat
        == Some(crate::game::artifacts::object_predicate::ControllerSeatBinding::ContextPlayer)
    {
        let (_,damaged)=super::player_hit::player_hit(state,entry,true)?;
        if !state.player(damaged)?.in_game { return Ok(completed(false)); }
        predicate.controller_seat=None;
        predicate.controller=crate::game::artifacts::ControllerRelation::ContextController;
        damaged
    } else { controller };
    let context = MatchContext { controller:selector_controller, source };

    // CR 611.2c: capture the exact set of matching live battlefield incarnations
    // before mutating control or tap state (essential for predicates such as
    // Broadcast Takeover's `excluded_controllers: ["$controller"]`).
    let matched = layers::select_battlefield(state, catalog, &predicate, context)
        .map_err(|error| effect_error(entry, error))?;
    apply_control_set(state, catalog, entry, matched, duration, untap, haste,
        untap_before_control, to_owners, chosen_recipient)
}

pub(super) fn announced_creatures(
    state: &State, catalog: &Catalog, entry: &StackEntry,
    groups: &[crate::game::artifacts::TargetGroup],
) -> Result<Vec<ObjectRef>, Error> {
    use crate::game::artifacts::TargetGroup;
    let Some(opponents) = TargetGroup::announced_creature_control(groups) else {
        return Err(super::invalid_state("control set lost its announced creature roles"));
    };
    let [domain] = groups else { unreachable!() };
    announced_members(state, catalog, entry, domain, opponents)
}

fn announced_members(
    state: &State, catalog: &Catalog, entry: &StackEntry,
    domain: &crate::game::artifacts::TargetGroup, opponents: bool,
) -> Result<Vec<ObjectRef>, Error> {
    use crate::game::wire::Target;
    let declarations = bindings::effective_target_groups(state, entry)?;
    let [declared] = declarations else {
        return Err(super::invalid_state("control set lost its declared target group"));
    };
    let targets = crate::game::actions::bound_group(declarations, &entry.object.targets, domain.id)?;
    if targets.len() != entry.object.targets.len()
        || (opponents && (declared.controllers.len() != targets.len()
            || !domain.validates_controllers(&declared.controllers)
            || declared.controllers.contains(&entry.object.controller)))
        || (!opponents && !declared.controllers.is_empty())
    {
        return Err(super::invalid_state("control set changed its announced controller roles"));
    }
    let mut result = Vec::new();
    for (index, target) in targets.iter().enumerate() {
        if !crate::game::actions::target_is_legal(
            state, catalog, bindings::target_context(entry), &domain.requirement, target,
        )? {
            continue;
        }
        let Target::Object { object } = *target else {
            return Err(super::invalid_state("control set declaration contains a nonpermanent target"));
        };
        if opponents && state.object(object)?.controller != declared.controllers[index] {
            continue;
        }
        result.push(object);
    }
    Ok(result)
}

pub(super) fn execute_role_control(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    groups: &[crate::game::artifacts::TargetGroup],
) -> Result<EffectProgress, Error> {
    use crate::game::artifacts::Operation;
    if crate::game::artifacts::target_plan::wicked_role_leading_effect(groups) != Some(Operation::GainControlAnnouncedCreatures) {
        return Err(super::invalid_state("control clause lost its independent Role target roles"));
    }
    let [crate::game::wire::Target::Object { object }] = bindings::bound_target_group(entry, 0)? else {
        return Err(super::invalid_state("control clause changed its mandatory creature"));
    };
    let Some(target) = bindings::legal_target_object(state, catalog, entry, 0)? else {
        return Ok(completed(false));
    };
    if target != *object {
        return Err(super::invalid_state("control clause changed its announced creature"));
    }
    apply_control_set(state, catalog, entry, vec![target], Duration::UntilEndOfTurn,
        true, true, false, false, Some(entry.object.controller))
}

pub(super) fn execute_announced(
    state: &mut State, catalog: &Catalog, entry: &StackEntry,
    groups: &[crate::game::artifacts::TargetGroup],
) -> Result<EffectProgress, Error> {
    let targets = announced_creatures(state, catalog, entry, groups)?;
    let actor = entry.object.controller;
    if !state.player(actor)?.in_game {
        return Ok(completed(false));
    }
    apply_control_set(state, catalog, entry, targets, Duration::UntilEndOfTurn,
        true, true, false, false, Some(actor))
}

pub(super) fn execute_paid_x_control(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, groups: &[crate::game::artifacts::TargetGroup],
) -> Result<EffectProgress, Error> {
    let [domain] = groups else {
        return Err(super::invalid_state("paid control has no exact target group"));
    };
    if *domain != crate::game::artifacts::TargetGroup::paid_x_control_cohort() {
        return Err(super::invalid_state("paid control changed its announced group"));
    }
    let targets = announced_members(state, catalog, entry, domain, false)?;
    let actor = entry.object.controller;
    if !state.player(actor)?.in_game {
        return Ok(completed(false));
    }
    apply_control_set(state, catalog, entry, targets, Duration::ZoneObject,
        false, false, false, false, Some(actor))
}

#[allow(clippy::too_many_arguments)]
fn apply_control_set(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, mut matched: Vec<ObjectRef>,
    duration: Duration, untap: bool, haste: bool, untap_before_control: bool,
    to_owners: bool, chosen_recipient: Option<SeatId>,
) -> Result<EffectProgress, Error> {
    let controller = entry.object.controller;
    if matched.is_empty() {
        return Ok(completed(false));
    }
    matched.sort();
    matched.dedup();

    let mut untapped_changed = false;
    if untap && untap_before_control {
        untapped_changed = untap_refs(state, catalog, entry, &matched)?;
    }

    let mut journal = std::mem::take(&mut state.control_effects);
    let control_result = (|| -> Result<bool, Error> {
        let applied_turn = state.turn_sequence();
        let mut pushed = false;
        // All assignments made by the single owner-restoration effect share a timestamp.
        let restoration_time = if to_owners || chosen_recipient.is_some() {
            Some(state.next_timestamp().map_err(|error| effect_error(entry, error))?)
        } else {
            None
        };
        for &target in &matched {
            let (current_controller, owner, live_target) = match state.object(target) {
                Ok(card) => (
                    card.controller,
                    card.owner,
                    card.zone == Zone::Battlefield
                        && !card.phased_out
                        && card.reference() == target,
                ),
                Err(_) => continue,
            };
            let controller = if to_owners { owner } else { chosen_recipient.unwrap_or(controller) };
            if !live_target || !state.player(controller).is_ok_and(|player| player.in_game) {
                continue;
            }
            // Record an immutable origin baseline before the first control effect
            // touches this incarnation (CR 800.4a).
            if !journal
                .iter()
                .any(|effect| effect.target == target && effect.is_origin())
            {
                journal.push(gain_control::ControlEffect {
                    target,
                    controller: current_controller,
                    timestamp: 0,
                    applied_turn,
                    duration: Duration::ZoneObject,
                    duration_source: None,
                    duration_controller: None,
                    duration_snapshot: None,
                });
            }
            // CR 613.7: always allocate a new timestamp, even when controller is
            // unchanged, so a newer effect outlasts an earlier steal's expiration.
            let timestamp = match restoration_time {
                Some(timestamp) => timestamp,
                None => state.next_timestamp().map_err(|error| effect_error(entry, error))?,
            };
            journal.push(gain_control::ControlEffect {
                target,
                controller,
                timestamp,
                applied_turn,
                duration,
                duration_source: None,
                duration_controller: None,
                duration_snapshot: None,
            });
            pushed = true;
        }
        if !pushed {
            return Ok(false);
        }
        let _synced =
            gain_control::synchronize_control_effects(state, &mut journal, cause(entry))?;
        Ok(true)
    })();
    state.control_effects = journal;
    let control_pushed = control_result?;

    if untap && !untap_before_control {
        untapped_changed |= untap_refs(state, catalog, entry, &matched)?;
    }

    let haste_applied = if haste {
        let live_for_haste = live_battlefield_refs(state, &matched, false);
        if live_for_haste.is_empty() {
            false
        } else {
            let haste_modifier = Modifier {
                granted_abilities: Vec::new(),
                power: 0,
                toughness: 0,
                keywords: vec![Keyword::Haste],
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            };
            layers::add_until_end_of_turn_set(state, catalog, &live_for_haste, haste_modifier)
                .map_err(|error| effect_error(entry, error))?;
            true
        }
    } else {
        false
    };

    Ok(completed(
        control_pushed || untapped_changed || haste_applied,
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::object_predicate::{PowerBound, SeatRelation};
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor,
        ManaCost, Operation, fixture_catalog_v6,
    };
    use crate::game::combat::{self, AttackAssignment};
    use crate::game::effects::InstructionOutcome;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, StackId,
    };

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);
    const DRAGON: &str = "30000000-0000-0000-0000-000000000001";
    const BEAR: &str = "30000000-0000-0000-0000-000000000002";
    const GIANT: &str = "30000000-0000-0000-0000-000000000003";
    const ARTIFACT: &str = "30000000-0000-0000-0000-000000000004";
    const ENCHANTMENT: &str = "30000000-0000-0000-0000-000000000005";
    const SPELL: &str = "30000000-0000-0000-0000-000000000006";

    #[allow(clippy::too_many_arguments)]
    fn perm_def(
        id: &str,
        name: &str,
        card_types: Vec<CardType>,
        subtypes: Vec<&str>,
        power: Option<i32>,
        toughness: Option<i32>,
    ) -> CardDefinition {
        let pin = "3".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types,
            legendary: false,
            basic: false,
            token: false,
            subtypes: subtypes.into_iter().map(str::to_owned).collect(),
            power,
            toughness,
            keywords: Vec::new(),
            colors: vec![ManaColor::Red],
            color_identity: vec![ManaColor::Red],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0, 0, 0, 1, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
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

    fn base_catalog() -> Catalog {
        let pin = "3".repeat(64);
        let spell = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: SPELL.into(),
            name: "Mass Steal".into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::Red],
            color_identity: vec![ManaColor::Red],
            mana_cost: Some(ManaCost {
                generic: 5,
                colored: [0, 0, 0, 1, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{SPELL}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: vec![Operation::GainControlSet {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    duration: Duration::UntilEndOfTurn,
                    untap: true,
                    haste: true,
                    untap_before_control: true,
                }],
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
        };
        fixture_catalog_v6(vec![
            perm_def(
                DRAGON,
                "Shivan Dragon",
                vec![CardType::Creature],
                vec!["dragon"],
                Some(5),
                Some(5),
            ),
            perm_def(
                BEAR,
                "Grizzly Bears",
                vec![CardType::Creature],
                vec!["bear"],
                Some(2),
                Some(2),
            ),
            perm_def(
                GIANT,
                "Hill Giant",
                vec![CardType::Creature],
                vec!["giant"],
                Some(4),
                Some(4),
            ),
            perm_def(
                ARTIFACT,
                "Sol Ring",
                vec![CardType::Artifact],
                Vec::new(),
                None,
                None,
            ),
            perm_def(
                ENCHANTMENT,
                "Shared Animosity",
                vec![CardType::Enchantment],
                Vec::new(),
                None,
                None,
            ),
            spell,
        ])
        .unwrap()
    }

    fn bf_card(definition: &str, owner: SeatId, controller: SeatId, tapped: bool) -> FixtureCard {
        FixtureCard {
            definition: definition.into(),
            owner,
            controller,
            zone: Zone::Battlefield,
            tapped,
            commander: false,
        }
    }

    fn state_with(catalog: &Catalog, cards: Vec<FixtureCard>) -> State {
        State::from_fixture(
            catalog,
            Fixture {
                game_id: "fixture-gain-control-set".into(),
                seed: 7,
                first_player: A,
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
            },
        )
        .unwrap()
    }

    fn stack_entry(id: u64, controller: SeatId) -> StackEntry {
        StackEntry {
            id: StackId(id),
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
                controller,
                kind: StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: SPELL.into(),
                    ability: Some(format!("{SPELL}:spell")),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    fn ref_of(state: &State, controller: SeatId, definition: &str) -> ObjectRef {
        state
            .objects_in(controller, Zone::Battlefield)
            .iter()
            .copied()
            .map(|id| state.card(id).unwrap())
            .find(|card| card.definition == definition)
            .unwrap()
            .reference()
    }

    fn completed_changed(progress: EffectProgress) -> bool {
        matches!(progress, EffectProgress::Complete(InstructionOutcome::Applied))
    }

    fn completed_skipped(progress: EffectProgress) -> bool {
        matches!(progress, EffectProgress::Complete(InstructionOutcome::Skipped))
    }

    #[test]
    fn karrthus_steals_all_dragons_persistently() {
        let catalog = base_catalog();
        let mut state = state_with(
            &catalog,
            vec![bf_card(DRAGON, B, B, true), bf_card(BEAR, B, B, true)],
        );
        let dragon = ref_of(&state, B, DRAGON);
        let bear = ref_of(&state, B, BEAR);
        let pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            subtypes_all: vec!["dragon".into()],
            ..ObjectPredicate::default()
        };
        let progress = execute(
            &mut state,
            &catalog,
            &stack_entry(1, A),
            &pred,
            Duration::ZoneObject,
            false,
            false,
            false,
        )
        .unwrap();
        assert!(completed_changed(progress));
        assert_eq!(state.object(dragon).unwrap().controller, A);
        assert!(state.object(dragon).unwrap().tapped);
        assert_eq!(state.object(bear).unwrap().controller, B);

        // End of turn must NOT expire Duration::ZoneObject.
        let mut journal = std::mem::take(&mut state.control_effects);
        assert!(!gain_control::expire_end_of_turn_control(&mut state, &mut journal).unwrap());
        state.control_effects = journal;
        assert_eq!(state.object(dragon).unwrap().controller, A);
    }

    #[test]
    fn insurrection_untaps_steals_grants_haste_removes_from_combat_and_expires() {
        let catalog = base_catalog();
        let mut state = state_with(
            &catalog,
            vec![
                bf_card(BEAR, B, B, true),
                bf_card(ARTIFACT, B, B, true),
            ],
        );
        let bear = ref_of(&state, B, BEAR);
        let artifact = ref_of(&state, B, ARTIFACT);

        // Declare B's bear attacking A (set untapped briefly to declare, then tap).
        state.object_mut(bear).unwrap().tapped = false;
        state.scheduler.turn.active = B;
        state.begin_player_turn(B).unwrap();
        combat::begin_combat(&mut state);
        combat::declare_attackers(
            &catalog,
            &mut state,
            B,
            &[AttackAssignment {
                attacker: bear,
                defender: A,
                permanent: None,
            }],
        )
        .unwrap();
        state.object_mut(bear).unwrap().tapped = true;
        assert_eq!(state.combat().attacks().count(), 1);

        let pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        let progress = execute(
            &mut state,
            &catalog,
            &stack_entry(2, A),
            &pred,
            Duration::UntilEndOfTurn,
            true,
            true,
            true,
        )
        .unwrap();
        assert!(completed_changed(progress));
        assert_eq!(state.object(bear).unwrap().controller, A);
        assert!(!state.object(bear).unwrap().tapped);
        assert_eq!(state.combat().attacks().count(), 0);
        let bear_facts = layers::current_characteristics(&state, &catalog, bear)
            .unwrap()
            .unwrap();
        assert!(bear_facts.has_keyword(Keyword::Haste));
        assert_eq!(state.object(artifact).unwrap().controller, B);
        assert!(state.object(artifact).unwrap().tapped);

        // End of turn restores control to B and drops Haste.
        let mut journal = std::mem::take(&mut state.control_effects);
        assert!(gain_control::expire_end_of_turn_control(&mut state, &mut journal).unwrap());
        state.control_effects = journal;
        layers::expire_end_of_turn(&mut state);
        assert_eq!(state.object(bear).unwrap().controller, B);
        let after = layers::current_characteristics(&state, &catalog, bear)
            .unwrap()
            .unwrap();
        assert!(!after.has_keyword(Keyword::Haste));
    }

    #[test]
    fn mob_rule_power_bounds_select_matching_creatures_only() {
        let catalog = base_catalog();
        let mut state = state_with(
            &catalog,
            vec![bf_card(BEAR, B, B, true), bf_card(GIANT, B, B, true)],
        );
        let bear = ref_of(&state, B, BEAR);
        let giant = ref_of(&state, B, GIANT);

        let pred_ge_4 = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            power: Some(PowerBound::AtLeast(4)),
            ..ObjectPredicate::default()
        };
        let progress = execute(
            &mut state,
            &catalog,
            &stack_entry(3, A),
            &pred_ge_4,
            Duration::UntilEndOfTurn,
            true,
            true,
            false,
        )
        .unwrap();
        assert!(completed_changed(progress));
        assert_eq!(state.object(giant).unwrap().controller, A);
        assert!(!state.object(giant).unwrap().tapped);
        assert!(
            layers::current_characteristics(&state, &catalog, giant)
                .unwrap()
                .unwrap()
                .has_keyword(Keyword::Haste)
        );
        assert_eq!(state.object(bear).unwrap().controller, B);
        assert!(state.object(bear).unwrap().tapped);
    }

    #[test]
    fn broadcast_takeover_snapshots_excluded_controllers_before_mutation() {
        let catalog = base_catalog();
        let mut state = state_with(
            &catalog,
            vec![
                bf_card(ARTIFACT, B, B, true),
                bf_card(ENCHANTMENT, B, B, false),
            ],
        );
        let artifact = ref_of(&state, B, ARTIFACT);
        let ench = ref_of(&state, B, ENCHANTMENT);

        let pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Artifact],
            excluded_controllers: vec![SeatRelation::ContextController],
            ..ObjectPredicate::default()
        };
        let progress = execute(
            &mut state,
            &catalog,
            &stack_entry(4, A),
            &pred,
            Duration::UntilEndOfTurn,
            true,
            true,
            false,
        )
        .unwrap();
        assert!(completed_changed(progress));
        assert_eq!(state.object(artifact).unwrap().controller, A);
        assert!(!state.object(artifact).unwrap().tapped);
        assert!(
            layers::current_characteristics(&state, &catalog, artifact)
                .unwrap()
                .unwrap()
                .has_keyword(Keyword::Haste)
        );
        assert_eq!(state.object(ench).unwrap().controller, B);
    }

    #[test]
    fn restoration_moves_each_creature_to_its_own_owner_in_one_layer_batch() {
        let catalog = base_catalog();
        let mut state = state_with(&catalog, vec![
            bf_card(BEAR, A, B, true),
            bf_card(DRAGON, B, A, false),
            bf_card(ARTIFACT, B, A, false),
            bf_card(GIANT, A, B, false),
        ]);
        let bear = ref_of(&state, B, BEAR);
        let dragon = ref_of(&state, A, DRAGON);
        let artifact = ref_of(&state, A, ARTIFACT);
        let phased = ref_of(&state, B, GIANT);
        state.object_mut(phased).unwrap().phased_out = true;
        assert!(completed_changed(restore_to_owners(
            &mut state, &catalog, &stack_entry(10, A), Some(CardType::Creature), false,
        ).unwrap()));
        assert_eq!(state.object(bear).unwrap().controller, A);
        assert!(state.object(bear).unwrap().tapped);
        assert_eq!(state.object(dragon).unwrap().controller, B);
        assert_eq!(state.object(artifact).unwrap().controller, A);
        assert_eq!(state.object(phased).unwrap().controller, B);
        let rows: Vec<_> = state.control_effects.iter().filter(|row| !row.is_origin()).collect();
        assert_eq!(rows.len(), 2);
        assert_eq!(rows[0].timestamp, rows[1].timestamp);
        gain_control::validate_control_journal(&state, &catalog, &state.control_effects).unwrap();
    }

    #[test]
    fn all_permanent_restoration_includes_nontarget_artifacts_and_preserves_phased_custody() {
        let catalog = base_catalog();
        let mut state = state_with(&catalog, vec![
            bf_card(BEAR, A, B, true), bf_card(ARTIFACT, B, A, false),
            bf_card(GIANT, B, A, false),
        ]);
        let bear = ref_of(&state, B, BEAR);
        let artifact = ref_of(&state, A, ARTIFACT);
        let phased = ref_of(&state, A, GIANT);
        state.object_mut(phased).unwrap().phased_out = true;
        assert!(completed_changed(restore_to_owners(&mut state, &catalog, &stack_entry(10, A), None, false).unwrap()));
        assert_eq!(state.object(bear).unwrap().controller, A);
        assert!(state.object(bear).unwrap().tapped);
        assert_eq!(state.object(artifact).unwrap().controller, B);
        assert_eq!(state.object(phased).unwrap().controller, A);
        let rows: Vec<_> = state.control_effects.iter().filter(|row| !row.is_origin()).collect();
        assert_eq!(rows.len(), 2);
        assert_eq!(rows[0].timestamp, rows[1].timestamp);
    }

    #[test]
    fn brand_reclaims_all_owned_permanents_persistently() {
        let catalog = base_catalog();
        let mut state = state_with(
            &catalog,
            vec![
                bf_card(BEAR, A, B, false),
                bf_card(DRAGON, B, B, false),
            ],
        );
        let bear = ref_of(&state, B, BEAR);
        let dragon = ref_of(&state, B, DRAGON);

        let pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            owner: Some(SeatRelation::ContextController),
            ..ObjectPredicate::default()
        };
        let progress = execute(
            &mut state,
            &catalog,
            &stack_entry(5, A),
            &pred,
            Duration::ZoneObject,
            false,
            false,
            false,
        )
        .unwrap();
        assert!(completed_changed(progress));
        assert_eq!(state.object(bear).unwrap().controller, A);
        assert_eq!(state.object(dragon).unwrap().controller, B);
    }

    #[test]
    fn aura_thief_steals_all_enchantments() {
        let catalog = base_catalog();
        let mut state = state_with(
            &catalog,
            vec![bf_card(ENCHANTMENT, B, B, false), bf_card(BEAR, B, B, false)],
        );
        let ench = ref_of(&state, B, ENCHANTMENT);
        let bear = ref_of(&state, B, BEAR);
        let pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Enchantment],
            ..ObjectPredicate::default()
        };
        let progress = execute(
            &mut state,
            &catalog,
            &stack_entry(6, A),
            &pred,
            Duration::ZoneObject,
            false,
            false,
            false,
        )
        .unwrap();
        assert!(completed_changed(progress));
        assert_eq!(state.object(ench).unwrap().controller, A);
        assert_eq!(state.object(bear).unwrap().controller, B);
    }

    #[test]
    fn skips_phased_out_and_noop_when_controller_departed_or_set_empty() {
        let catalog = base_catalog();
        let mut state = state_with(&catalog, vec![bf_card(DRAGON, B, B, false)]);
        let dragon = ref_of(&state, B, DRAGON);
        state.object_mut(dragon).unwrap().phased_out = true;

        let pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            subtypes_all: vec!["dragon".into()],
            ..ObjectPredicate::default()
        };
        let progress = execute(
            &mut state,
            &catalog,
            &stack_entry(7, A),
            &pred,
            Duration::ZoneObject,
            false,
            false,
            false,
        )
        .unwrap();
        assert!(completed_skipped(progress));
        assert!(state.control_effects.is_empty());

        state.object_mut(dragon).unwrap().phased_out = false;
        state.player_mut(A).unwrap().in_game = false;
        let departed = execute(
            &mut state,
            &catalog,
            &stack_entry(8, A),
            &pred,
            Duration::UntilEndOfTurn,
            true,
            true,
            true,
        )
        .unwrap();
        assert!(completed_skipped(departed));
        assert_eq!(state.object(dragon).unwrap().controller, B);
        assert!(state.control_effects.is_empty());
    }

    #[test]
    fn validation_and_serde_roundtrip() {
        let pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        assert!(validate_gain_control_set_operand(&pred, Duration::UntilSourceLeaves, false, false).is_err());
        assert!(validate_gain_control_set_operand(&pred, Duration::UntilUnattached, false, false).is_err());
        assert!(validate_gain_control_set_operand(&pred, Duration::UntilEndOfTurn, false, true).is_err());

        let op = Operation::GainControlSet {
            predicate: pred.clone(),
            duration: Duration::ZoneObject,
            untap: false,
            haste: false,
            untap_before_control: false,
        };
        op.validate().unwrap();
        let json = serde_json::to_value(&op).unwrap();
        assert!(json.get("untap").is_none());
        assert!(json.get("haste").is_none());
        assert!(json.get("untap_before_control").is_none());
        let decoded: Operation = serde_json::from_value(json).unwrap();
        assert_eq!(decoded, op);
    }
}
