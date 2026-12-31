//! Execute `Operation::CreateDamagePreventionShield` using the existing
//! durable damage-modifier queue in `events::damage`.

use super::{amounts, bindings, effect_error, invalid_state};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::instruction::{
    DamagePreventionKind, DamagePreventionMode, DamagePreventionSubject,
};
use crate::game::artifacts::prevention_scope::{
    DamagePreventionScope, ResolvedScopeRefs, ScopeObjectRef,
};
use crate::game::events::{
    self, DamageModifierEffect, DamageScope, DamageTarget, DynamicShieldFilter, NewDamageModifier,
    PreventionAmount,
};
use crate::game::layers::Duration;
use crate::game::scheduler::{self, StackEntry};
use crate::game::state::{ObjectRef, State, Zone};
use crate::game::wire::{Error, Target};

fn resolve_scope_ref(
    state: &State,
    entry: &StackEntry,
    reference: ScopeObjectRef,
) -> Result<Option<ObjectRef>, Error> {
    match reference {
        ScopeObjectRef::Source => Ok(bindings::live_battlefield_source(state, entry)),
        ScopeObjectRef::Target { slot } => {
            let Some(target) = bindings::current_bound_target(state, entry, usize::from(slot))?
            else {
                return Ok(None);
            };
            match target {
                Target::Object { object } => {
                    if state
                        .object(object)
                        .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
                    {
                        Ok(Some(object))
                    } else {
                        Ok(None)
                    }
                }
                Target::Player { .. } | Target::Stack { .. } => Ok(None),
            }
        }
    }
}

fn resolve_scope_refs(
    state: &State,
    entry: &StackEntry,
    scope: &DamagePreventionScope,
) -> Result<Option<ResolvedScopeRefs>, Error> {
    let source_ref = match scope.source_ref {
        None => None,
        Some(reference) => match resolve_scope_ref(state, entry, reference)? {
            Some(object) => Some(object),
            None => return Ok(None),
        },
    };
    let target_ref = match scope.target_ref {
        None => None,
        Some(reference) => match resolve_scope_ref(state, entry, reference)? {
            Some(object) => Some(object),
            None => return Ok(None),
        },
    };
    let excluded_source_ref = match scope.excluded_source_ref {
        None => None,
        Some(reference) => resolve_scope_ref(state, entry, reference)?,
    };
    let excluded_target_ref = match scope.excluded_target_ref {
        None => None,
        Some(reference) => resolve_scope_ref(state, entry, reference)?,
    };
    Ok(Some(ResolvedScopeRefs {
        source_ref,
        target_ref,
        excluded_source_ref,
        excluded_target_ref,
    }))
}

pub(super) fn apply(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    subject: &DamagePreventionSubject,
    mode: &DamagePreventionMode,
    damage_kind: DamagePreventionKind,
    application_group: Option<&str>,
    scope: Option<&DamagePreventionScope>,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 {
        return Err(invalid_state(
            "damage prevention shield requires artifact schema 6",
        ));
    }
    let scope_filter = match scope {
        None => None,
        Some(prevention_scope) => {
            let Some(resolved_refs) = resolve_scope_refs(state, entry, prevention_scope)? else {
                return Ok(false);
            };
            Some(DynamicShieldFilter {
                controller: entry.object.controller,
                scope: prevention_scope.clone(),
                resolved_refs,
            })
        }
    };
    let damage_scope = match subject {
        DamagePreventionSubject::Any => DamageScope::Any,
        DamagePreventionSubject::Controller => {
            if !state
                .player(entry.object.controller)
                .is_ok_and(|player| player.in_game)
            {
                return Ok(false);
            }
            DamageScope::Target(DamageTarget::Player(entry.object.controller))
        }
        DamagePreventionSubject::Source => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(false);
            };
            DamageScope::Target(DamageTarget::Object(source))
        }
        DamagePreventionSubject::Target { slot } => {
            let Some(target) = bindings::current_bound_target(state, entry, usize::from(*slot))?
            else {
                return Ok(false);
            };
            match target {
                Target::Player { seat } => {
                    if !state.player(seat).is_ok_and(|player| player.in_game) {
                        return Ok(false);
                    }
                    DamageScope::Target(DamageTarget::Player(seat))
                }
                Target::Object { object } => {
                    // Reject departed or phased-out permanent targets cleanly (CR 608.2b).
                    if !state.object(object).is_ok_and(|card| {
                        card.zone == Zone::Battlefield && !card.phased_out
                    }) {
                        return Ok(false);
                    }
                    DamageScope::Target(DamageTarget::Object(object))
                }
                Target::Stack { .. } => return Ok(false),
            }
        }
    };
    let (amount, label) = match mode {
        DamagePreventionMode::All => (PreventionAmount::All, "Prevent all damage".to_string()),
        DamagePreventionMode::NextInstance => (
            PreventionAmount::NextInstance { limit: None },
            "Prevent the next damage".to_string(),
        ),
        DamagePreventionMode::Amount { amount } => {
            let n = amounts::magnitude(state, catalog, entry, amount)?;
            if n == 0 {
                // Zero-amount prevention (e.g., X = 0) is a no-op and registers no shield.
                return Ok(false);
            }
            (
                PreventionAmount::Shield { remaining: n },
                format!("Prevent the next {n} damage"),
            )
        }
    };
    let combat = match damage_kind {
        DamagePreventionKind::Any => None,
        DamagePreventionKind::Combat => Some(true),
    };
    let label = if combat == Some(true) {
        format!("{label} (combat)")
    } else {
        label
    };
    let turn = scheduler::turn(state).number;
    events::register_damage_modifier(
        state,
        NewDamageModifier {
            scope: damage_scope,
            effect: DamageModifierEffect::Prevent {
                amount,
                aftermath: None,
            },
            label,
            expires_after_turn: Some(turn),
            combat,
            application_group: application_group.map(str::to_string),
            source: None,
            scope_filter,
        },
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

fn resolve_subject_target(
    state: &State,
    entry: &StackEntry,
    subject: &DamagePreventionSubject,
) -> Result<Option<DamageTarget>, Error> {
    match subject {
        DamagePreventionSubject::Any => Ok(None),
        DamagePreventionSubject::Controller => {
            if !state
                .player(entry.object.controller)
                .is_ok_and(|player| player.in_game)
            {
                return Ok(None);
            }
            Ok(Some(DamageTarget::Player(entry.object.controller)))
        }
        DamagePreventionSubject::Source => {
            Ok(bindings::live_battlefield_source(state, entry).map(DamageTarget::Object))
        }
        DamagePreventionSubject::Target { slot } => {
            let Some(target) = bindings::current_bound_target(state, entry, usize::from(*slot))?
            else {
                return Ok(None);
            };
            match target {
                Target::Player { seat } => {
                    if !state.player(seat).is_ok_and(|player| player.in_game) {
                        return Ok(None);
                    }
                    Ok(Some(DamageTarget::Player(seat)))
                }
                Target::Object { object } => {
                    if !state.object(object).is_ok_and(|card| {
                        card.zone == Zone::Battlefield && !card.phased_out
                    }) {
                        return Ok(None);
                    }
                    Ok(Some(DamageTarget::Object(object)))
                }
                Target::Stack { .. } => Ok(None),
            }
        }
    }
}

fn expires_after_turn_for(state: &State, duration: Option<Duration>) -> Option<u64> {
    match duration {
        Some(Duration::UntilEndOfTurn) => Some(scheduler::turn(state).number),
        _ => None,
    }
}

/// Register a single-instance prevention shield scoped to a player-chosen
/// damage source, preparing `PendingInstruction::ChooseDamageSource`.
pub(super) fn apply_chosen_source_shield(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    chosen_source: ObjectRef,
    subject: &DamagePreventionSubject,
    mode: &DamagePreventionMode,
    duration: Option<Duration>,
) -> Result<bool, Error> {
    let subject_target = match subject {
        DamagePreventionSubject::Any => None,
        _ => match resolve_subject_target(state, entry, subject)? {
            Some(target) => Some(target),
            None => return Ok(false),
        },
    };
    let (limit, label) = match mode {
        DamagePreventionMode::All => (None, "Prevent all damage from chosen source".to_string()),
        DamagePreventionMode::NextInstance => {
            (None, "Prevent the next damage from chosen source".to_string())
        }
        DamagePreventionMode::Amount { amount } => {
            let n = amounts::magnitude(state, catalog, entry, amount)?;
            if n == 0 {
                return Ok(false);
            }
            (
                Some(n),
                format!("Prevent the next {n} damage from chosen source"),
            )
        }
    };
    let expires_after_turn = expires_after_turn_for(state, duration);
    events::register_chosen_source_shield(
        state,
        chosen_source,
        subject_target,
        limit,
        expires_after_turn,
        label,
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

/// Register a damage redirection modifier scoped to a player-chosen damage
/// source, preparing `PendingInstruction::ChooseDamageSource`.
pub(super) fn apply_chosen_source_redirection(
    state: &mut State,
    _catalog: &Catalog,
    entry: &StackEntry,
    chosen_source: ObjectRef,
    subject: &DamagePreventionSubject,
    destination: &DamagePreventionSubject,
    duration: Option<Duration>,
    chosen_source_redirection_version: Option<u32>,
) -> Result<bool, Error> {
    let subject_target = match subject {
        DamagePreventionSubject::Any => None,
        _ => match resolve_subject_target(state, entry, subject)? {
            Some(target) => Some(target),
            None => return Ok(false),
        },
    };
    let Some(destination_target) = resolve_subject_target(state, entry, destination)? else {
        return Ok(false);
    };
    let expires_after_turn = expires_after_turn_for(state, duration);
    events::register_chosen_source_redirection(
        state,
        chosen_source,
        subject_target,
        destination_target,
        chosen_source_redirection_version,
        expires_after_turn,
        "Redirect damage from chosen source".to_string(),
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::quantity::AmountExpr;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor,
        ManaCost, Operation, ScopeTargetKind, TargetRequirement, fixture_catalog_v6,
    };
    use crate::game::events::{
        DamageKeywords, DamageProgress, DamageProposal, DamageSource, EventId, EventKind,
        SourceColors,
    };
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, StackId};

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SPELL: &str = "10000000-0000-0000-0000-0000000000f1";
    const ABILITY_SUFFIX: &str = ":spell";

    fn spell_definition(
        targets: Vec<TargetRequirement>,
        operation: Operation,
    ) -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: SPELL.into(),
            name: "Fixture prevention spell".into(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{SPELL}{ABILITY_SUFFIX}"),
                kind: AbilityKind::Spell,
                targets,
                instructions: vec![operation],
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

    fn setup(
        targets: Vec<TargetRequirement>,
        operation: Operation,
        bound_targets: Vec<Target>,
    ) -> (Catalog, State, StackEntry) {
        let catalog = fixture_catalog_v6(vec![spell_definition(targets, operation)]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-prevention".into(),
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
                cards: vec![FixtureCard {
                    definition: SPELL.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let hand_id = state.objects_in(CASTER, Zone::Hand)[0];
        let source = state.card(hand_id).unwrap().reference();
        let stack_source = state
            .move_object(source, Zone::Stack, Some(CASTER))
            .unwrap();
        let entry = StackEntry {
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
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(stack_source),
                program: ProgramRef {
                    card: SPELL.into(),
                    ability: Some(format!("{SPELL}{ABILITY_SUFFIX}")),
                },
                targets: bound_targets,
            },
            instruction: 0,
            targets_checked: true,
        };
        (catalog, state, entry)
    }

    fn deal_damage(
        state: &mut State,
        catalog: &Catalog,
        target: SeatId,
        amount: u32,
        combat: bool,
    ) {
        let proposal = DamageProposal {
            source: DamageSource {
                object: None,
                controller: CASTER,
                keywords: DamageKeywords::default(),
                colors: SourceColors::default(),
                protection_creature: None,
            },
            target: DamageTarget::Player(target),
            amount,
            combat,
        };
        match events::prepare_damage_with_catalog(state, catalog, vec![proposal]).unwrap() {
            DamageProgress::Complete(draft) => {
                events::commit_damage_with_catalog(state, catalog, draft).unwrap();
            }
            DamageProgress::Awaiting(_) => panic!("expected unambiguous damage resolution"),
        }
    }

    fn prevented_events(state: &State) -> Vec<u32> {
        events::events_after(state, EventId(0))
            .iter()
            .filter_map(|event| match event.kind {
                EventKind::DamagePrevented { amount, .. } => Some(amount),
                _ => None,
            })
            .collect()
    }

    #[test]
    fn fog_combat_only_ignores_noncombat_damage() {
        let (catalog, mut state, entry) = setup(
            vec![],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: None,
            },
            vec![],
        );

        let applied = apply(
            &mut state,
            &catalog,
            &entry,
            &DamagePreventionSubject::Any,
            &DamagePreventionMode::All,
            DamagePreventionKind::Combat,
            None,
            None,
        )
        .unwrap();
        assert!(applied);

        deal_damage(&mut state, &catalog, OPPONENT, 5, true);
        assert_eq!(state.player(OPPONENT).unwrap().life, 40);
        assert_eq!(prevented_events(&state), vec![5]);

        deal_damage(&mut state, &catalog, OPPONENT, 5, false);
        assert_eq!(state.player(OPPONENT).unwrap().life, 35);
        assert_eq!(prevented_events(&state), vec![5]);
    }

    #[test]
    fn healing_salve_amount_decrements_across_hits() {
        let (catalog, mut state, entry) = setup(
            vec![TargetRequirement::Player],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Target { slot: 0 },
                mode: DamagePreventionMode::Amount {
                    amount: AmountExpr::Fixed(3),
                },
                damage_kind: DamagePreventionKind::Any,
                application_group: None,
                scope: None,
            },
            vec![Target::Player { seat: OPPONENT }],
        );

        let applied = apply(
            &mut state,
            &catalog,
            &entry,
            &DamagePreventionSubject::Target { slot: 0 },
            &DamagePreventionMode::Amount {
                amount: AmountExpr::Fixed(3),
            },
            DamagePreventionKind::Any,
            None,
            None,
        )
        .unwrap();
        assert!(applied);

        deal_damage(&mut state, &catalog, OPPONENT, 2, false);
        assert_eq!(state.player(OPPONENT).unwrap().life, 40);
        assert_eq!(prevented_events(&state), vec![2]);

        deal_damage(&mut state, &catalog, OPPONENT, 2, false);
        assert_eq!(state.player(OPPONENT).unwrap().life, 39);
        assert_eq!(prevented_events(&state), vec![2, 1]);

        deal_damage(&mut state, &catalog, OPPONENT, 2, false);
        assert_eq!(state.player(OPPONENT).unwrap().life, 37);
        assert_eq!(prevented_events(&state), vec![2, 1]);
    }

    #[test]
    fn zero_amount_shield_is_noop() {
        let (catalog, mut state, entry) = setup(
            vec![TargetRequirement::Player],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Target { slot: 0 },
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Any,
                application_group: None,
                scope: None,
            },
            vec![Target::Player { seat: OPPONENT }],
        );

        let applied = apply(
            &mut state,
            &catalog,
            &entry,
            &DamagePreventionSubject::Target { slot: 0 },
            &DamagePreventionMode::Amount {
                amount: AmountExpr::Fixed(0),
            },
            DamagePreventionKind::Any,
            None,
            None,
        )
        .unwrap();
        assert!(!applied);

        deal_damage(&mut state, &catalog, OPPONENT, 3, false);
        assert_eq!(state.player(OPPONENT).unwrap().life, 37);
        assert!(prevented_events(&state).is_empty());
    }

    #[test]
    fn riot_control_self_shield_protects_controller_only() {
        let (catalog, mut state, entry) = setup(
            vec![],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Controller,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Any,
                application_group: None,
                scope: None,
            },
            vec![],
        );

        let applied = apply(
            &mut state,
            &catalog,
            &entry,
            &DamagePreventionSubject::Controller,
            &DamagePreventionMode::All,
            DamagePreventionKind::Any,
            None,
            None,
        )
        .unwrap();
        assert!(applied);

        deal_damage(&mut state, &catalog, CASTER, 4, true);
        assert_eq!(state.player(CASTER).unwrap().life, 40);
        deal_damage(&mut state, &catalog, CASTER, 3, false);
        assert_eq!(state.player(CASTER).unwrap().life, 40);

        deal_damage(&mut state, &catalog, OPPONENT, 4, false);
        assert_eq!(state.player(OPPONENT).unwrap().life, 36);
        assert_eq!(prevented_events(&state), vec![4, 3]);
    }

    #[test]
    fn cleanup_turn_expiry_removes_shield_at_current_turn_end() {
        let (catalog, mut state, entry) = setup(
            vec![],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: None,
            },
            vec![],
        );

        let current_turn = scheduler::turn(&state).number;
        let applied = apply(
            &mut state,
            &catalog,
            &entry,
            &DamagePreventionSubject::Any,
            &DamagePreventionMode::All,
            DamagePreventionKind::Combat,
            None,
            None,
        )
        .unwrap();
        assert!(applied);

        if current_turn > 0 {
            events::expire_damage_modifiers(&mut state, current_turn - 1);
            deal_damage(&mut state, &catalog, OPPONENT, 2, true);
            assert_eq!(state.player(OPPONENT).unwrap().life, 40);
            assert_eq!(prevented_events(&state), vec![2]);
        }

        events::expire_damage_modifiers(&mut state, current_turn);
        deal_damage(&mut state, &catalog, OPPONENT, 2, true);
        assert_eq!(state.player(OPPONENT).unwrap().life, 38);
    }

    const CREATURE_A: &str = "10000000-0000-0000-0000-0000000000f2";
    const CREATURE_B: &str = "10000000-0000-0000-0000-0000000000f3";

    fn creature_definition(id: &str, name: &str) -> CardDefinition {
        let pin = "2".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![],
            color_identity: vec![],
            mana_cost: None,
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

    fn setup_with_creatures(
        targets: Vec<TargetRequirement>,
        operation: Operation,
    ) -> (Catalog, State, StackEntry, ObjectRef, ObjectRef) {
        let catalog = fixture_catalog_v6(vec![
            spell_definition(targets, operation),
            creature_definition(CREATURE_A, "Creature A"),
            creature_definition(CREATURE_B, "Creature B"),
        ])
        .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-prevention-scope".into(),
                seed: 11,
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
                cards: vec![
                    FixtureCard {
                        definition: SPELL.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE_A.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE_B.into(),
                        owner: OPPONENT,
                        controller: OPPONENT,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let hand_id = state.objects_in(CASTER, Zone::Hand)[0];
        let spell_ref = state.card(hand_id).unwrap().reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let creature_a = state
            .card(state.objects_in(CASTER, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let creature_b = state
            .card(state.objects_in(OPPONENT, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let entry = StackEntry {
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
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(stack_source),
                program: ProgramRef {
                    card: SPELL.into(),
                    ability: Some(format!("{SPELL}{ABILITY_SUFFIX}")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
        };
        (catalog, state, entry, creature_a, creature_b)
    }

    fn deal_damage_from(
        state: &mut State,
        catalog: &Catalog,
        source_object: Option<ObjectRef>,
        source_controller: SeatId,
        target: DamageTarget,
        amount: u32,
        combat: bool,
    ) {
        let proposal = DamageProposal {
            source: DamageSource {
                object: source_object,
                controller: source_controller,
                keywords: DamageKeywords::default(),
                colors: SourceColors::default(),
                protection_creature: None,
            },
            target,
            amount,
            combat,
        };
        match events::prepare_damage_with_catalog(state, catalog, vec![proposal]).unwrap() {
            DamageProgress::Complete(draft) => {
                events::commit_damage_with_catalog(state, catalog, draft).unwrap();
            }
            DamageProgress::Awaiting(_) => panic!("expected unambiguous damage resolution"),
        }
    }

    #[test]
    fn defend_the_hearth_prevents_combat_damage_to_players_only() {
        let scope = DamagePreventionScope {
            target_kinds: vec![ScopeTargetKind::Player],
            ..DamagePreventionScope::default()
        };
        let (catalog, mut state, entry, creature_a, creature_b) = setup_with_creatures(
            vec![],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: Some(scope.clone()),
            },
        );

        let applied = apply(
            &mut state,
            &catalog,
            &entry,
            &DamagePreventionSubject::Any,
            &DamagePreventionMode::All,
            DamagePreventionKind::Combat,
            None,
            Some(&scope),
        )
        .unwrap();
        assert!(applied);

        // Combat damage to player is prevented.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_b),
            OPPONENT,
            DamageTarget::Player(CASTER),
            3,
            true,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 40);
        // Combat damage to creature is NOT prevented.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_b),
            OPPONENT,
            DamageTarget::Object(creature_a),
            1,
            true,
        );
        assert_eq!(state.object(creature_a).unwrap().marked_damage, 1);
        // Noncombat damage to player is NOT prevented.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_b),
            OPPONENT,
            DamageTarget::Player(CASTER),
            2,
            false,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 38);
        assert_eq!(prevented_events(&state), vec![3]);
    }

    #[test]
    fn terrifying_presence_excludes_targeted_creature_only() {
        let scope = DamagePreventionScope {
            source_characteristics_all: vec!["creature".into()],
            excluded_source_ref: Some(ScopeObjectRef::Target { slot: 0 }),
            ..DamagePreventionScope::default()
        };
        let (catalog, mut state, mut entry, creature_a, creature_b) = setup_with_creatures(
            vec![TargetRequirement::Creature],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: Some(scope.clone()),
            },
        );
        entry.object.targets = vec![Target::Object { object: creature_a }];

        let applied = apply(
            &mut state,
            &catalog,
            &entry,
            &DamagePreventionSubject::Any,
            &DamagePreventionMode::All,
            DamagePreventionKind::Combat,
            None,
            Some(&scope),
        )
        .unwrap();
        assert!(applied);

        // Excluded target creature deals combat damage normally.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_a),
            CASTER,
            DamageTarget::Player(OPPONENT),
            2,
            true,
        );
        assert_eq!(state.player(OPPONENT).unwrap().life, 38);
        // Other creature's combat damage is prevented.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_b),
            OPPONENT,
            DamageTarget::Player(CASTER),
            3,
            true,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 40);
        // Non-creature combat source is not matched by source_characteristics_all: ["creature"].
        deal_damage_from(
            &mut state,
            &catalog,
            None,
            OPPONENT,
            DamageTarget::Player(CASTER),
            1,
            true,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 39);
        assert_eq!(prevented_events(&state), vec![3]);
    }

    #[test]
    fn goblin_snowman_to_and_from_shields_isolate_source() {
        let from_scope = DamagePreventionScope {
            source_ref: Some(ScopeObjectRef::Source),
            ..DamagePreventionScope::default()
        };
        let (catalog, mut state, mut entry, creature_a, creature_b) = setup_with_creatures(
            vec![],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: Some("$stack".to_string()),
                scope: Some(from_scope.clone()),
            },
        );
        // Stack source is not on the battlefield, so the source_ref shield must fail closed.
        let skipped = apply(
            &mut state,
            &catalog,
            &entry,
            &DamagePreventionSubject::Any,
            &DamagePreventionMode::All,
            DamagePreventionKind::Combat,
            Some("$stack"),
            Some(&from_scope),
        )
        .unwrap();
        assert!(!skipped);

        entry.object.source = Some(creature_a);
        // "to" shield: prevent combat damage dealt to Goblin Snowman.
        assert!(
            apply(
                &mut state,
                &catalog,
                &entry,
                &DamagePreventionSubject::Source,
                &DamagePreventionMode::All,
                DamagePreventionKind::Combat,
                Some("$stack"),
                None,
            )
            .unwrap()
        );
        // "from" shield: prevent combat damage dealt by Goblin Snowman.
        assert!(
            apply(
                &mut state,
                &catalog,
                &entry,
                &DamagePreventionSubject::Any,
                &DamagePreventionMode::All,
                DamagePreventionKind::Combat,
                Some("$stack"),
                Some(&from_scope),
            )
            .unwrap()
        );

        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_b),
            OPPONENT,
            DamageTarget::Object(creature_a),
            2,
            true,
        );
        assert_eq!(state.object(creature_a).unwrap().marked_damage, 0);
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_a),
            CASTER,
            DamageTarget::Player(OPPONENT),
            2,
            true,
        );
        assert_eq!(state.player(OPPONENT).unwrap().life, 40);
        // Unrelated creature combat damage is untouched.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_b),
            OPPONENT,
            DamageTarget::Player(CASTER),
            2,
            true,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 38);
        assert_eq!(prevented_events(&state), vec![2, 2]);
    }

    #[test]
    fn scope_with_none_optional_refs_preserves_creature_filter() {
        let scope = DamagePreventionScope {
            source_characteristics_all: vec!["creature".into()],
            source_ref: None,
            target_ref: None,
            excluded_source_ref: None,
            excluded_target_ref: None,
            source_power_max: None,
            ..DamagePreventionScope::default()
        };
        let (catalog, mut state, entry, _creature_a, creature_b) = setup_with_creatures(
            vec![],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: Some(scope.clone()),
            },
        );

        assert!(
            apply(
                &mut state,
                &catalog,
                &entry,
                &DamagePreventionSubject::Any,
                &DamagePreventionMode::All,
                DamagePreventionKind::Combat,
                None,
                Some(&scope),
            )
            .unwrap()
        );

        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_b),
            OPPONENT,
            DamageTarget::Player(CASTER),
            3,
            true,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 40);
        deal_damage_from(
            &mut state,
            &catalog,
            None,
            OPPONENT,
            DamageTarget::Player(CASTER),
            2,
            true,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 38);
        assert_eq!(prevented_events(&state), vec![3]);
    }

    #[test]
    fn chosen_source_shield_prevents_only_chosen_source_and_validates_limit() {
        let (catalog, mut state, entry, creature_a, creature_b) = setup_with_creatures(
            vec![],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::NextInstance,
                damage_kind: DamagePreventionKind::Any,
                application_group: None,
                scope: None,
            },
        );
        let _turn = scheduler::turn(&state).number;

        assert!(
            !apply_chosen_source_shield(
                &mut state,
                &catalog,
                &entry,
                creature_b,
                &DamagePreventionSubject::Controller,
                &DamagePreventionMode::Amount {
                    amount: AmountExpr::Fixed(0),
                },
                Some(Duration::UntilEndOfTurn),
            )
            .unwrap()
        );
        assert!(
            events::build_chosen_source_shield_modifier(
                creature_b,
                Some(DamageTarget::Player(CASTER)),
                Some(0),
                None,
                "Invalid chosen source shield".into(),
            )
            .is_err()
        );

        let applied = apply_chosen_source_shield(
            &mut state,
            &catalog,
            &entry,
            creature_b,
            &DamagePreventionSubject::Controller,
            &DamagePreventionMode::NextInstance,
            Some(Duration::UntilEndOfTurn),
        )
        .unwrap();
        assert!(applied);

        // Damage from non-chosen source is untouched.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_a),
            CASTER,
            DamageTarget::Player(CASTER),
            2,
            false,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 38);

        // Next damage from chosen source is prevented once.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_b),
            OPPONENT,
            DamageTarget::Player(CASTER),
            4,
            false,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 38);
        assert_eq!(prevented_events(&state), vec![4]);

        // Subsequent damage from chosen source is no longer prevented.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_b),
            OPPONENT,
            DamageTarget::Player(CASTER),
            3,
            false,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 35);
    }

    #[test]
    fn chosen_source_redirection_redirects_only_chosen_source_and_validates_version() {
        let (catalog, mut state, mut entry, creature_a, creature_b) = setup_with_creatures(
            vec![TargetRequirement::Player],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Target { slot: 0 },
                mode: DamagePreventionMode::NextInstance,
                damage_kind: DamagePreventionKind::Any,
                application_group: None,
                scope: None,
            },
        );
        entry.object.targets = vec![Target::Player { seat: OPPONENT }];
        let _turn = scheduler::turn(&state).number;

        assert!(
            apply_chosen_source_redirection(
                &mut state,
                &catalog,
                &entry,
                creature_b,
                &DamagePreventionSubject::Controller,
                &DamagePreventionSubject::Target { slot: 0 },
                Some(Duration::UntilEndOfTurn),
                Some(99),
            )
            .is_err()
        );

        let applied = apply_chosen_source_redirection(
            &mut state,
            &catalog,
            &entry,
            creature_b,
            &DamagePreventionSubject::Controller,
            &DamagePreventionSubject::Target { slot: 0 },
            Some(Duration::UntilEndOfTurn),
            Some(1),
        )
        .unwrap();
        assert!(applied);

        // Damage from non-chosen source is not redirected.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_a),
            CASTER,
            DamageTarget::Player(CASTER),
            2,
            false,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 38);
        assert_eq!(state.player(OPPONENT).unwrap().life, 40);

        // Damage from chosen source is redirected to opponent.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_b),
            OPPONENT,
            DamageTarget::Player(CASTER),
            4,
            false,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 38);
        assert_eq!(state.player(OPPONENT).unwrap().life, 36);
    }
}
