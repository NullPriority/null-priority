//! Execute `Operation::ScheduleExtraCombat` reusing existing tap, goad,
//! temporary keyword, combat attacker, and scheduler phase-insertion hooks.

use std::collections::BTreeSet;

use super::{EffectProgress, completed, effect_error, goad};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::{
    CardType, Catalog, ExtraCombatPhaseMode, ExtraCombatPlan, ExtraCombatRider,
    ExtraCombatUntapScope, Keyword,
};
use crate::game::combat::{self, CombatEvent};
use crate::game::events::{self, EventKind};
use crate::game::layers::{self, Modifier};
use crate::game::scheduler::{self, ExtraCombatScheduleKind, StackEntry, Step};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::Error;

/// Collect every `ObjectRef` declared as an attacker during `turn_sequence`
/// from the committed event journal.
fn turn_attacker_refs(state: &State, turn_sequence: u64) -> BTreeSet<ObjectRef> {
    let mut attackers = BTreeSet::new();
    let mut current_turn: Option<u64> = None;
    for row in events::journal(state) {
        match &row.kind {
            EventKind::Scheduler(scheduler::SchedulerEvent::TurnBegan { number, .. }) => {
                current_turn = Some(*number);
            }
            EventKind::Combat(CombatEvent::AttackersDeclared {
                attackers: declared,
                ..
            }) if current_turn == Some(turn_sequence) => {
                for attack in declared {
                    attackers.insert(attack.attacker);
                }
            }
            _ => {}
        }
    }
    attackers
}

/// Collect live, phased-in battlefield creatures matching `scope`.
fn collect_scope_creatures(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    controller: SeatId,
    scope: ExtraCombatUntapScope,
) -> Result<Vec<ObjectRef>, Error> {
    match scope {
        ExtraCombatUntapScope::None => Ok(Vec::new()),
        ExtraCombatUntapScope::Source => Ok(super::bindings::live_battlefield_source(state, entry)
            .into_iter().collect()),
        ExtraCombatUntapScope::TargetCreature =>
            Ok(super::bindings::legal_target_object(state, catalog, entry, 0)?.into_iter().collect()),
        ExtraCombatUntapScope::AttackingCreatures
        | ExtraCombatUntapScope::AttackingCreaturesAfterFirstMostLifeAttack => {
            Ok(combat::current_attackers(state).collect())
        }
        ExtraCombatUntapScope::ControlledCreatures
        | ExtraCombatUntapScope::ControlledCreaturesExcludingSource => {
            let exclude_source =
                scope == ExtraCombatUntapScope::ControlledCreaturesExcludingSource;
            let mut objects = Vec::new();
            for card in state.battlefield() {
                if card.zone != Zone::Battlefield || card.phased_out {
                    continue;
                }
                let reference = card.reference();
                if exclude_source && entry.object.source == Some(reference) {
                    continue;
                }
                let Some(facts) = layers::current_characteristics(state, catalog, reference)
                    .map_err(|error| effect_error(entry, error))?
                else {
                    continue;
                };
                if facts.controller == controller && facts.has_type(CardType::Creature) {
                    objects.push(reference);
                }
            }
            Ok(objects)
        }
        ExtraCombatUntapScope::ControlledModifiedCreatures => {
            let mut predicate = ExtraCombatPlan::modified_attack_predicate();
            predicate.controller = crate::game::artifacts::ControllerRelation::ContextController;
            let context = layers::MatchContext { controller, source: entry.object.source };
            let mut objects = Vec::new();
            for card in state.battlefield().filter(|card| !card.phased_out) {
                let reference = card.reference();
                if let Some(facts) = layers::current_characteristics(state, catalog, reference)
                    .map_err(|error| effect_error(entry, error))?
                    && layers::predicates::matches_with_state(state, catalog, card, &facts, &predicate, context)
                {
                    objects.push(reference);
                }
            }
            Ok(objects)
        }
        ExtraCombatUntapScope::EquippedCreature => {
            // The pronoun refers to the declared attacker, even if the
            // Equipment moved or left before the trigger resolved.
            let events::TriggerContext::Attack { attacker, .. } = &entry.trigger_context else {
                return Err(super::invalid_state("untap requires an attack occurrence"));
            };
            Ok(state.object(*attacker).ok()
                .filter(|card| card.zone == Zone::Battlefield && !card.phased_out)
                .map(|_| *attacker)
                .into_iter().collect())
        }
        ExtraCombatUntapScope::SourceAndControlledSamurai => {
            let mut objects = Vec::new();
            for card in state.battlefield() {
                if card.zone != Zone::Battlefield || card.phased_out {
                    continue;
                }
                let reference = card.reference();
                if entry.object.source == Some(reference) {
                    objects.push(reference);
                    continue;
                }
                let Some(facts) = layers::current_characteristics(state, catalog, reference)
                    .map_err(|error| effect_error(entry, error))?
                else {
                    continue;
                };
                if facts.controller == controller
                    && facts
                        .subtypes
                        .iter()
                        .any(|subtype| subtype.eq_ignore_ascii_case("samurai"))
                {
                    objects.push(reference);
                }
            }
            Ok(objects)
        }
        ExtraCombatUntapScope::TurnAttackers | ExtraCombatUntapScope::ControlledTurnAttackers => {
            let turn_num = scheduler::turn(state).number;
            let declared = turn_attacker_refs(state, turn_num);
            if declared.is_empty() {
                return Ok(Vec::new());
            }
            let controlled_only = scope == ExtraCombatUntapScope::ControlledTurnAttackers;
            let mut objects = Vec::new();
            for card in state.battlefield() {
                if card.zone != Zone::Battlefield || card.phased_out {
                    continue;
                }
                let reference = card.reference();
                if !declared.contains(&reference) {
                    continue;
                }
                let Some(facts) = layers::current_characteristics(state, catalog, reference)
                    .map_err(|error| effect_error(entry, error))?
                else {
                    continue;
                };
                if facts.has_type(CardType::Creature)
                    && (!controlled_only || facts.controller == controller)
                {
                    objects.push(reference);
                }
            }
            Ok(objects)
        }
    }
}

/// Collect live battlefield creatures currently controlled by `controller` for
/// keyword riders that do not perform an untap (Response // Resurgence).
fn collect_controlled_creatures(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    controller: SeatId,
) -> Result<Vec<ObjectRef>, Error> {
    collect_scope_creatures(
        state,
        catalog,
        entry,
        controller,
        ExtraCombatUntapScope::ControlledCreatures,
    )
}

/// Untap all live tapped battlefield creatures that were declared as attackers
/// earlier this turn (called at `Step::BeginningCombat` for Full Throttle and
/// World at War).
pub(crate) fn untap_turn_attackers(state: &mut State, catalog: &Catalog) -> Result<(), Error> {
    let turn_num = scheduler::turn(state).number;
    let declared = turn_attacker_refs(state, turn_num);
    if declared.is_empty() {
        return Ok(());
    }
    let mut objects = Vec::new();
    for card in state.battlefield() {
        if card.zone != Zone::Battlefield || card.phased_out || !card.tapped {
            continue;
        }
        let reference = card.reference();
        if !declared.contains(&reference) {
            continue;
        }
        let Some(facts) = layers::current_characteristics(state, catalog, reference)? else {
            continue;
        };
        if facts.has_type(CardType::Creature) {
            objects.push(reference);
        }
    }
    if !objects.is_empty() {
        events::commit_ordinary_taps(
            state,
            catalog,
            &objects,
            false,
            events::CommittedTapCause::Effect,
        )?;
    }
    Ok(())
}

/// Returns whether a `Step::PostcombatMain` has already begun during `turn_num`.
fn has_postcombat_main_begun(state: &State, turn_num: u64, active: SeatId) -> bool {
    let mut current_turn: Option<u64> = None;
    for row in events::journal(state) {
        match row.kind {
            EventKind::Scheduler(scheduler::SchedulerEvent::TurnBegan { number, .. }) => {
                current_turn = Some(number);
            }
            EventKind::Scheduler(scheduler::SchedulerEvent::StepBegan {
                active: step_active,
                step: Step::PostcombatMain,
            }) if current_turn == Some(turn_num) && step_active == active => {
                return true;
            }
            _ => {}
        }
    }
    false
}

/// Returns whether the current step is the first `Step::PostcombatMain` of
/// `turn_num`.
fn is_currently_first_postcombat_main(state: &State, turn_num: u64, active: SeatId) -> bool {
    if scheduler::turn(state).step != Step::PostcombatMain {
        return false;
    }
    let last_step_event = events::journal(state).iter().rev().find_map(|row| {
        matches!(
            row.kind,
            EventKind::Scheduler(scheduler::SchedulerEvent::StepBegan {
                active: step_active,
                step: Step::PostcombatMain,
            }) if step_active == active
        )
        .then_some(row.id)
    });
    last_step_event.is_some_and(|event_id| {
        events::subscriptions::is_first_postcombat_main_of_turn(
            state, event_id, turn_num, active,
        )
    })
}

pub(super) fn execute(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    plan: ExtraCombatPlan,
) -> Result<EffectProgress, Error> {
    let controller = entry.object.controller;
    let current = scheduler::turn(state);
    let step = current.step;
    let active = current.active;
    let turn_num = current.number;
    let own_turn = active == controller;
    let in_main = matches!(step, Step::PrecombatMain | Step::PostcombatMain);

    // An Equipment's controller need not control its attacking wearer.
    // The first-combat intervening condition gates the entire trigger.
    let equipment_attack = matches!(
        (plan.untap, plan.rider),
        (ExtraCombatUntapScope::EquippedCreature, ExtraCombatRider::None)
            | (ExtraCombatUntapScope::AttackingCreatures, ExtraCombatRider::None)
    );
    if plan.phase_mode == ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat
        && matches!(plan.untap, ExtraCombatUntapScope::EquippedCreature
            | ExtraCombatUntapScope::AttackingCreatures)
        && (!step.is_combat() || (!own_turn && !equipment_attack)
            || !scheduler::is_first_combat_phase_of_turn(state, turn_num, active))
    {
        return Ok(completed(false));
    }

    if equipment_attack && plan.phase_mode == ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat {
        let events::TriggerContext::Attack { declaration, member, attacker, recipient } =
            &entry.trigger_context
        else {
            return Err(super::invalid_state("equipped attack requires a declared attacker"));
        };
        let sealed = events::event_at(state, *declaration).and_then(|row| match &row.kind {
            EventKind::Combat(CombatEvent::AttackersDeclared { declaration: Some(batch), .. }) => {
                batch.members.get(*member as usize)
            }
            _ => None,
        });
        if !sealed.is_some_and(|attack| {
            attack.facts.reference == *attacker
                && attack.recipient == *recipient
                && attack.equipment.iter().any(|observer| {
                    Some(observer.equipment) == entry.object.source && observer.wearer == *attacker
                })
        }) {
            return Err(super::invalid_state("equipped attack differs from its declaration"));
        }
    }

    let mut changed = false;

    // 1. Snapshot recipients before untapping (important for attacking-creature riders).
    let scope_objects = collect_scope_creatures(state, catalog, entry, controller, plan.untap)?;
    let tapped_objects: Vec<ObjectRef> = scope_objects
        .iter()
        .copied()
        .filter(|&reference| state.object(reference).is_ok_and(|card| card.tapped))
        .collect();

    if !tapped_objects.is_empty() {
        let emitted = if matches!(plan.untap, ExtraCombatUntapScope::Source
            | ExtraCombatUntapScope::TargetCreature | ExtraCombatUntapScope::ControlledModifiedCreatures)
        {
            events::commit_public_tap_state_snapshot(state, catalog, &tapped_objects, false)
        } else {
            events::commit_ordinary_taps(state, catalog, &tapped_objects, false, events::CommittedTapCause::Effect)
        }.map_err(|error| effect_error(entry, error))?;
        changed |= !emitted.is_empty();
    }

    // 2. Apply rider effects to the matched creature set.
    match plan.rider {
        ExtraCombatRider::None => {}
        ExtraCombatRider::GrantTrampleLifelinkHasteUntilEndOfTurn => {
            if !scope_objects.is_empty() {
                let modifier = Modifier {
                    power: 0,
                    toughness: 0,
                    keywords: vec![Keyword::Trample, Keyword::Lifelink, Keyword::Haste],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                    granted_abilities: Vec::new(),
                };
                layers::add_until_end_of_turn_set(state, catalog, &scope_objects, modifier)
                    .map_err(|error| effect_error(entry, error))?;
                changed = true;
            }
        }
        ExtraCombatRider::GrantFirstStrikeUntilEndOfTurn => {
            if !scope_objects.is_empty() {
                let modifier = Modifier {
                    power: 0,
                    toughness: 0,
                    keywords: vec![Keyword::FirstStrike],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                    granted_abilities: Vec::new(),
                };
                layers::add_until_end_of_turn_set(state, catalog, &scope_objects, modifier)
                    .map_err(|error| effect_error(entry, error))?;
                changed = true;
            }
        }
        ExtraCombatRider::GrantFirstStrikeVigilanceUntilEndOfTurn => {
            let recipients = collect_controlled_creatures(state, catalog, entry, controller)?;
            if !recipients.is_empty() {
                let modifier = Modifier {
                    power: 0,
                    toughness: 0,
                    keywords: vec![Keyword::FirstStrike, Keyword::Vigilance],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                    granted_abilities: Vec::new(),
                };
                layers::add_until_end_of_turn_set(state, catalog, &recipients, modifier)
                    .map_err(|error| effect_error(entry, error))?;
                changed = true;
            }
        }
        ExtraCombatRider::GoadAttackingCreatures => {
            if !scope_objects.is_empty() {
                let batch = goad::execute_goad_many(state, catalog, entry, &scope_objects, false)?;
                changed |= !batch.goaded.is_empty();
            }
        }
    }

    // 3. Schedule phase insertion if the timing condition holds.
    let schedule_kind = match plan.phase_mode {
        ExtraCombatPhaseMode::OneCombatAfterCurrent => {
            (in_main || step.is_combat()).then_some(ExtraCombatScheduleKind::OneCombat)
        }
        ExtraCombatPhaseMode::OneCombatAfterCurrentOwnTurn => {
            (own_turn && (in_main || step.is_combat()))
                .then_some(ExtraCombatScheduleKind::OneCombat)
        }
        ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat => {
            ((own_turn || equipment_attack)
                && step.is_combat()
                && scheduler::is_first_combat_phase_of_turn(state, turn_num, active))
            .then_some(ExtraCombatScheduleKind::OneCombat)
        }
        ExtraCombatPhaseMode::OneCombatAfterOwnMain => {
            (own_turn && in_main).then_some(ExtraCombatScheduleKind::OneCombat)
        }
        ExtraCombatPhaseMode::CombatAndMainAfterMain => {
            in_main.then_some(ExtraCombatScheduleKind::CombatAndMain)
        }
        ExtraCombatPhaseMode::CombatAndMainAfterOwnMain => {
            (own_turn && in_main).then_some(ExtraCombatScheduleKind::CombatAndMain)
        }
        ExtraCombatPhaseMode::TwoCombatsAfterMainUntapTurnAttackersEachCombat => in_main
            .then_some(ExtraCombatScheduleKind::TwoCombatsUntapTurnAttackersEachCombat),
        ExtraCombatPhaseMode::CombatAndMainAfterFirstPostcombatMainUntapTurnAttackers => {
            // Rebound resolves during upkeep, before the first main phase.
            let before_first_postcombat = (matches!(
                step, Step::Untap | Step::Upkeep | Step::Draw | Step::PrecombatMain
            ) || step.is_combat()) && !has_postcombat_main_begun(state, turn_num, active);
            let in_first_postcombat =
                is_currently_first_postcombat_main(state, turn_num, active);
            (before_first_postcombat || in_first_postcombat).then_some(
                ExtraCombatScheduleKind::CombatAndMainAfterFirstPostcombatMainUntapTurnAttackers,
            )
        }
    };

    if let Some(kind) = schedule_kind {
        scheduler::schedule_extra_combat(catalog, state, entry, path, kind)?;
        changed = true;
    }

    Ok(completed(changed))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn extra_combat_plan_validate_rejects_mismatched_riders() {
        let valid_najeela = ExtraCombatPlan {
            untap: ExtraCombatUntapScope::AttackingCreatures,
            phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
            rider: ExtraCombatRider::GrantTrampleLifelinkHasteUntilEndOfTurn,
        };
        assert!(valid_najeela.validate().is_ok());

        let valid_resurgence = ExtraCombatPlan {
            untap: ExtraCombatUntapScope::None,
            phase_mode: ExtraCombatPhaseMode::CombatAndMainAfterOwnMain,
            rider: ExtraCombatRider::GrantFirstStrikeVigilanceUntilEndOfTurn,
        };
        assert!(valid_resurgence.validate().is_ok());

        let bad_goad = ExtraCombatPlan {
            untap: ExtraCombatUntapScope::ControlledCreatures,
            phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
            rider: ExtraCombatRider::GoadAttackingCreatures,
        };
        assert!(bad_goad.validate().is_err());

        let bad_resurgence = ExtraCombatPlan {
            untap: ExtraCombatUntapScope::ControlledCreatures,
            phase_mode: ExtraCombatPhaseMode::CombatAndMainAfterOwnMain,
            rider: ExtraCombatRider::GrantFirstStrikeVigilanceUntilEndOfTurn,
        };
        assert!(bad_resurgence.validate().is_err());

        let valid_karlach = ExtraCombatPlan {
            untap: ExtraCombatUntapScope::AttackingCreatures,
            phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
            rider: ExtraCombatRider::GrantFirstStrikeUntilEndOfTurn,
        };
        assert!(valid_karlach.validate().is_ok());

        let bad_karlach = ExtraCombatPlan {
            untap: ExtraCombatUntapScope::ControlledCreatures,
            phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
            rider: ExtraCombatRider::GrantFirstStrikeUntilEndOfTurn,
        };
        assert!(bad_karlach.validate().is_err());
    }

    mod w9_variants {
        use super::*;
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, ManaColor, ManaCost,
            Operation, fixture_catalog_v6,
        };
        use crate::game::combat::AttackAssignment;
        use crate::game::effects::InstructionOutcome;
        use crate::game::scheduler::{ProgramRef, SchedulerEvent, StackKind, StackObject};
        use crate::game::state::{
            Fixture, FixtureCard, FixturePlayer, GameConfig, StackId,
        };

        const P0: SeatId = SeatId(0);
        const P1: SeatId = SeatId(1);
        const CELEBRANT_ID: &str = "90000000-0000-0000-0000-000000000001";
        const GLOVE_ID: &str = "90000000-0000-0000-0000-000000000002";
        const KARLACH_ID: &str = "90000000-0000-0000-0000-000000000003";
        const GODO_ID: &str = "90000000-0000-0000-0000-000000000004";
        const WALLBREAKER_ID: &str = "90000000-0000-0000-0000-000000000005";
        const BEAR_ID: &str = "90000000-0000-0000-0000-000000000006";
        const SAMURAI_ID: &str = "90000000-0000-0000-0000-000000000007";
        const VIGILANT_ID: &str = "90000000-0000-0000-0000-000000000008";

        fn spell_card(
            id: &str,
            name: &str,
            card_type: CardType,
            subtypes: &[&str],
            keywords: Vec<Keyword>,
            instructions: Vec<Operation>,
        ) -> CardDefinition {
            let is_creature = card_type == CardType::Creature;
            let pin = "9".repeat(64);
            use crate::game::artifacts::trigger::TriggerEvent;
            use crate::game::events::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing};
            let mut abilities = vec![AbilityDefinition {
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
            }];
            if !instructions.is_empty() {
                let event = if is_creature {
                    TriggerEvent::SelfAttacked
                } else {
                    TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Attack { subject: AttackSubject::EquippedCreature },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    })
                };
                abilities.push(AbilityDefinition {
                    id: format!("{id}:ab1"),
                    kind: AbilityKind::Triggered { event },
                    instructions,
                    ..abilities[0].clone()
                });
            }
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                snow: false,
                world: false,
                id: id.into(),
                name: name.into(),
                card_types: vec![card_type],
                legendary: false,
                basic: false,
                token: false,
                subtypes: subtypes.iter().map(|s| (*s).into()).collect(),
                power: is_creature.then_some(3),
                toughness: is_creature.then_some(3),
                keywords,
                colors: if is_creature {
                    vec![ManaColor::Red]
                } else {
                    Vec::new()
                },
                color_identity: if is_creature {
                    vec![ManaColor::Red]
                } else {
                    Vec::new()
                },
                mana_cost: Some(ManaCost {
                    generic: 3,
                    colored: [0; 6],
                }),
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

        fn v6_catalog() -> Catalog {
            let celebrant_plan = ExtraCombatPlan {
                untap: ExtraCombatUntapScope::ControlledCreaturesExcludingSource,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                rider: ExtraCombatRider::None,
            };
            let glove_plan = ExtraCombatPlan {
                untap: ExtraCombatUntapScope::EquippedCreature,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                rider: ExtraCombatRider::None,
            };
            let karlach_plan = ExtraCombatPlan {
                untap: ExtraCombatUntapScope::AttackingCreatures,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                rider: ExtraCombatRider::GrantFirstStrikeUntilEndOfTurn,
            };
            let godo_plan = ExtraCombatPlan {
                untap: ExtraCombatUntapScope::SourceAndControlledSamurai,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                rider: ExtraCombatRider::None,
            };
            let wallbreaker_plan = ExtraCombatPlan {
                untap: ExtraCombatUntapScope::AttackingCreatures,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                rider: ExtraCombatRider::None,
            };
            fixture_catalog_v6(vec![
                spell_card(
                    CELEBRANT_ID,
                    "Combat Celebrant Fixture",
                    CardType::Creature,
                    &["Human", "Warrior"],
                    vec![Keyword::Haste],
                    vec![Operation::ScheduleExtraCombat {
                        plan: celebrant_plan,
                    }],
                ),
                spell_card(
                    GLOVE_ID,
                    "Genji Glove Fixture",
                    CardType::Artifact,
                    &["equipment"],
                    Vec::new(),
                    vec![Operation::ScheduleExtraCombat { plan: glove_plan }],
                ),
                spell_card(
                    KARLACH_ID,
                    "Karlach Fixture",
                    CardType::Creature,
                    &["Tiefling", "Barbarian"],
                    vec![Keyword::Haste],
                    vec![Operation::ScheduleExtraCombat { plan: karlach_plan }],
                ),
                spell_card(
                    GODO_ID,
                    "Godo Fixture",
                    CardType::Creature,
                    &["Human", "Barbarian"],
                    vec![Keyword::Haste],
                    vec![Operation::ScheduleExtraCombat { plan: godo_plan }],
                ),
                spell_card(
                    WALLBREAKER_ID,
                    "Hexplate Wallbreaker Fixture",
                    CardType::Artifact,
                    &["equipment"],
                    Vec::new(),
                    vec![Operation::ScheduleExtraCombat {
                        plan: wallbreaker_plan,
                    }],
                ),
                spell_card(
                    BEAR_ID,
                    "Bear Fixture",
                    CardType::Creature,
                    &["Bear"],
                    vec![Keyword::Haste],
                    Vec::new(),
                ),
                spell_card(
                    SAMURAI_ID,
                    "Samurai Fixture",
                    CardType::Creature,
                    &["Samurai"],
                    vec![Keyword::Haste],
                    Vec::new(),
                ),
                spell_card(
                    VIGILANT_ID,
                    "Vigilant Fixture",
                    CardType::Creature,
                    &["Soldier"],
                    vec![Keyword::Haste, Keyword::Vigilance],
                    Vec::new(),
                ),
            ])
            .expect("all w9 ExtraCombatPlan variants should validate under schema v6")
        }

        fn make_state(catalog: &Catalog, cards: Vec<FixtureCard>) -> State {
            State::from_fixture(
                catalog,
                Fixture {
                    game_id: "w9-extra-combat".into(),
                    seed: 9,
                    first_player: P0,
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
                    cards,
                },
            )
            .unwrap()
        }

        fn bf(def: &str, owner: SeatId, controller: SeatId, tapped: bool) -> FixtureCard {
            FixtureCard {
                definition: def.into(),
                owner,
                controller,
                zone: Zone::Battlefield,
                tapped,
                commander: false,
            }
        }

        fn enter_declare_attackers(state: &mut State, seat: SeatId, emit_turn: bool) {
            state.scheduler.turn.number = 1;
            state.scheduler.turn.active = seat;
            if emit_turn {
                events::enable_event_time(state).unwrap();
                state.begin_player_turn(seat).unwrap();
                events::emit(
                    state,
                    EventKind::Scheduler(SchedulerEvent::TurnBegan {
                        active: seat,
                        number: 1,
                    }),
                )
                .unwrap();
            }
            for step in [Step::BeginningCombat, Step::DeclareAttackers] {
                state.scheduler.turn.step = step;
                state.scheduler.step_occurrence += 1;
                events::emit(
                    state,
                    EventKind::Scheduler(SchedulerEvent::StepBegan { active: seat, step }),
                )
                .unwrap();
            }
        }

        fn run_plan(
            state: &mut State,
            catalog: &Catalog,
            card_id: &str,
            source: Option<ObjectRef>,
            plan: ExtraCombatPlan,
        ) -> EffectProgress {
            state.scheduler.next_stack += 1;
            let entry = StackEntry {
                id: StackId(state.scheduler.next_stack),
                note: None,
                public_announcement: None,
                paid_cost: None,
                previous_effect_result: None,
                action_announcement: None,
                counter_target_snapshot: None,
                is_copy: false,
                ward_payment: None,
                trigger_context: if matches!(plan.untap, ExtraCombatUntapScope::EquippedCreature
                    | ExtraCombatUntapScope::AttackingCreatures)
                {
                    let attacker = combat::last_declared_attacks(state).unwrap()[0].attacker;
                    events::TriggerContext::Attack {
                        declaration: combat::declaration_id(state).unwrap(),
                        member: 0,
                        attacker,
                        recipient: combat::attack_recipient(state, attacker).unwrap(),
                    }
                } else {
                    Default::default()
                },
                trigger_source_damage: None,
                triggered_modes: Vec::new(),
                triggered_target_groups: Vec::new(),
                triggered_damage_shares: Vec::new(),
                trigger_declaration: None,
                trigger_occurrence: None,
                object: StackObject {
                    controller: P0,
                    kind: StackKind::TriggeredAbility,
                    source,
                    program: ProgramRef {
                        card: card_id.into(),
                        ability: Some(format!("{card_id}:ab1")),
                    },
                    targets: Vec::new(),
                },
                instruction: 0,
                targets_checked: true,
                reflexive_body: Vec::new(),
                reflexive_paid_x: None,
            };
            state.scheduler.stack.push(entry.clone());
            let path = InstructionPath::flat(0).unwrap();
            let progress = execute(state, catalog, &entry, &path, plan).unwrap();
            state.scheduler.stack.pop();
            progress
        }

        fn scheduled_one_combat_count(state: &State) -> usize {
            events::events_after(state, events::EventId(0))
                .iter()
                .filter(|row| {
                    matches!(
                        row.kind,
                        EventKind::Scheduler(SchedulerEvent::ExtraCombatScheduled {
                            kind: ExtraCombatScheduleKind::OneCombat,
                            ..
                        })
                    )
                })
                .count()
        }

        #[test]
        fn extra_combat_untaps_only_the_trigger_source_and_still_schedules_if_absent() {
            let catalog = v6_catalog();
            for source_live in [true, false] {
                let mut state = make_state(&catalog, vec![
                    bf(CELEBRANT_ID, P0, P0, true), bf(BEAR_ID, P0, P0, true),
                ]);
                let source = state.battlefield().find(|card| card.definition == CELEBRANT_ID)
                    .unwrap().reference();
                let other = state.battlefield().find(|card| card.definition == BEAR_ID)
                    .unwrap().reference();
                let announced = if source_live { source } else {
                    ObjectRef { incarnation: source.incarnation + 1, ..source }
                };
                enter_declare_attackers(&mut state, P0, true);
                let plan = ExtraCombatPlan {
                    untap: ExtraCombatUntapScope::Source,
                    phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                    rider: ExtraCombatRider::None,
                };
                assert!(matches!(run_plan(&mut state, &catalog, CELEBRANT_ID, Some(announced), plan),
                    EffectProgress::Complete(InstructionOutcome::Applied)));
                assert_eq!(state.object(source).unwrap().tapped, !source_live);
                assert!(state.object(other).unwrap().tapped);
                assert_eq!(scheduled_one_combat_count(&state), 1);
            }
        }

        #[test]
        fn v2_combat_celebrant_untaps_other_controlled_creatures_only() {
            let catalog = v6_catalog();
            let mut state = make_state(
                &catalog,
                vec![
                    bf(CELEBRANT_ID, P0, P0, true),
                    bf(BEAR_ID, P0, P0, true),
                    bf(BEAR_ID, P1, P1, true),
                ],
            );
            let celebrant = state
                .battlefield()
                .find(|c| c.definition == CELEBRANT_ID)
                .unwrap()
                .reference();
            let own_bear = state
                .battlefield()
                .find(|c| c.definition == BEAR_ID && c.controller == P0)
                .unwrap()
                .reference();
            let opp_bear = state
                .battlefield()
                .find(|c| c.definition == BEAR_ID && c.controller == P1)
                .unwrap()
                .reference();

            enter_declare_attackers(&mut state, P0, true);
            let plan = ExtraCombatPlan {
                untap: ExtraCombatUntapScope::ControlledCreaturesExcludingSource,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                rider: ExtraCombatRider::None,
            };
            let progress = run_plan(&mut state, &catalog, CELEBRANT_ID, Some(celebrant), plan);
            assert!(matches!(
                progress,
                EffectProgress::Complete(InstructionOutcome::Applied)
            ));
            assert!(state.object(celebrant).unwrap().tapped);
            assert!(!state.object(own_bear).unwrap().tapped);
            assert!(state.object(opp_bear).unwrap().tapped);
            assert_eq!(scheduled_one_combat_count(&state), 1);
        }

        #[test]
        fn v8_genji_glove_untaps_equipped_creature_and_checks_first_combat() {
            let catalog = v6_catalog();
            let mut state = make_state(
                &catalog,
                vec![
                    bf(GLOVE_ID, P0, P0, false),
                    bf(BEAR_ID, P1, P1, false),
                    bf(SAMURAI_ID, P0, P0, true),
                ],
            );
            let glove = state
                .battlefield()
                .find(|c| c.definition == GLOVE_ID)
                .unwrap()
                .reference();
            let equipped = state
                .battlefield()
                .find(|c| c.definition == BEAR_ID)
                .unwrap()
                .reference();
            let other = state
                .battlefield()
                .find(|c| c.definition == SAMURAI_ID)
                .unwrap()
                .reference();
            state.attach_to_object(glove, equipped).unwrap();

            enter_declare_attackers(&mut state, P1, true);
            combat::begin_combat(&mut state);
            combat::declare_attackers(
                &catalog, &mut state, P1,
                &[AttackAssignment { attacker: equipped, defender: P0, permanent: None }],
            ).unwrap();
            assert!(state.object(equipped).unwrap().tapped);
            let mut departed = state.clone();
            state.attach_to_object(glove, other).unwrap();
            let plan = ExtraCombatPlan {
                untap: ExtraCombatUntapScope::EquippedCreature,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                rider: ExtraCombatRider::None,
            };
            let progress = run_plan(&mut state, &catalog, GLOVE_ID, Some(glove), plan);
            assert!(matches!(
                progress,
                EffectProgress::Complete(InstructionOutcome::Applied)
            ));
            assert!(!state.object(equipped).unwrap().tapped);
            assert!(state.object(other).unwrap().tapped);
            assert_eq!(scheduled_one_combat_count(&state), 1);

            // The stack object survives its source leaving the battlefield.
            departed.move_object(glove, Zone::Graveyard, None).unwrap();
            run_plan(&mut departed, &catalog, GLOVE_ID, Some(glove), plan);
            assert!(!departed.object(equipped).unwrap().tapped);
            assert!(departed.object(other).unwrap().tapped);
            assert_eq!(scheduled_one_combat_count(&departed), 1);

            // A later combat must not apply either half of the trigger.
            state.object_mut(equipped).unwrap().tapped = true;
            enter_declare_attackers(&mut state, P1, false);
            let progress2 = run_plan(&mut state, &catalog, GLOVE_ID, Some(glove), plan);
            assert!(matches!(
                progress2,
                EffectProgress::Complete(InstructionOutcome::Skipped)
            ));
            assert!(state.object(equipped).unwrap().tapped);
            assert_eq!(scheduled_one_combat_count(&state), 1);

            assert!(state.object(other).unwrap().tapped);
        }

        #[test]
        fn v9_karlach_untaps_attackers_grants_first_strike_and_gates_first_combat() {
            let catalog = v6_catalog();
            let mut state = make_state(
                &catalog,
                vec![
                    bf(KARLACH_ID, P0, P0, false),
                    bf(VIGILANT_ID, P0, P0, false),
                    bf(BEAR_ID, P0, P0, true),
                ],
            );
            let karlach = state
                .battlefield()
                .find(|c| c.definition == KARLACH_ID)
                .unwrap()
                .reference();
            let vigilant = state
                .battlefield()
                .find(|c| c.definition == VIGILANT_ID)
                .unwrap()
                .reference();
            let bystander = state
                .battlefield()
                .find(|c| c.definition == BEAR_ID)
                .unwrap()
                .reference();

            state.object_mut(bystander).unwrap().tapped = true;
            enter_declare_attackers(&mut state, P0, true);
            combat::begin_combat(&mut state);
            combat::declare_attackers(
                &catalog,
                &mut state,
                P0,
                &[
                    AttackAssignment {
                        attacker: karlach,
                        defender: P1,
                        permanent: None,
                    },
                    AttackAssignment {
                        attacker: vigilant,
                        defender: P1,
                        permanent: None,
                    },
                ],
            )
            .unwrap();
            assert!(state.object(karlach).unwrap().tapped);
            assert!(!state.object(vigilant).unwrap().tapped);

            let plan = ExtraCombatPlan {
                untap: ExtraCombatUntapScope::AttackingCreatures,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                rider: ExtraCombatRider::GrantFirstStrikeUntilEndOfTurn,
            };
            let progress = run_plan(&mut state, &catalog, KARLACH_ID, Some(karlach), plan);
            assert!(matches!(
                progress,
                EffectProgress::Complete(InstructionOutcome::Applied)
            ));
            assert!(!state.object(karlach).unwrap().tapped);
            assert!(!state.object(vigilant).unwrap().tapped);
            assert!(state.object(bystander).unwrap().tapped);
            assert!(
                layers::current_characteristics(&state, &catalog, karlach)
                    .unwrap()
                    .unwrap()
                    .has_keyword(Keyword::FirstStrike)
            );
            assert!(
                layers::current_characteristics(&state, &catalog, vigilant)
                    .unwrap()
                    .unwrap()
                    .has_keyword(Keyword::FirstStrike)
            );
            assert!(
                !layers::current_characteristics(&state, &catalog, bystander)
                    .unwrap()
                    .unwrap()
                    .has_keyword(Keyword::FirstStrike)
            );
            assert_eq!(scheduled_one_combat_count(&state), 1);

            // Second combat phase: does not schedule a second extra combat.
            enter_declare_attackers(&mut state, P0, false);
            state.object_mut(karlach).unwrap().tapped = true;
            let second = run_plan(&mut state, &catalog, KARLACH_ID, Some(karlach), plan);
            assert!(matches!(second, EffectProgress::Complete(InstructionOutcome::Skipped)));
            assert!(state.object(karlach).unwrap().tapped);
            assert_eq!(scheduled_one_combat_count(&state), 1);
        }

        #[test]
        fn v11_godo_untaps_source_and_controlled_samurai_only() {
            let catalog = v6_catalog();
            let mut state = make_state(
                &catalog,
                vec![
                    bf(GODO_ID, P0, P0, true),
                    bf(SAMURAI_ID, P0, P0, true),
                    bf(BEAR_ID, P0, P0, true),
                    bf(SAMURAI_ID, P1, P1, true),
                ],
            );
            let godo = state
                .battlefield()
                .find(|c| c.definition == GODO_ID)
                .unwrap()
                .reference();
            let own_samurai = state
                .battlefield()
                .find(|c| c.definition == SAMURAI_ID && c.controller == P0)
                .unwrap()
                .reference();
            let own_bear = state
                .battlefield()
                .find(|c| c.definition == BEAR_ID)
                .unwrap()
                .reference();
            let opp_samurai = state
                .battlefield()
                .find(|c| c.definition == SAMURAI_ID && c.controller == P1)
                .unwrap()
                .reference();

            enter_declare_attackers(&mut state, P0, true);
            let plan = ExtraCombatPlan {
                untap: ExtraCombatUntapScope::SourceAndControlledSamurai,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                rider: ExtraCombatRider::None,
            };
            let progress = run_plan(&mut state, &catalog, GODO_ID, Some(godo), plan);
            assert!(matches!(
                progress,
                EffectProgress::Complete(InstructionOutcome::Applied)
            ));
            assert!(!state.object(godo).unwrap().tapped);
            assert!(!state.object(own_samurai).unwrap().tapped);
            assert!(state.object(own_bear).unwrap().tapped);
            assert!(state.object(opp_samurai).unwrap().tapped);
            assert_eq!(scheduled_one_combat_count(&state), 1);

            // Missing source still untaps controlled Samurai and schedules extra combat.
            let mut gone_state = make_state(
                &catalog,
                vec![bf(SAMURAI_ID, P0, P0, true), bf(BEAR_ID, P0, P0, true)],
            );
            let gone_samurai = gone_state
                .battlefield()
                .find(|c| c.definition == SAMURAI_ID)
                .unwrap()
                .reference();
            let gone_bear = gone_state
                .battlefield()
                .find(|c| c.definition == BEAR_ID)
                .unwrap()
                .reference();
            enter_declare_attackers(&mut gone_state, P0, true);
            run_plan(&mut gone_state, &catalog, GODO_ID, None, plan);
            assert!(!gone_state.object(gone_samurai).unwrap().tapped);
            assert!(gone_state.object(gone_bear).unwrap().tapped);
            assert_eq!(scheduled_one_combat_count(&gone_state), 1);
        }

        #[test]
        fn v12_hexplate_wallbreaker_untaps_attackers_in_first_combat() {
            let catalog = v6_catalog();
            let mut state = make_state(
                &catalog,
                vec![
                    bf(WALLBREAKER_ID, P0, P0, false),
                    bf(BEAR_ID, P0, P0, false),
                    bf(SAMURAI_ID, P0, P0, true),
                ],
            );
            let wallbreaker = state
                .battlefield()
                .find(|c| c.definition == WALLBREAKER_ID)
                .unwrap()
                .reference();
            let attacker = state
                .battlefield()
                .find(|c| c.definition == BEAR_ID)
                .unwrap()
                .reference();
            let bystander = state
                .battlefield()
                .find(|c| c.definition == SAMURAI_ID)
                .unwrap()
                .reference();

            state.attach_to_object(wallbreaker, attacker).unwrap();
            state.object_mut(bystander).unwrap().tapped = true;
            enter_declare_attackers(&mut state, P0, true);
            combat::begin_combat(&mut state);
            combat::declare_attackers(
                &catalog,
                &mut state,
                P0,
                &[AttackAssignment {
                    attacker,
                    defender: P1,
                    permanent: None,
                }],
            )
            .unwrap();
            assert!(state.object(attacker).unwrap().tapped);

            let plan = ExtraCombatPlan {
                untap: ExtraCombatUntapScope::AttackingCreatures,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                rider: ExtraCombatRider::None,
            };
            let progress = run_plan(&mut state, &catalog, WALLBREAKER_ID, Some(wallbreaker), plan);
            assert!(matches!(
                progress,
                EffectProgress::Complete(InstructionOutcome::Applied)
            ));
            assert!(!state.object(attacker).unwrap().tapped);
            assert!(state.object(bystander).unwrap().tapped);
            assert_eq!(scheduled_one_combat_count(&state), 1);

            state.object_mut(attacker).unwrap().tapped = true;
            enter_declare_attackers(&mut state, P0, false);
            let second = run_plan(&mut state, &catalog, WALLBREAKER_ID, Some(wallbreaker), plan);
            assert!(matches!(second, EffectProgress::Complete(InstructionOutcome::Skipped)));
            assert!(state.object(attacker).unwrap().tapped);
            assert_eq!(scheduled_one_combat_count(&state), 1);
        }
    }
}
